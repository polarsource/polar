import json
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, call

import pytest
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.config import settings
from polar.dispute.dispute_case import DISPUTE_GREETING
from polar.dispute.tasks import (
    attach_evidence_pack,
    attach_receipt,
    auto_accept,
    enqueue_auto_accepts,
    enqueue_response_reminders,
    notify_opened,
    notify_status_changed,
    post_dispute_greeting,
    send_response_reminder,
)
from polar.email.tasks import email_send
from polar.kit.utils import utc_now
from polar.models import (
    Customer,
    Dispute,
    NotificationEvent,
    Organization,
    Product,
    User,
    UserOrganization,
)
from polar.models.dispute import DisputeStatus
from polar.models.file import FileServiceTypes
from polar.models.support_case import (
    DisputeSupportCase,
    SupportCaseAudience,
    SupportCaseMessage,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
)
from polar.models.user_organization import OrganizationRole
from polar.postgres import AsyncSession
from polar.support_case.repository import (
    DisputeSupportCaseRepository,
    SupportCaseAttachmentRepository,
    SupportCaseMessageRepository,
)
from polar.worker import get_message_timestamp
from tests.fixtures.database import SaveFixture
from tests.fixtures.notifications import DeliverEmails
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
_enqueue_response_reminders = enqueue_response_reminders.__wrapped__  # type: ignore[attr-defined]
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
        organization.feature_settings = {"dispute_auto_accept_enabled": True}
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
        organization.feature_settings = {"dispute_auto_accept_enabled": True}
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
        organization.feature_settings = {"dispute_auto_accept_enabled": True}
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


def _expected_emails(
    recipients: Iterable[User],
    organization: Organization,
    dispute: Dispute,
    *,
    template: str,
    subject: str,
    props: Mapping[str, str | None],
    utm_content: str | None = None,
) -> list[dict[str, Any]]:
    url = (
        f"{settings.FRONTEND_BASE_URL}/dashboard/{organization.slug}"
        f"/sales/disputes/{dispute.id}?utm_source=email&utm_campaign={template}"
    )
    if utm_content is not None:
        url += f"&utm_content={utm_content}"
    return [
        {
            "to_email_addr": recipient.email,
            "subject": subject,
            "html_content": None,
            "template": template,
            "props_json": json.dumps(
                {
                    "email": recipient.email,
                    "organization_name": organization.name,
                    "amount": "$10.00",
                    **props,
                    "url": url,
                },
                separators=(",", ":"),
                ensure_ascii=False,
            ),
            "from_name": settings.EMAIL_FROM_NAME,
            "from_email_addr": f"noreply@{settings.EMAIL_FROM_DOMAIN}",
            "email_headers": None,
            "reply_to_name": None,
            "reply_to_email_addr": None,
            "attachments": None,
            "unsuppress": False,
        }
        for recipient in sorted(recipients, key=lambda user: user.email)
    ]


