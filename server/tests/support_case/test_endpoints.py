from typing import Any

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select

from polar.dispute.dispute_case import dispute_case as dispute_case_service
from polar.kit.versioning import VERSION_HEADER
from polar.models import BackofficeUser, Customer, Organization, Product
from polar.models.dispute import DisputeStatus
from polar.models.support_case import (
    DisputeSupportCase,
    DisputeWinReason,
    SupportCaseAudience,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
)
from polar.models.user_organization import OrganizationRole, UserOrganization
from polar.postgres import AsyncSession
from polar.support_case.repository import SupportCaseMessageRepository
from polar.support_case.service import support_case as support_case_service
from polar.version import V2026_10, V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_appeal_case,
    create_dispute_case,
    create_support_case_attachment_file,
)


@pytest.mark.anyio
class TestGetSupportCase:
    async def test_anonymous(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        response = await client.get(f"/v1/support-cases/{case.id}")
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_unknown_id(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(
            "/v1/support-cases/00000000-0000-4000-8000-000000000000"
        )
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_not_found_for_member_without_manage(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        user_organization.role = OrganizationRole.member
        await save_fixture(user_organization)
        case = await create_appeal_case(save_fixture, organization)

        response = await client.get(f"/v1/support-cases/{case.id}")
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_returns_thread(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        await support_case_service.post_message(
            session,
            case,
            author_kind=SupportCaseMessageAuthorKind.merchant,
            body="merchant message",
            audience=[SupportCaseAudience.merchant],
        )
        await support_case_service.post_message(
            session,
            case,
            author_kind=SupportCaseMessageAuthorKind.platform,
            body="internal note",
            audience=[],
        )
        await session.flush()

        response = await client.get(f"/v1/support-cases/{case.id}")
        assert response.status_code == 200
        data = response.json()
        assert data["is_open"] is True
        bodies = [m["body"] for m in data["messages"]]
        assert "merchant message" in bodies
        assert "internal note" not in bodies

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization_subject(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        response = await client.get(f"/v1/support-cases/{case.id}")
        assert response.status_code == 200


@pytest.mark.anyio
class TestReplyToSupportCase:
    async def test_anonymous(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={"type": "review_appeal", "body": "hello"},
        )
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_valid_body(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={"type": "review_appeal", "body": "here is more detail"},
        )
        assert response.status_code == 201
        assert response.json()["body"] == "here is more detail"

    @pytest.mark.auth
    async def test_valid_with_files(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        file = await create_support_case_attachment_file(save_fixture, organization)
        await session.flush()

        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={
                "type": "review_appeal",
                "body": "see attached",
                "file_ids": [str(file.id)],
            },
        )
        assert response.status_code == 201

        thread = await client.get(f"/v1/support-cases/{case.id}")
        attachments = thread.json()["attachments"]
        assert len(attachments) == 1
        assert attachments[0]["file"]["name"] == "evidence.pdf"

    @pytest.mark.auth
    async def test_file_from_other_org_rejected(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        file = await create_support_case_attachment_file(
            save_fixture, organization_second
        )
        await session.flush()

        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={"type": "review_appeal", "file_ids": [str(file.id)]},
        )
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_closed_case(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        await support_case_service.close(
            session,
            case,
            author_kind=SupportCaseMessageAuthorKind.platform,
            audience=[SupportCaseAudience.merchant],
        )
        await session.flush()

        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={"type": "review_appeal", "body": "reopen?"},
        )
        assert response.status_code == 409

    @pytest.mark.auth
    async def test_reply_type_must_match_case_type(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={"type": "dispute", "body": "wrong reply type"},
        )
        assert response.status_code == 422

    @pytest.mark.auth
    async def test_dispute_case_accepts_reply(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={"type": "dispute", "body": "my evidence"},
        )
        assert response.status_code == 201
        assert response.json()["body"] == "my evidence"

    @pytest.mark.auth
    async def test_dispute_reply_records_win_reason(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        assert case.win_reason is None

        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={
                "type": "dispute",
                "body": "my evidence",
                "win_reason": "cardholder_withdrew",
            },
        )
        assert response.status_code == 201

        win_reason = await session.scalar(
            select(DisputeSupportCase.win_reason).where(
                DisputeSupportCase.id == case.id
            )
        )
        assert win_reason == DisputeWinReason.cardholder_withdrew

    @pytest.mark.auth
    async def test_dispute_reply_records_win_reason_other(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)

        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={
                "type": "dispute",
                "body": "my evidence",
                "win_reason": "other",
                "win_reason_other": "The subscription was reactivated",
            },
        )
        assert response.status_code == 201

        row = (
            await session.execute(
                select(
                    DisputeSupportCase.win_reason,
                    DisputeSupportCase.win_reason_other,
                ).where(DisputeSupportCase.id == case.id)
            )
        ).one()
        assert row.win_reason == DisputeWinReason.other
        assert row.win_reason_other == "The subscription was reactivated"

    @pytest.mark.auth
    async def test_win_reason_other_without_other_reason_rejected(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={
                "type": "dispute",
                "body": "my evidence",
                "win_reason_other": "would be silently lost",
            },
        )
        assert response.status_code == 422

    @pytest.mark.auth
    async def test_win_reason_other_required_for_other(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={"type": "dispute", "body": "my evidence", "win_reason": "other"},
        )
        assert response.status_code == 422


async def create_dispute_case_with_reason(
    save_fixture: SaveFixture,
    organization: Organization,
    customer: Customer,
    product: Product,
    reason: str,
) -> DisputeSupportCase:
    case = await create_dispute_case(save_fixture, organization, customer, product)
    case.dispute.reason = reason
    await save_fixture(case.dispute)
    return case


async def get_case_evidence(
    session: AsyncSession, case: DisputeSupportCase
) -> dict[str, Any] | None:
    return await session.scalar(
        select(DisputeSupportCase.evidence).where(DisputeSupportCase.id == case.id)
    )


@pytest.mark.anyio
class TestReplyToDisputeCaseWithEvidence:
    @pytest.mark.auth
    async def test_stores_text_and_file_evidence(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case_with_reason(
            save_fixture, organization, customer, product, "subscription_canceled"
        )
        file = await create_support_case_attachment_file(save_fixture, organization)
        await session.flush()

        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={
                "type": "dispute",
                "body": "The subscription was never canceled.",
                "evidence": [
                    {"field": "cancellation_rebuttal", "text": "Still active."},
                    {"field": "cancellation_policy", "file_id": str(file.id)},
                ],
            },
        )

        assert response.status_code == 201
        assert await get_case_evidence(session, case) == {
            "cancellation_rebuttal": {"text": "Still active."},
            "cancellation_policy": {"file_id": str(file.id), "size": file.size},
        }
        thread = (await client.get(f"/v1/support-cases/{case.id}")).json()
        assert len(thread["attachments"]) == 1
        assert sorted(thread["evidence"], key=lambda item: item["field"]) == [
            {
                "field": "cancellation_policy",
                "text": None,
                "attachment_id": thread["attachments"][0]["id"],
            },
            {
                "field": "cancellation_rebuttal",
                "text": "Still active.",
                "attachment_id": None,
            },
        ]

    @pytest.mark.auth
    @pytest.mark.parametrize(
        "extra",
        [
            pytest.param(
                {"evidence": [{"field": "cancellation_rebuttal", "text": "Again."}]},
                id="evidence",
            ),
            pytest.param({"win_reason": "cardholder_withdrew"}, id="win reason"),
        ],
    )
    async def test_second_submission_rejected(
        self,
        extra: dict[str, Any],
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case_with_reason(
            save_fixture, organization, customer, product, "subscription_canceled"
        )
        url = f"/v1/support-cases/{case.id}/messages"
        first = await client.post(
            url,
            json={
                "type": "dispute",
                "body": "My evidence.",
                "evidence": [{"field": "cancellation_rebuttal", "text": "First."}],
            },
        )
        assert first.status_code == 201

        second = await client.post(
            url, json={"type": "dispute", "body": "My evidence.", **extra}
        )

        assert second.status_code == 409
        assert second.json()["error"] == "AlreadyRespondedError"
        assert await get_case_evidence(session, case) == {
            "cancellation_rebuttal": {"text": "First."}
        }

    @pytest.mark.auth
    @pytest.mark.parametrize(
        "item",
        [
            pytest.param(
                {"field": "refund_policy_disclosure", "text": "Shown at checkout."},
                id="not requested for the reason",
            ),
            pytest.param(
                {"field": "uncategorized_text", "text": "Goes in the body."},
                id="explanation belongs in the body",
            ),
            pytest.param(
                {"field": "cancellation_policy", "text": "Text for a file field."},
                id="text for a file field",
            ),
            pytest.param({"field": "cancellation_rebuttal"}, id="empty item"),
        ],
    )
    async def test_invalid_evidence_rejected(
        self,
        item: dict[str, str],
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case_with_reason(
            save_fixture, organization, customer, product, "subscription_canceled"
        )

        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={"type": "dispute", "body": "My evidence.", "evidence": [item]},
        )

        assert response.status_code == 422
        assert await get_case_evidence(session, case) is None

    @pytest.mark.auth
    async def test_platform_provided_evidence_rejected(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case_with_reason(
            save_fixture, organization, customer, product, "fraudulent"
        )

        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={
                "type": "dispute",
                "body": "My evidence.",
                "evidence": [{"field": "customer_name", "text": "Someone Else"}],
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("mime_type", "size"),
        [("video/mp4", 1234), ("application/pdf", 5_000_000)],
    )
    async def test_evidence_file_limits(
        self,
        mime_type: str,
        size: int,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case_with_reason(
            save_fixture, organization, customer, product, "subscription_canceled"
        )
        file = await create_support_case_attachment_file(save_fixture, organization)
        file.mime_type = mime_type
        file.size = size
        await save_fixture(file)
        await session.flush()

        response = await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={
                "type": "dispute",
                "body": "My evidence.",
                "evidence": [{"field": "cancellation_policy", "file_id": str(file.id)}],
            },
        )

        assert response.status_code == 422


@pytest.mark.anyio
class TestDownloadSupportCaseAttachment:
    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        file = await create_support_case_attachment_file(save_fixture, organization)
        await session.flush()
        await client.post(
            f"/v1/support-cases/{case.id}/messages",
            json={"type": "review_appeal", "file_ids": [str(file.id)]},
        )

        thread = await client.get(f"/v1/support-cases/{case.id}")
        attachment_id = thread.json()["attachments"][0]["id"]

        response = await client.get(
            f"/v1/support-cases/{case.id}/attachments/{attachment_id}/download"
        )
        assert response.status_code == 302
        assert response.headers["location"]

    @pytest.mark.auth
    async def test_internal_attachment_hidden(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        file = await create_support_case_attachment_file(save_fixture, organization)
        attachment = await support_case_service.add_attachment(
            session, case, file=file, audience=[]
        )
        await session.flush()

        response = await client.get(
            f"/v1/support-cases/{case.id}/attachments/{attachment.id}/download"
        )
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_unknown_attachment(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        response = await client.get(
            f"/v1/support-cases/{case.id}/attachments/"
            "00000000-0000-4000-8000-000000000000/download"
        )
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_not_found_for_member_without_manage(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        user_organization.role = OrganizationRole.member
        await save_fixture(user_organization)
        case = await create_appeal_case(save_fixture, organization)
        file = await create_support_case_attachment_file(save_fixture, organization)
        attachment = await support_case_service.add_attachment(
            session, case, file=file, audience=[SupportCaseAudience.merchant]
        )
        await session.flush()

        response = await client.get(
            f"/v1/support-cases/{case.id}/attachments/{attachment.id}/download"
        )
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_attachment_from_other_organization_case(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        other_case = await create_appeal_case(save_fixture, organization_second)
        file = await create_support_case_attachment_file(
            save_fixture, organization_second
        )
        attachment = await support_case_service.add_attachment(
            session, other_case, file=file, audience=[SupportCaseAudience.merchant]
        )
        await session.flush()

        for case_id in (case.id, other_case.id):
            response = await client.get(
                f"/v1/support-cases/{case_id}/attachments/{attachment.id}/download"
            )
            assert response.status_code == 404


@pytest.mark.anyio
class TestListSupportCases:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/support-cases/")
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_lists_dispute_cases_with_embedded_dispute(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)

        response = await client.get("/v1/support-cases/", params={"type": "dispute"})

        assert response.status_code == 200
        data = response.json()
        assert data["pagination"]["total_count"] == 1
        item = data["items"][0]
        assert item["id"] == str(case.id)
        assert item["type"] == "dispute"
        assert item["dispute"]["id"] == str(case.dispute_id)
        assert item["dispute"]["status"] == "needs_response"
        assert item["dispute"]["customer"]["email"] == customer.email

    @pytest.mark.auth
    async def test_filters_by_dispute_status(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        await create_dispute_case(save_fixture, organization, customer, product)

        matching = await client.get(
            "/v1/support-cases/",
            params={"type": "dispute", "dispute_status": "needs_response"},
        )
        assert matching.json()["pagination"]["total_count"] == 1

        other = await client.get(
            "/v1/support-cases/",
            params={"type": "dispute", "dispute_status": "won"},
        )
        assert other.json()["pagination"]["total_count"] == 0

    @pytest.mark.auth
    @pytest.mark.api_version(V2027_01)
    async def test_filters_by_merchant_responded(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        waiting = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            payment_processor_id="waiting",
        )
        responded = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            payment_processor_id="responded",
        )
        reopened = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            payment_processor_id="reopened",
        )
        for case in (responded, reopened):
            response = await client.post(
                f"/v1/support-cases/{case.id}/messages",
                json={"type": "dispute", "body": "my evidence"},
            )
            assert response.status_code == 201
        await dispute_case_service.reopen(session, reopened)
        with_the_bank = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            payment_processor_id="with_the_bank",
        )
        with_the_bank.dispute.status = DisputeStatus.under_review
        await save_fixture(with_the_bank.dispute)

        async def listed(**params: Any) -> dict[str, bool]:
            response = await client.get(
                "/v1/support-cases/", params={"type": "dispute", **params}
            )
            return {
                item["id"]: item["merchant_responded"]
                for item in response.json()["items"]
            }

        assert await listed(merchant_responded=True) == {
            str(responded.id): True,
            str(with_the_bank.id): True,
        }
        assert await listed(merchant_responded=False) == {
            str(waiting.id): False,
            str(reopened.id): False,
        }
        assert len(await listed()) == 4

        for path in ("", str(responded.id)):
            response = await client.get(
                f"/v1/support-cases/{path}",
                headers={VERSION_HEADER: str(V2026_10)},
            )
            assert response.status_code == 200
            assert "merchant_responded" not in response.text
            assert "chat_open" not in response.text

        for case, status in ((waiting, 201), (reopened, 201), (responded, 409)):
            response = await client.post(
                f"/v1/support-cases/{case.id}/messages",
                json={"type": "dispute", "body": "my evidence"},
            )
            assert response.status_code == status

    @pytest.mark.auth
    @pytest.mark.api_version(V2027_01)
    async def test_dispute_chat_opens_and_closes(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        staff = BackofficeUser(email="staff@example.com")
        await save_fixture(staff)

        async def reply(**extra: Any) -> int:
            response = await client.post(
                f"/v1/support-cases/{case.id}/messages",
                json={"type": "dispute", "body": "hello", **extra},
            )
            return response.status_code

        async def chat_open() -> bool:
            response = await client.get(f"/v1/support-cases/{case.id}")
            return response.json()["chat_open"]

        async def staff_writes(audience: list[SupportCaseAudience]) -> None:
            await support_case_service.post_message(
                session,
                case,
                author_kind=SupportCaseMessageAuthorKind.platform,
                body="hi",
                audience=audience,
            )

        assert await reply(win_reason="cardholder_withdrew") == 201
        await staff_writes([])
        assert await chat_open() is False
        assert await reply() == 409

        await staff_writes([SupportCaseAudience.merchant])
        assert await chat_open() is True
        assert await reply() == 201
        assert await reply() == 201
        assert await reply(win_reason="cardholder_withdrew") == 409

        await dispute_case_service.close_chat(session, case, user=staff)
        assert await chat_open() is False
        assert await reply() == 409

        await staff_writes([SupportCaseAudience.merchant])
        await dispute_case_service.close(session, case)
        await dispute_case_service.close_chat(session, case, user=staff)
        messages = await SupportCaseMessageRepository.from_session(
            session
        ).list_by_case(case.id)
        assert messages[-1].type == SupportCaseMessageType.closed

    @pytest.mark.auth
    async def test_type_filter_excludes_appeals(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        await create_appeal_case(save_fixture, organization)
        await create_dispute_case(save_fixture, organization, customer, product)

        response = await client.get("/v1/support-cases/", params={"type": "dispute"})

        data = response.json()
        assert data["pagination"]["total_count"] == 1
        assert data["items"][0]["type"] == "dispute"

    @pytest.mark.auth
    async def test_member_without_manage_sees_nothing(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        user_organization.role = OrganizationRole.member
        await save_fixture(user_organization)
        await create_dispute_case(save_fixture, organization, customer, product)

        response = await client.get("/v1/support-cases/", params={"type": "dispute"})

        assert response.status_code == 200
        assert response.json()["pagination"]["total_count"] == 0
