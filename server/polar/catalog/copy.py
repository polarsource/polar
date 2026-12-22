from collections.abc import Collection
from typing import Any

from pydantic import BaseModel
from sqlalchemy import Column, inspect

from polar.kit.db.models import RecordModel

# Identity, catalog membership and derived columns belong to the version itself.
_NOT_COPIED = frozenset(
    {
        "id",
        "created_at",
        "modified_at",
        "deleted_at",
        "catalog_id",
        "external_id",
        "is_current",
        "search_vector",
    }
)


def _copied_columns(member: RecordModel) -> dict[str, Any]:
    """The column values a new version of this catalog member starts from."""
    state = inspect(member)
    return {
        attr.key: getattr(member, attr.key)
        for attr in state.mapper.column_attrs
        if attr.key not in _NOT_COPIED and isinstance(attr.columns[0], Column)
    }


def omitted_columns(
    live: RecordModel, create_schema: BaseModel, *, exclude: Collection[str] = ()
) -> dict[str, Any]:
    """The column values of `live` that creating its next version doesn't set."""
    fields = type(create_schema).model_fields
    sent = {
        fields[name].serialization_alias or name
        for name in create_schema.model_fields_set
    }
    return {
        column: value
        for column, value in _copied_columns(live).items()
        if column not in sent and column not in exclude
    }
