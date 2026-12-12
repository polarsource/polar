from unittest.mock import MagicMock
from uuid import UUID

import pytest

from polar.auth.models import AuthSubject
from polar.auth.permission import OrganizationPermission
from polar.authz.service import get_accessible_org_ids, get_accessible_organization
from polar.kit.utils import utc_now
from polar.models import (
    Agent,
    OAuth2Token,
    Organization,
    PersonalAccessToken,
    Platform,
    User,
)
from polar.models.agent import AgentStatus
from polar.models.organization import OrganizationStatus
from polar.models.user_organization import UserOrganization
from polar.postgres import AsyncSession
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture

NONEXISTENT_ORG_ID = UUID("00000000-0000-0000-0000-000000000000")


@pytest.mark.anyio
class TestGetAccessibleOrganization:
    @pytest.mark.auth
    async def test_user_with_no_orgs(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
    ) -> None:
        result = await get_accessible_organization(
            session, auth_subject, organization.id
        )
        assert result is None

    @pytest.mark.auth
    async def test_user_with_org(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        result = await get_accessible_organization(
            session, auth_subject, organization.id
        )
        assert result is not None
        assert result.id == organization.id

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization_subject(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        result = await get_accessible_organization(
            session, auth_subject, organization.id
        )
        assert result is not None
        assert result.id == organization.id

    @pytest.mark.auth
    async def test_nonexistent_org(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
    ) -> None:
        result = await get_accessible_organization(
            session, auth_subject, NONEXISTENT_ORG_ID
        )
        assert result is None

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_subject(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Agent],
        organization: Organization,
    ) -> None:
        result = await get_accessible_organization(
            session, auth_subject, organization.id
        )
        assert result == organization

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_other_org(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Agent],
        organization_second: Organization,
    ) -> None:
        result = await get_accessible_organization(
            session, auth_subject, organization_second.id
        )
        assert result is None


