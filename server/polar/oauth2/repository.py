import time
from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, false, func, or_, select, update
from sqlalchemy.orm import Session, aliased, contains_eager, joinedload

from polar.config import settings
from polar.enums import TokenType
from polar.kit.crypto import get_token_hash_candidates
from polar.kit.repository import RepositoryBase, RepositoryTokenHashMixin
from polar.kit.utils import utc_now
from polar.models import (
    FederationPolicy,
    OAuth2AuthorizationCode,
    OAuth2Client,
    OAuth2Token,
    OAuth2TokenOrganization,
    Organization,
)


def stale_oauth2_client(cutoff: datetime) -> ColumnElement[bool]:
    protected_client_ids = settings.PROTECTED_OAUTH2_CLIENT_IDS
    if protected_client_ids is None:
        return false()

    has_tokens = (
        select(OAuth2Token.id)
        .where(OAuth2Token.client_id == OAuth2Client.client_id)
        .exists()
    )
    has_federation_policy = (
        select(FederationPolicy.id)
        .where(FederationPolicy.oauth2_client_id == OAuth2Client.id)
        .exists()
    )
    return and_(
        OAuth2Client.user_id.is_(None),
        OAuth2Client.agent_id.is_(None),
        OAuth2Client.created_at < cutoff - timedelta(days=7),
        OAuth2Client.first_party.is_(False),
        OAuth2Client.client_id.not_in(protected_client_ids),
        ~has_tokens,
        ~has_federation_policy,
    )


class OAuth2ClientRepository(RepositoryBase[OAuth2Client]):
    model = OAuth2Client

    async def count_stale(self, cutoff: datetime) -> int:
        statement = (
            select(func.count())
            .select_from(OAuth2Client)
            .where(stale_oauth2_client(cutoff))
        )
        return (await self.session.scalar(statement)) or 0

    async def delete_stale(self, cutoff: datetime) -> int:
        client_ids = (
            select(OAuth2Client.id)
            .where(stale_oauth2_client(cutoff))
            .order_by(OAuth2Client.created_at, OAuth2Client.id)
            .limit(1000)
        )
        statement = (
            delete(OAuth2Client)
            .where(OAuth2Client.id.in_(client_ids))
            .returning(OAuth2Client.id)
        )
        return len((await self.session.scalars(statement)).all())


def lock_refresh_token(
    session: Session, client_id: str, refresh_token: str
) -> OAuth2Token | None:
    matches = and_(
        OAuth2Token.client_id == client_id,
        OAuth2Token.refresh_token.in_(
            get_token_hash_candidates(refresh_token).values()
        ),
    )
    family_id = func.coalesce(OAuth2Token.refresh_token_family_id, OAuth2Token.id)
    lock_key = func.hashtextextended(func.concat("oauth2.refresh:", family_id), 0)
    # An ancestor's reuse must wait for a concurrent descendant rotation to commit.
    lock = select(func.pg_advisory_xact_lock(lock_key)).where(matches)
    if session.execute(lock).one_or_none() is None:
        return None
    result = session.execute(
        select(OAuth2Token).where(matches).with_for_update(of=OAuth2Token)
    )
    return result.unique().scalar_one_or_none()


def revoke_refresh_token_family(
    session: Session, family_id: UUID, client_id: str
) -> None:
    now = int(time.time())
    session.execute(
        update(OAuth2Token)
        .where(
            OAuth2Token.refresh_token_family_id == family_id,
            OAuth2Token.client_id == client_id,
            OAuth2Token.access_token_revoked_at == 0,
        )
        .values(access_token_revoked_at=now, refresh_token_revoked_at=now)
    )


def get_matching_federation_policies(
    session: Session,
    *,
    organization_id: UUID,
    issuer: str,
    subject: str,
    audiences: Sequence[str],
) -> Sequence[FederationPolicy]:
    statement = (
        select(FederationPolicy)
        .join(FederationPolicy.organization)
        .join(FederationPolicy.oauth2_client)
        .where(
            ~FederationPolicy.is_deleted,
            FederationPolicy.organization_id == organization_id,
            FederationPolicy.issuer == issuer,
            FederationPolicy.subject == subject,
            FederationPolicy.audience.in_(audiences),
            Organization.can_authenticate,
            ~OAuth2Client.is_deleted,
        )
        .options(
            contains_eager(FederationPolicy.organization),
            contains_eager(FederationPolicy.oauth2_client),
        )
    )
    return session.execute(statement).unique().scalars().all()


def lock_unused_subject_token(session: Session, jti: str) -> bool:
    """Tell whether no token was issued yet for this subject token.

    Concurrent exchanges of the same subject token wait for each other.
    """
    lock_key = func.hashtextextended(f"oauth2.subject_token:{jti}", 0)
    session.execute(select(func.pg_advisory_xact_lock(lock_key)))
    statement = select(OAuth2Token.id).where(OAuth2Token.nonce == jti).limit(1)
    return session.execute(statement).first() is None


