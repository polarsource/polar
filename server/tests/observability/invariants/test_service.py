import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
import time_machine
from fakeredis import FakeAsyncRedis
from pytest_mock import MockerFixture
from redis.exceptions import RedisError

from polar.config import Environment, settings
from polar.integrations.slack.client import SlackClientResponseError
from polar.observability.invariants.rules.base import Invariant, InvariantError
from polar.observability.invariants.service import (
    ALERT_STATE_TTL,
    REALERT_INTERVAL,
    _alert_key,
)
from polar.observability.invariants.service import invariant as invariant_service
from polar.postgres import AsyncSession
from polar.redis import Redis

SLACK_RESPONSE = {"ok": True, "channel": "C123", "ts": "1700000000.000100"}


@pytest.fixture
def decoding_redis() -> Redis:
    return FakeAsyncRedis(decode_responses=True)


@pytest.fixture
def slack_configured(mocker: MockerFixture) -> None:
    mocker.patch.object(settings, "SLACK_BOT_TOKEN", "token")
    mocker.patch.object(settings, "SLACK_CHANNEL", "channel")


class _AllEnvironmentsInvariant(Invariant):
    ENVIRONMENTS = None

    async def check(self) -> None:
        raise InvariantError(type(self), "always fails")


class _ProductionOnlyInvariant(Invariant):
    ENVIRONMENTS = {Environment.production}

    async def check(self) -> None:
        raise InvariantError(type(self), "always fails")


class _DecimalContextInvariant(Invariant):
    ENVIRONMENTS = None

    async def check(self) -> None:
        raise InvariantError(
            type(self),
            "always fails",
            {"differences": [Decimal(1234)], "ids": [uuid.uuid4()]},
        )


@pytest.mark.anyio
async def test_skips_invariant_outside_its_environments(
    session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
) -> None:
    mocker.patch.object(settings, "ENV", Environment.sandbox)
    check_spy = mocker.spy(_ProductionOnlyInvariant, "check")

    await invariant_service.check(session, decoding_redis, _ProductionOnlyInvariant)

    check_spy.assert_not_called()


@pytest.mark.anyio
async def test_runs_invariant_within_its_environments(
    session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
) -> None:
    mocker.patch.object(settings, "ENV", Environment.production)
    mocker.patch(
        "polar.observability.invariants.service.slack_client.chat_post_message"
    )
    check_spy = mocker.spy(_ProductionOnlyInvariant, "check")

    await invariant_service.check(session, decoding_redis, _ProductionOnlyInvariant)

    check_spy.assert_called_once()


@pytest.mark.anyio
async def test_runs_invariant_with_no_environment_restriction(
    session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
) -> None:
    mocker.patch.object(settings, "ENV", Environment.sandbox)
    mocker.patch(
        "polar.observability.invariants.service.slack_client.chat_post_message"
    )
    check_spy = mocker.spy(_AllEnvironmentsInvariant, "check")

    await invariant_service.check(session, decoding_redis, _AllEnvironmentsInvariant)

    check_spy.assert_called_once()


@pytest.mark.anyio
@pytest.mark.usefixtures("slack_configured")
async def test_notifies_when_context_is_not_natively_serializable(
    session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
) -> None:
    post_message_mock = mocker.patch(
        "polar.observability.invariants.service.slack_client.chat_post_message",
        return_value=SLACK_RESPONSE,
    )

    await invariant_service.check(session, decoding_redis, _DecimalContextInvariant)

    post_message_mock.assert_called_once()
    assert "1234" in str(post_message_mock.call_args.kwargs["blocks"])


class _TogglingInvariant(Invariant):
    ENVIRONMENTS = None
    failing_ids: list[str] = []

    async def check(self) -> None:
        if self.failing_ids:
            raise InvariantError(type(self), "fails", {"ids": self.failing_ids})


