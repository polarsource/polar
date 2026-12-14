import hashlib
import json
from datetime import datetime, timedelta
from typing import Any, NotRequired, TypedDict, cast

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


class _SlackMessage(TypedDict):
    channel: str
    ts: str


class _AlertState(TypedDict):
    fingerprint: str
    notified_at: datetime
    messages: list[_SlackMessage]
    failing_since: NotRequired[datetime]
    resolved: NotRequired[bool]
    alert_count: NotRequired[int]


def _alert_count(state: _AlertState) -> int:
    return state.get("alert_count", len(state["messages"]))


def _slack_date(value: datetime) -> str:
    return f"<!date^{int(value.timestamp())}^{{date_short_pretty}} at {{time}}|{value.isoformat()}>"


def _format_invariant_failure_payload(
    error: InvariantError, fingerprint: str, previous: _AlertState | None
) -> SlackPayload:
    invariant_name = error.invariant.__name__
    if previous is None:
        title = ":rotating_light: Invariant Check Failed"
        text = f":rotating_light: Invariant check `{invariant_name}` failed"
    elif previous["fingerprint"] == fingerprint:
        title = ":repeat: Invariant Still Failing"
        text = f":repeat: Invariant check `{invariant_name}` is still failing"
    else:
        title = ":rotating_light: Invariant Failure Changed"
        text = f":rotating_light: Invariant check `{invariant_name}` is failing differently"
    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": title,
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
    if previous is not None:
        status = ["Unresolved"]
        if "failing_since" in previous:
            status.append(f"failing since {_slack_date(previous['failing_since'])}")
        if earlier_alerts := _alert_count(previous):
            status.append(
                f"{earlier_alerts} earlier alert{'s' if earlier_alerts > 1 else ''}"
            )
        blocks.insert(
            1,
            {
                "type": "context",
                "elements": [{"type": "mrkdwn", "text": " · ".join(status)}],
            },
        )
    return get_branded_slack_payload({"text": text, "blocks": blocks})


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
            ongoing = None if state is None or state.get("resolved") else state
            if not _should_notify(ongoing, fingerprint):
                log.debug(
                    "Invariant failure already notified",
                    invariant=invariant_cls.__name__,
                )
                return
            message = await self._notify(
                _format_invariant_failure_payload(e, fingerprint, ongoing)
            )
            if message is None:
                return
            now = utc_now()
            new_state: _AlertState = {
                "fingerprint": fingerprint,
                "notified_at": now,
                "messages": [*(state["messages"] if state else []), message],
                "alert_count": 1,
            }
            if ongoing is None:
                new_state["failing_since"] = now
            else:
                new_state["alert_count"] += _alert_count(ongoing)
                if "failing_since" in ongoing:
                    new_state["failing_since"] = ongoing["failing_since"]
            try:
                await _store_alert_state(redis, alert_key, new_state)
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
                        redis,
                        alert_key,
                        {**state, "messages": unmarked, "resolved": True},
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