def _comparable(emails: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """`deduplication_key` stays in `email_logs`: the recipient never sees it."""
    return sorted(
        (
            {key: value for key, value in email.items() if key != "deduplication_key"}
            for email in emails
        ),
        key=lambda email: email["to_email_addr"],
    )


@pytest.mark.anyio
class TestNotifyOpened:
    async def test_emails_the_managers_what_to_do(
        self,
        deliver_emails: DeliverEmails,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        member_by_role_settings_off: dict[OrganizationRole, User],
    ) -> None:
        announced_at = utc_now()
        dispute = await _dispute(
            save_fixture, organization, customer, product, announced_at=announced_at
        )
        dispute.evidence_due_by = datetime(2026, 12, 23, 11, 53, tzinfo=UTC)
        await save_fixture(dispute)

        await notify_opened(dispute.id)

        assert _comparable(await deliver_emails()) == _expected_emails(
            [
                member_by_role_settings_off[OrganizationRole.owner],
                member_by_role_settings_off[OrganizationRole.admin],
            ],
            organization,
            dispute,
            template="dispute_opened",
            subject=(
                f"[Action required] A $10.00 payment was disputed · {organization.name}"
            ),
            props={
                "respond_by": "2026-12-20T11:53:00+00:00",
                "auto_accept_at": (announced_at + timedelta(hours=24)).isoformat(),
            },
        )

    async def test_sends_once_per_opening(
        self,
        deliver_emails: DeliverEmails,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        dispute = await _dispute(save_fixture, organization, customer, product)
        enqueued_at = get_message_timestamp().isoformat()
        opened_at = "2026-12-01T10:00:00+00:00"
        reopened_at = "2026-12-05T10:00:00+00:00"

        sent = []
        # Jobs enqueued before `changed_at` existed don't carry it.
        for changed_at in (None, None, opened_at, opened_at, reopened_at):
            await notify_opened(dispute.id, changed_at=changed_at)
            sent.append(len(await deliver_emails()))

        assert sent == [1, 0, 1, 0, 1]
        events = (await session.scalars(select(NotificationEvent))).all()
        assert {(event.type, event.dedup_key) for event in events} == {
            ("dispute_opened", f"{dispute.id}:{enqueued_at}"),
            ("dispute_opened", f"{dispute.id}:{opened_at}"),
            ("dispute_opened", f"{dispute.id}:{reopened_at}"),
        }

    async def test_leaves_out_an_auto_accept_date_that_has_passed(
        self,
        deliver_emails: DeliverEmails,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        dispute = await _dispute(
            save_fixture,
            organization,
            customer,
            product,
            announced_at=utc_now() - timedelta(hours=25),
        )

        await notify_opened(dispute.id)

        [email] = await deliver_emails()
        assert json.loads(email["props_json"])["auto_accept_at"] is None


@pytest.mark.anyio
class TestEnqueueResponseReminders:
    async def test_enqueues_each_reminder_once_for_unanswered_disputes(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        now = utc_now()
        case_repository = DisputeSupportCaseRepository.from_session(session)

        async def dispute_due_in(
            days: int, processor_id: str, opened_days_ago: int = 5
        ) -> tuple[Dispute, DisputeSupportCase]:
            dispute = await _dispute(
                save_fixture, organization, customer, product, processor_id=processor_id
            )
            dispute.evidence_due_by = now + timedelta(days=days + 3)
            dispute.created_at = now - timedelta(days=30)
            await save_fixture(dispute)
            case = await case_repository.get_by_dispute(dispute.id)
            assert case is not None
            case.created_at = now - timedelta(days=opened_days_ago)
            await save_fixture(case)
            return dispute, case

        due_soon, _ = await dispute_due_in(2, "du_due_soon")
        await dispute_due_in(10, "du_due_later")
        week_old, _ = await dispute_due_in(10, "du_week_old", opened_days_ago=8)
        _, answered_case = await dispute_due_in(2, "du_answered")
        await save_fixture(
            SupportCaseMessage(
                case=answered_case,
                type=SupportCaseMessageType.chat,
                author_kind=SupportCaseMessageAuthorKind.merchant,
                audience=[SupportCaseAudience.merchant],
            )
        )
        reminded, _ = await dispute_due_in(2, "du_reminded")
        email_log = await create_email_log(save_fixture, created_at=now)
        email_log.deduplication_key = (
            f"dispute_response_reminder:{reminded.id}:before_deadline"
        )
        await save_fixture(email_log)
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get", return_value=session
        )
        enqueue_mock = mocker.patch("polar.dispute.tasks.enqueue_job")

        await _enqueue_response_reminders()

        assert enqueue_mock.call_count == 2
        enqueue_mock.assert_has_calls(
            [
                call(
                    "dispute.send_response_reminder", week_old.id, "week_after_opening"
                ),
                call("dispute.send_response_reminder", due_soon.id, "before_deadline"),
            ],
            any_order=True,
        )

    async def test_skips_deleted_organization(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        now = utc_now()
        dispute = await _dispute(save_fixture, organization, customer, product)
        dispute.evidence_due_by = now + timedelta(days=5)
        await save_fixture(dispute)
        case_repository = DisputeSupportCaseRepository.from_session(session)
        case = await case_repository.get_by_dispute(dispute.id)
        assert case is not None
        case.created_at = now - timedelta(days=5)
        await save_fixture(case)
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get", return_value=session
        )
        enqueue_mock = mocker.patch("polar.dispute.tasks.enqueue_job")

        await _enqueue_response_reminders()
        enqueue_mock.assert_called_once_with(
            "dispute.send_response_reminder", dispute.id, "before_deadline"
        )
        enqueue_mock.reset_mock()

        organization.set_deleted_at()
        await save_fixture(organization)
        await _enqueue_response_reminders()

        enqueue_mock.assert_not_called()


@pytest.mark.anyio
class TestSendResponseReminder:
    async def test_emails_the_managers_the_respond_by_date(
        self,
        deliver_emails: DeliverEmails,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        member_by_role_settings_off: dict[OrganizationRole, User],
    ) -> None:
        dispute = await _dispute(save_fixture, organization, customer, product)
        dispute.evidence_due_by = datetime(2026, 12, 23, 11, 53, tzinfo=UTC)
        await save_fixture(dispute)

        await send_response_reminder(dispute.id, "before_deadline")

        emails = await deliver_emails()
        assert {email["deduplication_key"] for email in emails} == {
            f"dispute_response_reminder:{dispute.id}:before_deadline"
        }
        assert _comparable(emails) == _expected_emails(
            [
                member_by_role_settings_off[OrganizationRole.owner],
                member_by_role_settings_off[OrganizationRole.admin],
            ],
            organization,
            dispute,
            template="dispute_response_reminder",
            subject=(
                "[Action required] A $10.00 dispute still needs your response · "
                f"{organization.name}"
            ),
            props={"respond_by": "2026-12-20T11:53:00+00:00"},
            utm_content="before_deadline",
        )

    async def test_sends_each_reminder_once(
        self,
        mocker: MockerFixture,
        deliver_emails: DeliverEmails,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        dispute = await _dispute(save_fixture, organization, customer, product)
        dispute.evidence_due_by = utc_now() + timedelta(days=5)
        await save_fixture(dispute)
        case = await DisputeSupportCaseRepository.from_session(session).get_by_dispute(
            dispute.id
        )
        assert case is not None
        case.created_at = utc_now() - timedelta(days=5)
        await save_fixture(case)
        enqueue_mock = mocker.patch("polar.dispute.tasks.enqueue_job")

        await enqueue_response_reminders()
        job = call("dispute.send_response_reminder", dispute.id, "before_deadline")
        assert enqueue_mock.call_args_list == [job]

        await send_response_reminder(dispute.id, "before_deadline")
        [email] = await deliver_emails()
        await send_response_reminder(dispute.id, "before_deadline")
        assert await deliver_emails() == []

        await email_send(**email)
        await enqueue_response_reminders()
        assert enqueue_mock.call_args_list == [job]


@pytest.mark.anyio
class TestNotifyStatusChanged:
    @pytest.mark.parametrize(
        ("status", "message_type", "update", "subject"),
        [
            (DisputeStatus.under_review, None, "under_review", "is under review"),
            (DisputeStatus.won, None, "won", "was won"),
            (DisputeStatus.lost, None, "lost", "was lost"),
            (
                DisputeStatus.lost,
                SupportCaseMessageType.merchant_accepted,
                "accepted",
                "was accepted",
            ),
            (
                DisputeStatus.lost,
                SupportCaseMessageType.dispute_auto_accepted,
                "accepted_automatically",
                "was accepted automatically",
            ),
        ],
    )
    async def test_emails_the_managers_the_new_status(
        self,
        status: DisputeStatus,
        message_type: SupportCaseMessageType | None,
        update: str,
        subject: str,
        deliver_emails: DeliverEmails,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        member_by_role_settings_off: dict[OrganizationRole, User],
    ) -> None:
        case = await create_dispute_case(
            save_fixture, organization, customer, product, dispute_status=status
        )
        if message_type is not None:
            await save_fixture(
                SupportCaseMessage(
                    case=case,
                    type=message_type,
                    author_kind=SupportCaseMessageAuthorKind.system,
                    audience=[SupportCaseAudience.merchant],
                )
            )

        await notify_status_changed(case.dispute.id, status)

        assert _comparable(await deliver_emails()) == _expected_emails(
            [
                member_by_role_settings_off[OrganizationRole.owner],
                member_by_role_settings_off[OrganizationRole.admin],
            ],
            organization,
            case.dispute,
            template="dispute_status_changed",
            subject=f"A $10.00 dispute {subject} · {organization.name}",
            props={"update": update},
            utm_content=update,
        )

    async def test_sends_once_per_change(
        self,
        deliver_emails: DeliverEmails,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        dispute = await _dispute(save_fixture, organization, customer, product)
        enqueued_at = get_message_timestamp().isoformat()
        won_at = "2026-12-01T10:00:00+00:00"
        lost_at = "2026-12-05T10:00:00+00:00"
        won_again_at = "2026-12-09T10:00:00+00:00"

        sent = []
        for status, changed_at in (
            # Jobs enqueued before `changed_at` existed don't carry it.
            (DisputeStatus.won, None),
            (DisputeStatus.won, None),
            (DisputeStatus.won, won_at),
            (DisputeStatus.won, won_at),
            (DisputeStatus.lost, lost_at),
            (DisputeStatus.won, won_again_at),
        ):
            dispute.status = status
            await save_fixture(dispute)
            await notify_status_changed(dispute.id, status, changed_at=changed_at)
            sent.append(len(await deliver_emails()))

        assert sent == [1, 0, 1, 0, 1, 1]
        events = (await session.scalars(select(NotificationEvent))).all()
        assert {(event.type, event.dedup_key) for event in events} == {
            ("dispute_status_changed", f"{dispute.id}:won:{enqueued_at}"),
            ("dispute_status_changed", f"{dispute.id}:won:{won_at}"),
            ("dispute_status_changed", f"{dispute.id}:lost:{lost_at}"),
            ("dispute_status_changed", f"{dispute.id}:won:{won_again_at}"),
        }

    async def test_skips_a_status_the_dispute_has_already_left(
        self,
        deliver_emails: DeliverEmails,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            dispute_status=DisputeStatus.won,
        )

        await notify_status_changed(case.dispute.id, DisputeStatus.under_review)

        assert await deliver_emails() == []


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
        assert [attachment.file.name for attachment in attachments] == [
            f"receipt-{case.dispute.payment_processor_id}.pdf"
        ]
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
        assert [
            (attachment.file.name, attachment.file.mime_type)
            for attachment in attachments
        ] == [
            (
                f"access-activity-log-{case.dispute.payment_processor_id}.txt",
                "text/plain",
            )
        ]
