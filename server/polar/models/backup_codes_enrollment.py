from uuid import UUID

from sqlalchemy import ForeignKey, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models import RecordModel


class BackupCodesEnrollment(RecordModel):
    __tablename__ = "backup_codes_enrollments"

    codes_hashes: Mapped[list[str]] = mapped_column(JSONB, key="codes", nullable=False)
    used_codes_hashes: Mapped[list[str]] = mapped_column(
        JSONB, key="used_codes", nullable=False
    )
    identity_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="cascade"), nullable=False, unique=True
    )
