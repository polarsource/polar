import time
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Select,
    and_,
    delete,
    false,
    func,
    literal,
    or_,
    select,
    tuple_,
    update,
)
from sqlalchemy.orm import Session, aliased, joinedload

from polar.config import settings
from polar.enums import TokenType
from polar.kit.crypto import get_token_hash_candidates
from polar.kit.repository import RepositoryBase, RepositoryTokenHashMixin
from polar.models import (
    FederationPolicy,
    OAuth2AuthorizationCode,
    OAuth2Client,
    OAuth2Token,
    OAuth2TokenOrganization,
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


def _refresh_token_family_lock() -> Select[tuple[None]]:
    family_id = func.coalesce(OAuth2Token.refresh_token_family_id, OAuth2Token.id)
    lock_key = func.hashtextextended(func.concat("oauth2.refresh:", family_id), 0)
    return select(func.pg_advisory_xact_lock(lock_key))


def lock_refresh_token(
    session: Session, client_id: str, refresh_token: str
) -> OAuth2Token | None:
    matches = and_(
        OAuth2Token.client_id == client_id,
        OAuth2Token.refresh_token.in_(
            get_token_hash_candidates(refresh_token).values()
        ),
    )
    # An ancestor's reuse must wait for a concurrent descendant rotation to commit.
    lock = _refresh_token_family_lock().where(matches)
    if session.execute(lock).one_or_none() is None:
        return None
    result = session.execute(
        select(OAuth2Token).where(matches).with_for_update(of=OAuth2Token)
    )
    return result.unique().scalar_one_or_none()


def revoke_refresh_token_family(
    session: Session, family_id: UUID, client_id: str
) -> bool:
    now = int(time.time())
    result = session.execute(
        update(OAuth2Token)
        .where(
            OAuth2Token.refresh_token_family_id == family_id,
            OAuth2Token.client_id == client_id,
            OAuth2Token.access_token_revoked_at == 0,
        )
        .values(access_token_revoked_at=now, refresh_token_revoked_at=now)
        .returning(OAuth2Token.id)
    )
    return result.first() is not None


def lock_unused_subject_token(session: Session, nonce: str) -> bool:
    """Tell whether no token was issued yet for this subject token.

    Concurrent exchanges of the same subject token wait for each other.
    """
    lock_key = func.hashtextextended(f"oauth2.subject_token:{nonce}", 0)
    session.execute(select(func.pg_advisory_xact_lock(lock_key)))
    statement = select(OAuth2Token.id).where(OAuth2Token.nonce == nonce).limit(1)
    return session.execute(statement).first() is None


type ExpiryCursor = tuple[int, UUID]


class OAuth2TokenRepository(
    RepositoryTokenHashMixin[OAuth2Token],
    RepositoryBase[OAuth2Token],
):
    model = OAuth2Token
    token_hash_attribute = "access_token"

    @staticmethod
    def _expiry_candidate_clause(cutoff: datetime) -> ColumnElement[bool]:
        timestamp = int(cutoff.timestamp())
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
        )

    @staticmethod
    def _live_refresh_token_clause(
        token: type[OAuth2Token], cutoff: datetime
    ) -> ColumnElement[bool]:
        return and_(
            token.refresh_token.is_not(None),
            or_(
                token.refresh_token_revoked_at == 0,
                token.refresh_token_revoked_at > int(cutoff.timestamp()),
            ),
        )

    @classmethod
    def expired_clause(cls, cutoff: datetime) -> ColumnElement[bool]:
        member = aliased(OAuth2Token)
        live_family = (
            select(member.id)
            .where(
                member.refresh_token_family_id == OAuth2Token.refresh_token_family_id,
                cls._live_refresh_token_clause(member, cutoff),
            )
            .exists()
        )
        return and_(cls._expiry_candidate_clause(cutoff), ~live_family)

    @classmethod
    def overdue_statement(cls, cutoff: datetime) -> Select[int]:
        family_id = OAuth2Token.refresh_token_family_id
        candidates = select(family_id).where(cls._expiry_candidate_clause(cutoff))
        # EXCEPT treats NULLs as equal. An ungrouped token cannot protect another.
        live_families = select(family_id).where(
            family_id.is_not(None), cls._live_refresh_token_clause(OAuth2Token, cutoff)
        )
        overdue = candidates.except_(live_families).subquery()
        return select(literal(1)).select_from(overdue).limit(1)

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
            matches = self.token_hash_clause(candidates, attribute="refresh_token")
            # The first rotation can assign the family ID while we wait.
            lock = _refresh_token_family_lock().where(matches)
            if (await self.session.execute(lock)).one_or_none() is None:
                return None
            statement = statement.where(matches).execution_options(
                populate_existing=True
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

    async def delete_expired(
        self, cutoff: datetime, *, after: ExpiryCursor | None = None, limit: int = 1000
    ) -> ExpiryCursor | None:
        """Advance past the candidates even when live families protect the whole batch."""
        expires_at = OAuth2Token.issued_at + OAuth2Token.expires_in
        candidates = (
            select(expires_at, OAuth2Token.id)
            .where(self._expiry_candidate_clause(cutoff))
            .order_by(expires_at, OAuth2Token.id)
            .limit(limit)
        )
        if after is not None:
            candidates = candidates.where(tuple_(expires_at, OAuth2Token.id) > after)
        rows = (await self.session.execute(candidates)).all()
        if not rows:
            return None

        await self.session.execute(
            delete(OAuth2Token).where(
                OAuth2Token.id.in_([token_id for _, token_id in rows]),
                self.expired_clause(cutoff),
            )
        )
        if len(rows) < limit:
            return None
        last_expiry, last_id = rows[-1]
        return last_expiry, last_id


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
