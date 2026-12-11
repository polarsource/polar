from typing import TYPE_CHECKING, Any, cast
from uuid import UUID

from authlib.integrations.sqla_oauth2 import OAuth2TokenMixin
from sqlalchemy import BigInteger, ForeignKey, Index, String, Uuid, text
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.auth.scope import Scope, scope_to_set
from polar.kit.db.models import RecordModel
from polar.oauth2.sub_type import SubType, SubTypeModelMixin

if TYPE_CHECKING:
    from .oauth2_client import OAuth2Client
    from .oauth2_token_organization import OAuth2TokenOrganization
    from .platform import Platform


class OAuth2Token(RecordModel, OAuth2TokenMixin, SubTypeModelMixin):
    __tablename__ = "oauth2_tokens"
    __table_args__ = (
        # Supports the `oauth2_token.delete_expired` cron: the expiration is an
        # expression, and the partial predicate leaves out the tokens it can
        # never delete, i.e. those still holding a live refresh token.
        Index(
            "ix_oauth2_tokens_expires_at",
            text("(issued_at + expires_in)"),
            postgresql_where=text(
                "refresh_token IS NULL OR refresh_token_revoked_at != 0"
            ),
        ),
    )

    client_id: Mapped[str] = mapped_column(String(52), nullable=False)
    refresh_token_family_id: Mapped[UUID | None] = mapped_column(index=True)
    nonce: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    subject_token_expires_at: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True, default=None
    )
    platform_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("platforms.id", ondelete="cascade"), nullable=True
    )

    @declared_attr
    def platform(cls) -> Mapped["Platform | None"]:
        return relationship("Platform", lazy="joined")

    @declared_attr
    def client(cls) -> "Mapped[OAuth2Client]":
        return relationship(
            "OAuth2Client",
            primaryjoin="foreign(OAuth2Token.client_id) == OAuth2Client.client_id",
            viewonly=True,
            lazy="raise",
        )

    @declared_attr
    def organization_scopes(cls) -> Mapped[list["OAuth2TokenOrganization"]]:
        # Down-scope links (M2M). Eager-loaded so the auth middleware can read
        # the scope on every request without a lazy load. No rows means the
        # token is unrestricted.
        return relationship(
            "OAuth2TokenOrganization",
            lazy="selectin",
            cascade="all, delete-orphan",
        )

    @property
    def expires_at(self) -> int:
        return cast(int, self.issued_at) + cast(int, self.expires_in)

    @property
    def scopes(self) -> set[Scope]:
        return scope_to_set(cast(str, self.get_scope()))

    @property
    def organization_ids(self) -> frozenset[UUID] | None:
        """Organizations this token is down-scoped to, or ``None`` if unrestricted.

        Only meaningful for user-subject tokens; organization-subject tokens are
        never down-scoped.
        """
        if self.sub_type != SubType.user:
            return None
        return (
            frozenset(scope.organization_id for scope in self.organization_scopes)
            or None
        )

    def get_introspection_data(self, issuer: str) -> dict[str, Any]:
        return {
            "active": not cast(bool, self.is_revoked())
            and not cast(bool, self.is_expired()),
            "client_id": self.client_id,
            "token_type": self.token_type,
            "scope": self.get_scope(),
            "sub_type": self.sub_type,
            "sub": str(self.sub.id),
            "organizations": [
                str(scope.organization_id) for scope in self.organization_scopes
            ],
            "aud": self.client_id,
            "iss": issuer,
            "exp": self.expires_at,
            "iat": self.issued_at,
        }
