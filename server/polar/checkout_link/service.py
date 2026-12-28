import builtins
import uuid
from collections.abc import Sequence
from typing import Any, cast

from pydantic import MISSING
from sqlalchemy import UnaryExpression, asc, desc
from sqlalchemy.orm import contains_eager
from sqlalchemy.sql.elements import OrderByList

from polar.auth.models import Agent, AuthSubject
from polar.auth.permission import OrganizationPermission
from polar.authz.service import (
    assert_organization_permission,
    assert_resource_permission,
    get_accessible_org_ids,
)
from polar.checkout_link.repository import CheckoutLinkRepository
from polar.discount.service import discount as discount_service
from polar.exceptions import PolarRequestValidationError, ValidationError
from polar.kit.crypto import generate_token
from polar.kit.pagination import PaginationParams
from polar.kit.services import ResourceServiceReader
from polar.kit.sorting import Sorting
from polar.kit.visibility import Visibility
from polar.models import (
    CheckoutLink,
    CheckoutLinkProduct,
    Discount,
    Organization,
    Platform,
    Product,
    ProductPrice,
    User,
)
from polar.postgres import AsyncSession
from polar.product.guard import SeatPrice, UnitPrice, is_seat_price, is_unit_price
from polar.product.repository import ProductPriceRepository, ProductRepository
from polar.product.service import product as product_service

from .schemas import (
    CheckoutLinkCreateProduct,
    CheckoutLinkCreateProductPrice,
    CheckoutLinkCreateProducts,
    CheckoutLinkUpdate,
)
from .sorting import CheckoutLinkSortProperty

CHECKOUT_LINK_CLIENT_SECRET_PREFIX = "polar_cl_"


