"""Tests for the shared backoffice support-case list query — the polymorphic
join that resolves an organization for both appeal and dispute cases."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from polar.backoffice.support_cases.queries import (
    Row,
    cases_statement,
    open_case_organization_ids,
)
from polar.models import BackofficeUser, Customer, Organization, Product, User
from polar.models.dispute import DisputeStatus
from polar.models.support_case import (
    SupportCaseAudience,
    SupportCaseMessage,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
    SupportCaseParticipant,
    SupportCaseParticipantKind,
    SupportCaseType,
)
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_appeal_case,
    create_dispute_case,
)


async def _rows(session: AsyncSession, **kwargs: object) -> list[Row]:
    result = await session.execute(cases_statement(**kwargs))  # type: ignore[arg-type]
    return list(result.all())  # type: ignore[arg-type]


@pytest.mark.anyio
class TestCasesStatement:
    async def test_returns_both_case_types_for_organization(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        appeal = await create_appeal_case(save_fixture, organization)
        dispute = await create_dispute_case(
            save_fixture, organization, customer, product
        )

        rows = await _rows(session, organization_id=organization.id)

        by_id = {row[0].id: row for row in rows}
        assert appeal.id in by_id
        assert dispute.id in by_id
        # Each row resolves to the owning organization, regardless of type.
        for case, org, is_open, *_rest in rows:
            assert org.id == organization.id
            assert is_open is True
        assert by_id[appeal.id][0].type == SupportCaseType.review_appeal
        assert by_id[dispute.id][0].type == SupportCaseType.dispute
        assert by_id[dispute.id][6] == DisputeStatus.needs_response
        assert by_id[appeal.id][6] is None

    async def test_assignment_filters_use_backoffice_identity(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        backoffice_user: BackofficeUser,
        user: User,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        case.backoffice_assigned_user = backoffice_user
        await save_fixture(case)

        rows = await _rows(session, assigned="me", assigned_user_id=backoffice_user.id)
        assert [(row[0].id, row[3]) for row in rows] == [
            (case.id, backoffice_user.email)
        ]
        assert await _rows(session, assigned="me", assigned_user_id=user.id) == []

        case.backoffice_assigned_user = None
        await save_fixture(case)

        assert [row[0].id for row in await _rows(session, assigned="unassigned")] == [
            case.id
        ]

    async def test_type_filter_narrows_to_disputes(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        await create_appeal_case(save_fixture, organization)
        dispute = await create_dispute_case(
            save_fixture, organization, customer, product
        )

        rows = await _rows(
            session,
            organization_id=organization.id,
            case_type=SupportCaseType.dispute.value,
        )

        assert [row[0].id for row in rows] == [dispute.id]

    async def test_needs_action(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        appeal = await create_appeal_case(save_fixture, organization)
        countered = await create_dispute_case(
            save_fixture, organization, customer, product, payment_processor_id="a"
        )
        submitted = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            dispute_status=DisputeStatus.under_review,
            payment_processor_id="b",
        )
        silent = await create_dispute_case(
            save_fixture, organization, customer, product, payment_processor_id="c"
        )
        for case in (appeal, countered, submitted):
            await save_fixture(
                SupportCaseMessage(
                    case=case,
                    type=SupportCaseMessageType.chat,
                    author_kind=SupportCaseMessageAuthorKind.merchant,
                    audience=[SupportCaseAudience.merchant],
                )
            )

        rows = await _rows(session, organization_id=organization.id)

        needs_action = {row[0].id: row[9] for row in rows}
        assert needs_action[appeal.id]
        assert needs_action[countered.id]
        assert not needs_action[submitted.id]
        assert not needs_action[silent.id]

        filtered = await _rows(
            session, organization_id=organization.id, status="needs_action"
        )
        assert {row[0].id for row in filtered} == {appeal.id, countered.id}

    async def test_closed_case_excluded_by_open_status(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        dispute = await create_dispute_case(
            save_fixture, organization, customer, product
        )
        await save_fixture(
            SupportCaseMessage(
                case=dispute,
                type=SupportCaseMessageType.closed,
                author_kind=SupportCaseMessageAuthorKind.system,
                audience=[],
            )
        )

        open_rows = await _rows(session, organization_id=organization.id, status="open")
        closed_rows = await _rows(
            session, organization_id=organization.id, status="closed"
        )

        assert dispute.id not in [row[0].id for row in open_rows]
        assert dispute.id in [row[0].id for row in closed_rows]

    async def test_unread_per_viewer(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        backoffice_user: BackofficeUser,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)
        base = datetime.now(UTC)
        await save_fixture(
            SupportCaseMessage(
                case=case,
                type=SupportCaseMessageType.chat,
                author_kind=SupportCaseMessageAuthorKind.merchant,
                body="Here is my evidence.",
                audience=[SupportCaseAudience.merchant],
                created_at=base + timedelta(minutes=1),
            )
        )

        rows = await _rows(
            session, organization_id=organization.id, viewer_user_id=backoffice_user.id
        )
        assert rows[0][5] is True  # unread

        await save_fixture(
            SupportCaseParticipant(
                case=case,
                kind=SupportCaseParticipantKind.platform,
                backoffice_platform_user=backoffice_user,
                last_read_at=base + timedelta(minutes=2),
            )
        )
        rows = await _rows(
            session, organization_id=organization.id, viewer_user_id=backoffice_user.id
        )
        assert rows[0][5] is False

        rows = await _rows(
            session, organization_id=organization.id, viewer_user_id=uuid4()
        )
        assert rows[0][5] is True

        await save_fixture(
            SupportCaseMessage(
                case=case,
                type=SupportCaseMessageType.chat,
                author_kind=SupportCaseMessageAuthorKind.merchant,
                body="Any update?",
                audience=[SupportCaseAudience.merchant],
                created_at=base + timedelta(minutes=3),
            )
        )
        rows = await _rows(
            session, organization_id=organization.id, viewer_user_id=backoffice_user.id
        )
        assert rows[0][5] is True


@pytest.mark.anyio
class TestCasesStatementEvidenceDueSort:
    async def test_orders_by_soonest_deadline_dropping_nothing(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        now = datetime.now(UTC)
        appeal = await create_appeal_case(save_fixture, organization)
        later = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            evidence_due_by=now + timedelta(days=7),
            payment_processor_id="STRIPE_DISPUTE_LATER",
        )
        soon = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            evidence_due_by=now + timedelta(days=1),
            payment_processor_id="STRIPE_DISPUTE_SOON",
        )
        undated = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            payment_processor_id="STRIPE_DISPUTE_NO_DEADLINE",
        )

        rows = await _rows(
            session, organization_id=organization.id, sort="evidence_due"
        )

        ids = [row[0].id for row in rows]
        assert ids[:2] == [soon.id, later.id]
        # Rows without a deadline sink to the bottom instead of disappearing.
        assert set(ids[2:]) == {undated.id, appeal.id}

    async def test_resolved_past_due_dispute_sorts_first_and_exposes_fields(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        now = datetime.now(UTC)
        lost = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            dispute_status=DisputeStatus.lost,
            evidence_due_by=now - timedelta(days=20),
            past_due=True,
            payment_processor_id="STRIPE_DISPUTE_LOST",
        )
        upcoming = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            evidence_due_by=now + timedelta(days=3),
            payment_processor_id="STRIPE_DISPUTE_UPCOMING",
        )

        rows = await _rows(
            session, organization_id=organization.id, sort="evidence_due"
        )

        assert [row[0].id for row in rows] == [lost.id, upcoming.id]
        evidence_due_by, evidence_past_due = rows[0][7], rows[0][8]
        assert evidence_due_by is not None
        assert evidence_past_due is True


@pytest.mark.anyio
class TestCasesStatementOpenedSort:
    async def test_oldest_reverses_the_default_newest_first_order(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        older = await create_appeal_case(save_fixture, organization)
        older.created_at = datetime.now(UTC) - timedelta(days=3)
        await save_fixture(older)
        newer = await create_dispute_case(save_fixture, organization, customer, product)

        newest_first = await _rows(session, organization_id=organization.id)
        oldest_first = await _rows(
            session, organization_id=organization.id, sort="oldest"
        )

        assert [row[0].id for row in newest_first] == [newer.id, older.id]
        assert [row[0].id for row in oldest_first] == [older.id, newer.id]


class TestCasesStatementQueueFilters:
    async def test_due_filters_split_owed_responses_by_deadline(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        now = datetime.now(UTC)
        soon = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            evidence_due_by=now + timedelta(days=1),
            payment_processor_id="STRIPE_DISPUTE_SOON",
        )
        overdue = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            evidence_due_by=now - timedelta(days=1),
            payment_processor_id="STRIPE_DISPUTE_OVERDUE",
        )
        later = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            evidence_due_by=now + timedelta(days=10),
            payment_processor_id="STRIPE_DISPUTE_LATER",
        )
        await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            dispute_status=DisputeStatus.lost,
            evidence_due_by=now - timedelta(days=1),
            past_due=True,
            payment_processor_id="STRIPE_DISPUTE_LOST",
        )
        await create_appeal_case(save_fixture, organization)

        soon_rows = await _rows(session, organization_id=organization.id, due="soon")
        overdue_rows = await _rows(
            session, organization_id=organization.id, due="past_due"
        )

        day_rows = await _rows(
            session,
            organization_id=organization.id,
            due=(now + timedelta(days=10)).date().isoformat(),
        )

        assert [row[0].id for row in soon_rows] == [soon.id]
        assert [row[0].id for row in overdue_rows] == [overdue.id]
        assert [row[0].id for row in day_rows] == [later.id]

    async def test_waiting_counts_from_the_first_unanswered_message(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        now = datetime.now(UTC)
        merchant = SupportCaseMessageAuthorKind.merchant
        platform = SupportCaseMessageAuthorKind.platform
        nudged = await create_dispute_case(
            save_fixture, organization, customer, product, payment_processor_id="a"
        )
        answered = await create_dispute_case(
            save_fixture, organization, customer, product, payment_processor_id="b"
        )
        for case, author_kind, days_ago in (
            (nudged, merchant, 3),
            (nudged, merchant, 0),
            (answered, merchant, 5),
            (answered, platform, 4),
            (answered, merchant, 1),
        ):
            await save_fixture(
                SupportCaseMessage(
                    case=case,
                    type=SupportCaseMessageType.chat,
                    author_kind=author_kind,
                    audience=[SupportCaseAudience.merchant],
                    created_at=now - timedelta(days=days_ago),
                )
            )

        rows = await _rows(session, organization_id=organization.id, waiting="2")

        assert [row[0].id for row in rows] == [nudged.id]

    async def test_dispute_status_and_search(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        lost = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            dispute_status=DisputeStatus.lost,
            payment_processor_id="STRIPE_DISPUTE_LOST",
        )
        open_dispute = await create_dispute_case(
            save_fixture,
            organization,
            customer,
            product,
            payment_processor_id="STRIPE_DISPUTE_OPEN",
        )
        appeal = await create_appeal_case(save_fixture, organization)

        by_status = await _rows(
            session, organization_id=organization.id, dispute_status="lost"
        )
        by_dispute_id = await _rows(session, query="STRIPE_DISPUTE_OPEN")
        by_slug = await _rows(session, query=organization.display_name.upper())
        by_wildcard = await _rows(session, query="%")

        assert [row[0].id for row in by_status] == [lost.id]
        assert [row[0].id for row in by_dispute_id] == [open_dispute.id]
        assert {row[0].id for row in by_slug} == {lost.id, open_dispute.id, appeal.id}
        assert by_wildcard == []


@pytest.mark.anyio
class TestOpenCaseOrganizationIds:
    async def test_includes_org_with_open_dispute_case(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        await create_dispute_case(save_fixture, organization, customer, product)

        result = await session.execute(
            open_case_organization_ids(organization_ids=[organization.id])
        )

        assert organization.id in set(result.scalars().all())

    async def test_awaiting_reply_requires_merchant_last_message(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        case = await create_dispute_case(save_fixture, organization, customer, product)

        # Opened only (lifecycle, no audience): not awaiting a platform reply.
        result = await session.execute(
            open_case_organization_ids(
                organization_ids=[organization.id], awaiting_reply=True
            )
        )
        assert organization.id not in set(result.scalars().all())

        # A merchant-visible message from the merchant flips it to awaiting.
        await save_fixture(
            SupportCaseMessage(
                case=case,
                type=SupportCaseMessageType.chat,
                author_kind=SupportCaseMessageAuthorKind.merchant,
                body="Here is my evidence.",
                audience=[SupportCaseAudience.merchant],
            )
        )
        result = await session.execute(
            open_case_organization_ids(
                organization_ids=[organization.id], awaiting_reply=True
            )
        )
        assert organization.id in set(result.scalars().all())
