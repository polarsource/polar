import hashlib
import json
import typing
from datetime import timedelta
from typing import Any, TypedDict

import structlog
from redis.exceptions import RedisError

from polar.config import settings
from polar.integrations.slack.client import client as slack_client
from polar.integrations.slack.payload import SlackPayload, get_branded_slack_payload
from polar.logging import Logger
from polar.postgres import AsyncReadSession
from polar.redis import Redis

from .rules import Invariant, InvariantError

log: Logger = structlog.get_logger()

REALERT_INTERVAL = timedelta(hours=24)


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
    messages: list[_SlackMessage]


async def _get_alert_state(redis: Redis, key: str) -> _AlertState | None:
    value = await redis.get(key)
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode()
    try:
        state = json.loads(value)
    except json.JSONDecodeError:
        state = None
    if not isinstance(state, dict):
        return {"fingerprint": value, "messages": []}
    return typing.cast(_AlertState, state)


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
            if state is not None and state["fingerprint"] == fingerprint:
                log.debug(
                    "Invariant failure already notified",
                    invariant=invariant_cls.__name__,
                )
                return
            message = await self._notify(_format_invariant_failure_payload(e))
            if message is None:
                return
            new_state: _AlertState = {
                "fingerprint": fingerprint,
                "messages": [*(state["messages"] if state else []), message],
            }
            try:
                await redis.set(alert_key, json.dumps(new_state), ex=REALERT_INTERVAL)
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
            await self._mark_resolved(state["messages"])
            try:
                await redis.delete(alert_key)
            except RedisError:
                log.exception(
                    "Failed to clear invariant alert state",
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

    async def _mark_resolved(self, messages: list[_SlackMessage]) -> None:
        if not settings.SLACK_BOT_TOKEN:
            return
        for message in messages:
            await slack_client.reactions_add(
                bot_token=settings.SLACK_BOT_TOKEN,
                channel=message["channel"],
                timestamp=message["ts"],
                name="white_check_mark",
            )


invariant = InvariantService()
