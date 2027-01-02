from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from pytest_mock import MockerFixture
from sqlalchemy.dialects import postgresql

from polar.config import settings
from polar.kit.utils import utc_now
from polar.models import (
    AuthenticationSession,
    Customer,
    CustomerEmailVerification,
    CustomerSession,
    CustomerSessionAuthenticationSession,
    CustomerSessionEmailOTP,
    EmailOTP,
    EmailVerification,
    ExternalEvent,
    Member,
    MemberSession,
    MerchantMigration,
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
    NotificationEvent,
    OAuth2Client,
    OAuth2State,
    OAuth2Token,
    Organization,
    Product,
    User,
    UserSession,
    WebhookDelivery,
    WebhookEvent,
)
from polar.models.checkout import CheckoutStatus
from polar.models.email_log import EmailLogStatus
from polar.models.external_event import ExternalEventSource
from polar.models.webhook_endpoint import WebhookEventType
from polar.oauth2.sub_type import SubType
from polar.observability.invariants.rules.expired_records_not_deleted import (
    CLEANUP_TASKS,
    ExpiredRecordsNotDeletedInvariant,
    ExpiredRecordsNotDeletedInvariantError,
)
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_checkout,
    create_email_log,
    create_webhook_endpoint,
)

RETENTION = (
    ExpiredRecordsNotDeletedInvariant.CLEANUP_INTERVAL
    + ExpiredRecordsNotDeletedInvariant.LEEWAY
)
OVERDUE = RETENTION + timedelta(hours=1)


async def create_webhook_event(
    save_fixture: SaveFixture,
    organization: Organization,
    *,
    payload: str | None,
    created_at: datetime,
) -> None:
    webhook_endpoint = await create_webhook_endpoint(
        save_fixture, organization=organization
    )
    await save_fixture(
        WebhookEvent(
            organization=organization,
            webhook_endpoint=webhook_endpoint,
            type=WebhookEventType.customer_created,
            payload=payload,
            created_at=created_at,
        )
    )


async def create_webhook_delivery(
    save_fixture: SaveFixture,
    organization: Organization,
    *,
    created_at: datetime,
) -> None:
    webhook_endpoint = await create_webhook_endpoint(
        save_fixture, organization=organization
    )
    webhook_event = WebhookEvent(
        organization=organization,
        webhook_endpoint=webhook_endpoint,
        type=WebhookEventType.customer_created,
        payload="{}",
    )
    await save_fixture(webhook_event)
    await save_fixture(
        WebhookDelivery(
            webhook_endpoint=webhook_endpoint,
            webhook_event=webhook_event,
            organization=organization,
            succeeded=True,
            http_code=200,
            response=None,
            created_at=created_at,
        )
    )


