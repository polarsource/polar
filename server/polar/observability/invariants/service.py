import hashlib
import json
from datetime import timedelta
from typing import Any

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


def _format_invariant_resolved_payload(invariant_cls: type[Invariant]) -> SlackPayload:
    invariant_name = invariant_cls.__name__
    return get_branded_slack_payload(
        {
            "text": f":white_check_mark: Invariant check `{invariant_name}` resolved",
            "blocks": [
                {
                    "type": "header",
                    "text": {
                        "type": "plain_text",
                        "text": ":white_check_mark: Invariant Check Resolved",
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
            ],
        }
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
            try:
                if await redis.get(alert_key) == fingerprint:
                    log.debug(
                        "Invariant failure already notified",
                        invariant=invariant_cls.__name__,
                    )
                    return
            except RedisError:
                log.exception(
                    "Failed to read invariant alert state, notifying anyway",
                    invariant=invariant_cls.__name__,
                )
            if await self._notify(_format_invariant_failure_payload(e)):
                try:
                    await redis.set(alert_key, fingerprint, ex=REALERT_INTERVAL)
                except RedisError:
                    log.exception(
                        "Failed to store invariant alert state",
                        invariant=invariant_cls.__name__,
                    )
        else:
            log.debug("Invariant check passed", invariant=invariant_cls.__name__)
            try:
                was_alerting = await redis.exists(alert_key)
            except RedisError:
                log.exception(
                    "Failed to read invariant alert state",
                    invariant=invariant_cls.__name__,
                )
                return
            if not was_alerting:
                return
            await self._notify(_format_invariant_resolved_payload(invariant_cls))
            try:
                await redis.delete(alert_key)
            except RedisError:
                log.exception(
                    "Failed to clear invariant alert state",
                    invariant=invariant_cls.__name__,
                )

    async def _notify(self, payload: SlackPayload) -> bool:
        if not settings.SLACK_BOT_TOKEN or not settings.SLACK_CHANNEL:
            log.warning(
                "Slack bot token or channel not configured, "
                "cannot send invariant notification"
            )
            return False
        await slack_client.chat_post_message(
            bot_token=settings.SLACK_BOT_TOKEN,
            channel=settings.SLACK_CHANNEL,
            **payload,
        )
        return True


invariant = InvariantService()
