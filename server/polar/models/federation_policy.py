from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.kit.db.models.base import RecordModel

from .organization import Organization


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
    )

    issuer: Mapped[str] = mapped_column(String, nullable=False)
    audience: Mapped[str] = mapped_column(String, nullable=False)
    subject: Mapped[str] = mapped_column(String, nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False)

    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )

    @declared_attr
    def organization(cls) -> Mapped["Organization"]:
        return relationship(Organization, lazy="raise")