async def create_deletable_records(
    save_fixture: SaveFixture,
    user: User,
    customer: Customer,
    member: Member,
    organization: Organization,
    product: Product,
    *,
    deletable_for: timedelta,
) -> None:
    deletable_at = utc_now() - deletable_for
    epoch_deletable_at = int(deletable_at.timestamp())

    authentication_session = AuthenticationSession(
        token_identifier="a" * 16,
        token_verifier="verifier",
        expires_at=epoch_deletable_at,
        verified_factors=[],
        pending_factors=["email_otp"],
        context={},
        identity_id=None,
    )
    await save_fixture(authentication_session)

    await save_fixture(
        EmailOTP(
            code_verifier="b" * 64,
            expires_at=epoch_deletable_at,
            email=user.email,
            identity_id=user.id,
            authentication_session_id=authentication_session.id,
        )
    )
    await save_fixture(
        OAuth2State(
            token_identifier="c" * 16,
            token_verifier="verifier",
            provider="google",
            code_verifier="code-verifier",
            nonce="nonce",
            redirect_uri="https://example.com/callback",
            scope=["openid", "email"],
            expires_at=epoch_deletable_at,
            identity_id=None,
            context=None,
        )
    )
    customer_session_authentication_session = CustomerSessionAuthenticationSession(
        token_identifier="a" * 16,
        token_verifier="verifier",
        expires_at=epoch_deletable_at,
        verified_factors=[],
        pending_factors=["email_otp"],
        context={},
        identity_id=None,
    )
    await save_fixture(customer_session_authentication_session)

    await save_fixture(
        CustomerSessionEmailOTP(
            code_verifier="b" * 64,
            expires_at=epoch_deletable_at,
            email=member.email,
            identity_id=member.id,
            authentication_session_id=customer_session_authentication_session.id,
        )
    )
    await save_fixture(
        EmailVerification(
            email=user.email,
            token_hash="e" * 64,
            user_id=user.id,
            expires_at=deletable_at,
        )
    )
    await save_fixture(
        CustomerEmailVerification(
            email=customer.email,
            token_hash="f" * 64,
            customer_id=customer.id,
            organization_id=customer.organization_id,
            expires_at=deletable_at,
        )
    )
    await save_fixture(
        CustomerSession(
            token="customer_session_token",
            customer_id=customer.id,
            expires_at=deletable_at,
        )
    )
    await save_fixture(
        MemberSession(
            token="member_session_token",
            member_id=member.id,
            expires_at=deletable_at,
        )
    )
    await save_fixture(
        OAuth2Client(
            client_id="polar_ci_stale_client",
            created_at=deletable_at - timedelta(days=7),
        )
    )
    await save_fixture(
        OAuth2Token(
            client_id="polar_ci_client",
            token_type="bearer",
            access_token="access_token",
            refresh_token=None,
            scope="openid",
            sub_type=SubType.user,
            user_id=user.id,
            issued_at=epoch_deletable_at - 3600,
            expires_in=3600,
        )
    )
    await save_fixture(
        UserSession(
            token="user_session_token",
            user_agent="pytest",
            scopes=[],
            user_id=user.id,
            expires_at=deletable_at,
        )
    )
    await save_fixture(
        ExternalEvent(
            source=ExternalEventSource.stripe,
            task_name="task_name",
            external_id="handled_event",
            data={},
            handled_at=deletable_at,
            created_at=deletable_at - settings.EXTERNAL_EVENT_RETENTION_PERIOD,
        )
    )
    await create_email_log(
        save_fixture,
        created_at=deletable_at - settings.EMAIL_LOG_RETENTION_PERIOD,
    )
    await save_fixture(
        NotificationEvent(
            organization=organization,
            type="MaintainerNewProductSaleNotification",
            payload={},
            dedup_key="order",
            is_free_product=False,
            created_at=deletable_at - settings.NOTIFICATION_RETENTION_PERIOD,
        )
    )
    await create_webhook_event(
        save_fixture,
        organization,
        payload="{}",
        created_at=deletable_at - settings.WEBHOOK_EVENT_RETENTION_PERIOD,
    )
    await create_webhook_delivery(
        save_fixture,
        organization,
        created_at=deletable_at - settings.WEBHOOK_DELIVERY_RETENTION_PERIOD,
    )
    checkout = await create_checkout(
        save_fixture,
        products=[product],
        status=CheckoutStatus.expired,
        created_at=deletable_at - settings.EXPIRED_CHECKOUT_RETENTION_PERIOD,
    )
    checkout.customer_email = "john@example.com"
    await save_fixture(checkout)
    await save_fixture(
        MerchantMigration(
            organization=organization,
            source_platform=MerchantMigrationSourcePlatform.stripe,
            step=MerchantMigrationStep.activate_subscriptions,
            modified_at=deletable_at
            - settings.MERCHANT_MIGRATION_IDLE_RETENTION_PERIOD,
        )
    )


