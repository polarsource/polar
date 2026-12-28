from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from alembic_utils.pg_extension import PGExtension
from alembic_utils.pg_function import PGFunction
from alembic_utils.pg_trigger import PGTrigger
from alembic_utils.replaceable_entity import register_entities
from sqlalchemy import (
    TIMESTAMP,
    Boolean,
    ColumnElement,
    Index,
    MetaData,
    Table,
    Uuid,
    event,
    inspect,
    type_coerce,
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import DeclarativeBase, Mapped, Mapper, mapped_column

from polar.enums import RateLimitGroup
from polar.kit.extensions.sqlalchemy.types import StringEnum
from polar.kit.utils import generate_uuid, utc_now

my_metadata = MetaData(
    naming_convention={
        "ix": "ix_%(column_0_N_label)s",
        "uq": "%(table_name)s_%(column_0_N_name)s_key",
        "ck": "%(table_name)s_%(constraint_name)s_check",
        "fk": "%(table_name)s_%(column_0_N_name)s_fkey",
        "pk": "%(table_name)s_pkey",
    }
)


class Model(DeclarativeBase):
    __abstract__ = True

    metadata = my_metadata


created_at = Annotated[
    datetime,
    mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=utc_now, index=True
    ),
]


class TimestampedModel(Model):
    __abstract__ = True

    created_at: Mapped[created_at]
    modified_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), onupdate=utc_now, nullable=True, default=None
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None, index=True
    )

    def set_modified_at(self) -> None:
        self.modified_at = utc_now()

    def set_deleted_at(self) -> None:
        self.deleted_at = utc_now()

    @hybrid_property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    @is_deleted.inplace.expression
    @classmethod
    def _is_deleted_expression(cls) -> ColumnElement[bool]:
        return type_coerce(cls.deleted_at.is_not(None), Boolean)


class IDModel(Model):
    __abstract__ = True

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=generate_uuid)

    def __eq__(self, value: object, /) -> bool:
        return isinstance(value, self.__class__) and self.id == value.id

    def __hash__(self) -> int:
        return self.id.int

    def __repr__(self) -> str:
        # We do this complex thing because we might be outside a session with
        # an expired object; typically when Sentry tries to serialize the object for
        # error reporting.
        # But basically, we want to show the ID if we have it.
        insp = inspect(self)
        if insp.identity is not None:
            id_value = insp.identity[0]
            return f"{self.__class__.__name__}(id={id_value!r})"
        return f"{self.__class__.__name__}(id=None)"

    @classmethod
    def generate_id(cls) -> UUID:
        return generate_uuid()


class RecordModel(IDModel, TimestampedModel):
    __abstract__ = True


class RateLimitGroupMixin:
    __abstract__ = True

    rate_limit_group: Mapped[RateLimitGroup] = mapped_column(
        StringEnum(RateLimitGroup, length=16),
        nullable=False,
        default=RateLimitGroup.default,
    )


class OrganizationCreatedAtIndexMixin:
    """Adds ix_<table>_organization_id_created_at, whatever __table_args__ the model sets."""


@event.listens_for(
    OrganizationCreatedAtIndexMixin, "after_mapper_constructed", propagate=True
)
def _add_organization_created_at_index(mapper: Mapper[Any], class_: type) -> None:
    if mapper.single:
        return
    table = mapper.local_table
    assert isinstance(table, Table)
    Index(
        f"ix_{table.name}_organization_id_created_at",
        table.c.organization_id,
        table.c.created_at,
    )


uuid_ossp = PGExtension(schema="public", signature="uuid-ossp")
citext = PGExtension(schema="public", signature="citext")
pg_trgm = PGExtension(schema="public", signature="pg_trgm")
register_entities(
    (uuid_ossp, citext, pg_trgm),
    entity_types=(PGExtension, PGFunction, PGTrigger),
)
