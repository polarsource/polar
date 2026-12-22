from collections.abc import Collection
from typing import Any

from pydantic import BaseModel
from sqlalchemy import Column, inspect

from polar.kit.db.models import RecordModel
from polar.models import (
    Benefit,
    Product,
    ProductBenefit,
    ProductCustomField,
    ProductMedia,
)

# Identity, catalog membership and derived columns belong to the version itself.
_NOT_COPIED = frozenset(
    {
        "id",
        "created_at",
        "modified_at",
        "deleted_at",
        "product_id",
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


def copy_product(product: Product) -> Product:
    """A new version of `product`."""
    prices = [type(price)(**_copied_columns(price)) for price in product.prices]
    return Product(
        **_copied_columns(product),
        external_id=product.external_id,
        is_current=False,
        organization=product.organization,
        prices=prices,
        all_prices=prices,
        product_benefits=[
            ProductBenefit(benefit=product_benefit.benefit, order=product_benefit.order)
            for product_benefit in product.product_benefits
        ],
        product_medias=[
            ProductMedia(file=media.file, order=media.order)
            for media in product.product_medias
        ],
        attached_custom_fields=[
            ProductCustomField(
                custom_field=attached.custom_field,
                order=attached.order,
                required=attached.required,
            )
            for attached in product.attached_custom_fields
        ],
    )


def copy_benefit(benefit: Benefit) -> Benefit:
    """A new version of `benefit`."""
    return Benefit(
        **_copied_columns(benefit),
        external_id=benefit.external_id,
        is_current=False,
    )