@pytest.mark.anyio
class TestCheck:
    def test_oauth2_checks_families_as_sets(self) -> None:
        task = next(
            t for t in CLEANUP_TASKS if t.actor_name == "oauth2_token.delete_expired"
        )
        sql = str(task.statement(utc_now()).compile(dialect=postgresql.dialect()))
        assert "EXCEPT" in sql
        assert "EXISTS" not in sql

    @pytest.mark.time_machine("2027-01-01T12:00:00Z", tick=False)
    @pytest.mark.parametrize(
        ("with_family", "revocation_offset", "overdue"),
        [
            pytest.param(True, None, False, id="live-family"),
            pytest.param(True, 1, False, id="revoked-after-cutoff"),
            pytest.param(True, 0, True, id="revoked-at-cutoff"),
            pytest.param(False, None, True, id="unrelated-tokens-without-family"),
        ],
    )
    async def test_oauth2_refresh_token_family(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        with_family: bool,
        revocation_offset: int | None,
        overdue: bool,
    ) -> None:
        family_id = uuid4() if with_family else None
        now = utc_now()
        cutoff = int((now - RETENTION).timestamp())
        expired = OAuth2Token(
            client_id="polar_ci_client",
            token_type="bearer",
            access_token="expired",
            refresh_token="revoked",
            refresh_token_revoked_at=cutoff - 1,
            refresh_token_family_id=family_id,
            scope="openid",
            sub_type=SubType.user,
            user_id=user.id,
            issued_at=cutoff - 7200,
            expires_in=3600,
        )
        successor = OAuth2Token(
            client_id="polar_ci_client",
            token_type="bearer",
            access_token="active",
            refresh_token="current",
            refresh_token_revoked_at=(
                0 if revocation_offset is None else cutoff + revocation_offset
            ),
            refresh_token_family_id=family_id,
            scope="openid",
            sub_type=SubType.user,
            user_id=user.id,
            issued_at=int(now.timestamp()),
            expires_in=3600,
        )
        await save_fixture(expired)
        await save_fixture(successor)

        invariant = ExpiredRecordsNotDeletedInvariant(session)
        if overdue:
            with pytest.raises(ExpiredRecordsNotDeletedInvariantError) as exc_info:
                await invariant.check()
            assert exc_info.value.context["cleanup_tasks"] == [
                "oauth2_token.delete_expired"
            ]
        else:
            await invariant.check()

    @pytest.mark.parametrize(
        "deletable_for", [-timedelta(hours=1), timedelta(minutes=5)]
    )
    async def test_records_within_cleanup_interval(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        customer: Customer,
        member: Member,
        organization: Organization,
        product: Product,
        deletable_for: timedelta,
    ) -> None:
        await create_deletable_records(
            save_fixture,
            user,
            customer,
            member,
            organization,
            product,
            deletable_for=deletable_for,
        )

        invariant = ExpiredRecordsNotDeletedInvariant(session)
        await invariant.check()

    async def test_overdue_records(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        customer: Customer,
        member: Member,
        organization: Organization,
        product: Product,
    ) -> None:
        await create_deletable_records(
            save_fixture,
            user,
            customer,
            member,
            organization,
            product,
            deletable_for=OVERDUE,
        )

        invariant = ExpiredRecordsNotDeletedInvariant(session)
        with pytest.raises(ExpiredRecordsNotDeletedInvariantError) as exc_info:
            await invariant.check()

        assert exc_info.value.context["cleanup_tasks"] == [
            cleanup_task.actor_name for cleanup_task in CLEANUP_TASKS
        ]

    async def test_reports_overdue_when_webhook_event_query_fails(
        self, session: AsyncSession, save_fixture: SaveFixture, mocker: MockerFixture
    ) -> None:
        await save_fixture(
            AuthenticationSession(
                token_identifier="a" * 16,
                token_verifier="verifier",
                expires_at=int((utc_now() - OVERDUE).timestamp()),
                verified_factors=[],
                pending_factors=["email_otp"],
                context={},
                identity_id=None,
            )
        )

        execute = session.execute
        timeout = TimeoutError()

        async def execute_or_time_out(statement: Any, *args: Any, **kwargs: Any) -> Any:
            if WebhookEvent.__table__ in statement.get_final_froms():
                raise timeout
            return await execute(statement, *args, **kwargs)

        mocker.patch.object(session, "execute", side_effect=execute_or_time_out)

        invariant = ExpiredRecordsNotDeletedInvariant(session)
        with pytest.raises(ExpiredRecordsNotDeletedInvariantError) as exc_info:
            await invariant.check()

        assert exc_info.value.context["cleanup_tasks"] == [
            "authentication_session.delete_expired"
        ]
        assert exc_info.value.__cause__ is timeout

    async def test_ignores_records_their_task_keeps(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
    ) -> None:
        deletable_at = utc_now() - OVERDUE
        await save_fixture(
            OAuth2Token(
                client_id="polar_ci_client",
                token_type="bearer",
                access_token="access_token",
                refresh_token="refresh_token",
                scope="openid",
                sub_type=SubType.user,
                user_id=user.id,
                issued_at=int(deletable_at.timestamp()) - 3600,
                expires_in=3600,
            )
        )
        await save_fixture(
            ExternalEvent(
                source=ExternalEventSource.stripe,
                task_name="task_name",
                external_id="unhandled_event",
                data={},
                handled_at=None,
                created_at=deletable_at - settings.EXTERNAL_EVENT_RETENTION_PERIOD,
            )
        )
        await create_email_log(
            save_fixture,
            created_at=utc_now()
            - settings.EMAIL_LOG_RETENTION_PERIOD
            + timedelta(days=1),
            status=EmailLogStatus.failed,
        )
        await save_fixture(
            MerchantMigration(
                organization=organization,
                source_platform=MerchantMigrationSourcePlatform.stripe,
                step=MerchantMigrationStep.completed,
                modified_at=deletable_at
                - settings.MERCHANT_MIGRATION_IDLE_RETENTION_PERIOD,
            )
        )

        invariant = ExpiredRecordsNotDeletedInvariant(session)
        await invariant.check()
