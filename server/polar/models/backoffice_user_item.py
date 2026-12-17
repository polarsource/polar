from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models import RecordModel
from polar.kit.extensions.sqlalchemy.types import StringEnum


class BackofficeUserItemKind(StrEnum):
    favorite = "favorite"


class BackofficeUserItem(RecordModel):
    __tablename__ = "backoffice_user_items"
    __table_args__ = (UniqueConstraint("backoffice_user_id", "kind", "key"),)

    backoffice_user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("backoffice_users.id", ondelete="cascade"), nullable=False
    )
    kind: Mapped[BackofficeUserItemKind] = mapped_column(
        StringEnum(BackofficeUserItemKind, length=64), nullable=False
    )
    key: Mapped[str] = mapped_column(String, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
