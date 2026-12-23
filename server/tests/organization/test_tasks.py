import json
import uuid
from datetime import timedelta
from unittest.mock import AsyncMock, Mock

import httpx2
import pytest
import stripe as stripe_lib
from dramatiq import Message
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.config import settings
from polar.kit.db.postgres import AsyncSession
from polar.kit.utils import utc_now
from polar.models import (
    Notification,
    NotificationEvent,
    Organization,
    User,
    UserOrganization,
)
from polar.models.organization import OrganizationStatus
from polar.models.user_organization import OrganizationRole
from polar.organization.tasks import (
    OrganizationDoesNotExist,
    evaluate_website_risk,
    organization_cancel_expired_subscriptions,
    organization_created,
    organization_offboarded,
    organization_under_review,
    sync_payout_account_website,
)
from polar.organization_review.repository import OrganizationRiskSignalRepository
from tests.fixtures.database import SaveFixture
from tests.fixtures.notifications import DeliverEmails, assert_default_sender_emails
from tests.fixtures.random_objects import create_payout_account


@pytest.mark.anyio
class TestOrganizationCreated:
    async def test_not_existing_organization(self, session: AsyncSession) -> None:
        # then
        session.expunge_all()

        with pytest.raises(OrganizationDoesNotExist):
            await organization_created(uuid.uuid4())

    async def test_existing_organization(
        self, organization: Organization, session: AsyncSession
    ) -> None:
        # then
        session.expunge_all()

        await organization_created(organization.id)


