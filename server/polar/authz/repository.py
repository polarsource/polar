from typing import Self
from uuid import UUID

from sqlalchemy import Select, false, select

from polar.auth.models import (
    Agent,
    AuthSubject,
    Platform,
    User,
    is_agent,
    is_organization,
    is_platform,
    is_user,
)
from polar.auth.permission import (
    AGENT_PERMISSIONS,
    OrganizationPermission,
    roles_with_permission,
)
from polar.models import OAuth2Token, Organization, UserOrganization, UserSession
from polar.postgres import AsyncReadSession


def select_user_org_ids(
    user_id: UUID,
    *,
    permission: OrganizationPermission | None = None,
) -> Select[UUID]:
    """SQL `SELECT` of organization IDs a user is a member of.

    Joins ``Organization`` so soft-deleted orgs and orgs without ``api_access``
    are excluded. When ``permission`` is provided, results are restricted to
    organizations where the user's role grants that permission.

    Takes a raw ``user_id`` and applies **no** session down-scope — it answers
    "which orgs does this user belong to?". Use it for flows that check a
    particular user's membership (e.g. OAuth consent), not the caller's
    accessible resources — for the latter use ``select_accessible_org_ids``.
    """
    stmt = (
        # The one blessed place that expands user memberships into org ids;
        # every other caller must go through this helper.
        select(UserOrganization.organization_id)  # lint-skip: org-scope
        .join(Organization, UserOrganization.organization_id == Organization.id)
        .where(
            UserOrganization.user_id == user_id,
            ~UserOrganization.is_deleted,
            Organization.can_authenticate,
        )
    )
    if permission is not None:
        stmt = stmt.where(UserOrganization.role.in_(roles_with_permission(permission)))
    return stmt


def _select_agent_org_ids(
    agent: Agent,
    *,
    permission: OrganizationPermission | None = None,
) -> Select[UUID]:
    """SQL `SELECT` of the agent's organization ID, while the agent is unclaimed.

    When ``permission`` is provided, the result is empty unless the agent's fixed
    role (``AGENT_PERMISSIONS``) grants it.
    """
    stmt = select(Organization.id).where(
        Organization.id == agent.organization_id, Organization.can_authenticate
    )
    if not agent.can_authenticate or (
        permission is not None and permission not in AGENT_PERMISSIONS
    ):
        stmt = stmt.where(false())
    return stmt


def select_accessible_org_ids(
    auth_subject: AuthSubject[Platform | User | Agent],
    *,
    permission: OrganizationPermission | None = None,
) -> Select[UUID]:
    """SQL `SELECT` of organization IDs the subject can access.

    The SQL-subquery sibling of ``get_accessible_org_ids``: use it inside
    ``Resource.organization_id.in_(...)`` when building auth-aware statements.
    Takes the full ``AuthSubject`` so the session/token down-scope
    (``organization_ids``) travels with the subject and can't be forgotten or
    mismatched with a stray ``user_id``: results are the user's memberships
    (optionally narrowed by ``permission``) intersected with that scope.

    A subject scoped to specific organizations (``organization_ids``) is
    narrowed to them. Without such a scope, a **user session** or an
    **unrestricted OAuth2 token** cannot reach organizations that enforce SSO
    (``sso_enforced``) — those are only accessible through an SSO-scoped session
    or a token explicitly scoped to them (which can only be issued via SSO).
    Personal access tokens remain exempt from SSO enforcement.

    An agent resolves to its one organization (``_select_agent_org_ids``).
    A platform resolves to its own organizations within the requested scope.
    """
    if is_platform(auth_subject):
        stmt = select(Organization.id).where(
            Organization.platform_id == auth_subject.subject.id,
            ~Organization.is_deleted,
        )
        if auth_subject.organization_ids is not None:
            stmt = stmt.where(Organization.id.in_(auth_subject.organization_ids))
        return stmt
    if is_agent(auth_subject):
        return _select_agent_org_ids(auth_subject.subject, permission=permission)

    # Composes the raw helper, then applies the session down-scope right below.
    stmt = select_user_org_ids(  # lint-skip: org-scope
        auth_subject.subject.id, permission=permission
    )
    if auth_subject.organization_ids is not None:
        stmt = stmt.where(
            UserOrganization.organization_id.in_(auth_subject.organization_ids)
        )
    elif isinstance(auth_subject.session, (UserSession, OAuth2Token)):
        stmt = stmt.where(Organization.sso_enforced.is_not(True))
    return stmt


class AuthzRepository:
    def __init__(self, session: AsyncReadSession) -> None:
        self.session = session

    @classmethod
    def from_session(cls, session: AsyncReadSession) -> Self:
        return cls(session)

    async def get_accessible_org_ids(
        self,
        auth_subject: AuthSubject[Platform | User | Agent],
        *,
        permission: OrganizationPermission | None = None,
    ) -> set[UUID]:
        """Get accessible organization IDs for the subject.

        When ``permission`` is provided, results are restricted to organizations
        where the user's role grants that permission. The subject's session
        down-scope (``organization_ids``) is applied intrinsically.
        """
        result = await self.session.scalars(
            select_accessible_org_ids(auth_subject, permission=permission)
        )
        return set(result.all())

    async def get_accessible_organization(
        self,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        organization_id: UUID | str,
    ) -> Organization | None:
        """Fetch an accessible organization by Polar UUID or external ID.

        Platform access follows ownership. Other subjects require an organization
        that can authenticate.
        """
        stmt = select(Organization).where(
            Organization.id == organization_id
            if isinstance(organization_id, UUID)
            else Organization.external_id == organization_id
        )

        if is_platform(auth_subject) or is_user(auth_subject) or is_agent(auth_subject):
            stmt = stmt.where(
                Organization.id.in_(select_accessible_org_ids(auth_subject))
            )
        elif is_organization(auth_subject):
            stmt = stmt.where(
                Organization.id == auth_subject.subject.id,
                Organization.can_authenticate,
            )
        else:
            return None

        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_platform_organization_id(
        self, platform_id: UUID, external_id: str
    ) -> UUID | None:
        stmt = select(Organization.id).where(
            Organization.platform_id == platform_id,
            Organization.external_id == external_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
