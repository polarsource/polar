import pytest
from sqlalchemy import select

from polar.auth.models import AuthSubject
from polar.customer_session.schemas import CustomerSessionCustomerIDCreate
from polar.customer_session.service import customer_session as customer_session_service
from polar.models import (
    Member,
    MemberSession,
    Organization,
    User,
    UserOrganization,
)
from polar.models.customer import CustomerType
from polar.models.member import MemberRole
from polar.postgres import AsyncSession
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_customer, create_member


@pytest.mark.anyio
class TestCreateGracefulFallback:
    """Tests for graceful owner member auto-creation in customer session service."""

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_auto_creates_owner_member_for_customer_session(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
        user_organization: UserOrganization,
        auth_subject: AuthSubject[User | Organization],
    ) -> None:
        """When member_model enabled but customer has no owner member,
        auto-create one and return MemberSession."""
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="no-member@example.com",
        )

        create_schema = CustomerSessionCustomerIDCreate(
            customer_id=customer.id,
        )

        result = await customer_session_service.create(
            session, auth_subject, create_schema
        )

        # Should succeed — an owner member was auto-created
        assert result is not None

        # Verify the owner member was created
        stmt = select(Member).where(
            Member.customer_id == customer.id,
            Member.role == MemberRole.owner,
            Member.deleted_at.is_(None),
        )
        db_result = await session.execute(stmt)
        members = db_result.scalars().all()
        assert len(members) == 1
        assert members[0].email == "no-member@example.com"

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_team_customer_uses_owner_member(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        auth_subject: AuthSubject[User | Organization],
    ) -> None:
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture, organization=organization, email="team@example.com"
        )
        customer.type = CustomerType.team
        await save_fixture(customer)
        await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            email="member@example.com",
        )
        owner = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            role=MemberRole.owner,
            email="owner@example.com",
        )

        result = await customer_session_service.create(
            session,
            auth_subject,
            CustomerSessionCustomerIDCreate(customer_id=customer.id),
        )

        assert isinstance(result, MemberSession)
        assert result.member_id == owner.id
