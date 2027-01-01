"""Tests for support_case.tasks — merchant reply email fan-out and the
attachment PDF merge."""

from collections.abc import Iterable, Mapping, Sequence
from io import BytesIO
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fpdf import FPDF
from pypdf import PdfReader
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.config import settings
from polar.models import (
    Customer,
    Notification,
    NotificationEvent,
    Organization,
    Product,
    User,
    UserOrganization,
)
from polar.models.file import FileServiceTypes
from polar.models.support_case import (
    SupportCase,
    SupportCaseAudience,
    SupportCaseMessage,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
    SupportCaseType,
)
from polar.models.user_organization import OrganizationRole
from polar.postgres import AsyncSession
from polar.support_case.repository import SupportCaseAttachmentRepository
from polar.support_case.service import support_case as support_case_service
from polar.support_case.tasks import (
    SupportCaseAttachmentsNotFound,
    merge_case_attachments,
    notify_organization_of_new_message,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.notifications import DeliverEmails, assert_default_sender_emails
from tests.fixtures.random_objects import (
    create_appeal_case,
    create_dispute_case,
    create_support_case_attachment_file,
)

# Unwrap to bypass the actor decorator (which needs the Dramatiq broker).
_merge = merge_case_attachments.__wrapped__  # type: ignore[attr-defined]


async def _message(
    save_fixture: SaveFixture,
    case: SupportCase,
    *,
    author_kind: SupportCaseMessageAuthorKind,
    audience: Sequence[SupportCaseAudience],
    body: str = "A staff reply.",
) -> SupportCaseMessage:
    message = SupportCaseMessage(
        case=case,
        type=SupportCaseMessageType.chat,
        author_kind=author_kind,
        body=body,
        audience=list(audience),
    )
    await save_fixture(message)
    return message


def _assert_emails(
    emails: Iterable[Mapping[str, Any]],
    recipients: Iterable[User],
    organization: Organization,
    *,
    case_label: str,
    path: str,
) -> None:
    assert_default_sender_emails(
        emails,
        recipients,
        template="support_case_organization_new_message",
        subject=f"Update on your {case_label} · {organization.name}",
        props={
            "organization_name": organization.name,
            "case_label": case_label,
            "url": f"{settings.FRONTEND_BASE_URL}/dashboard/{organization.slug}{path}",
        },
        # A reply would open a Plain thread disconnected from the case.
        options={
            "from_email_addr": f"noreply@{settings.EMAIL_FROM_DOMAIN}",
            "reply_to_name": None,
            "reply_to_email_addr": None,
        },
    )


@pytest.mark.anyio
class TestNotifyOrganization:
    async def test_emails_every_member_about_an_appeal(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        member_by_role_settings_off: dict[OrganizationRole, User],
        deliver_emails: DeliverEmails,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        message = await _message(
            save_fixture,
            case,
            author_kind=SupportCaseMessageAuthorKind.platform,
            audience=[SupportCaseAudience.merchant],
        )

        await notify_organization_of_new_message(message.id)

        _assert_emails(
            await deliver_emails(),
            member_by_role_settings_off.values(),
            organization,
            case_label="appeal",
            path="/finance/account",
        )

    async def test_emails_owners_and_admins_about_a_dispute(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        member_by_role_settings_off: dict[OrganizationRole, User],
        deliver_emails: DeliverEmails,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        message = await _message(
            save_fixture,
            case,
            author_kind=SupportCaseMessageAuthorKind.platform,
            audience=[SupportCaseAudience.merchant],
        )

        await notify_organization_of_new_message(message.id)

        _assert_emails(
            await deliver_emails(),
            [
                member_by_role_settings_off[role]
                for role in (OrganizationRole.owner, OrganizationRole.admin)
            ],
            organization,
            case_label="dispute",
            path=f"/sales/disputes/{case.dispute_id}",
        )

    @pytest.mark.parametrize("role", OrganizationRole)
    @pytest.mark.parametrize(
        ("case_type", "notified"),
        [
            (SupportCaseType.dispute, {OrganizationRole.owner, OrganizationRole.admin}),
            (SupportCaseType.review_appeal, set(OrganizationRole)),
        ],
    )
    async def test_case_type_decides_which_roles_are_notified(
        self,
        case_type: SupportCaseType,
        notified: set[OrganizationRole],
        role: OrganizationRole,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        member_by_role_settings_off: dict[OrganizationRole, User],
        deliver_emails: DeliverEmails,
    ) -> None:
        case: SupportCase
        if case_type == SupportCaseType.dispute:
            case = await create_dispute_case(
                save_fixture, organization, customer, product
            )
        else:
            case = await create_appeal_case(save_fixture, organization)
        message = await _message(
            save_fixture,
            case,
            author_kind=SupportCaseMessageAuthorKind.platform,
            audience=[SupportCaseAudience.merchant],
        )

        await notify_organization_of_new_message(message.id)

        user = member_by_role_settings_off[role]
        emailed = {email["to_email_addr"] for email in await deliver_emails()}
        inbox = (await session.scalars(select(Notification.user_id))).all()
        assert (user.email in emailed, user.id in inbox) == (
            role in notified,
            role in notified,
        )

    async def test_redelivered_job_notifies_once(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        deliver_emails: DeliverEmails,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        messages = [
            await _message(
                save_fixture,
                case,
                author_kind=SupportCaseMessageAuthorKind.platform,
                audience=[SupportCaseAudience.merchant],
            )
            for _ in range(2)
        ]

        sent = []
        for message in (messages[0], messages[0], messages[1]):
            await notify_organization_of_new_message(message.id)
            sent.append(len(await deliver_emails()))

        assert sent == [1, 0, 1]
        events = (await session.scalars(select(NotificationEvent))).all()
        assert {(event.type, event.dedup_key) for event in events} == {
            ("support_case_organization_new_message", str(message.id))
            for message in messages
        }
        assert {event.organization_id for event in events} == {organization.id}
        inbox = (await session.scalars(select(Notification.user_id))).all()
        assert inbox == [user_organization.user_id] * 2

    async def test_skips_non_staff_message(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        deliver_emails: DeliverEmails,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        message = await _message(
            save_fixture,
            case,
            author_kind=SupportCaseMessageAuthorKind.merchant,
            audience=[SupportCaseAudience.merchant],
        )

        await notify_organization_of_new_message(message.id)

        assert await deliver_emails() == []


def _pdf_bytes() -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    pdf.cell(0, 6, "evidence")
    return bytes(pdf.output())


@pytest.mark.anyio
class TestMergeCaseAttachments:
    async def test_stores_merged_pdf_as_case_level_attachment(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        first = await create_support_case_attachment_file(
            save_fixture, organization, name="a.pdf"
        )
        second = await create_support_case_attachment_file(
            save_fixture, organization, name="b.pdf"
        )
        one = await support_case_service.add_attachment(session, case, file=first)
        two = await support_case_service.add_attachment(session, case, file=second)
        await session.flush()

        s3 = MagicMock()
        s3.get_object_or_raise.side_effect = lambda path: {
            "Body": BytesIO(_pdf_bytes())
        }
        mocker.patch(
            "polar.support_case.tasks.S3_SERVICES",
            {FileServiceTypes.support_case_attachment: s3},
        )
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )

        await _merge(case.id, [one.id, two.id])

        attachments = await SupportCaseAttachmentRepository.from_session(
            session
        ).list_by_case(case.id)
        merged = [
            attachment
            for attachment in attachments
            if attachment.file.name.startswith("merged-attachments-")
        ]
        assert len(merged) == 1
        assert merged[0].message_id is None
        assert merged[0].file.mime_type == "application/pdf"
        assert merged[0].file.is_uploaded is True

        s3.upload.assert_called_once()
        content = s3.upload.call_args.args[0]
        assert content.startswith(b"%PDF")

    async def test_stores_a_single_image_unchanged(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        file = await create_support_case_attachment_file(
            save_fixture, organization, name="screenshot.png"
        )
        file.mime_type = "image/png"
        await save_fixture(file)
        attachment = await support_case_service.add_attachment(session, case, file=file)
        await session.flush()

        s3 = MagicMock()
        s3.get_object_or_raise.return_value = {"Body": BytesIO(b"png-bytes")}
        mocker.patch(
            "polar.support_case.tasks.S3_SERVICES",
            {FileServiceTypes.support_case_attachment: s3},
        )
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )

        await _merge(case.id, [attachment.id], "customer-communication.pdf")

        attachments = await SupportCaseAttachmentRepository.from_session(
            session
        ).list_by_case(case.id)
        prepared = [item.file for item in attachments if item.id != attachment.id]
        assert [(file.name, file.mime_type) for file in prepared] == [
            ("customer-communication.png", "image/png")
        ]
        assert s3.upload.call_args.args[0] == b"png-bytes"

    async def test_raises_when_nothing_selected(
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

        with pytest.raises(SupportCaseAttachmentsNotFound):
            await _merge(case.id, [])

    async def test_stores_notes_only_pdf_when_all_attachments_gone(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        s3 = MagicMock()
        mocker.patch(
            "polar.support_case.tasks.S3_SERVICES",
            {FileServiceTypes.support_case_attachment: s3},
        )
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )

        await _merge(case.id, [uuid4()])

        s3.upload.assert_called_once()
        content = s3.upload.call_args.args[0]
        pages = PdfReader(BytesIO(content)).pages
        assert len(pages) == 1
        assert "was deleted before the merge" in pages[0].extract_text()

    async def test_notes_attachments_deleted_before_merge(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        file = await create_support_case_attachment_file(
            save_fixture, organization, name="a.pdf"
        )
        attachment = await support_case_service.add_attachment(session, case, file=file)
        await session.flush()

        s3 = MagicMock()
        s3.get_object_or_raise.side_effect = lambda path: {
            "Body": BytesIO(_pdf_bytes())
        }
        mocker.patch(
            "polar.support_case.tasks.S3_SERVICES",
            {FileServiceTypes.support_case_attachment: s3},
        )
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )

        await _merge(case.id, [attachment.id, uuid4()])

        s3.upload.assert_called_once()
        content = s3.upload.call_args.args[0]
        pages = PdfReader(BytesIO(content)).pages
        assert len(pages) == 2
        assert "was deleted before the merge" in pages[1].extract_text()
