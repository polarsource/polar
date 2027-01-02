from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import Column, ColumnElement, Select, and_, func, select
from sqlalchemy.sql.visitors import iterate

from polar.checkout.repository import expired_pending_anonymization
from polar.config import settings
from polar.kit.db.models import RecordModel
from polar.kit.utils import utc_now
from polar.models import (
    AuthenticationSession,
    Checkout,
    CustomerEmailVerification,
    CustomerSession,
    CustomerSessionAuthenticationSession,
    CustomerSessionEmailOTP,
    EmailLog,
    EmailOTP,
    EmailVerification,
    ExternalEvent,
    MemberSession,
    MerchantMigration,
    NotificationEvent,
    OAuth2Client,
    OAuth2State,
    UserSession,
    WebhookDelivery,
    WebhookEvent,
)
from polar.models.merchant_migration import MERCHANT_MIGRATION_FINISHED_STEPS
from polar.oauth2.repository import OAuth2TokenRepository, stale_oauth2_client

from .base import Invariant, InvariantError


@dataclass(frozen=True)
class CleanupTask:
    actor_name: str
    model: type[RecordModel]
    deletable_clause: Callable[[datetime], ColumnElement[bool]]

    def statement(self, cutoff: datetime) -> Select[UUID]:
        clause = self.deletable_clause(cutoff)
        statement = select(self.model.id).where(clause).limit(1)
        # Steer created_at-bounded queries to their (partial) created_at index;
        # without it the planner may pick a seq scan over the whole table.
        if any(
            isinstance(element, Column) and element.key == "created_at"
            for element in iterate(clause)
        ):
            statement = statement.order_by(self.model.created_at)
        return statement


@dataclass(frozen=True)
class CleanupQuery:
    actor_name: str
    statement: Callable[[datetime], Select[int]]


CLEANUP_TASKS: tuple[CleanupTask | CleanupQuery, ...] = (
    CleanupTask(
        "authentication_session.delete_expired",
        AuthenticationSession,
        lambda cutoff: AuthenticationSession.expires_at < int(cutoff.timestamp()),
    ),
    CleanupTask(
        "email_otp.delete_expired",
        EmailOTP,
        lambda cutoff: EmailOTP.expires_at < int(cutoff.timestamp()),
    ),
    CleanupTask(
        "oauth2_state.delete_expired",
        OAuth2State,
        lambda cutoff: OAuth2State.expires_at < int(cutoff.timestamp()),
    ),
    CleanupTask(
        "customer_session_authentication_session.delete_expired",
        CustomerSessionAuthenticationSession,
        lambda cutoff: (
            CustomerSessionAuthenticationSession.expires_at < int(cutoff.timestamp())
        ),
    ),
    CleanupTask(
        "customer_session_email_otp.delete_expired",
        CustomerSessionEmailOTP,
        lambda cutoff: CustomerSessionEmailOTP.expires_at < int(cutoff.timestamp()),
    ),
    CleanupTask(
        "email_update.delete_expired_record",
        EmailVerification,
        lambda cutoff: EmailVerification.expires_at < cutoff,
    ),
    CleanupTask(
        "customer_email_update.delete_expired",
        CustomerEmailVerification,
        lambda cutoff: CustomerEmailVerification.expires_at < cutoff,
    ),
    CleanupTask(
        "customer_session.delete_expired",
        CustomerSession,
        lambda cutoff: CustomerSession.expires_at < cutoff,
    ),
    CleanupTask(
        "member_session.delete_expired",
        MemberSession,
        lambda cutoff: MemberSession.expires_at < cutoff,
    ),
    CleanupQuery(
        "oauth2_token.delete_expired",
        OAuth2TokenRepository.overdue_statement,
    ),
    CleanupTask(
        "oauth2_client.delete_stale",
        OAuth2Client,
        stale_oauth2_client,
    ),
    CleanupTask(
        "auth.delete_expired",
        UserSession,
        lambda cutoff: UserSession.expires_at < cutoff,
    ),
    CleanupTask(
        "external_event.prune",
        ExternalEvent,
        lambda cutoff: and_(
            ExternalEvent.handled_at < cutoff,
            ExternalEvent.created_at
            < cutoff - settings.EXTERNAL_EVENT_RETENTION_PERIOD,
        ),
    ),
    CleanupTask(
        "email_log.prune",
        EmailLog,
        lambda cutoff: (
            EmailLog.created_at < cutoff - settings.EMAIL_LOG_RETENTION_PERIOD
        ),
    ),
    CleanupTask(
        "notifications.prune",
        NotificationEvent,
        lambda cutoff: (
            NotificationEvent.created_at
            < cutoff - settings.NOTIFICATION_RETENTION_PERIOD
        ),
    ),
    CleanupTask(
        "checkout.anonymize_expired",
        Checkout,
        lambda cutoff: and_(
            *expired_pending_anonymization(
                cutoff - settings.EXPIRED_CHECKOUT_RETENTION_PERIOD
            )
        ),
    ),
    CleanupTask(
        "merchant_migration.close_idle",
        MerchantMigration,
        lambda cutoff: and_(
            MerchantMigration.deleted_at.is_(None),
            MerchantMigration.step.not_in(MERCHANT_MIGRATION_FINISHED_STEPS),
            func.coalesce(MerchantMigration.modified_at, MerchantMigration.created_at)
            < cutoff - settings.MERCHANT_MIGRATION_IDLE_RETENTION_PERIOD,
        ),
    ),
    CleanupTask(
        "webhook_delivery.prune",
        WebhookDelivery,
        lambda cutoff: (
            WebhookDelivery.created_at
            < cutoff - settings.WEBHOOK_DELIVERY_RETENTION_PERIOD
        ),
    ),
    # Last: this query is slow on the large webhook_events table and can time out,
    # which must not prevent the other cleanup tasks from being checked.
    CleanupTask(
        "webhook_event.archive",
        WebhookEvent,
        lambda cutoff: and_(
            WebhookEvent.payload.is_not(None),
            WebhookEvent.created_at < cutoff - settings.WEBHOOK_EVENT_RETENTION_PERIOD,
        ),
    ),
)


class ExpiredRecordsNotDeletedInvariantError(InvariantError):
    def __init__(self, actor_names: Sequence[str]) -> None:
        super().__init__(
            ExpiredRecordsNotDeletedInvariant,
            f"Found records past their retention period for {len(actor_names)} "
            "cleanup tasks; they may have stopped running.",
            {"cleanup_tasks": list(actor_names)},
        )


class ExpiredRecordsNotDeletedInvariant(Invariant):
    """
    Records past their retention period must be deleted by their cleanup task.

    Each cleanup task runs once a day, so a record is only overdue once it has been
    deletable for a full cleanup cycle, plus some leeway for the task to complete.
    """

    CLEANUP_INTERVAL = timedelta(days=1)
    LEEWAY = timedelta(hours=1)

    async def check(self) -> None:
        cutoff = utc_now() - self.CLEANUP_INTERVAL - self.LEEWAY
        overdue: list[str] = []
        for cleanup_task in CLEANUP_TASKS:
            try:
                result = await self.session.execute(cleanup_task.statement(cutoff))
            except Exception as e:
                # Still report what was found so far rather than losing it
                if overdue:
                    raise ExpiredRecordsNotDeletedInvariantError(overdue) from e
                raise
            if result.scalar_one_or_none() is not None:
                overdue.append(cleanup_task.actor_name)

        if overdue:
            raise ExpiredRecordsNotDeletedInvariantError(overdue)
