from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from pytest_mock import MockerFixture

from polar.dispute.dispute_case import DISPUTE_GREETING
from polar.dispute.tasks import (
    attach_evidence_pack,
    attach_receipt,
    auto_accept,
    enqueue_auto_accepts,
    notify_opened,
    post_dispute_greeting,
    send_response_reminders,
)
from polar.kit.utils import utc_now
from polar.models import (
    Customer,
    Dispute,
    Organization,
    Product,
    UserOrganization,
)
from polar.models.file import FileServiceTypes
from polar.models.support_case import (
    DisputeSupportCase,
    SupportCaseAudience,
    SupportCaseMessage,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
)
from polar.postgres import AsyncSession
from polar.support_case.repository import (
    DisputeSupportCaseRepository,
    SupportCaseAttachmentRepository,
    SupportCaseMessageRepository,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_dispute,
    create_dispute_case,
    create_email_log,
    create_order,
    create_payment,
)

_post_dispute_greeting = post_dispute_greeting.__wrapped__  # type: ignore[attr-defined]
_enqueue_auto_accepts = enqueue_auto_accepts.__wrapped__  # type: ignore[attr-defined]
_auto_accept = auto_accept.__wrapped__  # type: ignore[attr-defined]
_attach_receipt = attach_receipt.__wrapped__  # type: ignore[attr-defined]
_notify_opened = notify_opened.__wrapped__  # type: ignore[attr-defined]
_send_response_reminders = send_response_reminders.__wrapped__  # type: ignore[attr-defined]
_attach_evidence_pack = attach_evidence_pack.__wrapped__  # type: ignore[attr-defined]


async def _dispute(
    save_fixture: SaveFixture,
    organization: Organization,
    customer: Customer,
    product: Product,
    *,
    announced_at: datetime | None = None,
    processor_id: str = "STRIPE_DISPUTE_ID",
) -> Dispute:
    order = await create_order(save_fixture, customer=customer, product=product)
    payment = await create_payment(save_fixture, organization, order=order)
    dispute = await create_dispute(
        save_fixture, order, payment, payment_processor_id=processor_id
    )
    case = DisputeSupportCase(dispute=dispute, organization=organization)
    await save_fixture(case)
    if announced_at is not None:
        message = SupportCaseMessage(
            case=case,
            type=SupportCaseMessageType.dispute_auto_accept_scheduled,
            author_kind=SupportCaseMessageAuthorKind.system,
            audience=[SupportCaseAudience.merchant],
            created_at=announced_at,
        )
        await save_fixture(message)
    return dispute


@pytest.mark.anyio
class TestPostDisputeGreeting:
    async def test_posts_greeting(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )

        await _post_dispute_greeting(case.id)
        await session.flush()

        messages = await SupportCaseMessageRepository.from_session(
            session
        ).list_by_case(case.id, visible_to=None)
        greetings = [
            message for message in messages if message.body == DISPUTE_GREETING
        ]
        assert len(greetings) == 1
        assert greetings[0].author_kind == SupportCaseMessageAuthorKind.system

    async def test_idempotent(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )

        await _post_dispute_greeting(case.id)
        await _post_dispute_greeting(case.id)
        await session.flush()

        messages = await SupportCaseMessageRepository.from_session(
            session
        ).list_by_case(case.id, visible_to=None)
        greetings = [
            message for message in messages if message.body == DISPUTE_GREETING
        ]
        assert len(greetings) == 1


@pytest.mark.anyio
class TestEnqueueAutoAccepts:
    async def test_enqueues_only_aged_opted_in_disputes(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        organization.feature_settings = {
            "disputes_enabled": True,
            "dispute_auto_accept_enabled": True,
        }
        organization.dispute_settings = {"auto_accept_below_amount": 2500}
        await save_fixture(organization)

        aged = await _dispute(
            save_fixture,
            organization,
            customer,
            product,
            announced_at=utc_now() - timedelta(hours=48),
        )
        await _dispute(
            save_fixture, organization, customer, product, processor_id="STRIPE_FRESH"
        )

        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )
        enqueue_mock = mocker.patch("polar.dispute.tasks.enqueue_job")

        await _enqueue_auto_accepts()

        enqueue_mock.assert_called_once_with("dispute.auto_accept", aged.id)

    async def test_skips_organizations_without_a_threshold(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        organization.feature_settings = {
            "disputes_enabled": True,
            "dispute_auto_accept_enabled": True,
        }
        organization.dispute_settings = {"auto_accept_below_amount": None}
        await save_fixture(organization)
        await _dispute(
            save_fixture,
            organization,
            customer,
            product,
            announced_at=utc_now() - timedelta(hours=48),
        )

        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )
        enqueue_mock = mocker.patch("polar.dispute.tasks.enqueue_job")

        await _enqueue_auto_accepts()

        enqueue_mock.assert_not_called()

    async def test_skips_disputes_never_announced(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        organization.feature_settings = {
            "disputes_enabled": True,
            "dispute_auto_accept_enabled": True,
        }
        organization.dispute_settings = {"auto_accept_below_amount": 2500}
        await save_fixture(organization)
        await _dispute(save_fixture, organization, customer, product)

        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )
        enqueue_mock = mocker.patch("polar.dispute.tasks.enqueue_job")

        await _enqueue_auto_accepts()

        enqueue_mock.assert_not_called()


