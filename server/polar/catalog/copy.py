from collections.abc import Collection
from typing import Any

from pydantic import BaseModel
from sqlalchemy import inspect

from polar.kit.db.models import RecordModel


def omitted_columns(
    live: RecordModel, create_schema: BaseModel, *, exclude: Collection[str] = ()
) -> dict[str, Any]:
    """The values of `live` for the fields that creating its next version leaves
    out."""
    columns = inspect(live).mapper.column_attrs
    return {
        column: getattr(live, column)
        for name, field in type(create_schema).model_fields.items()
        if name not in create_schema.model_fields_set
        and name not in exclude
        and (column := field.serialization_alias or name) in columns
    }
