from typing import Any

from sqlalchemy import Column, inspect

from polar.kit.db.models import RecordModel
from polar.models import (
    Benefit,
    CustomField,
    Meter,
    Organization,
    Product,
    ProductBenefit,
    ProductCustomField,
    ProductMedia,
)

# Identity, catalog membership and billing state belong to the row itself.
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
        "last_billed_event_id",
    }
)


def copied_columns(row: RecordModel) -> dict[str, Any]:
    """The loaded column values a copy of this catalog row starts from."""
    state = inspect(row)
    return {
        attr.key: getattr(row, attr.key)
        for attr in state.mapper.column_attrs
        if attr.key not in _NOT_COPIED
        and attr.key not in state.unloaded
        and isinstance(attr.columns[0], Column)
    }


def copy_row[M: Benefit | Meter | CustomField](row: M, organization: Organization) -> M:
    values = copied_columns(row)
    if not isinstance(row, CustomField):
        values["external_id"] = row.external_id
    return type(row)(**values, is_current=False, organization=organization)


def copy_product(product: Product) -> Product:
    prices = [type(price)(**copied_columns(price)) for price in product.prices]
    return Product(
        **copied_columns(product),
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