class CheckoutLinkService(ResourceServiceReader[CheckoutLink]):
    async def list(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        organization_id: Sequence[uuid.UUID] | None = None,
        product_id: Sequence[uuid.UUID] | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[CheckoutLinkSortProperty]] = (
            (CheckoutLinkSortProperty.created_at, False),
        ),
    ) -> tuple[Sequence[CheckoutLink], int]:
        repository = CheckoutLinkRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = repository.get_statement_by_org_ids(org_ids)
        checkout_link_product_load = None

        if organization_id is not None:
            statement = statement.where(
                CheckoutLink.organization_id.in_(organization_id)
            )

        if product_id is not None:
            statement = statement.join(
                CheckoutLinkProduct,
                onclause=CheckoutLinkProduct.checkout_link_id == CheckoutLink.id,
            ).where(CheckoutLinkProduct.product_id.in_(product_id))
            checkout_link_product_load = contains_eager(
                CheckoutLink.checkout_link_products
            )

        order_by_clauses: list[OrderByList | UnaryExpression[Any]] = []
        for criterion, is_desc in sorting:
            clause_function = desc if is_desc else asc
            if criterion == CheckoutLinkSortProperty.created_at:
                order_by_clauses.append(clause_function(CheckoutLink.created_at))
            elif criterion == CheckoutLinkSortProperty.label:
                order_by_clauses.append(clause_function(CheckoutLink.label))
            elif criterion == CheckoutLinkSortProperty.success_url:
                order_by_clauses.append(clause_function(CheckoutLink._success_url))
            elif criterion == CheckoutLinkSortProperty.allow_discount_codes:
                order_by_clauses.append(
                    clause_function(CheckoutLink.allow_discount_codes)
                )
        statement = statement.order_by(*order_by_clauses)

        statement = statement.options(
            *repository.get_eager_options(
                checkout_link_product_load=checkout_link_product_load
            )
        )

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get_by_id(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        id: uuid.UUID,
    ) -> CheckoutLink | None:
        repository = CheckoutLinkRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(CheckoutLink.id == id)
            .options(*repository.get_eager_options())
        )
        return await repository.get_one_or_none(statement)

    async def create(
        self,
        session: AsyncSession,
        checkout_link_create: CheckoutLinkCreateProducts
        | CheckoutLinkCreateProduct
        | CheckoutLinkCreateProductPrice,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> CheckoutLink:
        if isinstance(checkout_link_create, CheckoutLinkCreateProducts):
            products = await self._get_validated_products(
                session, checkout_link_create.products, auth_subject
            )
        elif isinstance(checkout_link_create, CheckoutLinkCreateProduct):
            products = await self._get_validated_products(
                session, [checkout_link_create.product_id], auth_subject
            )
        elif isinstance(checkout_link_create, CheckoutLinkCreateProductPrice):
            product, _ = await self._get_validated_price(
                session, checkout_link_create.product_price_id, auth_subject
            )
            products = [product]
        organization = products[0].organization

        await assert_organization_permission(
            session,
            auth_subject,
            organization.id,
            OrganizationPermission.products_manage,
        )

        discount: Discount | None = None
        if checkout_link_create.discount_id is not None:
            discount = await self._get_validated_discount(
                session, checkout_link_create.discount_id, organization, products
            )

        if checkout_link_create.seats is not None:
            self._validate_seats_for_products(checkout_link_create.seats, products)

        if checkout_link_create.units is not None:
            self._validate_units_for_products(checkout_link_create.units, products)

        checkout_link = CheckoutLink(
            client_secret=generate_token(prefix=CHECKOUT_LINK_CLIENT_SECRET_PREFIX),
            organization=organization,
            discount=discount,
            checkout_link_products=[
                CheckoutLinkProduct(product=product, order=i)
                for i, product in enumerate(products)
            ],
            **checkout_link_create.model_dump(
                exclude={
                    "products",
                    "product_id",
                    "product_price_id",
                    "discount_id",
                },
                by_alias=True,
            ),
        )

        repository = CheckoutLinkRepository.from_session(session)
        return await repository.create(checkout_link)

    async def update(
        self,
        session: AsyncSession,
        checkout_link: CheckoutLink,
        checkout_link_update: CheckoutLinkUpdate,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> CheckoutLink:
        await assert_resource_permission(
            session, auth_subject, checkout_link, OrganizationPermission.products_manage
        )

        exclude = {"products", "discount_id", "seats", "units"}

        if checkout_link_update.products is not MISSING:
            products = await self._get_validated_products(
                session, checkout_link_update.products, auth_subject
            )
            if checkout_link.organization_id != products[0].organization_id:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "products"),
                            "msg": (
                                "Products don't belong to "
                                "the checkout link's organization."
                            ),
                            "input": checkout_link_update.products,
                        }
                    ]
                )
            checkout_link.checkout_link_products = []
            await session.flush()
            checkout_link.checkout_link_products = [
                CheckoutLinkProduct(product=product, order=i)
                for i, product in enumerate(products)
            ]
            if not any(product.is_recurring for product in products):
                checkout_link.trial_interval = None
                checkout_link.trial_interval_count = None
                checkout_link.trial_payment_setup_required = None
                exclude |= {
                    "trial_interval",
                    "trial_interval_count",
                    "trial_payment_setup_required",
                }

        if checkout_link_update.discount_id is not MISSING:
            if checkout_link_update.discount_id is None:
                checkout_link.discount = None
            else:
                discount = await self._get_validated_discount(
                    session,
                    checkout_link_update.discount_id,
                    checkout_link.organization,
                    checkout_link.products,
                )
                checkout_link.discount = discount

        # An explicit `seats` value is strict-validated against the (possibly
        # updated) product set. A products-only change that leaves the existing lock
        # invalid auto-clears it, mirroring how trial config is dropped above.
        if checkout_link_update.seats is not MISSING:
            if checkout_link_update.seats is not None:
                self._validate_seats_for_products(
                    checkout_link_update.seats, checkout_link.products
                )
            checkout_link.seats = checkout_link_update.seats
        elif (
            checkout_link_update.products is not MISSING
            and checkout_link.seats is not None
            and not self._seats_valid_for_products(
                checkout_link.seats, checkout_link.products
            )
        ):
            checkout_link.seats = None

        # Same rules for a `units` lock, mirroring the seat lock above.
        if checkout_link_update.units is not MISSING:
            if checkout_link_update.units is not None:
                self._validate_units_for_products(
                    checkout_link_update.units, checkout_link.products
                )
            checkout_link.units = checkout_link_update.units
        elif (
            checkout_link_update.products is not MISSING
            and checkout_link.units is not None
            and not self._units_valid_for_products(
                checkout_link.units, checkout_link.products
            )
        ):
            checkout_link.units = None

        repository = CheckoutLinkRepository.from_session(session)
        return await repository.update(
            checkout_link,
            update_dict=checkout_link_update.model_dump(
                exclude_unset=True,
                exclude=exclude,
                by_alias=True,
            ),
        )

    async def delete(
        self,
        session: AsyncSession,
        checkout_link: CheckoutLink,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> CheckoutLink:
        await assert_resource_permission(
            session, auth_subject, checkout_link, OrganizationPermission.products_manage
        )
        repository = CheckoutLinkRepository.from_session(session)
        return await repository.soft_delete(checkout_link)

    async def _get_validated_products(
        self,
        session: AsyncSession,
        product_ids: Sequence[uuid.UUID],
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> Sequence[Product]:
        products: list[Product] = []
        errors: list[ValidationError] = []

        for index, product_id in enumerate(product_ids):
            product = await product_service.get(session, auth_subject, product_id)

            if product is None:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "products", index),
                        "msg": "Product does not exist.",
                        "input": product_id,
                    }
                )
                continue

            if product.is_archived:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "products", index),
                        "msg": "Product is archived.",
                        "input": product_id,
                    }
                )
                continue

            if not product.is_current:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "products", index),
                        "msg": "Product is no longer sold. Use the current version.",
                        "input": product_id,
                    }
                )
                continue

            if product.visibility == Visibility.draft:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "products", index),
                        "msg": "Product is a draft.",
                        "input": product_id,
                    }
                )
                continue

            products.append(product)

        organization_ids = {product.organization_id for product in products}
        if len(organization_ids) > 1:
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", "products"),
                    "msg": "Products must all belong to the same organization.",
                    "input": products,
                }
            )

        if len(errors) > 0:
            raise PolarRequestValidationError(errors)

        return products

    async def _get_validated_price(
        self,
        session: AsyncSession,
        price_id: uuid.UUID,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> tuple[Product, ProductPrice]:
        product_price_repository = ProductPriceRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        price = await product_price_repository.get_readable_by_id(price_id, org_ids)

        if price is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_price_id"),
                        "msg": "Price does not exist.",
                        "input": price_id,
                    }
                ]
            )

        if price.is_archived:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_price_id"),
                        "msg": "Price is archived.",
                        "input": price_id,
                    }
                ]
            )

        product = price.product
        if product.is_archived:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_price_id"),
                        "msg": "Product is archived.",
                        "input": price_id,
                    }
                ]
            )

        if not product.is_current:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_price_id"),
                        "msg": "Product is no longer sold. Use the current version.",
                        "input": price_id,
                    }
                ]
            )

        if product.visibility == Visibility.draft:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_price_id"),
                        "msg": "Product is a draft.",
                        "input": price_id,
                    }
                ]
            )

        product_repository = ProductRepository.from_session(session)
        product = cast(
            Product,
            await product_repository.get_by_id(
                product.id, options=product_repository.get_eager_options()
            ),
        )
        return (product, price)

    async def _get_validated_discount(
        self,
        session: AsyncSession,
        discount_id: uuid.UUID,
        organization: Organization,
        products: Sequence[Product],
    ) -> Discount:
        discount = await discount_service.get_by_id_and_organization(
            session,
            discount_id,
            organization,
            products=products,
            redeemable=False,
        )

        if discount is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "discount_id"),
                        "msg": (
                            "Discount does not exist or "
                            "is not applicable to this product."
                        ),
                        "input": discount_id,
                    }
                ]
            )

        return discount

    def _get_seat_price(self, product: Product) -> SeatPrice | None:
        for price in product.prices:
            if is_seat_price(price):
                return price
        return None

    def _seats_valid_for_products(
        self, seats: int, products: Sequence[Product]
    ) -> bool:
        """Whether `seats` fits the seat tiers of *every* product on the link.

        Seat-count bounds are currency-independent, so no currency is needed.
        """
        for product in products:
            seat_price = self._get_seat_price(product)
            if seat_price is None:
                return False
            minimum_seats = seat_price.get_minimum_seats()
            maximum_seats = seat_price.get_maximum_seats()
            if seats < minimum_seats or (
                maximum_seats is not None and seats > maximum_seats
            ):
                return False
        return True

    def _get_unit_prices(self, product: Product) -> builtins.list[UnitPrice]:
        return [price for price in product.prices if is_unit_price(price)]

    def _units_valid_for_products(
        self, units: int, products: Sequence[Product]
    ) -> bool:
        """Whether `units` fits every unit price on every product on the link."""
        for product in products:
            unit_prices = self._get_unit_prices(product)
            if not unit_prices:
                return False
            for unit_price in unit_prices:
                minimum_units = unit_price.get_minimum_purchasable_units()
                maximum_units = unit_price.get_maximum_units()
                if units < minimum_units or (
                    maximum_units is not None and units > maximum_units
                ):
                    return False
        return True

    def _validate_units_for_products(
        self, units: int, products: Sequence[Product]
    ) -> None:
        """Strict-validate a unit lock against every product, raising on mismatch."""
        for product in products:
            unit_prices = self._get_unit_prices(product)
            if not unit_prices:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "units"),
                            "msg": (
                                "Units can only be preconfigured when all products "
                                "use unit-based pricing."
                            ),
                            "input": units,
                        }
                    ]
                )
            for unit_price in unit_prices:
                minimum_units = unit_price.get_minimum_purchasable_units()
                maximum_units = unit_price.get_maximum_units()
                if units < minimum_units or (
                    maximum_units is not None and units > maximum_units
                ):
                    maximum_label = (
                        str(maximum_units) if maximum_units is not None else "unlimited"
                    )
                    raise PolarRequestValidationError(
                        [
                            {
                                "type": "value_error",
                                "loc": ("body", "units"),
                                "msg": (
                                    f"Product '{product.name}' allows between "
                                    f"{minimum_units} and {maximum_label} units "
                                    f"for {unit_price.price_currency.upper()}."
                                ),
                                "input": units,
                            }
                        ]
                    )

    def _validate_seats_for_products(
        self, seats: int, products: Sequence[Product]
    ) -> None:
        """Strict-validate a seat lock against every product, raising on mismatch."""
        for product in products:
            seat_price = self._get_seat_price(product)
            if seat_price is None:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "seats"),
                            "msg": (
                                "Seats can only be preconfigured when all products "
                                "use seat-based pricing."
                            ),
                            "input": seats,
                        }
                    ]
                )
            minimum_seats = seat_price.get_minimum_seats()
            maximum_seats = seat_price.get_maximum_seats()
            if seats < minimum_seats or (
                maximum_seats is not None and seats > maximum_seats
            ):
                maximum_label = (
                    str(maximum_seats) if maximum_seats is not None else "unlimited"
                )
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "seats"),
                            "msg": (
                                f"Product '{product.name}' allows between "
                                f"{minimum_seats} and {maximum_label} seats."
                            ),
                            "input": seats,
                        }
                    ]
                )


checkout_link = CheckoutLinkService(CheckoutLink)
