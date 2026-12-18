from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, Select, select
from sqlalchemy.orm import Session, contains_eager, joinedload

from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.models import FederationPolicy, OAuth2Client, Organization, Platform


class FederationPolicyRepository(
    RepositorySoftDeletionIDMixin[FederationPolicy, UUID],
    RepositorySoftDeletionMixin[FederationPolicy],
    RepositoryBase[FederationPolicy],
):
    model = FederationPolicy

    def get_statement_by_owner(
        self, owner: Organization | Platform
    ) -> Select[FederationPolicy]:
        owner_id = (
            FederationPolicy.platform_id
            if isinstance(owner, Platform)
            else FederationPolicy.organization_id
        )
        return self.get_base_statement().where(owner_id == owner.id)

    async def get_by_owner_and_id(
        self, owner: Organization | Platform, id: UUID
    ) -> FederationPolicy | None:
        statement = (
            self.get_statement_by_owner(owner)
            .where(FederationPolicy.id == id)
            .options(joinedload(FederationPolicy.oauth2_client))
        )
        return await self.get_one_or_none(statement)


def _matches_subject_token(
    issuer: str, subject: str, audiences: Sequence[str]
) -> list[ColumnElement[bool]]:
    return [
        ~FederationPolicy.is_deleted,
        FederationPolicy.issuer == issuer,
        FederationPolicy.subject == subject,
        FederationPolicy.audience.in_(audiences),
        ~OAuth2Client.is_deleted,
    ]


def get_matching_organization_policies(
    session: Session,
    *,
    organization_id: UUID,
    issuer: str,
    subject: str,
    audiences: Sequence[str],
) -> Sequence[tuple[FederationPolicy, Organization]]:
    """Policies of the organization, or of the platform that owns it."""
    statement = (
        select(FederationPolicy, Organization)
        .join(
            Organization,
            (FederationPolicy.organization_id == Organization.id)
            | (FederationPolicy.platform_id == Organization.platform_id),
        )
        .join(FederationPolicy.oauth2_client)
        .where(
            Organization.id == organization_id,
            Organization.can_authenticate,
            *_matches_subject_token(issuer, subject, audiences),
        )
        .options(contains_eager(FederationPolicy.oauth2_client))
    )
    return session.execute(statement).unique().tuples().all()


def get_matching_external_organization_policies(
    session: Session,
    *,
    platform_id: UUID,
    external_id: str,
    issuer: str,
    subject: str,
    audiences: Sequence[str],
) -> Sequence[tuple[FederationPolicy, Organization]]:
    """Policies of the platform that knows the organization by this external ID."""
    statement = (
        select(FederationPolicy, Organization)
        .join(Organization, FederationPolicy.platform_id == Organization.platform_id)
        .join(FederationPolicy.oauth2_client)
        .where(
            Organization.platform_id == platform_id,
            Organization.external_id == external_id,
            Organization.can_authenticate,
            *_matches_subject_token(issuer, subject, audiences),
        )
        .options(contains_eager(FederationPolicy.oauth2_client))
    )
    return session.execute(statement).unique().tuples().all()


def get_matching_platform_policies(
    session: Session,
    *,
    platform_id: UUID,
    issuer: str,
    subject: str,
    audiences: Sequence[str],
) -> Sequence[tuple[FederationPolicy, Platform]]:
    statement = (
        select(FederationPolicy, Platform)
        .join(Platform, FederationPolicy.platform_id == Platform.id)
        .join(FederationPolicy.oauth2_client)
        .where(
            Platform.id == platform_id,
            ~Platform.is_deleted,
            *_matches_subject_token(issuer, subject, audiences),
        )
        .options(contains_eager(FederationPolicy.oauth2_client))
    )
    return session.execute(statement).unique().tuples().all()