@pytest.mark.anyio
class TestAutoAccept:
    async def test_noop_when_no_longer_eligible(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        dispute = await _dispute(save_fixture, organization, customer, product)
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )
        accept_mock = mocker.patch(
            "polar.dispute.tasks.dispute_service.accept", new_callable=AsyncMock
        )

        await _auto_accept(dispute.id)

        accept_mock.assert_not_awaited()


@pytest.mark.anyio
class TestNotifyOpened:
    async def test_emails_the_managers_what_to_do(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
        user_organization_second: UserOrganization,
    ) -> None:
        organization.feature_settings = {"disputes_enabled": True}
        await save_fixture(organization)
        announced_at = utc_now()
        dispute = await _dispute(
            save_fixture, organization, customer, product, announced_at=announced_at
        )
        dispute.evidence_due_by = datetime(2026, 12, 23, 11, 53, tzinfo=UTC)
        await save_fixture(dispute)
        enqueue_email = mocker.patch("polar.dispute.tasks.enqueue_email_template")
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get", return_value=session
        )

        await _notify_opened(dispute.id)

        enqueue_email.assert_called_once()
        assert enqueue_email.call_args.kwargs["to_email_addr"] == (
            user_organization.user.email
        )
        assert enqueue_email.call_args.kwargs["subject"] == (
            f"[Action required] A $10.00 payment was disputed · {organization.name}"
        )
        props = enqueue_email.call_args.args[0].props
        assert props.respond_by == "2026-12-20T11:53:00+00:00"
        assert props.auto_accept_at == (announced_at + timedelta(hours=24)).isoformat()
        assert props.url.endswith(f"/sales/disputes/{dispute.id}")


@pytest.mark.anyio
class TestSendResponseReminders:
    async def test_reminds_once_a_week_after_opening_and_before_the_deadline(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        organization.feature_settings = {"disputes_enabled": True}
        await save_fixture(organization)
        now = utc_now()

        async def dispute_due_in(
            days: int, processor_id: str, opened_days_ago: int = 5
        ) -> Dispute:
            dispute = await _dispute(
                save_fixture, organization, customer, product, processor_id=processor_id
            )
            dispute.evidence_due_by = now + timedelta(days=days + 3)
            dispute.created_at = now - timedelta(days=opened_days_ago)
            await save_fixture(dispute)
            return dispute

        due_soon = await dispute_due_in(2, "du_due_soon")
        await dispute_due_in(10, "du_due_later")
        week_old = await dispute_due_in(10, "du_week_old", opened_days_ago=8)
        answered = await dispute_due_in(2, "du_answered")
        case = await DisputeSupportCaseRepository.from_session(session).get_by_dispute(
            answered.id
        )
        assert case is not None
        await save_fixture(
            SupportCaseMessage(
                case=case,
                type=SupportCaseMessageType.chat,
                author_kind=SupportCaseMessageAuthorKind.merchant,
                audience=[SupportCaseAudience.merchant],
            )
        )
        reminded = await dispute_due_in(2, "du_reminded")
        email_log = await create_email_log(save_fixture, created_at=now)
        email_log.deduplication_key = (
            f"dispute_response_reminder:{reminded.id}:before_deadline"
        )
        await save_fixture(email_log)
        enqueue_email = mocker.patch("polar.dispute.tasks.enqueue_email_template")
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get", return_value=session
        )

        await _send_response_reminders()

        assert [
            call.kwargs["deduplication_key"] for call in enqueue_email.call_args_list
        ] == [
            f"dispute_response_reminder:{week_old.id}:week_after_opening",
            f"dispute_response_reminder:{due_soon.id}:before_deadline",
        ]
        assert enqueue_email.call_args.kwargs["to_email_addr"] == (
            user_organization.user.email
        )
        props = enqueue_email.call_args.args[0].props
        assert props.respond_by == (now + timedelta(days=2)).isoformat()
        assert props.url.endswith(f"/sales/disputes/{due_soon.id}")


@pytest.mark.anyio
class TestAttachReceipt:
    async def test_stores_the_order_receipt_on_the_case(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        order = case.dispute.order
        order.receipt_number = "RCPT-1"
        order.receipt_path = "receipts/receipt.pdf"
        await save_fixture(order)
        mocker.patch(
            "polar.dispute.tasks.receipt_service.download_pdf",
            return_value=b"%PDF-receipt",
        )
        mocker.patch(
            "polar.support_case.tasks.S3_SERVICES",
            {FileServiceTypes.support_case_attachment: MagicMock()},
        )
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get", return_value=session
        )

        await _attach_receipt(case.id)

        attachments = await SupportCaseAttachmentRepository.from_session(
            session
        ).list_by_case(case.id)
        assert [attachment.file.name for attachment in attachments] == ["receipt.pdf"]
        assert attachments[0].message_id is None


@pytest.mark.anyio
class TestAttachEvidencePack:
    async def test_stores_the_platform_records_on_the_case(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        mocker.patch(
            "polar.support_case.tasks.S3_SERVICES",
            {FileServiceTypes.support_case_attachment: MagicMock()},
        )
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get", return_value=session
        )

        await _attach_evidence_pack(case.id)

        attachments = await SupportCaseAttachmentRepository.from_session(
            session
        ).list_by_case(case.id)
        assert [attachment.file.name for attachment in attachments] == [
            "service-documentation.pdf"
        ]