@pytest.mark.anyio
@pytest.mark.usefixtures("slack_configured")
class TestCheck:
    async def test_does_not_repeat_same_failure(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        post_message_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message",
            return_value=SLACK_RESPONSE,
        )

        await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        post_message_mock.assert_called_once()
        assert (
            0
            < await decoding_redis.ttl(_alert_key(_TogglingInvariant))
            <= int(ALERT_STATE_TTL.total_seconds())
        )

    async def test_realerts_and_keeps_earlier_messages(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        post_message_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message",
            side_effect=[
                {"ok": True, "channel": "C123", "ts": "1.1"},
                {"ok": True, "channel": "C123", "ts": "2.2"},
            ],
        )
        reactions_add_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.reactions_add"
        )
        start = datetime(2026, 1, 1, tzinfo=UTC)

        with time_machine.travel(start, tick=False):
            await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        with time_machine.travel(start + REALERT_INTERVAL, tick=False):
            await invariant_service.check(session, decoding_redis, _TogglingInvariant)
            mocker.patch.object(_TogglingInvariant, "failing_ids", [])
            await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        assert post_message_mock.call_count == 2
        assert [
            call.kwargs["timestamp"] for call in reactions_add_mock.call_args_list
        ] == ["1.1", "2.2"]

    async def test_realert_says_still_failing(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        post_message_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message",
            return_value=SLACK_RESPONSE,
        )
        start = datetime(2026, 1, 1, tzinfo=UTC)

        with time_machine.travel(start, tick=False):
            await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        with time_machine.travel(start + REALERT_INTERVAL, tick=False):
            await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        with time_machine.travel(start + 2 * REALERT_INTERVAL, tick=False):
            await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        first, second, third = (
            call.kwargs for call in post_message_mock.call_args_list
        )
        assert first["blocks"][0]["text"]["text"] == (
            ":rotating_light: Invariant Check Failed"
        )
        assert "Unresolved" not in str(first["blocks"])
        assert second["blocks"][0]["text"]["text"] == (
            ":repeat: Invariant Still Failing"
        )
        assert "still failing" in second["text"]
        assert second["blocks"][1]["elements"][0]["text"] == (
            f"Unresolved · failing since <!date^{int(start.timestamp())}"
            f"^{{date_short_pretty}} at {{time}}|{start.isoformat()}> · 1 earlier alert"
        )
        assert "· 2 earlier alerts" in third["blocks"][1]["elements"][0]["text"]
        assert (
            f"<!date^{int(start.timestamp())}^"
            in third["blocks"][1]["elements"][0]["text"]
        )

    async def test_new_failure_after_resolution_starts_fresh(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        post_message_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message",
            return_value=SLACK_RESPONSE,
        )
        mocker.patch(
            "polar.observability.invariants.service.slack_client.reactions_add"
        )

        await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        mocker.patch.object(_TogglingInvariant, "failing_ids", [])
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        assert post_message_mock.call_count == 2
        assert post_message_mock.call_args.kwargs["blocks"][0]["text"]["text"] == (
            ":rotating_light: Invariant Check Failed"
        )

    async def test_new_failure_after_unmarked_resolution_starts_fresh(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        post_message_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message",
            side_effect=[
                {"ok": True, "channel": "C123", "ts": "1.1"},
                {"ok": True, "channel": "C123", "ts": "2.2"},
                {"ok": True, "channel": "C123", "ts": "3.3"},
            ],
        )
        reactions_add_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.reactions_add",
            side_effect=[Exception("Slack is down"), None, None],
        )
        start = datetime(2026, 1, 1, tzinfo=UTC)

        with time_machine.travel(start, tick=False):
            await invariant_service.check(session, decoding_redis, _TogglingInvariant)
            mocker.patch.object(_TogglingInvariant, "failing_ids", [])
            await invariant_service.check(session, decoding_redis, _TogglingInvariant)
            mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
            await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        with time_machine.travel(start + REALERT_INTERVAL, tick=False):
            await invariant_service.check(session, decoding_redis, _TogglingInvariant)
            mocker.patch.object(_TogglingInvariant, "failing_ids", [])
            await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        second, third = (call.kwargs for call in post_message_mock.call_args_list[1:])
        assert second["blocks"][0]["text"]["text"] == (
            ":rotating_light: Invariant Check Failed"
        )
        assert "Unresolved" not in str(second["blocks"])
        assert third["blocks"][1]["elements"][0]["text"].endswith("· 1 earlier alert")
        assert [
            call.kwargs["timestamp"] for call in reactions_add_mock.call_args_list
        ] == ["1.1", "1.1", "2.2", "3.3"]
        assert not await decoding_redis.exists(_alert_key(_TogglingInvariant))

    async def test_notifies_when_failure_changes(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        post_message_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message",
            return_value=SLACK_RESPONSE,
        )

        await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a", "b"])
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        assert post_message_mock.call_count == 2
        assert post_message_mock.call_args.kwargs["blocks"][0]["text"]["text"] == (
            ":rotating_light: Invariant Failure Changed"
        )

    async def test_reacts_to_failure_messages_on_resolution(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        post_message_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message",
            side_effect=[
                {"ok": True, "channel": "C123", "ts": "1.1"},
                {"ok": True, "channel": "C123", "ts": "2.2"},
            ],
        )
        reactions_add_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.reactions_add"
        )

        await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a", "b"])
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        mocker.patch.object(_TogglingInvariant, "failing_ids", [])
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        assert post_message_mock.call_count == 2
        assert [
            (call.kwargs["channel"], call.kwargs["timestamp"], call.kwargs["name"])
            for call in reactions_add_mock.call_args_list
        ] == [("C123", "1.1", "white_check_mark"), ("C123", "2.2", "white_check_mark")]
        assert not await decoding_redis.exists(_alert_key(_TogglingInvariant))

    async def test_retries_only_unmarked_messages(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message",
            side_effect=[
                {"ok": True, "channel": "C123", "ts": "1.1"},
                {"ok": True, "channel": "C123", "ts": "2.2"},
            ],
        )
        reactions_add_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.reactions_add",
            side_effect=[Exception("Slack is down"), None, None],
        )
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a", "b"])
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        mocker.patch.object(_TogglingInvariant, "failing_ids", [])
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)
        assert await decoding_redis.exists(_alert_key(_TogglingInvariant))

        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        assert [
            call.kwargs["timestamp"] for call in reactions_add_mock.call_args_list
        ] == ["1.1", "2.2", "1.1"]
        assert not await decoding_redis.exists(_alert_key(_TogglingInvariant))

    async def test_drops_deleted_messages(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message",
            return_value=SLACK_RESPONSE,
        )
        mocker.patch(
            "polar.observability.invariants.service.slack_client.reactions_add",
            side_effect=SlackClientResponseError(
                {"ok": False, "error": "message_not_found"}
            ),
        )
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        mocker.patch.object(_TogglingInvariant, "failing_ids", [])
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        assert not await decoding_redis.exists(_alert_key(_TogglingInvariant))

    async def test_keeps_state_when_token_is_missing(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message",
            return_value=SLACK_RESPONSE,
        )
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        mocker.patch.object(_TogglingInvariant, "failing_ids", [])
        mocker.patch.object(settings, "SLACK_BOT_TOKEN", None)
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        assert await decoding_redis.exists(_alert_key(_TogglingInvariant))

    async def test_does_not_notify_resolution_without_prior_failure(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        post_message_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message"
        )

        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        post_message_mock.assert_not_called()

    async def test_notifies_when_redis_is_unavailable(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        mocker.patch.object(decoding_redis, "get", side_effect=RedisError)
        mocker.patch.object(decoding_redis, "set", side_effect=RedisError)
        post_message_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message",
            return_value=SLACK_RESPONSE,
        )

        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        post_message_mock.assert_called_once()

    async def test_passes_when_redis_is_unavailable(
        self, session: AsyncSession, decoding_redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(_TogglingInvariant, "failing_ids", ["a"])
        mocker.patch(
            "polar.observability.invariants.service.slack_client.chat_post_message",
            return_value=SLACK_RESPONSE,
        )
        reactions_add_mock = mocker.patch(
            "polar.observability.invariants.service.slack_client.reactions_add"
        )
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        mocker.patch.object(_TogglingInvariant, "failing_ids", [])
        mocker.patch.object(decoding_redis, "get", side_effect=RedisError)
        await invariant_service.check(session, decoding_redis, _TogglingInvariant)

        reactions_add_mock.assert_not_called()