@pytest.mark.anyio
class TestOrganizationUnderReview:
    async def test_not_existing_organization(self, session: AsyncSession) -> None:
        # then
        session.expunge_all()

        with pytest.raises(OrganizationDoesNotExist):
            await organization_under_review(uuid.uuid4())

    async def test_review_status_eligible(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        # Org in REVIEW status → auto-approve eligible (no prior review needed)
        organization.status = OrganizationStatus.REVIEW
        await save_fixture(organization)

        session.expunge_all()

        enqueue_job_mock = mocker.patch("polar.organization.tasks.enqueue_job")

        await organization_under_review(organization.id)

        enqueue_job_mock.assert_any_call(
            "organization_review.run_agent",
            organization_id=organization.id,
            auto_approve_eligible=True,
        )
        enqueue_job_mock.assert_any_call(
            "organization.evaluate_website_risk",
            organization_id=organization.id,
        )

    async def test_non_review_status_not_eligible(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        organization.status = OrganizationStatus.CREATED
        await save_fixture(organization)

        session.expunge_all()

        enqueue_job_mock = mocker.patch("polar.organization.tasks.enqueue_job")

        await organization_under_review(organization.id)

        enqueue_job_mock.assert_any_call(
            "organization_review.run_agent",
            organization_id=organization.id,
            auto_approve_eligible=False,
        )
        enqueue_job_mock.assert_any_call(
            "organization.evaluate_website_risk",
            organization_id=organization.id,
        )


@pytest.mark.anyio
class TestOrganizationOffboarded:
    async def test_not_existing_organization(self, session: AsyncSession) -> None:
        session.expunge_all()

        with pytest.raises(OrganizationDoesNotExist):
            await organization_offboarded(uuid.uuid4())

    @pytest.mark.parametrize(
        "status", [OrganizationStatus.OFFBOARDED, OrganizationStatus.BLOCKED]
    )
    async def test_emails_every_member(
        self,
        status: OrganizationStatus,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        member_by_role_settings_off: dict[OrganizationRole, User],
        deliver_emails: DeliverEmails,
    ) -> None:
        organization.status = status
        await save_fixture(organization)
        session.expunge_all()

        await organization_offboarded(organization.id)

        assert_default_sender_emails(
            await deliver_emails(),
            member_by_role_settings_off.values(),
            template="organization_offboarded",
            subject=f"{organization.name} has been offboarded from Polar",
            props={
                "organization_name": organization.name,
                "account_url": (
                    f"{settings.FRONTEND_BASE_URL}/dashboard/{organization.slug}"
                    "/finance/account"
                ),
            },
        )

    async def test_offboarded_again_notifies_again(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        deliver_emails: DeliverEmails,
    ) -> None:
        organization.status = OrganizationStatus.OFFBOARDED
        first, second = utc_now() - timedelta(days=90), utc_now()

        sent = []
        for offboarded_at in (first, first, second):
            organization.status_updated_at = offboarded_at
            await save_fixture(organization)
            await organization_offboarded(organization.id)
            sent.append(len(await deliver_emails()))

        assert sent == [1, 0, 1]
        events = (await session.scalars(select(NotificationEvent))).all()
        assert {(event.type, event.dedup_key) for event in events} == {
            ("organization_offboarded", f"{organization.id}:{instant.isoformat()}")
            for instant in (first, second)
        }
        assert {event.organization_id for event in events} == {organization.id}
        inbox = (await session.scalars(select(Notification.user_id))).all()
        assert inbox == [user_organization.user_id] * 2


@pytest.mark.anyio
class TestOrganizationCancelExpiredSubscriptions:
    async def test_invokes_service(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
    ) -> None:
        cancel_mock = mocker.patch(
            "polar.organization.tasks.organization_service."
            "cancel_expired_organizations_subscriptions"
        )

        await organization_cancel_expired_subscriptions()

        cancel_mock.assert_called_once()


@pytest.mark.anyio
class TestSyncPayoutAccountWebsite:
    async def test_pushes_website_to_stripe(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        organization.website = "https://example.com"
        await save_fixture(organization)
        payout_account = await create_payout_account(
            save_fixture, organization, user, stripe_id="acct_website_sync"
        )
        update_website_mock = mocker.patch(
            "polar.organization.service.stripe_service.update_account_website",
            new=AsyncMock(),
        )

        await sync_payout_account_website(organization.id)

        update_website_mock.assert_awaited_once_with(
            payout_account.stripe_id, "https://example.com"
        )

    async def test_rejection_does_not_raise(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        organization.website = "https://example.com"
        await save_fixture(organization)
        await create_payout_account(
            save_fixture, organization, user, stripe_id="acct_website_sync"
        )
        mocker.patch(
            "polar.organization.service.stripe_service.update_account_website",
            new=AsyncMock(
                side_effect=stripe_lib.InvalidRequestError("Invalid URL", None)
            ),
        )

        await sync_payout_account_website(organization.id)


@pytest.mark.anyio
class TestEvaluateWebsiteRisk:
    async def test_triggers_evaluation_for_org_with_website(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        current_message: Message[None],
        http_mocks: dict[tuple[str, str], Mock],
    ) -> None:
        mocker.patch.object(
            settings, "STRIPE_ACCOUNT_RISK_WEBHOOK_SECRET", "whsec_test"
        )
        organization.website = "  https://example.com  "
        await save_fixture(organization)
        evaluate_mock = Mock(
            return_value=httpx2.Response(200, json={"id": "acctevl_123"})
        )
        http_mocks["POST", "https://api.stripe.com/v2/signals/account_evaluations"] = (
            evaluate_mock
        )

        await evaluate_website_risk(organization.id)

        evaluate_mock.assert_called_once()
        request = evaluate_mock.call_args.args[0]
        assert request.headers["Idempotency-Key"] == current_message.message_id
        assert json.loads(request.content)["account_details"]["data"]["defaults"] == {
            "profile": {"business_url": "https://example.com"}
        }
        pending = await OrganizationRiskSignalRepository.from_session(
            session
        ).get_by_account_evaluation("acctevl_123")
        assert pending is not None
        assert pending.organization_id == organization.id
        assert pending.account_evaluation_id == "acctevl_123"

    async def test_noop_without_website(
        self,
        mocker: MockerFixture,
        organization: Organization,
    ) -> None:
        mocker.patch.object(
            settings, "STRIPE_ACCOUNT_RISK_WEBHOOK_SECRET", "whsec_test"
        )
        evaluate_mock = mocker.patch(
            "polar.organization.service.stripe_service.create_website_risk_evaluation",
            new=AsyncMock(),
        )

        await evaluate_website_risk(organization.id)

        evaluate_mock.assert_not_awaited()

    async def test_evaluation_rejection_does_not_raise(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        mocker.patch.object(
            settings, "STRIPE_ACCOUNT_RISK_WEBHOOK_SECRET", "whsec_test"
        )
        organization.website = "https://example.com"
        await save_fixture(organization)
        mocker.patch(
            "polar.organization.service.stripe_service.create_website_risk_evaluation",
            new=AsyncMock(
                side_effect=stripe_lib.InvalidRequestError(
                    "The account or account data does not have the required fields"
                    " to perform requested evaluations.",
                    None,
                )
            ),
        )

        await evaluate_website_risk(organization.id)

    async def test_noop_when_secret_unset(
        self,
        mocker: MockerFixture,
        organization: Organization,
    ) -> None:
        mocker.patch.object(settings, "STRIPE_ACCOUNT_RISK_WEBHOOK_SECRET", "")
        evaluate_mock = mocker.patch(
            "polar.organization.service.stripe_service.create_website_risk_evaluation",
            new=AsyncMock(),
        )

        await evaluate_website_risk(organization.id)

        evaluate_mock.assert_not_awaited()
