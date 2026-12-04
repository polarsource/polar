import datetime
import typing

from sqlalchemy import (
    TIMESTAMP,
    BigInteger,
    ColumnElement,
    Index,
    String,
    func,
    literal_column,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models.base import IDModel, created_at


class TaskDict(typing.TypedDict):
    created_at: datetime.datetime
    actor: str
    payload: dict[str, typing.Any]
    delay_milliseconds: int | None
    debounce_key: str | None


class Task(IDModel):
    __tablename__ = "tasks"
    __table_args__ = (
        Index(
            "ix_tasks_debounce_key",
            "debounce_key",
            unique=True,
            postgresql_where=text("debounce_key IS NOT NULL"),
        ),
        Index(
            "ix_outbox_tasks_eta",
            text(
                "date_add(created_at, COALESCE(delay_milliseconds, 0) * INTERVAL '1 millisecond', 'UTC')"
            ),
        ),
    )

    created_at: Mapped[created_at]
    actor: Mapped[str] = mapped_column(String, nullable=False)
    payload: Mapped[dict[str, typing.Any]] = mapped_column(JSONB, nullable=False)
    delay_milliseconds: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    debounce_key: Mapped[str | None] = mapped_column(nullable=True)

    @hybrid_property
    def eta(self) -> datetime.datetime:
        return self.created_at + datetime.timedelta(
            milliseconds=self.delay_milliseconds or 0
        )

    @eta.inplace.expression
    @classmethod
    def _is_eta_expression(cls) -> ColumnElement[datetime.datetime]:
        return func.date_add(
            cls.created_at,
            func.coalesce(cls.delay_milliseconds, literal_column("0"))
            * literal_column("INTERVAL '1 millisecond'"),
            literal_column("'UTC'"),
            type_=TIMESTAMP(timezone=True),
        )
