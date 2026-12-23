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
    create_appeal_case,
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


def _active_nav_label(html: str) -> str:
    return html.split('class="menu-active"')[1].split("</a>")[0].rsplit(">", 1)[1]


@pytest.mark.anyio
class TestCaseLists:
    async def test_appeals_list_hides_dispute_filters(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        response = await backoffice_client.get("/support-cases/appeals")

        assert response.status_code == 200
        assert '<h1 class="text-4xl">Appeals</h1>' in response.text
        assert _active_nav_label(response.text) == "Appeals"
        assert 'name="dispute_status"' not in response.text
        assert 'href="http://test/support-cases/appeals?status=needs_action' in (
            response.text
        )

    async def test_disputes_list(self, backoffice_client: httpx2.AsyncClient) -> None:
        response = await backoffice_client.get("/support-cases/disputes")

        assert '<h1 class="text-4xl">Disputes</h1>' in response.text
        assert _active_nav_label(response.text) == "Disputes"
        assert 'name="dispute_status"' in response.text

    @pytest.mark.parametrize(
        ("query", "location"),
        [
            ("", "/support-cases/appeals"),
            ("?type=dispute&status=closed", "/support-cases/disputes?status=closed"),
            ("?type=review_appeal", "/support-cases/appeals"),
        ],
    )
    async def test_root_redirects_to_one_list(
        self, backoffice_client: httpx2.AsyncClient, query: str, location: str
    ) -> None:
        response = await backoffice_client.get(f"/support-cases/{query}")

        assert response.status_code == 307
        assert response.headers["location"] == f"http://test{location}"

    async def test_all_types_list_stays_on_the_root(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        response = await backoffice_client.get(
            "/support-cases/", params={"type": "all"}
        )

        assert response.status_code == 200
        assert '<h1 class="text-4xl">Cases</h1>' in response.text
        assert "/support-cases/?status=needs_action&amp;type=all" in response.text

    async def test_tab_badges_count_their_own_status(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await create_appeal_case(save_fixture, organization)

        response = await backoffice_client.get(
            "/support-cases/appeals", params={"status": "closed"}
        )

        open_tab = response.text.split(">Open", 1)[1]
        assert open_tab.split('ml-2">', 1)[1].split("<", 1)[0] == "1"

    async def test_case_page_points_back_to_its_list(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)

        response = await backoffice_client.get(f"/support-cases/{case.id}")

        assert response.status_code == 200
        assert _active_nav_label(response.text) == "Appeals"
        assert 'href="http://test/support-cases/appeals"' in response.text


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
            "/support-cases/disputes", params={"q": "STRIPE_DISPUTE_ID", "due": "all"}
        )
        empty = await backoffice_client.get(
            "/support-cases/disputes", params={"due": "soon"}
        )
        detail = await backoffice_client.get(f"/support-cases/{case.id}")

        assert listing.status_code == 200
        assert organization.display_name in listing.text
        assert "10 days left" in listing.text
        assert "Merchant" in listing.text
        assert "No cases in this view." in empty.text
        assert detail.status_code == 200
        assert "Waiting on merchant" in detail.text
        assert "Needs response" not in detail.text
        assert "10 days left" in detail.text
        assert customer.display_name in detail.text

    async def test_closing_the_chat_puts_a_dispute_back_on_polar(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        enqueue_job_mock: MagicMock,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        await support_case_service.post_message(
            session,
            case,
            author_kind=SupportCaseMessageAuthorKind.merchant,
            body="my evidence",
            audience=[SupportCaseAudience.merchant],
        )

        async def waiting_on_polar() -> tuple[bool, bool]:
            page = await backoffice_client.get(f"/support-cases/{case.id}")
            queue = await backoffice_client.get(
                "/support-cases/disputes?status=needs_action"
            )
            return "Waiting on Polar" in page.text, str(case.id) in queue.text

        assert await waiting_on_polar() == (True, True)

        await backoffice_client.post(
            f"/support-cases/{case.id}/reply", data={"body": "One more file?"}
        )
        assert await waiting_on_polar() == (False, False)

        await backoffice_client.post(f"/support-cases/{case.id}/close-chat")
        assert await waiting_on_polar() == (True, True)

    async def test_dispute_waiting_on_the_merchant_says_so_instead_of_needs_response(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)

        listing = await backoffice_client.get(
            "/support-cases/disputes", params={"due": "all"}
        )
        detail = await backoffice_client.get(f"/support-cases/{case.id}")

        for response in (listing, detail):
            assert "Waiting on merchant" in response.text
            assert "Needs response</div>" not in response.text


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
