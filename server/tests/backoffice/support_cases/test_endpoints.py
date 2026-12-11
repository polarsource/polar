from collections.abc import AsyncGenerator
from datetime import timedelta
from unittest.mock import MagicMock, call

import httpx2
import pytest
from pytest_mock import MockerFixture

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.kit.utils import utc_now
from polar.models import BackofficeUserSession, Customer, Organization, Product
from polar.models.support_case import (
    DisputeSupportCase,
    SupportCaseAttachment,
    SupportCaseAudience,
    SupportCaseMessageAuthorKind,
)
from polar.postgres import AsyncSession, get_db_read_session, get_db_session
from polar.support_case.repository import SupportCaseAttachmentRepository
from polar.support_case.service import support_case as support_case_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_dispute_case,
    create_support_case_attachment_file,
)


@pytest.fixture
async def backoffice_client(
    session: AsyncSession, backoffice_user_session: BackofficeUserSession
) -> AsyncGenerator[httpx2.AsyncClient]:
    backoffice_app.dependency_overrides[get_db_session] = lambda: session
    backoffice_app.dependency_overrides[get_db_read_session] = lambda: session
    backoffice_app.dependency_overrides[get_admin] = lambda: backoffice_user_session
    try:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=backoffice_app),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        backoffice_app.dependency_overrides.pop(get_db_session, None)
        backoffice_app.dependency_overrides.pop(get_db_read_session, None)
        backoffice_app.dependency_overrides.pop(get_admin, None)


@pytest.fixture
def enqueue_job_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch("polar.backoffice.support_cases.endpoints.enqueue_job")


async def _merchant_file(
    session: AsyncSession,
    save_fixture: SaveFixture,
    organization: Organization,
    case: DisputeSupportCase,
    name: str,
) -> SupportCaseAttachment:
    message = await support_case_service.post_message(
        session,
        case,
        author_kind=SupportCaseMessageAuthorKind.merchant,
        body="Evidence",
        audience=[SupportCaseAudience.merchant],
    )
    file = await create_support_case_attachment_file(
        save_fixture, organization, name=name
    )
    return await support_case_service.add_attachment(
        session, case, file=file, message=message
    )


@pytest.mark.anyio
class TestCaseQueue:
    async def test_list_and_case_page_show_the_deadline_and_who_acts_next(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        case = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            evidence_due_by=utc_now() + timedelta(days=10, hours=1),
        )

        listing = await backoffice_client.get(
            "/support-cases/", params={"q": "STRIPE_DISPUTE_ID", "due": "all"}
        )
        empty = await backoffice_client.get("/support-cases/", params={"due": "soon"})
        detail = await backoffice_client.get(f"/support-cases/{case.id}")

        assert listing.status_code == 200
        assert organization.display_name in listing.text
        assert "10 days left" in listing.text
        assert "Merchant" in listing.text
        assert "No cases in this view." in empty.text
        assert detail.status_code == 200
        assert "Waiting on Merchant" in detail.text
        assert "10 days left" in detail.text
        assert customer.display_name in detail.text


@pytest.mark.anyio
class TestPrepareCaseAttachments:
    async def test_enqueues_one_pdf_per_category_and_replaces_prepared_files(
        self,
        backoffice_client: httpx2.AsyncClient,
        enqueue_job_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        emails = await _merchant_file(
            session, save_fixture, organization, case, "emails.pdf"
        )
        chat = await _merchant_file(
            session, save_fixture, organization, case, "chat.pdf"
        )
        earlier = await support_case_service.add_attachment(
            session,
            case,
            file=await create_support_case_attachment_file(
                save_fixture, organization, name="other-evidence.pdf"
            ),
        )

        response = await backoffice_client.post(
            f"/support-cases/{case.id}/attachments/prepare",
            data={
                f"category:{emails.id}": "customer_communication",
                f"category:{chat.id}": "customer_communication",
            },
        )

        assert response.status_code == 200
        assert enqueue_job_mock.call_args_list == [
            call(
                "support_case.merge_attachments",
                case_id=case.id,
                attachment_ids=[emails.id, chat.id],
                filename=(
                    f"customer-communication-{case.dispute.payment_processor_id}.pdf"
                ),
            ),
            call("dispute.attach_evidence_pack", case.id),
        ]
        remaining = await SupportCaseAttachmentRepository.from_session(
            session
        ).list_by_case(case.id)
        assert earlier.id not in {attachment.id for attachment in remaining}