class OAuth2TokenRepository(
    RepositoryTokenHashMixin[OAuth2Token],
    RepositoryBase[OAuth2Token],
):
    model = OAuth2Token
    token_hash_attribute = "access_token"

    @staticmethod
    def expired_clause(cutoff: datetime) -> ColumnElement[bool]:
        timestamp = int(cutoff.timestamp())
        member = aliased(OAuth2Token)
        live_family = (
            select(member.id)
            .where(
                member.refresh_token_family_id == OAuth2Token.refresh_token_family_id,
                member.refresh_token.is_not(None),
                or_(
                    member.refresh_token_revoked_at == 0,
                    member.refresh_token_revoked_at > timestamp,
                ),
            )
            .exists()
        )
        return and_(
            OAuth2Token.issued_at + OAuth2Token.expires_in < timestamp,
            or_(
                OAuth2Token.subject_token_expires_at.is_(None),
                OAuth2Token.subject_token_expires_at < timestamp,
            ),
            or_(
                OAuth2Token.refresh_token.is_(None),
                and_(
                    OAuth2Token.refresh_token_revoked_at != 0,
                    OAuth2Token.refresh_token_revoked_at <= timestamp,
                ),
            ),
            ~live_family,
        )

    async def get_by_access_token(self, access_token: str) -> OAuth2Token | None:
        statement = (
            self.get_base_statement()
            .where(self.token_hash_clause(get_token_hash_candidates(access_token)))
            .options(joinedload(OAuth2Token.client))
        )
        return await self.get_one_or_none(statement)

    async def get_by_leaked_token(
        self, token: str, token_type: TokenType
    ) -> OAuth2Token | None:
        statement = self.get_base_statement().options(
            joinedload(OAuth2Token.user),
            joinedload(OAuth2Token.organization),
            joinedload(OAuth2Token.client),
        )
        candidates = get_token_hash_candidates(token)
        if token_type == TokenType.access_token:
            statement = statement.where(self.token_hash_clause(candidates))
        elif token_type == TokenType.refresh_token:
            statement = statement.where(
                self.token_hash_clause(candidates, attribute="refresh_token")
            )
        else:
            raise ValueError(f"Unsupported token type: {token_type}")
        return await self.get_one_or_none(statement)

    async def revoke_scoped_to_organization(self, organization_id: UUID) -> None:
        """Revoke tokens explicitly down-scoped to an organization."""
        now = int(time.time())
        scoped_token_ids = (
            select(OAuth2TokenOrganization.oauth2_token_id)
            .where(OAuth2TokenOrganization.organization_id == organization_id)
            .scalar_subquery()
        )
        statement = (
            update(OAuth2Token)
            .where(
                OAuth2Token.id.in_(scoped_token_ids),
                or_(
                    OAuth2Token.access_token_revoked_at == 0,
                    OAuth2Token.refresh_token_revoked_at == 0,
                ),
            )
            .values(access_token_revoked_at=now, refresh_token_revoked_at=now)
        )
        await self.session.execute(statement)

    async def revoke_by_agent(self, agent_id: UUID) -> None:
        now = int(time.time())
        statement = (
            update(OAuth2Token)
            .where(
                OAuth2Token.agent_id == agent_id,
                or_(
                    OAuth2Token.access_token_revoked_at == 0,
                    OAuth2Token.refresh_token_revoked_at == 0,
                ),
            )
            .values(access_token_revoked_at=now, refresh_token_revoked_at=now)
        )
        await self.session.execute(statement)

    async def revoke_by_client(self, client_id: str) -> None:
        now = int(time.time())
        statement = (
            update(OAuth2Token)
            .where(
                OAuth2Token.client_id == client_id,
                or_(
                    OAuth2Token.access_token_revoked_at == 0,
                    OAuth2Token.refresh_token_revoked_at == 0,
                ),
            )
            .values(access_token_revoked_at=now, refresh_token_revoked_at=now)
        )
        await self.session.execute(statement)

    async def delete_expired(self) -> None:
        statement = delete(OAuth2Token).where(self.expired_clause(utc_now()))
        await self.session.execute(statement)


class OAuth2AuthorizationCodeRepository(
    RepositoryTokenHashMixin[OAuth2AuthorizationCode],
    RepositoryBase[OAuth2AuthorizationCode],
):
    model = OAuth2AuthorizationCode
    token_hash_attribute = "code"

    async def get_by_code(self, code: str) -> OAuth2AuthorizationCode | None:
        statement = self.get_base_statement().where(
            self.token_hash_clause(get_token_hash_candidates(code))
        )
        return await self.get_one_or_none(statement)
