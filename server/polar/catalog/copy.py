from collections.abc import Collection
from typing import Any

from pydantic import BaseModel
from sqlalchemy import Column, inspect

from polar.kit.db.models import RecordModel
from polar.models import (
    Benefit,
    Organization,
    Product,
    ProductBenefit,
    ProductCustomField,
    ProductMedia,
)
from polar.models.product_price import MeteredPrice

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


def copy_product(product: Product) -> Product:
    """A new version of `product`."""
    prices = []
    for price in product.prices:
        values = _copied_columns(price)
        if isinstance(price, MeteredPrice):
            values["meter"] = price.meter
        prices.append(type(price)(**values))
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


def copy_benefit(benefit: Benefit, organization: Organization) -> Benefit:
    """A new version of `benefit`."""
    return Benefit(
        **_copied_columns(benefit),
        external_id=benefit.external_id,
        is_current=False,
        organization=organization,
    )
