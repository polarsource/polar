import hashlib
import json
from datetime import datetime, timedelta
from typing import Any, TypedDict, cast

import structlog
from pydantic import TypeAdapter, ValidationError
from redis.exceptions import RedisError

from polar.config import settings
from polar.integrations.slack.client import SlackClientResponseError
from polar.integrations.slack.client import client as slack_client
from polar.integrations.slack.payload import SlackPayload, get_branded_slack_payload
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.postgres import AsyncReadSession
from polar.redis import Redis

from .rules import Invariant, InvariantError

log: Logger = structlog.get_logger()

REALERT_INTERVAL = timedelta(hours=24)
ALERT_STATE_TTL = timedelta(days=7)
_UNREACHABLE_MESSAGE_ERRORS = {"message_not_found", "channel_not_found", "is_archived"}


def _alert_key(invariant_cls: type[Invariant]) -> str:
    return f"invariants:alert:{invariant_cls.__module__}.{invariant_cls.__qualname__}"


def _fingerprint(error: InvariantError) -> str:
    serialized = json.dumps(error.context, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode()).hexdigest()


def _format_invariant_failure_payload(error: InvariantError) -> SlackPayload:
    invariant_name = error.invariant.__name__
    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": ":rotating_light: Invariant Check Failed",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Invariant*\n`{invariant_name}`",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Environment*\n`{settings.ENV.value}`",
                },
            ],
        },
        {"type": "divider"},
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Failure Details*\n>{error.message}",
            },
        },
        {"type": "divider"},
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Context*\n\n```{json.dumps(error.context, indent=2, default=str)}```",
            },
        },
    ]
    return get_branded_slack_payload(
        {
            "text": f":rotating_light: Invariant check `{invariant_name}` failed",
            "blocks": blocks,
        }
    )


class _SlackMessage(TypedDict):
    channel: str
    ts: str


class _AlertState(TypedDict):
    fingerprint: str
    notified_at: datetime
    messages: list[_SlackMessage]


_alert_state_adapter = TypeAdapter(_AlertState)


async def _get_alert_state(redis: Redis, key: str) -> _AlertState | None:
    value = cast(str | None, await redis.get(key))
    if value is None:
        return None
    try:
        return _alert_state_adapter.validate_json(value)
    except ValidationError:
        return {"fingerprint": value, "notified_at": utc_now(), "messages": []}


async def _store_alert_state(redis: Redis, key: str, state: _AlertState) -> None:
    await redis.set(key, _alert_state_adapter.dump_json(state), ex=ALERT_STATE_TTL)


def _should_notify(state: _AlertState | None, fingerprint: str) -> bool:
    return (
        state is None
        or state["fingerprint"] != fingerprint
        or utc_now() - state["notified_at"] >= REALERT_INTERVAL
    )


class InvariantService:
    async def check(
        self,
        session: AsyncReadSession,
        redis: Redis,
        invariant_cls: type[Invariant],
    ) -> None:
        if (
            invariant_cls.ENVIRONMENTS is not None
            and settings.ENV not in invariant_cls.ENVIRONMENTS
        ):
            log.debug(
                "Skipping invariant in this environment",
                invariant=invariant_cls.__name__,
                environment=settings.ENV,
            )
            return

        log.debug("Checking invariant", invariant=invariant_cls.__name__)
        invariant = invariant_cls(session)
        alert_key = _alert_key(invariant_cls)
        try:
            await invariant.check()
        except InvariantError as e:
            log.warning(
                "Invariant check failed",
                invariant=e.invariant.__name__,
                message=e.message,
                context=e.context,
            )
            fingerprint = _fingerprint(e)
            state: _AlertState | None = None
            try:
                state = await _get_alert_state(redis, alert_key)
            except RedisError:
                log.exception(
                    "Failed to read invariant alert state, notifying anyway",
                    invariant=invariant_cls.__name__,
                )
            if not _should_notify(state, fingerprint):
                log.debug(
                    "Invariant failure already notified",
                    invariant=invariant_cls.__name__,
                )
                return
            message = await self._notify(_format_invariant_failure_payload(e))
            if message is None:
                return
            try:
                await _store_alert_state(
                    redis,
                    alert_key,
                    {
                        "fingerprint": fingerprint,
                        "notified_at": utc_now(),
                        "messages": [*(state["messages"] if state else []), message],
                    },
                )
            except RedisError:
                log.exception(
                    "Failed to store invariant alert state",
                    invariant=invariant_cls.__name__,
                )
        else:
            log.debug("Invariant check passed", invariant=invariant_cls.__name__)
            try:
                state = await _get_alert_state(redis, alert_key)
            except RedisError:
                log.exception(
                    "Failed to read invariant alert state",
                    invariant=invariant_cls.__name__,
                )
                return
            if state is None:
                return
            unmarked = await self._mark_resolved(state["messages"])
            try:
                if unmarked:
                    await _store_alert_state(
                        redis, alert_key, {**state, "messages": unmarked}
                    )
                else:
                    await redis.delete(alert_key)
            except RedisError:
                log.exception(
                    "Failed to update invariant alert state",
                    invariant=invariant_cls.__name__,
                )

    async def _notify(self, payload: SlackPayload) -> _SlackMessage | None:
        if not settings.SLACK_BOT_TOKEN or not settings.SLACK_CHANNEL:
            log.warning(
                "Slack bot token or channel not configured, "
                "cannot send invariant notification"
            )
            return None
        response = await slack_client.chat_post_message(
            bot_token=settings.SLACK_BOT_TOKEN,
            channel=settings.SLACK_CHANNEL,
            **payload,
        )
        return {"channel": response["channel"], "ts": response["ts"]}

    async def _mark_resolved(
        self, messages: list[_SlackMessage]
    ) -> list[_SlackMessage]:
        if not settings.SLACK_BOT_TOKEN:
            log.warning(
                "Slack bot token not configured, cannot mark invariant resolved"
            )
            return messages
        unmarked: list[_SlackMessage] = []
        for message in messages:
            try:
                await slack_client.reactions_add(
                    bot_token=settings.SLACK_BOT_TOKEN,
                    channel=message["channel"],
                    timestamp=message["ts"],
                    name="white_check_mark",
                )
            except SlackClientResponseError as e:
                if e.payload.get("error") not in _UNREACHABLE_MESSAGE_ERRORS:
                    log.exception("Failed to mark invariant alert resolved")
                    unmarked.append(message)
            except Exception:
                log.exception("Failed to mark invariant alert resolved")
                unmarked.append(message)
        return unmarked


invariant = InvariantService()
