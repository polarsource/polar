import datetime
import typing

from sqlalchemy import (
    TIMESTAMP,
    Index,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models.base import IDModel, created_at
from polar.kit.utils import utc_now


class TaskDict(typing.TypedDict):
    created_at: datetime.datetime
    actor: str
    payload: dict[str, typing.Any]
    queue_name: str
    eta: datetime.datetime
    debounce_key: str | None
    debounce_deadline: datetime.datetime | None


class Task(IDModel):
    __tablename__ = "tasks"
    __table_args__ = (
        Index(
            "ix_tasks_debounce_key",
            "debounce_key",
            unique=True,
            postgresql_where=text("debounce_key IS NOT NULL"),
        ),
    )

    created_at: Mapped[created_at]
    actor: Mapped[str] = mapped_column(String, nullable=False)
    payload: Mapped[dict[str, typing.Any]] = mapped_column(JSONB, nullable=False)
    queue_name: Mapped[str] = mapped_column(String, nullable=False)
    eta: Mapped[datetime.datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=utc_now, index=True
    )
    debounce_key: Mapped[str | None] = mapped_column(nullable=True)
    debounce_deadline: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
