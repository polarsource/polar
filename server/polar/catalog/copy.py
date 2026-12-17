import uuid
from typing import Any

from sqlalchemy import Column, inspect

from polar.kit.db.models import RecordModel
from polar.models import (
    Benefit,
    CustomField,
    Meter,
    Product,
    ProductBenefit,
    ProductCustomField,
    ProductMedia,
    ProductPrice,
)

# Identity, catalog membership, billing state and derived columns belong to the
# version itself.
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


def copy_product(product: Product) -> tuple[Product, dict[uuid.UUID, ProductPrice]]:
    """A new version of `product`, and its prices by the ID of the price each copies."""
    copies = {
        price.id: type(price)(**_copied_columns(price)) for price in product.prices
    }
    prices = list(copies.values())
    copy = Product(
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
    return copy, copies


def copy_member[M: Benefit | CustomField | Meter](member: M) -> M:
    """A new version of `member`. A meter bills from the events after its publish."""
    values = _copied_columns(member)
    # A custom field's key is its slug, which is one of the copied columns.
    if not isinstance(member, CustomField):
        values["external_id"] = member.external_id
    return type(member)(**values, is_current=False)