@pytest.mark.anyio
class TestGetAccessibleOrgIds:
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform_ownership_and_downscope(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[Platform],
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        organization_second.platform = Platform(name="Other platform")
        await save_fixture(organization_second)
        assert await get_accessible_org_ids(session, auth_subject) == {organization.id}
        assert (
            await get_accessible_organization(
                session, auth_subject, organization_second.id
            )
            is None
        )

        organization_second.platform = auth_subject.subject
        await save_fixture(organization_second)
        assert await get_accessible_org_ids(session, auth_subject) == {
            organization.id,
            organization_second.id,
        }
        auth_subject.organization_ids = frozenset({organization_second.id})
        assert await get_accessible_org_ids(session, auth_subject) == {
            organization_second.id
        }
        organization_second.set_status(OrganizationStatus.BLOCKED)
        await save_fixture(organization_second)
        assert await get_accessible_org_ids(session, auth_subject) == {
            organization_second.id
        }
        assert (
            await get_accessible_organization(
                session, auth_subject, organization_second.id
            )
            == organization_second
        )

    @pytest.mark.auth
    async def test_user_with_no_orgs(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
    ) -> None:
        result = await get_accessible_org_ids(session, auth_subject)
        assert result == set()

    @pytest.mark.auth
    async def test_user_with_org(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        result = await get_accessible_org_ids(session, auth_subject)
        assert result == {organization.id}

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization_subject(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        result = await get_accessible_org_ids(session, auth_subject)
        assert result == {organization.id}

    @pytest.mark.auth
    async def test_excludes_soft_deleted_org(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.set_deleted_at()
        await session.flush()

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == set()

    @pytest.mark.auth
    async def test_excludes_blocked_org(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.set_status(OrganizationStatus.BLOCKED)
        await session.flush()

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == set()

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_subject(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Agent],
        organization: Organization,
    ) -> None:
        result = await get_accessible_org_ids(session, auth_subject)
        assert result == {organization.id}

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    @pytest.mark.parametrize(
        ("permission", "allowed"),
        [
            (OrganizationPermission.products_manage, True),
            (OrganizationPermission.members_manage, False),
            (OrganizationPermission.finance_read, False),
        ],
    )
    async def test_agent_permission(
        self,
        permission: OrganizationPermission,
        allowed: bool,
        session: AsyncSession,
        auth_subject: AuthSubject[Agent],
        organization: Organization,
    ) -> None:
        result = await get_accessible_org_ids(
            session, auth_subject, permission=permission
        )
        assert result == ({organization.id} if allowed else set())

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_excludes_soft_deleted_org(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Agent],
        organization: Organization,
    ) -> None:
        organization.set_deleted_at()
        await session.flush()

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == set()

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_without_org(
        self, session: AsyncSession, auth_subject: AuthSubject[Agent]
    ) -> None:
        auth_subject.subject.organization = None
        await session.flush()

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == set()

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_claimed_agent(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Agent],
        user: User,
    ) -> None:
        agent = auth_subject.subject
        agent.status = AgentStatus.claimed
        agent.claimed_at = utc_now()
        agent.claimed_by_user = user
        await session.flush()

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == set()


@pytest.mark.anyio
class TestGetAccessibleOrgIdsSSOEnforced:
    """A non-SSO user session cannot reach organizations that enforce SSO."""

    @pytest.mark.auth
    async def test_global_session_denied_enforced_org(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.sso_enforced = True
        await session.flush()

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == set()

    @pytest.mark.auth
    async def test_global_session_allowed_non_enforced_org(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.sso_enforced = False
        await session.flush()

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == {organization.id}

    @pytest.mark.auth
    async def test_sso_scoped_session_allowed_enforced_org(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.sso_enforced = True
        await session.flush()
        auth_subject.organization_ids = frozenset({organization.id})

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == {organization.id}

    @pytest.mark.auth
    async def test_personal_access_token_exempt(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.sso_enforced = True
        await session.flush()
        # A PAT is the user's own credential and stays exempt from SSO enforcement.
        auth_subject.session = MagicMock(spec=PersonalAccessToken)

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == {organization.id}

    @pytest.mark.auth
    async def test_unrestricted_oauth2_token_denied_enforced_org(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.sso_enforced = True
        await session.flush()
        # An unrestricted OAuth2 token (no down-scope) can't reach enforced orgs.
        auth_subject.session = MagicMock(spec=OAuth2Token)
        auth_subject.organization_ids = None

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == set()

    @pytest.mark.auth
    async def test_scoped_oauth2_token_allowed_enforced_org(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.sso_enforced = True
        await session.flush()
        # A token explicitly scoped to the org (only issuable via SSO) is allowed.
        auth_subject.session = MagicMock(spec=OAuth2Token)
        auth_subject.organization_ids = frozenset({organization.id})

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == {organization.id}


@pytest.mark.anyio
class TestGetAccessibleOrgIdsScopedTo:
    """`AuthSubject.organization_ids` down-scopes the accessible set."""

    @pytest.mark.auth
    async def test_none_is_unrestricted(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user: User,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await save_fixture(
            UserOrganization(user=user, organization=organization_second)
        )
        auth_subject.organization_ids = None

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == {organization.id, organization_second.id}

    @pytest.mark.auth
    async def test_scopes_to_subset(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user: User,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await save_fixture(
            UserOrganization(user=user, organization=organization_second)
        )
        auth_subject.organization_ids = frozenset({organization.id})

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == {organization.id}

    @pytest.mark.auth
    async def test_intersects_with_membership(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # Scoped to an org the user is not a member of: membership is the floor.
        auth_subject.organization_ids = frozenset({NONEXISTENT_ORG_ID})

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == set()

    @pytest.mark.auth
    async def test_empty_scope_grants_nothing(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # An explicit empty set restricts to nothing (distinct from None).
        auth_subject.organization_ids = frozenset()

        result = await get_accessible_org_ids(session, auth_subject)
        assert result == set()


@pytest.mark.anyio
class TestGetAccessibleOrganizationScopedTo:
    @pytest.mark.auth
    async def test_returned_when_in_scope(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        auth_subject.organization_ids = frozenset({organization.id})

        result = await get_accessible_organization(
            session, auth_subject, organization.id
        )
        assert result is not None
        assert result.id == organization.id

    @pytest.mark.auth
    async def test_excluded_when_out_of_scope(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        auth_subject.organization_ids = frozenset({NONEXISTENT_ORG_ID})

        result = await get_accessible_organization(
            session, auth_subject, organization.id
        )
        assert result is None
