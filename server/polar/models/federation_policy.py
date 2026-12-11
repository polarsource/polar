from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.auth.scope import Scope, scope_to_set
from polar.kit.db.models.base import RecordModel
from polar.models.organization import Organization

if TYPE_CHECKING:
    from polar.models.oauth2_client import OAuth2Client
    from polar.models.platform import Platform


class FederationPolicy(RecordModel):
    __tablename__ = "federation_policies"
    __table_args__ = (
        Index(
            "ix_federation_policies_organization_id_issuer_audience_subject",
            "organization_id",
            "issuer",
            "audience",
            "subject",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_federation_policies_platform_id_issuer_audience_subject",
            "platform_id",
            "issuer",
            "audience",
            "subject",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint(
            "(organization_id IS NULL) <> (platform_id IS NULL)",
            name="single_owner",
        ),
    )

    issuer: Mapped[str] = mapped_column(String, nullable=False)
    audience: Mapped[str] = mapped_column(String, nullable=False)
    subject: Mapped[str] = mapped_column(String, nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False)

    @property
    def scopes(self) -> list[Scope]:
        return sorted(scope_to_set(self.scope))

    organization_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=True
    )

    @declared_attr
    def organization(cls) -> Mapped["Organization | None"]:
        return relationship(Organization, lazy="raise")

    platform_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("platforms.id"), nullable=True
    )

    @declared_attr
    def platform(cls) -> Mapped["Platform | None"]:
        return relationship("Platform", lazy="raise")

    oauth2_client_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("oauth2_clients.id"), nullable=False, unique=True
    )

    @declared_attr
    def oauth2_client(cls) -> Mapped["OAuth2Client"]:
        return relationship("OAuth2Client", lazy="raise")
