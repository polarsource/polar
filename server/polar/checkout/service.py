import contextlib
import typing
import uuid
from collections.abc import AsyncGenerator, Mapping, Sequence
from datetime import datetime

import sentry_sdk
import stripe as stripe_lib
import structlog
from polar_currency import (
    get_presentment_currency,
)
from pydantic import MISSING, UUID4
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import contains_eager, joinedload, selectinload, undefer

from polar.auth.models import Agent, Anonymous, AuthSubject
from polar.auth.permission import OrganizationPermission
from polar.authz.service import assert_resource_permission, get_accessible_org_ids
from polar.checkout.guard import has_product_checkout
from polar.checkout.legacy_schemas import CheckoutProductPriceUpdateMixin
from polar.checkout.schemas import (
    CheckoutConfirm,
    CheckoutConfirmBase,
    CheckoutConfirmSharedPaymentToken,
    CheckoutConfirmStripe,
    CheckoutCreate,
    CheckoutPriceCreate,
    CheckoutProductCreate,
    CheckoutProductsExternalCreate,
    CheckoutUpdate,
    CheckoutUpdatePublic,
    CustomerIPAddress,
)
from polar.config import settings
from polar.custom_field.data import validate_custom_field_data
from polar.customer.repository import CustomerRepository
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_seat.repository import CustomerSeatRepository
from polar.customer_seat.service import seat_service
from polar.customer_session.service import customer_session as customer_session_service
from polar.discount.service import DiscountNotRedeemableError
from polar.discount.service import discount as discount_service
from polar.enums import PaymentProcessor, TaxBehavior
from polar.event.service import event as event_service
from polar.event.system import (
    CheckoutCreatedMetadata,
    SystemEvent,
    build_checkout_event,
)
from polar.exceptions import (
    NotPermitted,
    PaymentNotReady,
    PolarError,
    PolarRequestValidationError,
    ResourceNotFound,
    ValidationError,
)
from polar.integrations.stripe.service import (
    STRIPE_METADATA_SHARED_PAYMENT_TOKEN,
)
from polar.integrations.stripe.service import stripe as stripe_service
from polar.integrations.stripe.utils import (
    get_fingerprint,
    get_next_action_type,
)
from polar.kit.address import STATE_REQUIRED_COUNTRIES, AddressInput
from polar.kit.crypto import generate_token
from polar.kit.db.locking import is_lock_not_available_error
from polar.kit.email import EmailNotValidError, validate_email_syntax
from polar.kit.operator import attrgetter
from polar.kit.pagination import PaginationParams
from polar.kit.sorting import Sorting
from polar.kit.utils import generate_uuid, utc_now
from polar.kit.visibility import Visibility
from polar.logging import Logger
from polar.member.service import member_service
from polar.models import (
    Checkout,
    CheckoutLink,
    Customer,
    Discount,
    Order,
    Organization,
    Payment,
    PaymentMethod,
    Platform,
    Product,
    ProductPrice,
    Subscription,
    User,
)
from polar.models.checkout import (
    US_SHORT_BILLING_ADDRESS_EXPERIMENT,
    CheckoutStatus,
)
from polar.models.checkout_product import CheckoutProduct
from polar.models.custom_field import INT32_MAX
from polar.models.customer import CustomerType
from polar.models.order import OrderBillingReasonInternal
from polar.models.organization import OrganizationStatus
from polar.models.product_price import ProductPriceSource
from polar.models.webhook_endpoint import WebhookEventType
from polar.observability.checkout_metrics import (
    CHECKOUT_CREATED_TOTAL,
    CHECKOUT_SUCCEEDED_TOTAL,
)
from polar.order.service import order as order_service
from polar.organization.embed_hosts import match_origin, parse_origin
from polar.payment_method.service import payment_method as payment_method_service
from polar.postgres import AsyncReadSession, AsyncSession
from polar.posthog import posthog
from polar.product.custom_price import validate_custom_price_amount
from polar.product.guard import (
    CustomPrice,
    SeatPrice,
    UnitPrice,
    is_custom_price,
    is_discount_applicable,
    is_seat_price,
    is_static_price,
)
from polar.product.price_set import (
    NoPricesForCurrencies,
    PriceSet,
    calculate_upfront_amount,
)
from polar.product.repository import ProductPriceRepository, ProductRepository
from polar.product.schemas import ProductPriceCreateList
from polar.product.service import product as product_service
from polar.product.unit_price import validate_unit_limits
from polar.shared_payment_token.service import SharedPaymentTokenGrantError
from polar.shared_payment_token.service import (
    shared_payment_token as shared_payment_token_service,
)
from polar.subscription.repository import SubscriptionRepository
from polar.subscription.service import subscription as subscription_service
from polar.tax.calculation import TaxCode
from polar.tax.calculation import tax_calculation as tax_calculation_service
from polar.tax.calculation.base import InvalidTaxIDError, TaxCalculationLogicalError
from polar.tax.tax_id import InvalidTaxID, TaxID, validate_tax_id
from polar.trial_redemption.service import trial_redemption as trial_redemption_service
from polar.webhook.service import webhook as webhook_service
from polar.worker import enqueue_job

from . import ip_geolocation
from .eventstream import CheckoutEvent, publish_checkout_event
from .payment_methods import get_payment_method_country
from .repository import CheckoutRepository
from .sorting import CheckoutSortProperty

if typing.TYPE_CHECKING:
    from stripe.params._customer_create_params import CustomerCreateParams
    from stripe.params._customer_modify_params import CustomerModifyParams
    from stripe.params._payment_intent_create_params import (
        PaymentIntentCreateParams,
        PaymentIntentCreateParamsPaymentMethodOptions,
    )
    from stripe.params._setup_intent_create_params import SetupIntentCreateParams


log: Logger = structlog.get_logger()


class CheckoutError(PolarError): ...


class ExpiredCheckoutError(CheckoutError):
    def __init__(self) -> None:
        message = "This checkout session has expired."
        super().__init__(message, 410)


class AlreadyActiveSubscriptionError(CheckoutError):
    def __init__(self) -> None:
        message = "You already have an active subscription."
        super().__init__(message, 403)


class PaymentError(CheckoutError):
    def __init__(
        self, checkout: Checkout, error_type: str | None, error: str | None
    ) -> None:
        self.checkout = checkout
        self.error_type = error_type
        self.error = error
        message = (
            f"The payment failed{f': {error}' if error else '.'} "
            "Please try again with a different payment method."
        )
        super().__init__(message, 400)


class SharedPaymentTokenError(CheckoutError):
    def __init__(self, checkout: Checkout, message: str) -> None:
        self.checkout = checkout
        super().__init__(message, 400)


class CheckoutDoesNotExist(CheckoutError):
    def __init__(self, checkout_id: uuid.UUID) -> None:
        self.checkout_id = checkout_id
        message = f"Checkout {checkout_id} does not exist."
        super().__init__(message)


class NotOpenCheckout(CheckoutError):
    def __init__(self, checkout: Checkout) -> None:
        self.checkout = checkout
        self.status = checkout.status
        message = f"Checkout {checkout.id} is not open: {checkout.status}"
        super().__init__(message, 403)


class NotConfirmedCheckout(CheckoutError):
    def __init__(self, checkout: Checkout) -> None:
        self.checkout = checkout
        self.status = checkout.status
        message = f"Checkout {checkout.id} is not confirmed: {checkout.status}"
        super().__init__(message)


class NoPaymentMethodOnIntent(CheckoutError):
    def __init__(self, checkout: Checkout, intent_id: str) -> None:
        self.checkout = checkout
        self.intent_id = intent_id
        message = (
            f"Intent {intent_id} for {checkout.id} has no payment method associated."
        )
        super().__init__(message)


class TrialAlreadyRedeemed(CheckoutError):
    def __init__(self, checkout: Checkout) -> None:
        self.checkout = checkout
        message = (
            "You have already used a trial for this product. "
            "Trials can only be used once per customer."
        )
        super().__init__(message, 403)


class DiscountRedemptionLimitReached(CheckoutError):
    def __init__(self, checkout: Checkout) -> None:
        self.checkout = checkout
        message = (
            "You have already redeemed this discount the maximum number of "
            "times allowed per customer."
        )
        super().__init__(message, 403)


class CheckoutLocked(CheckoutError):
    """Raised when checkout is locked by another transaction."""

    @typing.overload
    def __init__(self, *, checkout_id: uuid.UUID) -> None: ...

    @typing.overload
    def __init__(self, *, checkout_secret: str) -> None: ...

    def __init__(
        self,
        *,
        checkout_id: uuid.UUID | None = None,
        checkout_secret: str | None = None,
    ) -> None:
        self.checkout_id = checkout_id
        self.checkout_secret = checkout_secret
        message = "Checkout is currently being processed. Please try again."
        super().__init__(message, 409)


class CheckoutCustomerDeleted(CheckoutError):
    def __init__(self, checkout: Checkout) -> None:
        self.checkout = checkout
        message = "The customer associated with this checkout has been deleted."
        super().__init__(message, 409)


class CheckoutCustomerExternalIdMismatch(CheckoutError):
    def __init__(self) -> None:
        message = (
            "A customer with this external ID already exists "
            "but with a different email address."
        )
        super().__init__(message, 422)


class EmbedHostNotAllowed(CheckoutError):
    def __init__(self, embed_origin: str) -> None:
        self.embed_origin = embed_origin
        message = f"{embed_origin} is not allowed to embed this checkout."
        super().__init__(message, 403)


CHECKOUT_CLIENT_SECRET_PREFIX = "polar_c_"

MAXIMUM_LINK_SEATS = 10000


def _parse_query_quantity(value: object, *, minimum: int, maximum: int) -> int:
    """Fall back to the minimum when the value is missing, invalid or out of bounds."""
    if not isinstance(value, str):
        return minimum
    try:
        quantity = int(value)
    except ValueError:
        return minimum
    return quantity if minimum <= quantity <= maximum else minimum


class CheckoutService:
    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        organization_id: Sequence[uuid.UUID] | None = None,
        product_id: Sequence[uuid.UUID] | None = None,
        external_product_id: Sequence[str] | None = None,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        status: Sequence[CheckoutStatus] | None = None,
        query: str | None = None,
        created_after: datetime | None = None,
        created_before: datetime | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[CheckoutSortProperty]] = (
            (CheckoutSortProperty.created_at, True),
        ),
    ) -> tuple[Sequence[Checkout], int]:
        repository = CheckoutRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.sales_read
        )
        statement = repository.get_statement_by_org_ids(org_ids).options(
            *repository.get_eager_options()
        )

        if organization_id is not None:
            statement = statement.where(Checkout.organization_id.in_(organization_id))

        if product_id is not None:
            statement = statement.where(Checkout.product_id.in_(product_id))

        if external_product_id is not None:
            statement = statement.where(
                Checkout.product.has(Product.external_id.in_(external_product_id))
            )

        if customer_id is not None:
            statement = statement.where(Checkout.customer_id.in_(customer_id))

        if external_customer_id is not None:
            statement = statement.join(Customer).where(
                Customer.external_id.in_(external_customer_id)
            )

        if status is not None:
            statement = statement.where(Checkout.status.in_(status))

        if query is not None:
            statement = statement.where(Checkout.customer_email.ilike(f"%{query}%"))

        if created_after is not None:
            statement = statement.where(Checkout.created_at > created_after)

        if created_before is not None:
            statement = statement.where(Checkout.created_at < created_before)

        statement = repository.apply_sorting(statement, sorting)

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get_by_id(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Checkout | None:
        repository = CheckoutRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.sales_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(Checkout.id == id)
            .options(*repository.get_eager_options())
        )
        if for_update:
            statement = statement.with_for_update(of=Checkout, nowait=True)

        try:
            checkout = await repository.get_one_or_none(statement)
        except DBAPIError as e:
            if is_lock_not_available_error(e):
                raise CheckoutLocked(checkout_id=id) from e
            raise

        if checkout is None:
            return None

        if not checkout.organization.can_authenticate:
            raise NotPermitted()

        return checkout

    async def create(
        self,
        session: AsyncSession,
        checkout_create: CheckoutCreate | CheckoutProductCreate | CheckoutPriceCreate,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        ip_geolocation_client: ip_geolocation.IPGeolocationClient | None = None,
    ) -> Checkout:
        ip_country = self._get_ip_country(
            ip_geolocation_client, checkout_create.customer_ip_address
        )

        ad_hoc_prices: dict[Product, Sequence[ProductPrice]] = {}
        if isinstance(checkout_create, CheckoutPriceCreate):
            products, product, price_set, currency = await self._get_validated_price(
                session, auth_subject, checkout_create.product_price_id
            )
            subscription, customer = await self._get_validated_customer(
                session, checkout_create, product.organization_id
            )
        elif isinstance(checkout_create, CheckoutProductCreate):
            products, product, price_set, currency = await self._get_validated_product(
                session,
                auth_subject,
                checkout_create.product_id,
                checkout_create.currency,
                ip_country,
            )
            subscription, customer = await self._get_validated_customer(
                session, checkout_create, product.organization_id
            )
        else:
            if isinstance(checkout_create, CheckoutProductsExternalCreate):
                products_field = "external_products"
                products = await self._get_validated_external_products(
                    session, auth_subject, checkout_create.external_products
                )
            else:
                products_field = "products"
                products = await self._get_validated_products(
                    session, auth_subject, checkout_create.products
                )
            subscription, customer = await self._get_validated_customer(
                session, checkout_create, products[0].organization_id
            )
            if (
                subscription is None
                and not checkout_create.prices
                and products[0].organization.is_catalog_versioning_enabled
            ):
                customer_id = customer.id if customer is not None else None
                if customer_id is None and checkout_create.customer_email is not None:
                    customer_id = (
                        await self._get_customer_id_on_previous_meter_versions(
                            session,
                            products[0].organization_id,
                            checkout_create.customer_email,
                        )
                    )
                if customer_id is not None:
                    products = await self._resolve_meter_versions(
                        session, products, customer_id, products_field
                    )
            product = products[0]
            if checkout_create.prices:
                ad_hoc_prices = await self._get_validated_prices(
                    session,
                    auth_subject,
                    product.organization,
                    products,
                    checkout_create.prices,
                    by_external_id=products_field == "external_products",
                )

            currencies = self._get_currencies(
                checkout_create.currency, product, product.organization, ip_country
            )

            try:
                prices = ad_hoc_prices[product]
            except KeyError:
                prices = product.prices

            try:
                price_set = PriceSet.from_prices(prices, *currencies)
                currency = price_set.currency
            except NoPricesForCurrencies as e:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", products_field, 0),
                            "msg": "Product is not available in the specified currency.",
                            "input": (
                                product.external_id
                                if products_field == "external_products"
                                else product.id
                            ),
                        }
                    ]
                ) from e

        price = price_set.get_default_price()

        if not product.organization.can_authenticate:
            raise NotPermitted()

        await assert_resource_permission(
            session, auth_subject, product, OrganizationPermission.sales_manage
        )

        if checkout_create.amount is not None and is_custom_price(price):
            validate_custom_price_amount(price, checkout_create.amount, currency)

        discount: Discount | None = None
        if checkout_create.discount_id is not None:
            discount = await self._get_validated_discount(
                session,
                product.organization,
                product,
                price,
                currency,
                discount_id=checkout_create.discount_id,
            )

        customer_tax_id: TaxID | None = None
        if checkout_create.customer_tax_id is not None:
            if checkout_create.customer_billing_address is None:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "missing",
                            "loc": ("body", "customer_billing_address"),
                            "msg": "Country is required to validate tax ID.",
                            "input": None,
                        }
                    ]
                )
            try:
                customer_tax_id = validate_tax_id(
                    checkout_create.customer_tax_id,
                    checkout_create.customer_billing_address.country,
                )
            except InvalidTaxID as e:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "customer_tax_id"),
                            "msg": "Invalid tax ID.",
                            "input": checkout_create.customer_tax_id,
                        }
                    ]
                ) from e

        # Validate seats for seat-based pricing
        min_seats = checkout_create.min_seats
        max_seats = checkout_create.max_seats
        seat_price = price_set.get_seat_price()
        self._validate_checkout_seat_constraints(seat_price, min_seats, max_seats)

        if seat_price is not None:
            if checkout_create.seats is None:
                checkout_create.seats = (
                    min_seats
                    if min_seats is not None
                    else seat_price.get_minimum_seats()
                )
            self._validate_seat_limits(
                seat_price,
                checkout_create.seats,
                checkout_min_seats=min_seats,
                checkout_max_seats=max_seats,
            )
        elif checkout_create.seats is not None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "seats"),
                        "msg": "Seats can only be set for seat-based pricing.",
                        "input": checkout_create.seats,
                    }
                ]
            )

        # Validate units for unit-based pricing
        min_units = checkout_create.min_units
        max_units = checkout_create.max_units
        unit_price = price_set.get_unit_price()
        self._validate_checkout_unit_constraints(unit_price, min_units, max_units)

        if unit_price is not None:
            if checkout_create.units is None:
                checkout_create.units = (
                    min_units
                    if min_units is not None
                    else unit_price.get_minimum_purchasable_units()
                )
            validate_unit_limits(
                unit_price,
                checkout_create.units,
                min_units=min_units,
                max_units=max_units,
            )
        elif checkout_create.units is not None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "units"),
                        "msg": "Units can only be set for unit-based pricing.",
                        "input": checkout_create.units,
                    }
                ]
            )

        product = await self._eager_load_product(session, product)

        amount = calculate_upfront_amount(
            price_set.get_static_prices(),
            custom_amount=checkout_create.amount,
            seats=checkout_create.seats,
            units=checkout_create.units,
        )

        custom_field_data = validate_custom_field_data(
            product.attached_custom_fields,
            checkout_create.custom_field_data,
            validate_required=False,
        )

        checkout_products = [
            CheckoutProduct(product=product, order=i, ad_hoc_prices=[])
            for i, product in enumerate(products)
        ]

        require_billing_address = checkout_create.require_billing_address
        customer_billing_address = checkout_create.customer_billing_address
        if customer_billing_address is not None and any(
            (
                customer_billing_address.has_address(),
                customer_billing_address.has_state()
                and customer_billing_address.country not in STATE_REQUIRED_COUNTRIES,
            )
        ):
            require_billing_address = True

        checkout = Checkout(
            payment_processor=PaymentProcessor.stripe,
            client_secret=generate_token(prefix=CHECKOUT_CLIENT_SECRET_PREFIX),
            amount=amount,
            currency=currency,
            organization=product.organization,
            checkout_products=checkout_products,
            product=product,
            product_price=price,
            discount=discount,
            customer_billing_address=customer_billing_address,
            require_billing_address=require_billing_address,
            customer_tax_id=customer_tax_id,
            subscription=subscription,
            customer=customer,
            custom_field_data=custom_field_data,
            **checkout_create.model_dump(
                exclude={
                    "product_price_id",
                    "product_id",
                    "products",
                    "external_products",
                    "prices",
                    "amount",
                    "currency",
                    "require_billing_address",
                    "customer_billing_address",
                    "customer_tax_id",
                    "subscription_id",
                    "custom_field_data",
                },
                by_alias=True,
            ),
        )

        if checkout.customer is not None:
            prefill_attributes: tuple[str, ...] = (
                "email",
                "billing_name",
                "billing_address",
                "tax_id",
            )
            # A team customer's name refers to the team, not the purchaser.
            if checkout.customer.type != CustomerType.team:
                prefill_attributes += ("name",)
            for attribute in prefill_attributes:
                checkout_attribute = f"customer_{attribute}"
                if getattr(checkout, checkout_attribute) is None:
                    setattr(
                        checkout,
                        checkout_attribute,
                        getattr(checkout.customer, attribute),
                    )

            # For team customers without email, use the owner member email
            if (
                checkout.customer_email is None
                and checkout.customer.email is None
                and checkout.customer.type == CustomerType.team
            ):
                owner_member = checkout.customer.owner
                if owner_member is not None and owner_member.email is not None:
                    checkout.customer_email = owner_member.email

            if checkout.locale is None and checkout.customer.locale is not None:
                checkout.locale = checkout.customer.locale

            # Auto-select business customer if they have both a billing name (without the fallback to customer.name)
            # and a billing address since that means they've previously checked the is_business_customer checkbox
            # Only auto-select if is_business_customer wasn't explicitly set in the request
            if (
                "is_business_customer" not in checkout_create.model_fields_set
                and checkout.customer.actual_billing_name is not None
                and checkout.customer.billing_address is not None
                and checkout.customer.billing_address.has_address()
            ):
                checkout.is_business_customer = True

        if checkout.payment_processor == PaymentProcessor.stripe:
            checkout.payment_processor_metadata = {
                **(checkout.payment_processor_metadata or {}),
                "publishable_key": settings.STRIPE_PUBLISHABLE_KEY,
            }
            if checkout.customer and checkout.customer.stripe_customer_id is not None:
                stripe_customer_session = await stripe_service.create_customer_session(
                    checkout.customer.stripe_customer_id
                )
                checkout.payment_processor_metadata = {
                    **(checkout.payment_processor_metadata or {}),
                    "customer_session_client_secret": stripe_customer_session.client_secret,
                }

        # `None` locale would opt in to browser-based language detection.
        # If people haven't opted in to this yet, we hardcode the default locale
        # to `en-US` to keep the current behavior
        if not product.organization.feature_settings.get(
            "checkout_localization_enabled", False
        ):
            checkout.locale = "en"

        session.add(checkout)

        checkout = await self._update_ip_country(session, checkout, ip_country)
        checkout = await self._update_trial_end(checkout)
        checkout = await self._disable_redeemed_trial(session, checkout)

        try:
            checkout = await self._update_checkout_tax(session, checkout)
        # Swallow incomplete tax calculation error: require it only on confirm
        except TaxCalculationLogicalError:
            pass

        await session.flush()

        if ad_hoc_prices:
            for checkout_product in checkout.checkout_products:
                checkout_product.ad_hoc_prices = ad_hoc_prices.get(
                    checkout_product.product, []
                )
                session.add(checkout_product)
            await session.flush()

        await self._after_checkout_created(session, checkout)

        return checkout

    async def checkout_link_create(
        self,
        session: AsyncSession,
        checkout_link: CheckoutLink,
        embed_origin: str | None = None,
        ip_geolocation_client: ip_geolocation.IPGeolocationClient | None = None,
        ip_address: str | None = None,
        query_prefill: dict[str, str | UUID4 | dict[str, str] | None] | None = None,
        **query_metadata: str | None,
    ) -> Checkout:
        if embed_origin is not None:
            organization = checkout_link.organization
            parsed_embed_origin = parse_origin(embed_origin)
            if parsed_embed_origin is None:
                embed_origin = None
            else:
                embed_origin = match_origin(
                    str(parsed_embed_origin), organization.embed_hosts
                )
                if embed_origin is None:
                    log.warning(
                        "Embedded checkout refused: origin is not an allowed embed host",
                        organization_id=str(organization.id),
                        embed_origin=str(parsed_embed_origin),
                        embed_hosts=organization.embed_hosts,
                    )
                    raise EmbedHostNotAllowed(str(parsed_embed_origin))

        products: list[Product] = []
        for product in checkout_link.products:
            if (
                not product.is_archived
                and product.is_current
                and product.visibility != Visibility.draft
            ):
                products.append(product)

        if len(products) == 0:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "products"),
                        "msg": "No valid products.",
                        "input": checkout_link.products,
                    }
                ]
            )

        # Pre-select product if product_id is provided and matches a configured product
        product = products[0]
        query_product_id = query_prefill.get("product_id") if query_prefill else None
        product_id = (
            query_product_id if isinstance(query_product_id, uuid.UUID) else None
        )

        if product_id is not None:
            for p in products:
                if p.id == product_id:
                    product = p
                    break

        ip_country = self._get_ip_country(ip_geolocation_client, ip_address)
        currencies = self._get_currencies(
            None, product, product.organization, ip_country
        )

        try:
            currency_prices = PriceSet.from_product(product, *currencies)
        except NoPricesForCurrencies as e:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "products"),
                        "msg": "Product is not available in the specified currency.",
                        "input": str(product.id),
                    }
                ]
            ) from e

        price = currency_prices.get_default_price()
        currency = currency_prices.currency

        seat_price = currency_prices.get_seat_price()
        seats = None
        min_seats: int | None = None
        max_seats: int | None = None
        if seat_price is not None:
            seats = seat_price.get_minimum_seats()
            # Honor a seat lock preconfigured on the checkout link, but only if it
            # still fits the product's current seat tiers. On drift (tiers changed
            # since the link was created, or a different product was selected), fall
            # back to the tier minimum so the customer is never blocked.
            if checkout_link.seats is not None:
                tier_minimum = seat_price.get_minimum_seats()
                tier_maximum = seat_price.get_maximum_seats()
                if checkout_link.seats >= tier_minimum and (
                    tier_maximum is None or checkout_link.seats <= tier_maximum
                ):
                    seats = checkout_link.seats
                    min_seats = checkout_link.seats
                    max_seats = checkout_link.seats
            elif query_prefill is not None:
                seats = _parse_query_quantity(
                    query_prefill.get("seats"),
                    minimum=seats,
                    maximum=min(
                        seat_price.get_maximum_seats() or MAXIMUM_LINK_SEATS,
                        MAXIMUM_LINK_SEATS,
                    ),
                )

        unit_price = currency_prices.get_unit_price()
        units = None
        min_units: int | None = None
        max_units: int | None = None
        if unit_price is not None:
            units = unit_price.get_minimum_purchasable_units()
            # Honor a unit lock preconfigured on the checkout link, but only if it
            # still fits the product's current bounds. On drift, fall back to the
            # minimum so the customer is never blocked.
            if checkout_link.units is not None:
                price_minimum = unit_price.get_minimum_purchasable_units()
                price_maximum = unit_price.get_maximum_units()
                if checkout_link.units >= price_minimum and (
                    price_maximum is None or checkout_link.units <= price_maximum
                ):
                    units = checkout_link.units
                    min_units = checkout_link.units
                    max_units = checkout_link.units
            elif query_prefill is not None:
                units = _parse_query_quantity(
                    query_prefill.get("units"),
                    minimum=units,
                    maximum=min(unit_price.get_maximum_units() or INT32_MAX, INT32_MAX),
                )

        custom_price = currency_prices.get_custom_price()
        custom_amount: int | None = None
        if custom_price is not None:
            query_amount_str = query_prefill.get("amount") if query_prefill else None

            # Try to parse and validate query amount
            if query_amount_str is not None and isinstance(query_amount_str, str):
                try:
                    query_amount_int = int(float(query_amount_str))
                    validate_custom_price_amount(
                        custom_price, query_amount_int, currency
                    )
                    custom_amount = query_amount_int
                except (
                    ValueError,
                    TypeError,
                    OverflowError,
                    PolarRequestValidationError,
                ):
                    pass

        amount = calculate_upfront_amount(
            currency_prices.get_static_prices(),
            # A validated `0` prefill is honored (PWYW prices that allow 0);
            # `None` falls back to the preset/minimum.
            custom_amount=custom_amount,
            seats=seats,
            units=units,
        )

        discount: Discount | None = None
        if checkout_link.discount_id is not None:
            try:
                discount = await self._get_validated_discount(
                    session,
                    product.organization,
                    product,
                    price,
                    currency,
                    discount_id=checkout_link.discount_id,
                )
            # If the discount is not valid, just ignore it
            except PolarRequestValidationError:
                pass

        checkout = Checkout(
            client_secret=generate_token(prefix=CHECKOUT_CLIENT_SECRET_PREFIX),
            amount=amount,
            currency=currency,
            seats=seats,
            min_seats=min_seats,
            max_seats=max_seats,
            units=units,
            min_units=min_units,
            max_units=max_units,
            trial_interval=checkout_link.trial_interval,
            trial_interval_count=checkout_link.trial_interval_count,
            trial_payment_setup_required=checkout_link.trial_payment_setup_required,
            allow_discount_codes=checkout_link.allow_discount_codes,
            allow_trial=True,
            require_billing_address=checkout_link.require_billing_address,
            organization=checkout_link.organization,
            checkout_products=[
                CheckoutProduct(product=p, order=i, ad_hoc_prices=[])
                for i, p in enumerate(products)
            ],
            product=product,
            product_price=price,
            discount=discount,
            embed_origin=embed_origin,
            customer_ip_address=ip_address,
            payment_processor=checkout_link.payment_processor,
            success_url=checkout_link.success_url,
            return_url=checkout_link.return_url,
            user_metadata=checkout_link.user_metadata,
        )

        # Handle query parameter prefill
        if query_prefill:
            customer_email = query_prefill.get("customer_email")
            if customer_email is not None and isinstance(customer_email, str):
                try:
                    validate_email_syntax(customer_email)
                except EmailNotValidError:
                    pass
                else:
                    checkout.customer_email = customer_email

            customer_name = query_prefill.get("customer_name")
            if customer_name is not None and isinstance(customer_name, str):
                checkout.customer_name = customer_name

            discount_code = query_prefill.get("discount_code")
            if (
                discount_code is not None
                and isinstance(discount_code, str)
                and checkout_link.allow_discount_codes
            ):
                try:
                    discount = await self._get_validated_discount(
                        session,
                        product.organization,
                        product,
                        price,
                        currency,
                        discount_code=discount_code,
                    )
                    checkout.discount = discount
                except PolarRequestValidationError:
                    pass

            custom_field_data_value = query_prefill.get("custom_field_data")
            if custom_field_data_value is not None and isinstance(
                custom_field_data_value, dict
            ):
                valid_slugs = {
                    cf.custom_field.slug for cf in product.attached_custom_fields
                }

                filtered_data = {
                    slug: value
                    for slug, value in custom_field_data_value.items()
                    if slug in valid_slugs
                }

                if filtered_data:
                    try:
                        validated_data = validate_custom_field_data(
                            product.attached_custom_fields,
                            filtered_data,
                            validate_required=False,
                        )
                        checkout.custom_field_data = {
                            **(checkout.custom_field_data or {}),
                            **validated_data,
                        }
                    except PolarRequestValidationError:
                        # If validation fails, just ignore the custom field data
                        pass

        for key, value in query_metadata.items():
            if value is not None and key not in checkout.user_metadata:
                checkout.user_metadata = {
                    **(checkout.user_metadata or {}),
                    key: value,
                }

        if checkout.payment_processor == PaymentProcessor.stripe:
            checkout.payment_processor_metadata = {
                **(checkout.payment_processor_metadata or {}),
                "publishable_key": settings.STRIPE_PUBLISHABLE_KEY,
            }

        # Allow people setting locale on checkout links
        #
        # `None` locale would opt in to browser-based language detection.
        # If people haven't opted in to this yet, we hardcode the default locale
        # to `en-US` to keep the current behavior
        if product.organization.feature_settings.get(
            "checkout_localization_enabled", False
        ):
            if query_prefill:
                locale = query_prefill.get("locale")
                if locale is not None and isinstance(locale, str):
                    checkout.locale = locale
        else:
            checkout.locale = "en"

        session.add(checkout)

        checkout = await self._update_ip_country(session, checkout, ip_country)
        checkout = await self._update_trial_end(checkout)
        checkout = await self._disable_redeemed_trial(session, checkout)

        try:
            checkout = await self._update_checkout_tax(session, checkout)
        # Swallow incomplete tax calculation error: require it only on confirm
        except TaxCalculationLogicalError:
            pass

        await session.flush()
        await self._after_checkout_created(session, checkout)

        return checkout

    async def update(
        self,
        session: AsyncSession,
        checkout: Checkout,
        checkout_update: CheckoutUpdate | CheckoutUpdatePublic,
        ip_geolocation_client: ip_geolocation.IPGeolocationClient | None = None,
    ) -> Checkout:
        checkout = await self._update_checkout(
            session, checkout, checkout_update, ip_geolocation_client
        )
        checkout = await self._disable_redeemed_trial(session, checkout)
        try:
            checkout = await self._update_checkout_tax(session, checkout)
        # Swallow incomplete tax calculation error: require it only on confirm
        except TaxCalculationLogicalError:
            pass

        self._reset_payment_form_fields_if_needed(checkout)

        await self._after_checkout_updated(session, checkout)
        return checkout

    async def confirm(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Anonymous],
        checkout: Checkout,
        checkout_confirm: CheckoutConfirm,
        ip_geolocation_client: ip_geolocation.IPGeolocationClient | None = None,
        ip_address: str | None = None,
    ) -> Checkout:
        checkout = await self._update_checkout(session, checkout, checkout_confirm)
        if ip_address is not None:
            checkout.customer_signals = {
                **(checkout.customer_signals or {}),
                "ip_address": ip_address,
                "ip_country": self._get_ip_country(ip_geolocation_client, ip_address),
            }
        # When redeeming a discount, we need to lock the discount to prevent concurrent redemptions
        if checkout.discount is not None:
            try:
                async with discount_service.redeem_discount(
                    session, checkout.discount
                ) as discount_redemption:
                    discount_redemption.checkout = checkout
                    return await self._confirm_inner(
                        session, auth_subject, checkout, checkout_confirm
                    )
            except DiscountNotRedeemableError as e:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "discount_id"),
                            "msg": "Discount is no longer redeemable.",
                            "input": checkout.discount.id,
                        }
                    ]
                ) from e

        return await self._confirm_inner(
            session, auth_subject, checkout, checkout_confirm
        )

    async def _confirm_inner(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Anonymous],
        checkout: Checkout,
        checkout_confirm: CheckoutConfirm,
    ) -> Checkout:
        errors: list[ValidationError] = []
        try:
            checkout = await self._update_checkout_tax(session, checkout)
        except TaxCalculationLogicalError as e:
            billing_address = checkout.customer_billing_address
            log.warning(
                "Checkout confirmation blocked by tax calculation error",
                error_type=type(e).__name__,
                error_message=e.message,
                checkout_id=str(checkout.id),
                organization_id=str(checkout.organization_id),
                product_id=str(checkout.product_id) if checkout.product_id else None,
                billing_country=billing_address.country if billing_address else None,
                billing_state=billing_address.state if billing_address else None,
            )
            errors.append(
                {
                    "type": "value_error",
                    "loc": (
                        "body",
                        "customer_tax_id"
                        if isinstance(e, InvalidTaxIDError)
                        else "customer_billing_address",
                    ),
                    "msg": e.message,  # pyright: ignore
                    "input": None,
                }
            )

        self._reset_payment_form_fields_if_needed(checkout)

        # Case where the price was archived after the checkout was created
        if has_product_checkout(checkout) and checkout.product_price.is_archived:
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", "product_price_id"),
                    "msg": "Price is archived.",
                    "input": checkout.product_price_id,
                }
            )

        if checkout.organization.status == OrganizationStatus.DENIED:
            raise PaymentNotReady()

        if not checkout.organization.can_accept_payments:
            if checkout.is_payment_required:
                raise PaymentNotReady()

            if checkout.has_future_charges:
                raise PaymentNotReady()

        billing_address = checkout.customer_billing_address
        matching_countries = (
            ip_geolocation.get_matching_countries(billing_address.country)
            if billing_address is not None
            else set()
        )
        ip_country = (checkout.customer_signals or {}).get("ip_country")
        is_billing_country_confirmed = (
            billing_address is None or ip_country in matching_countries
        )
        # The payment method country costs a Stripe round trip:
        # only ask for it when the IP country doesn't confirm the billing country.
        should_load_confirmation_token = (
            not is_billing_country_confirmed
            or checkout.customer_name is None
            or (
                checkout.discount is not None
                and checkout.discount.max_redemptions_per_customer is not None
            )
            or (
                checkout.trial_end is not None
                and checkout.organization.prevent_trial_abuse
            )
        )

        confirmation_token: stripe_lib.ConfirmationToken | None = None
        if (
            checkout.payment_processor == PaymentProcessor.stripe
            and isinstance(checkout_confirm, CheckoutConfirmStripe)
            and checkout_confirm.confirmation_token_id is not MISSING
        ):
            if should_load_confirmation_token:
                try:
                    confirmation_token = await stripe_service.get_confirmation_token(
                        checkout_confirm.confirmation_token_id
                    )
                except stripe_lib.StripeError:
                    confirmation_token = None

            if not is_billing_country_confirmed:
                payment_method_country = (
                    get_payment_method_country(
                        confirmation_token.payment_method_preview
                    )
                    if confirmation_token is not None
                    and confirmation_token.payment_method_preview is not None
                    else None
                )
                if payment_method_country not in matching_countries:
                    # Shadow mode: measure how often this triggers before blocking on it.
                    log.info(
                        "checkout.billing_country_mismatch"
                        if ip_country is not None or payment_method_country is not None
                        else "checkout.billing_country_unverified",
                        checkout_id=str(checkout.id),
                        organization_id=str(checkout.organization_id),
                        payment_method_country=payment_method_country,
                        ip_country=ip_country,
                        billing_country=billing_address.country
                        if billing_address is not None
                        else None,
                    )

        # For wallet payments (Apple Pay, Google Pay, Link), we hide the customer name
        # field for better UX and instead extract the name from Stripe's confirmation token.
        if confirmation_token is not None and checkout.customer_name is None:
            payment_method_preview = confirmation_token.payment_method_preview
            if (
                payment_method_preview is not None
                and payment_method_preview.billing_details is not None
            ):
                wallet_name = payment_method_preview.billing_details.name
                if wallet_name:
                    checkout.customer_name = wallet_name
                    session.add(checkout)

        required_fields = self._get_required_confirm_fields(checkout, checkout_confirm)
        for required_field in required_fields:
            if attrgetter(checkout, required_field) is None and attrgetter(
                checkout_confirm, required_field
            ) in (None, MISSING):
                errors.append(
                    {
                        "type": "missing",
                        "loc": ("body", *required_field),
                        "msg": "Field is required.",
                        "input": None,
                    }
                )

        if checkout.is_billing_address_required and (
            checkout.customer_billing_address is None
            or not checkout.customer_billing_address.has_address()
        ):
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", "customer_billing_address"),
                    "msg": "Full billing address is required.",
                    "input": checkout.customer_billing_address,
                }
            )

        if (
            checkout.is_payment_form_required
            and isinstance(checkout_confirm, CheckoutConfirmStripe)
            and checkout_confirm.confirmation_token_id is MISSING
        ):
            errors.append(
                {
                    "type": "missing",
                    "loc": ("body", "confirmation_token_id"),
                    "msg": "Confirmation token is required.",
                    "input": None,
                }
            )

        if len(errors) > 0:
            raise PolarRequestValidationError(errors)

        if checkout.payment_processor == PaymentProcessor.stripe and isinstance(
            checkout_confirm, CheckoutConfirmSharedPaymentToken
        ):
            await self._validate_shared_payment_token(
                checkout, checkout_confirm.shared_payment_token_id
            )

        if checkout.payment_processor == PaymentProcessor.stripe:
            async with self._create_or_update_customer(
                session, auth_subject, checkout
            ) as (customer, generate_customer_session):
                checkout.customer = customer
                stripe_customer_id = customer.stripe_customer_id
                assert stripe_customer_id is not None
                checkout.payment_processor_metadata = {
                    **checkout.payment_processor_metadata,
                    "customer_id": stripe_customer_id,
                }

                # Enforce the per-customer discount redemption limit and trial abuse
                # prevention *before* creating any payment intent, so we never charge
                # or set up a customer we're about to reject. The card fingerprint is
                # read from the confirmation token's payment method preview.
                payment_method_fingerprint: str | None = None
                if (
                    confirmation_token is not None
                    and confirmation_token.payment_method_preview is not None
                ):
                    payment_method_fingerprint = get_fingerprint(
                        typing.cast(
                            stripe_lib.PaymentMethod,
                            confirmation_token.payment_method_preview,
                        )
                    )

                if (
                    checkout.discount is not None
                    and checkout.discount.max_redemptions_per_customer is not None
                ):
                    # Serialize concurrent confirmations of the same buyer, so two
                    # checkouts can't both read the count before either redeems.
                    customer_repository = CustomerRepository.from_session(session)
                    await customer_repository.get_by_id(customer.id, for_update=True)

                    if await discount_service.check_per_customer_limit_reached(
                        session,
                        checkout.discount,
                        checkout=checkout,
                        customer=customer,
                        payment_method_fingerprint=payment_method_fingerprint,
                    ):
                        raise DiscountRedemptionLimitReached(checkout)

                if (
                    checkout.trial_end is not None
                    and checkout.organization.prevent_trial_abuse
                    and await trial_redemption_service.check_trial_already_redeemed(
                        session,
                        checkout.organization,
                        customer_email=customer.email,
                        customer_id=customer.id,
                        payment_method_fingerprint=payment_method_fingerprint,
                    )
                ):
                    raise TrialAlreadyRedeemed(checkout)

                intent: stripe_lib.PaymentIntent | stripe_lib.SetupIntent | None = None
                payment_method: PaymentMethod | None = None
                if (
                    isinstance(checkout_confirm, CheckoutConfirmSharedPaymentToken)
                    and not checkout.is_payment_required
                ):
                    # Nothing is due yet: the token is charged when the trial ends.
                    payment_method = (
                        await payment_method_service.upsert_from_shared_payment_token(
                            session,
                            customer,
                            checkout_confirm.shared_payment_token_id,
                        )
                    )
                    checkout.analytics_metadata = {
                        **(checkout.analytics_metadata or {}),
                        "agent_channel": "shared_payment_token",
                    }
                elif checkout.is_payment_form_required:
                    assert checkout.customer_billing_address is not None
                    intent_metadata: dict[str, str] = {
                        "organization_id": str(checkout.organization_id),
                        "checkout_id": str(checkout.id),
                        "type": "product",
                        "tax_amount": str(checkout.tax_amount),
                        "tax_country": checkout.customer_billing_address.country,
                    }
                    if (
                        state
                        := checkout.customer_billing_address.get_unprefixed_state()
                    ) is not None:
                        intent_metadata["tax_state"] = state

                    # Dynamic and rule-based by default
                    three_d_secure = checkout.organization.checkout_require_3ds

                    try:
                        if checkout.is_payment_required:
                            payment_intent_params: PaymentIntentCreateParams = {
                                "amount": checkout.total_amount,
                                "currency": checkout.currency,
                                "confirm": True,
                                "customer": stripe_customer_id,
                                "statement_descriptor_suffix": checkout.organization.statement_descriptor(),
                                "description": checkout.description,
                                "metadata": intent_metadata,
                                "return_url": settings.generate_frontend_url(
                                    f"/checkout/{checkout.client_secret}/confirmation"
                                ),
                                "expand": ["payment_method"],
                            }
                            payment_method_options: PaymentIntentCreateParamsPaymentMethodOptions = {}
                            if three_d_secure:
                                payment_method_options["card"] = {
                                    "request_three_d_secure": "any"
                                }
                            if checkout.payment_method_type == "wechat_pay":
                                payment_method_options["wechat_pay"] = {"client": "web"}
                            if payment_method_options:
                                payment_intent_params["payment_method_options"] = (
                                    payment_method_options
                                )

                            if isinstance(
                                checkout_confirm, CheckoutConfirmSharedPaymentToken
                            ):
                                payment_intent_params["automatic_payment_methods"] = {
                                    "enabled": True
                                }
                                # Stripe rejects setup_future_usage on SPTs: renewals
                                # charge the token itself, not a saved PaymentMethod.
                                if checkout.should_save_payment_method:
                                    payment_intent_params["metadata"] = {
                                        **intent_metadata,
                                        STRIPE_METADATA_SHARED_PAYMENT_TOKEN: checkout_confirm.shared_payment_token_id,
                                    }
                                intent = await stripe_service.create_payment_intent_from_shared_payment_token(
                                    checkout_confirm.shared_payment_token_id,
                                    **payment_intent_params,
                                )
                                checkout.analytics_metadata = {
                                    **(checkout.analytics_metadata or {}),
                                    "agent_channel": "shared_payment_token",
                                }
                            else:
                                assert (
                                    checkout_confirm.confirmation_token_id
                                    is not MISSING
                                )
                                payment_intent_params[
                                    "allowed_payment_method_types"
                                ] = checkout.payment_method_types
                                if checkout.should_save_payment_method:
                                    payment_intent_params["setup_future_usage"] = (
                                        "off_session"
                                    )
                                payment_intent_params["confirmation_token"] = (
                                    checkout_confirm.confirmation_token_id
                                )
                                intent = await stripe_service.create_payment_intent(
                                    **payment_intent_params
                                )
                        else:
                            assert isinstance(checkout_confirm, CheckoutConfirmStripe)
                            assert checkout_confirm.confirmation_token_id is not MISSING
                            setup_intent_params: SetupIntentCreateParams = {
                                "allowed_payment_method_types": checkout.payment_method_types,
                                "confirm": True,
                                "confirmation_token": checkout_confirm.confirmation_token_id,
                                "customer": stripe_customer_id,
                                "description": checkout.description,
                                "metadata": intent_metadata,
                                "return_url": settings.generate_frontend_url(
                                    f"/checkout/{checkout.client_secret}/confirmation"
                                ),
                                "expand": ["payment_method"],
                            }

                            if three_d_secure:
                                setup_intent_params["payment_method_options"] = {
                                    "card": {"request_three_d_secure": "any"}
                                }

                            intent = await stripe_service.create_setup_intent(
                                **setup_intent_params
                            )
                    except stripe_lib.StripeError as e:
                        error = e.error
                        error_type = error.type if error is not None else None
                        error_message = error.message if error is not None else None
                        raise PaymentError(checkout, error_type, error_message) from e
                    else:
                        processor_metadata = {
                            **checkout.payment_processor_metadata,
                            "intent_id": intent.id,
                            "intent_client_secret": intent.client_secret,
                            "intent_status": intent.status,
                        }
                        next_action_type = get_next_action_type(intent)
                        if next_action_type is not None:
                            processor_metadata["intent_next_action_type"] = (
                                next_action_type
                            )
                        checkout.payment_processor_metadata = processor_metadata

        else:
            raise NotImplementedError()

        if payment_method is not None:
            enqueue_job(
                "checkout.success",
                checkout_id=checkout.id,
                payment_method_id=payment_method.id,
            )
        elif not checkout.is_payment_form_required:
            enqueue_job("checkout.handle_free_success", checkout_id=checkout.id)

        checkout.status = CheckoutStatus.confirmed
        session.add(checkout)

        await self._after_checkout_updated(session, checkout)

        assert checkout.customer is not None
        if generate_customer_session:
            (
                customer_session_token,
                _,
            ) = await customer_session_service.create_customer_session(
                session, checkout.customer
            )
            checkout.customer_session_token = customer_session_token
        else:
            checkout.customer_session_token = None

        return checkout

    async def _validate_shared_payment_token(
        self, checkout: Checkout, shared_payment_token_id: str
    ) -> None:
        is_trial = checkout.has_trial_charge
        if not checkout.is_payment_required and not is_trial:
            raise SharedPaymentTokenError(
                checkout,
                "Shared payment tokens are not supported for free checkouts.",
            )
        if not checkout.should_save_payment_method:
            return

        try:
            granted_token = await stripe_service.get_shared_payment_granted_token(
                shared_payment_token_id
            )
        except stripe_lib.InvalidRequestError as e:
            raise SharedPaymentTokenError(
                checkout, "Shared payment token is invalid."
            ) from e

        assert checkout.product is not None
        assert checkout.product.recurring_interval is not None
        try:
            await shared_payment_token_service.validate_recurring_grant(
                granted_token,
                currency=checkout.currency,
                recurring_interval=checkout.product.recurring_interval,
                recurring_interval_count=checkout.product.recurring_interval_count or 1,
                first_charge_at=checkout.trial_end if is_trial else None,
                first_charge_amount=checkout.total_amount if is_trial else None,
            )
        except SharedPaymentTokenGrantError as e:
            raise SharedPaymentTokenError(checkout, e.message) from e

    async def handle_success(
        self,
        session: AsyncSession,
        checkout: Checkout,
        payment: Payment | None = None,
        payment_method: PaymentMethod | None = None,
    ) -> Checkout:
        if checkout.status != CheckoutStatus.confirmed:
            raise NotConfirmedCheckout(checkout)

        if not has_product_checkout(checkout):
            raise NotImplementedError()

        product_price = checkout.product_price
        if product_price.is_archived:
            log.warning(
                "Fulfilling checkout with archived price",
                checkout_id=str(checkout.id),
                price_id=str(product_price.id),
            )

        product = checkout.product
        subscription: Subscription | None = None
        order: Order | None = None
        if product.is_recurring:
            (
                subscription,
                created,
            ) = await subscription_service.create_or_update_from_checkout(
                session, checkout, payment_method
            )
            order = await order_service.create_from_checkout_subscription(
                session,
                checkout,
                subscription,
                OrderBillingReasonInternal.subscription_create
                if created
                else OrderBillingReasonInternal.subscription_update,
                payment,
            )
        else:
            order = await order_service.create_from_checkout_one_time(
                session, checkout, payment
            )

        await self._maybe_auto_claim_buyer_seat(session, checkout, subscription, order)

        # Create trial redemption record if this checkout had a trial period
        if checkout.trial_end is not None:
            assert checkout.customer is not None
            await trial_redemption_service.create_trial_redemption(
                session,
                customer=checkout.customer,
                product=product,
                payment_method_fingerprint=payment_method.fingerprint
                if payment_method
                else None,
            )

        repository = CheckoutRepository.from_session(session)
        checkout = await repository.update(
            checkout,
            update_dict={
                "status": CheckoutStatus.succeeded,
                "payment_processor_metadata": {
                    **{
                        key: value
                        for key, value in checkout.payment_processor_metadata.items()
                        if key != "intent_next_action_type"
                    },
                    "intent_status": "succeeded",
                },
            },
        )

        await self._after_checkout_updated(session, checkout)

        CHECKOUT_SUCCEEDED_TOTAL.inc()

        distinct_id = (
            (
                checkout.analytics_metadata.get("distinct_id")
                if checkout.analytics_metadata
                else None
            )
            or checkout.customer_email
            or f"checkout:{checkout.id}"
        )

        try:
            posthog.capture(
                distinct_id=distinct_id,
                event="storefront:subscriptions:checkout:complete",
                properties={
                    "checkout_id": str(checkout.id),
                    "organization_id": str(checkout.organization_id),
                    "organization_slug": checkout.organization.slug,
                    "product_id": str(checkout.product_id)
                    if checkout.product_id
                    else None,
                    "amount": checkout.amount,
                    "is_embedded": checkout.embed_origin is not None,
                    "embed_origin": checkout.embed_origin,
                    "currency": checkout.currency,
                    "has_discount": checkout.discount_id is not None,
                    "is_subscription": checkout.product.is_recurring
                    if checkout.product
                    else None,
                    "has_trial": checkout.trial_end is not None,
                    "is_free": checkout.is_free_product_price,
                    "country": checkout.customer_billing_address.country
                    if checkout.customer_billing_address
                    else None,
                    "is_returning_customer": checkout.customer_id is not None,
                    "agent_channel": checkout.analytics_metadata.get("agent_channel")
                    if checkout.analytics_metadata
                    else None,
                },
            )
        except Exception as e:
            log.error("Failed to capture PostHog event", error=str(e))

        return checkout

    async def _maybe_auto_claim_buyer_seat(
        self,
        session: AsyncSession,
        checkout: Checkout,
        subscription: Subscription | None,
        order: Order | None,
    ) -> None:
        """When a buyer purchases one or more seats through the default Polar
        confirmation flow, immediately claim a single seat for themselves so
        they get access without going through the invitation email loop. Any
        remaining seats stay available for them to invite teammates.
        """
        if checkout.seats is None or checkout.seats < 1:
            return
        product_price = checkout.product_price
        if product_price is None or not is_seat_price(product_price):
            return
        # Only apply to the default internal confirmation flow. If the merchant
        # set a custom success_url, they own the post-checkout seat-assignment
        # UX and we leave things alone.
        if checkout._success_url is not None:
            return

        container: Subscription | Order | None = subscription or order
        if container is None or container.customer is None:
            return

        # One-time seat purchases mint a fresh order (and thus a fresh seat
        # container) on every checkout, so the per-container assignment guards
        # can't tell that a repeat buyer already self-claimed a seat for this
        # product on an earlier order. Bail out if they did, to avoid claiming
        # a duplicate seat for the same person.
        if isinstance(container, Order):
            product = container.product
            if product is not None:
                seat_repository = CustomerSeatRepository.from_session(session)
                already_claimed = (
                    await seat_repository.has_claimed_seat_for_product_via_orders(
                        product.id, container.customer_id
                    )
                )
                if already_claimed:
                    return

        # Team customers can have no email of their own; in that case the
        # checkout's customer_email was backfilled from the owner member earlier
        # in the confirmation flow, so prefer that as the claim target.
        email = container.customer.email or checkout.customer_email

        try:
            await seat_service.assign_seat(
                session,
                container,
                email=email,
                immediate_claim=True,
            )
        except Exception as e:
            sentry_sdk.capture_exception(
                e,
                extras={"checkout_id": str(checkout.id)},
            )

    async def handle_failure(
        self, session: AsyncSession, checkout: Checkout, payment: Payment | None = None
    ) -> Checkout:
        if checkout.status != CheckoutStatus.confirmed:
            return checkout

        # Put back checkout in open state so the customer can try another payment method
        checkout.status = CheckoutStatus.open
        checkout.payment_processor_metadata = {
            k: v
            for k, v in checkout.payment_processor_metadata.items()
            if k
            not in {
                "intent_status",
                "intent_client_secret",
                "intent_next_action_type",
            }
        }
        session.add(checkout)

        # Make sure to remove the Discount Redemptions
        # To avoid race conditions, we save the Discount Redemption when *confirming*
        # the Checkout.
        # However, if it ultimately fails, we need to free up the Discount Redemption.
        await discount_service.remove_checkout_redemption(session, checkout)

        await self._after_checkout_updated(session, checkout)

        return checkout

    async def cancel_payment(
        self, session: AsyncSession, checkout: Checkout
    ) -> Checkout:
        """
        Cancel the pending payment intent of a confirmed checkout and reopen it,
        e.g. when the customer dismissed a next action like a Cash App Pay QR code.

        If the intent can't be canceled anymore because the customer completed it
        in the meantime, the checkout is left confirmed.
        """
        if checkout.status != CheckoutStatus.confirmed:
            return checkout

        if checkout.payment_processor == PaymentProcessor.stripe:
            intent_id = checkout.payment_processor_metadata.get("intent_id")
            if intent_id is None:
                return checkout

            intent: stripe_lib.PaymentIntent | stripe_lib.SetupIntent
            try:
                if checkout.is_payment_required:
                    intent = await stripe_service.cancel_payment_intent(intent_id)
                else:
                    intent = await stripe_service.cancel_setup_intent(intent_id)
            except stripe_lib.InvalidRequestError:
                if checkout.is_payment_required:
                    intent = await stripe_service.get_payment_intent(intent_id)
                else:
                    intent = await stripe_service.get_setup_intent(intent_id)

            if intent.status != "canceled":
                return checkout
        else:
            raise NotImplementedError()

        return await self.handle_failure(session, checkout)

    async def get_by_client_secret(
        self, session: AsyncSession, client_secret: str, *, for_update: bool = False
    ) -> Checkout:
        repository = CheckoutRepository.from_session(session)
        if for_update:
            try:
                checkout = await repository.get_by_client_secret(
                    client_secret,
                    options=repository.get_eager_options(),
                    for_update=True,
                    nowait=True,
                )
            except DBAPIError as e:
                if is_lock_not_available_error(e):
                    raise CheckoutLocked(checkout_secret=client_secret) from e
                raise
        else:
            checkout = await repository.get_by_client_secret(
                client_secret, options=repository.get_eager_options()
            )
        return self._check_client_access(checkout)

    async def get_public_by_client_secret(
        self, session: AsyncReadSession, client_secret: str
    ) -> Checkout:
        repository = CheckoutRepository.from_session(session)
        checkout = await repository.get_by_client_secret(
            client_secret, options=repository.get_public_eager_options()
        )
        return self._check_client_access(checkout)

    def _check_client_access(self, checkout: Checkout | None) -> Checkout:
        if checkout is None:
            raise ResourceNotFound()

        if checkout.is_expired:
            raise ExpiredCheckoutError()

        if not checkout.organization.can_authenticate:
            raise NotPermitted()
        return checkout

    async def mark_opened(
        self, session: AsyncSession, checkout: Checkout, distinct_id: str | None = None
    ) -> Checkout:
        """
        Mark a checkout as opened. This is called when the checkout page is first viewed.
        Stores opened_at timestamp and posthog distinct_id in analytics_metadata.
        """
        # Already opened - no-op
        if checkout.analytics_metadata and checkout.analytics_metadata.get("opened_at"):
            return checkout

        resolved_distinct_id = (
            distinct_id or checkout.customer_email or f"checkout:{checkout.id}"
        )

        analytics_metadata = {
            **(checkout.analytics_metadata or {}),
            "opened_at": utc_now().isoformat(),
            "distinct_id": resolved_distinct_id,
        }

        repository = CheckoutRepository.from_session(session)
        checkout = await repository.update(
            checkout,
            update_dict={"analytics_metadata": analytics_metadata},
        )

        try:
            variant = checkout.us_short_billing_address_variant
            experiment_properties = (
                {f"$feature/{US_SHORT_BILLING_ADDRESS_EXPERIMENT}": variant}
                if variant is not None and checkout.is_payment_form_required
                else {}
            )
            posthog.capture(
                distinct_id=resolved_distinct_id,
                event="storefront:subscriptions:checkout:open",
                properties={
                    "checkout_id": str(checkout.id),
                    "organization_id": str(checkout.organization_id),
                    "organization_slug": checkout.organization.slug,
                    "product_id": str(checkout.product_id)
                    if checkout.product_id
                    else None,
                    "amount": checkout.amount,
                    "is_embedded": checkout.embed_origin is not None,
                    "embed_origin": checkout.embed_origin,
                    "currency": checkout.currency,
                    "has_discount": checkout.discount_id is not None,
                    "is_subscription": checkout.product.is_recurring
                    if checkout.product
                    else None,
                    "has_trial": checkout.trial_end is not None,
                    "is_free": checkout.is_free_product_price,
                    "country": checkout.customer_billing_address.country
                    if checkout.customer_billing_address
                    else None,
                    "is_returning_customer": checkout.customer_id is not None,
                    **experiment_properties,
                },
            )
        except Exception as e:
            log.error("Failed to capture PostHog event", error=str(e))

        return checkout

    async def _get_validated_price(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        product_price_id: uuid.UUID,
    ) -> tuple[Sequence[Product], Product, PriceSet, str]:
        product_price_repository = ProductPriceRepository.from_session(session)
        org_ids = await get_accessible_org_ids(session, auth_subject)
        price = await product_price_repository.get_readable_by_id(
            product_price_id,
            org_ids,
            options=(
                contains_eager(ProductPrice.product).options(
                    joinedload(Product.organization).joinedload(Organization.account),
                    selectinload(Product.prices),
                ),
            ),
        )

        if price is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_price_id"),
                        "msg": "Price does not exist.",
                        "input": product_price_id,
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
                        "input": product_price_id,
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
                        "input": product_price_id,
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
                        "input": product_price_id,
                    }
                ]
            )

        currency = price.price_currency

        # Legacy explicit-price checkout: the caller picked one price by ID, so
        # the set is exactly that price. Keeps the amount/seat math identical to
        # selecting it directly (e.g. a metered price still contributes nothing).
        price_set = self._get_explicit_price_set(price, product.prices)

        return [product], product, price_set, currency

    def _get_explicit_price_set(
        self, price: ProductPrice, product_prices: Sequence[ProductPrice]
    ) -> PriceSet:
        # Prices are billed together, so one can only be selected if it stands alone.
        other_static_prices = [
            p
            for p in product_prices
            if p.id != price.id
            and is_static_price(p)
            and p.price_currency == price.price_currency
        ]
        if other_static_prices:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_price_id"),
                        "msg": (
                            "Price is combined with other prices "
                            "and can't be selected alone."
                        ),
                        "input": price.id,
                    }
                ]
            )
        return PriceSet.from_prices([price], price.price_currency)

    async def _get_validated_product(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        product_id: uuid.UUID,
        currency: str | None,
        ip_country: str | None,
    ) -> tuple[Sequence[Product], Product, PriceSet, str]:
        product = await product_service.get(session, auth_subject, product_id)

        if product is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_id"),
                        "msg": "Product does not exist.",
                        "input": product_id,
                    }
                ]
            )

        if product.is_archived:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_id"),
                        "msg": "Product is archived.",
                        "input": product_id,
                    }
                ]
            )

        if not product.is_current:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_id"),
                        "msg": "Product is no longer sold. Use the current version.",
                        "input": product_id,
                    }
                ]
            )

        if product.visibility == Visibility.draft:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_id"),
                        "msg": "Product is a draft.",
                        "input": product_id,
                    }
                ]
            )

        currencies = self._get_currencies(
            currency, product, product.organization, ip_country
        )
        try:
            currency_prices = PriceSet.from_product(product, *currencies)
        except NoPricesForCurrencies as e:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_id"),
                        "msg": "Product is not available in the specified currency.",
                        "input": product_id,
                    }
                ]
            ) from e

        currency = currency_prices.currency

        return [product], product, currency_prices, currency

    async def _get_validated_products(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        product_ids: Sequence[uuid.UUID],
    ) -> Sequence[Product]:
        products = [
            await product_service.get(session, auth_subject, product_id)
            for product_id in product_ids
        ]
        return self._validate_products(products, product_ids, "products")

    async def _get_validated_external_products(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        external_product_ids: Sequence[str],
    ) -> Sequence[Product]:
        products_by_external_id: dict[str | None, list[Product]] = {}
        for product in await product_service.get_by_external_ids(
            session, auth_subject, external_product_ids
        ):
            products_by_external_id.setdefault(product.external_id, []).append(product)

        errors: list[ValidationError] = []
        for index, external_product_id in enumerate(external_product_ids):
            if len(products_by_external_id.get(external_product_id, [])) > 1:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "external_products", index),
                        "msg": (
                            "Several products match this external ID "
                            "across your organizations."
                        ),
                        "input": external_product_id,
                    }
                )
        if len(errors) > 0:
            raise PolarRequestValidationError(errors)

        products = [
            next(iter(products_by_external_id.get(external_product_id, [])), None)
            for external_product_id in external_product_ids
        ]
        return self._validate_products(
            products, external_product_ids, "external_products"
        )

    async def _resolve_meter_versions(
        self,
        session: AsyncSession,
        products: Sequence[Product],
        customer_id: uuid.UUID,
        field: str,
    ) -> Sequence[Product]:
        """Swap each product for its version on the same meter versions as the
        customer: a customer on an older catalog buys from that catalog."""
        repository = ProductRepository.from_session(session)

        resolved: list[Product] = []
        errors: list[ValidationError] = []
        for index, product in enumerate(products):
            version = await product_service.resolve_meter_versions(
                session,
                product,
                customer_id,
                options=(undefer(Product.external_id), *repository.get_eager_options()),
            )
            if version is None:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", field, index),
                        "msg": (
                            "No version of this product uses the meter versions "
                            "of the customer."
                        ),
                        "input": product.external_id
                        if field == "external_products"
                        else product.id,
                    }
                )
                continue
            resolved.append(version)

        if len(errors) > 0:
            raise PolarRequestValidationError(errors)

        return resolved

    def _validate_products(
        self,
        products: Sequence[Product | None],
        inputs: Sequence[uuid.UUID | str],
        field: str,
    ) -> Sequence[Product]:
        validated_products: list[Product] = []
        errors: list[ValidationError] = []

        for index, (product, input) in enumerate(zip(products, inputs, strict=True)):
            if product is None:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", field, index),
                        "msg": "Product does not exist.",
                        "input": input,
                    }
                )
                continue

            if product.is_archived:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", field, index),
                        "msg": "Product is archived.",
                        "input": input,
                    }
                )
                continue

            if not product.is_current:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", field, index),
                        "msg": "Product is no longer sold. Use the current version.",
                        "input": input,
                    }
                )
                continue

            if product.visibility == Visibility.draft:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", field, index),
                        "msg": "Product is a draft.",
                        "input": input,
                    }
                )
                continue

            validated_products.append(product)

        organization_ids = {product.organization_id for product in validated_products}
        if len(organization_ids) > 1:
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", field),
                    "msg": "Products must all belong to the same organization.",
                    "input": validated_products,
                }
            )

        if len(errors) > 0:
            raise PolarRequestValidationError(errors)

        return validated_products

    async def _get_validated_prices(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        organization: Organization,
        products: Sequence[Product],
        prices: Mapping[uuid.UUID, ProductPriceCreateList]
        | Mapping[str, ProductPriceCreateList],
        *,
        by_external_id: bool = False,
    ) -> dict[Product, Sequence[ProductPrice]]:
        products_by_key = {
            (product.external_id if by_external_id else str(product.id)): product
            for product in products
        }
        validated_prices: dict[Product, Sequence[ProductPrice]] = {}
        errors: list[ValidationError] = []
        for key, product_prices in prices.items():
            product = products_by_key.get(
                str(key) if by_external_id else str(key).lower()
            )
            if product is None:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "prices", str(key)),
                        "msg": "Product is not set on that checkout.",
                        "input": key,
                    }
                )
                continue

            (
                validated_product_prices,
                _,
                _,
                price_errors,
            ) = await product_service.get_validated_prices(
                session,
                organization,
                product_prices,
                product.recurring_interval,
                product,
                auth_subject,
                source=ProductPriceSource.ad_hoc,
                error_prefix=(
                    "body",
                    "prices",
                    str(key),
                ),
            )
            errors = [*errors, *price_errors]
            # Set the tie-breakers now so the default price chosen at creation
            # matches the order `CheckoutProduct.ad_hoc_prices` reloads them in
            for price in validated_product_prices:
                price.id = generate_uuid()
                price.created_at = utc_now()
            validated_prices[product] = sorted(
                validated_product_prices, key=lambda price: price.sort_key
            )

        if len(errors) > 0:
            raise PolarRequestValidationError(errors)

        return validated_prices

    @typing.overload
    async def _get_validated_discount(
        self,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        price: ProductPrice,
        currency: str,
        *,
        discount_id: uuid.UUID,
    ) -> Discount: ...

    @typing.overload
    async def _get_validated_discount(
        self,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        price: ProductPrice,
        currency: str,
        *,
        discount_code: str,
    ) -> Discount: ...

    async def _get_validated_discount(
        self,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        price: ProductPrice,
        currency: str,
        *,
        discount_id: uuid.UUID | None = None,
        discount_code: str | None = None,
    ) -> Discount:
        loc_field = "discount_id" if discount_id is not None else "discount_code"

        if not any(is_discount_applicable(price) for price in product.prices):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", loc_field),
                        "msg": "Discounts are not applicable to this product.",
                        "input": discount_id,
                    }
                ]
            )

        discount: Discount | None = None
        if discount_id is not None:
            discount = await discount_service.get_by_id_and_organization(
                session,
                discount_id,
                organization,
                currency=currency,
                products=[product],
            )
        elif discount_code is not None:
            discount = await discount_service.get_by_code_and_product(
                session, discount_code, organization, product, currency
            )

        if discount is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", loc_field),
                        "msg": "Discount does not exist.",
                        "input": discount_id,
                    }
                ]
            )

        return discount

    async def _get_validated_customer(
        self,
        session: AsyncSession,
        checkout_create: CheckoutCreate | CheckoutProductCreate | CheckoutPriceCreate,
        organization_id: uuid.UUID,
    ) -> tuple[Subscription | None, Customer | None]:
        subscription: Subscription | None = None
        customer: Customer | None = None
        customer_repository = CustomerRepository.from_session(session)
        if checkout_create.subscription_id is not None:
            subscription, customer = await self._get_validated_subscription(
                session, checkout_create.subscription_id, organization_id
            )
        elif checkout_create.customer_id is not None:
            customer = await customer_repository.get_by_id_and_organization(
                checkout_create.customer_id, organization_id
            )
            if customer is None:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "customer_id"),
                            "msg": "Customer does not exist.",
                            "input": checkout_create.customer_id,
                        }
                    ]
                )
        elif checkout_create.external_customer_id is not None:
            # Link customer by external ID, if it exists.
            # It not, that's fine': we'll create a new customer on confirm.
            customer = await customer_repository.get_by_external_id_and_organization(
                checkout_create.external_customer_id, organization_id
            )

        return subscription, customer

    async def _get_validated_subscription(
        self,
        session: AsyncSession,
        subscription_id: uuid.UUID,
        organization_id: uuid.UUID,
    ) -> tuple[Subscription, Customer]:
        subscription_repository = SubscriptionRepository.from_session(session)
        subscription = await subscription_repository.get_by_id_and_organization(
            subscription_id,
            organization_id,
            options=(joinedload(Subscription.customer),),
        )

        if subscription is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "subscription_id"),
                        "msg": "Subscription does not exist.",
                        "input": subscription_id,
                    }
                ]
            )

        for price in subscription.prices:
            if not price.is_free:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "subscription_id"),
                            "msg": "Only free subscriptions can be upgraded.",
                            "input": subscription_id,
                        }
                    ]
                )

        return subscription, subscription.customer

    async def _update_checkout(
        self,
        session: AsyncSession,
        checkout: Checkout,
        checkout_update: CheckoutUpdate | CheckoutUpdatePublic | CheckoutConfirm,
        ip_geolocation_client: ip_geolocation.IPGeolocationClient | None = None,
    ) -> Checkout:
        if checkout.status != CheckoutStatus.open:
            raise NotOpenCheckout(checkout)

        updated_currency = (
            checkout_update.currency
            if isinstance(checkout_update, CheckoutUpdate)
            else MISSING
        )

        updated_external_product_id = (
            checkout_update.external_product_id
            if isinstance(checkout_update, CheckoutUpdate)
            else MISSING
        )
        updates_product = (
            checkout_update.product_id is not MISSING
            or updated_external_product_id is not MISSING
        )

        # Currency is updated, but not the product, make sure the product supports it
        if updated_currency is not MISSING and not updates_product:
            assert checkout.product is not None
            checkout.currency = updated_currency
            try:
                currency_prices = PriceSet.from_product(
                    checkout.product, updated_currency
                )
            except NoPricesForCurrencies as e:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "currency"),
                            "msg": "Product is not available in the specified currency.",
                            "input": updated_currency,
                        }
                    ]
                ) from e
            checkout = await self._update_price(
                checkout, checkout_update, currency_prices
            )
        # Product is updated
        elif updates_product:
            product_repository = ProductRepository.from_session(session)
            product_loc: str
            product_input: uuid.UUID | str
            if updated_external_product_id is not MISSING:
                product_loc = "external_product_id"
                product_input = updated_external_product_id
                product = await product_repository.get_by_external_id_and_checkout(
                    updated_external_product_id,
                    checkout.id,
                    options=product_repository.get_eager_options(),
                )
            else:
                assert checkout_update.product_id is not MISSING
                product_loc, product_input = "product_id", checkout_update.product_id
                product = await product_repository.get_by_id_and_checkout(
                    checkout_update.product_id,
                    checkout.id,
                    options=product_repository.get_eager_options(),
                )

            if product is None:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", product_loc),
                            "msg": "Product is not available in this checkout.",
                            "input": product_input,
                        }
                    ]
                )

            if product.is_archived:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", product_loc),
                            "msg": "Product is archived.",
                            "input": product_input,
                        }
                    ]
                )

            checkout.product = product

            if (
                isinstance(checkout_update, CheckoutProductPriceUpdateMixin)
                and checkout_update.product_price_id is not MISSING
            ):
                try:
                    price = next(
                        p
                        for p in checkout.prices[product.id]
                        if p.id == checkout_update.product_price_id
                    )
                except StopIteration as e:
                    raise PolarRequestValidationError(
                        [
                            {
                                "type": "value_error",
                                "loc": ("body", "product_price_id"),
                                "msg": "Price is not available in this checkout.",
                                "input": checkout_update.product_price_id,
                            }
                        ]
                    ) from e
                # Explicit price selection: the set is exactly that price.
                # Currency follows the selected price (mirrors creation in
                # `_get_validated_price`) so switching to a price in a different
                # currency doesn't require updating `checkout.currency` first.
                currency_prices = self._get_explicit_price_set(
                    price, checkout.prices[product.id]
                )
                checkout.currency = price.price_currency
            else:
                # Product and currency are both updated, make sure the product supports it
                if updated_currency is not MISSING:
                    try:
                        currency_prices = PriceSet.from_product(
                            product, updated_currency
                        )
                        checkout.currency = updated_currency
                    except NoPricesForCurrencies:
                        raise PolarRequestValidationError(
                            [
                                {
                                    "type": "value_error",
                                    "loc": ("body", "currency"),
                                    "msg": "Product is not available in the specified currency.",
                                    "input": updated_currency,
                                }
                            ]
                        )
                # Only product is updated, try to use the existing currency
                # or fallback to default currency if existing currency is not supported
                else:
                    currency_prices = PriceSet.from_product(
                        product,
                        checkout.currency,
                        product.organization.default_presentment_currency,
                    )
                    checkout.currency = currency_prices.currency

            checkout = await self._update_price(
                checkout, checkout_update, currency_prices
            )

        # When changing product, remove the discount if it's not applicable
        if (
            has_product_checkout(checkout)
            and checkout.discount is not None
            and not checkout.discount.is_applicable(checkout.product, checkout.currency)
        ):
            checkout.discount = None

        # Resolve the checkout's current price set once, then drive the amount /
        # seat logic off it rather than the single `product_price` FK.
        seat_price: SeatPrice | None = None
        unit_price: UnitPrice | None = None
        custom_price: CustomPrice | None = None
        static_prices: list[ProductPrice] = []
        if has_product_checkout(checkout):
            price_set = PriceSet.from_prices(
                checkout.prices[checkout.product.id], checkout.currency
            )
            seat_price = price_set.get_seat_price()
            unit_price = price_set.get_unit_price()
            custom_price = price_set.get_custom_price()
            static_prices = price_set.get_static_prices()

        if custom_price is not None and checkout_update.amount is not MISSING:
            validate_custom_price_amount(
                custom_price, checkout_update.amount, checkout.currency
            )
            self._set_upfront_amount(
                checkout, static_prices, custom_amount=checkout_update.amount
            )

        # Handle seat updates for seat-based pricing
        if seat_price is not None and checkout_update.seats is not MISSING:
            self._validate_seat_limits(
                seat_price,
                checkout_update.seats,
                checkout_min_seats=checkout.min_seats,
                checkout_max_seats=checkout.max_seats,
            )
            checkout.seats = checkout_update.seats
            self._set_upfront_amount(checkout, static_prices)
        elif checkout_update.seats is not MISSING:
            # Seats provided for non-seat-based pricing
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "seats"),
                        "msg": "Seats can only be set for seat-based pricing.",
                        "input": checkout_update.seats,
                    }
                ]
            )

        # Handle unit updates for unit-based pricing
        if unit_price is not None and checkout_update.units is not MISSING:
            validate_unit_limits(
                unit_price,
                checkout_update.units,
                min_units=checkout.min_units,
                max_units=checkout.max_units,
            )
            checkout.units = checkout_update.units
            self._set_upfront_amount(checkout, static_prices)
        elif checkout_update.units is not MISSING:
            # Units provided for non-unit-based pricing
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "units"),
                        "msg": "Units can only be set for unit-based pricing.",
                        "input": checkout_update.units,
                    }
                ]
            )

        if isinstance(checkout_update, CheckoutUpdate):
            if has_product_checkout(checkout) and isinstance(
                checkout_update.discount_id, uuid.UUID
            ):
                checkout.discount = await self._get_validated_discount(
                    session,
                    checkout.organization,
                    checkout.product,
                    checkout.product_price,
                    checkout.currency,
                    discount_id=checkout_update.discount_id,
                )
            # User explicitly removed the discount
            elif checkout_update.discount_id is not MISSING:
                checkout.discount = None
        elif (
            isinstance(checkout_update, CheckoutUpdatePublic)
            and checkout.allow_discount_codes
        ):
            if has_product_checkout(checkout) and isinstance(
                checkout_update.discount_code, str
            ):
                discount = await self._get_validated_discount(
                    session,
                    checkout.organization,
                    checkout.product,
                    checkout.product_price,
                    checkout.currency,
                    discount_code=checkout_update.discount_code,
                )
                checkout.discount = discount
            # User explicitly removed the discount
            elif checkout_update.discount_code is not MISSING:
                checkout.discount = None

        if checkout_update.customer_billing_address is not MISSING:
            checkout.customer_billing_address = checkout_update.customer_billing_address

        # Turning off business purchase must clear the business billing fields.
        # Otherwise a stale tax ID keeps reverse-charge (0% VAT) treatment on the
        # order and invoice even though the checkout is no longer a business purchase.
        # `customer_billing_name` is cleared after the field-copy loop below, since
        # that loop would otherwise re-apply it from the same request.
        disabling_business_customer = checkout_update.is_business_customer is False

        if disabling_business_customer or checkout_update.customer_tax_id is None:
            checkout.customer_tax_id = None
        else:
            customer_tax_id_number = (
                checkout.customer_tax_id_number
                if checkout_update.customer_tax_id is MISSING
                else checkout_update.customer_tax_id
            )
            if customer_tax_id_number is not None:
                customer_billing_address = checkout.customer_billing_address
                if customer_billing_address is None:
                    raise PolarRequestValidationError(
                        [
                            {
                                "type": "missing",
                                "loc": ("body", "customer_billing_address"),
                                "msg": "Country is required to validate tax ID.",
                                "input": None,
                            }
                        ]
                    )
                try:
                    checkout.customer_tax_id = validate_tax_id(
                        customer_tax_id_number, customer_billing_address.country
                    )
                except InvalidTaxID as e:
                    raise PolarRequestValidationError(
                        [
                            {
                                "type": "value_error",
                                "loc": ("body", "customer_tax_id"),
                                "msg": "Invalid tax ID.",
                                "input": customer_tax_id_number,
                            }
                        ]
                    ) from e

        if has_product_checkout(checkout) and (
            isinstance(checkout_update, CheckoutConfirmBase)
            or "custom_field_data" in checkout_update.model_fields_set
        ):
            custom_field_data = validate_custom_field_data(
                checkout.product.attached_custom_fields,
                checkout_update.custom_field_data,
                validate_required=isinstance(checkout_update, CheckoutConfirmBase),
            )
            if isinstance(checkout_update, CheckoutConfirmBase):
                checkout.custom_field_data = custom_field_data
            else:
                checkout.custom_field_data = {
                    **(checkout.custom_field_data or {}),
                    **custom_field_data,
                }

        ip_country = self._get_ip_country(
            ip_geolocation_client, checkout.customer_ip_address
        )
        checkout = await self._update_ip_country(session, checkout, ip_country)

        exclude = {
            "product_id",
            "product_price_id",
            "amount",
            "seats",
            "units",
            "currency",
            "customer_billing_address",
            "customer_tax_id",
            "custom_field_data",
        }

        if checkout.customer_id is not None:
            exclude.add("customer_email")

        for attr, value in checkout_update.model_dump(
            exclude_unset=True, exclude=exclude, by_alias=True
        ).items():
            setattr(checkout, attr, value)

        if disabling_business_customer:
            checkout.customer_billing_name = None

        # `None` locale would opt in to browser-based language detection.
        # If people haven't opted in to this yet, we hardcode the default locale
        # to `en-US` to keep the current behavior
        if not checkout.organization.feature_settings.get(
            "checkout_localization_enabled", False
        ):
            checkout.locale = "en"

        checkout = await self._update_trial_end(checkout)

        session.add(checkout)

        # Tell the buyer as soon as they apply the code, instead of letting them fill in
        # the payment form first. Confirmation re-checks with the card fingerprint, which
        # isn't available yet, so it stays the authoritative gate.
        if (
            isinstance(checkout_update, CheckoutUpdatePublic)
            and not isinstance(checkout_update, CheckoutConfirmBase)
            and checkout.discount is not None
            and await discount_service.check_per_customer_limit_reached(
                session, checkout.discount, checkout=checkout
            )
        ):
            raise DiscountRedemptionLimitReached(checkout)

        await self._validate_subscription_uniqueness(session, checkout)
        checkout = await self._resolve_meter_versions_on_update(
            session, checkout, checkout_update
        )

        return checkout

    def _reset_payment_form_fields_if_needed(self, checkout: Checkout) -> None:
        # Reset payment form fields if it's no longer required
        # This handles the case where a 100% discount is applied and the
        # payment and billing address sections disappear from the frontend
        if not checkout.is_payment_form_required:
            checkout.payment_method_type = None
            if not checkout.require_billing_address:
                checkout.is_business_customer = False
                checkout.customer_tax_id = None
                checkout.customer_billing_name = None

    async def _update_price(
        self,
        checkout: Checkout,
        checkout_update: CheckoutUpdate | CheckoutUpdatePublic | CheckoutConfirmStripe,
        price_set: PriceSet,
        *,
        custom_amount: int | None = None,
    ) -> Checkout:
        checkout.product_price = price_set.get_default_price()
        previous_seats = checkout.seats
        checkout.seats = None
        seat_price = price_set.get_seat_price()
        seats: int | None = None
        if seat_price is not None:
            is_seat_count_locked = (
                checkout.min_seats is not None or checkout.max_seats is not None
            )
            if checkout_update.seats is not MISSING:
                seats = checkout_update.seats
            elif previous_seats is not None and not is_seat_count_locked:
                # Preserve the existing seat count across a product switch,
                # clamped to the new product's own bounds.
                seats = max(previous_seats, seat_price.get_minimum_seats())
                maximum_seats = seat_price.get_maximum_seats()
                if maximum_seats is not None:
                    seats = min(seats, maximum_seats)
            else:
                seats = previous_seats or seat_price.get_minimum_seats()
            self._validate_seat_limits(
                seat_price,
                seats,
                checkout_min_seats=checkout.min_seats,
                checkout_max_seats=checkout.max_seats,
            )
            checkout.seats = seats
        previous_units = checkout.units
        checkout.units = None
        unit_price = price_set.get_unit_price()
        units: int | None = None
        if unit_price is not None:
            is_unit_count_locked = (
                checkout.min_units is not None or checkout.max_units is not None
            )
            if checkout_update.units is not MISSING:
                units = checkout_update.units
            elif previous_units is not None and not is_unit_count_locked:
                # Preserve the existing unit count across a product switch,
                # clamped to the new product's own bounds.
                units = max(previous_units, unit_price.get_minimum_purchasable_units())
                maximum_units = unit_price.get_maximum_units()
                if maximum_units is not None:
                    units = min(units, maximum_units)
            else:
                units = previous_units or unit_price.get_minimum_purchasable_units()
            validate_unit_limits(
                unit_price,
                units,
                min_units=checkout.min_units,
                max_units=checkout.max_units,
            )
            checkout.units = units
        custom_price = price_set.get_custom_price()
        if custom_price is None:
            custom_amount = None
        elif custom_amount is not None:
            validate_custom_price_amount(custom_price, custom_amount, checkout.currency)
        self._set_upfront_amount(
            checkout, price_set.get_static_prices(), custom_amount=custom_amount
        )

        return checkout

    def _set_upfront_amount(
        self,
        checkout: Checkout,
        static_prices: Sequence[ProductPrice],
        *,
        custom_amount: int | None = None,
    ) -> None:
        checkout.amount = calculate_upfront_amount(
            static_prices,
            custom_amount=custom_amount,
            seats=checkout.seats,
            units=checkout.units,
        )

    async def _update_checkout_tax(
        self, session: AsyncSession, checkout: Checkout
    ) -> Checkout:
        is_tax_applicable = True
        tax_code = TaxCode.general_electronically_supplied_services
        tax_behavior = checkout.organization.default_tax_behavior
        if has_product_checkout(checkout):
            is_tax_applicable = checkout.product.is_tax_applicable
            tax_code = checkout.product.tax_code
            if checkout.product_price.tax_behavior is not None:
                tax_behavior = checkout.product_price.tax_behavior

        checkout.net_amount = checkout.amount - checkout.discount_amount

        if not (checkout.is_payment_form_required and is_tax_applicable):
            checkout.tax_amount = 0
            checkout.tax_processor_id = None
            return checkout

        if checkout.customer_billing_address is not None:
            try:
                (
                    tax_calculation,
                    tax_processor,
                ) = await tax_calculation_service.calculate(
                    checkout.id,
                    checkout.currency,
                    checkout.net_amount,
                    tax_behavior,
                    tax_code,
                    checkout.customer_billing_address,
                    (
                        [checkout.customer_tax_id]
                        if checkout.customer_tax_id is not None
                        else []
                    ),
                    customer_exempt=False,
                )
                checkout.tax_processor = tax_processor
                checkout.tax_amount = tax_calculation["amount"]
                checkout.tax_behavior = tax_calculation["tax_behavior"]
                checkout.net_amount = (
                    checkout.net_amount - checkout.tax_amount
                    if checkout.tax_behavior == TaxBehavior.inclusive
                    else checkout.net_amount
                )
                checkout.tax_processor_id = tax_calculation["processor_id"]
                checkout.tax_breakdown = tax_calculation["tax_breakdown"] or None
            except TaxCalculationLogicalError:
                checkout.tax_processor = None
                checkout.tax_amount = None
                checkout.tax_behavior = None
                checkout.tax_processor_id = None
                checkout.tax_breakdown = None
                raise
            finally:
                session.add(checkout)

        return checkout

    def _get_ip_country(
        self,
        ip_geolocation_client: ip_geolocation.IPGeolocationClient | None,
        ip_address: CustomerIPAddress | str | None,
    ) -> str | None:
        if ip_geolocation_client is None:
            return None

        if ip_address is None:
            return None

        return ip_geolocation.get_ip_country(ip_geolocation_client, str(ip_address))

    def _get_currencies(
        self,
        currency_request: str | None,
        product: Product,
        organization: Organization,
        ip_country: str | None,
    ) -> Sequence[str]:
        if currency_request is not None:
            return [currency_request]

        currencies: list[str] = []

        if (
            ip_country is not None
            and (country_currency := get_presentment_currency(ip_country)) is not None
        ):
            currencies.append(country_currency)

        currencies.append(organization.default_presentment_currency)
        return currencies

    async def _update_ip_country(
        self, session: AsyncSession, checkout: Checkout, ip_country: str | None
    ) -> Checkout:
        if ip_country is None:
            return checkout

        if checkout.customer_billing_address is not None:
            return checkout

        try:
            address = AddressInput.model_validate({"country": ip_country})
        except PydanticValidationError:
            return checkout

        checkout.customer_billing_address = address
        session.add(checkout)
        return checkout

    async def _update_trial_end(self, checkout: Checkout) -> Checkout:
        if not has_product_checkout(checkout):
            checkout.trial_end = None
            return checkout

        if not checkout.product.is_recurring:
            checkout.trial_end = None
            return checkout

        trial_interval = checkout.active_trial_interval
        trial_interval_count = checkout.active_trial_interval_count

        if trial_interval is not None and trial_interval_count is not None:
            checkout.trial_end = trial_interval.get_end(utc_now(), trial_interval_count)
        else:
            checkout.trial_end = None

        return checkout

    async def _disable_redeemed_trial(
        self, session: AsyncSession, checkout: Checkout
    ) -> Checkout:
        if checkout.trial_end is None or not checkout.organization.prevent_trial_abuse:
            return checkout

        customer = checkout.customer
        with session.no_autoflush:
            trial_already_redeemed = (
                await trial_redemption_service.check_trial_already_redeemed(
                    session,
                    checkout.organization,
                    customer_email=customer.email
                    if customer
                    else checkout.customer_email,
                    customer_id=customer.id if customer else None,
                )
            )
        if trial_already_redeemed:
            checkout.allow_trial = False
            checkout.trial_end = None

        return checkout

    async def _validate_subscription_uniqueness(
        self, session: AsyncSession, checkout: Checkout
    ) -> None:
        organization = checkout.organization

        # No product checkout
        if not has_product_checkout(checkout):
            return

        # Multiple subscriptions allowed
        if organization.allow_multiple_subscriptions:
            return

        # One-time purchase
        if not checkout.product.is_recurring:
            return

        # Subscription upgrade
        if checkout.subscription is not None:
            return

        # No information yet to check customer subscription uniqueness
        if checkout.customer_id is None and checkout.customer_email is None:
            return

        statement = (
            select(Subscription)
            .join(Product, onclause=Product.id == Subscription.product_id)
            .where(
                Product.organization_id == organization.id,
                Subscription.billable,
            )
        )
        if checkout.customer is not None:
            statement = statement.where(
                Subscription.customer_id == checkout.customer_id
            )
        elif checkout.customer_email is not None:
            statement = statement.join(
                Customer, onclause=Customer.id == Subscription.customer_id
            ).where(
                func.lower(Customer.email) == checkout.customer_email.lower(),
                ~Customer.is_deleted,
            )

        result = await session.execute(statement)
        existing_subscriptions = result.scalars().all()

        if len(existing_subscriptions) > 0:
            raise AlreadyActiveSubscriptionError()

    async def _get_customer_id_on_previous_meter_versions(
        self, session: AsyncSession, organization_id: uuid.UUID, email: str
    ) -> uuid.UUID | None:
        """`None` unless that customer has a customer meter on a meter that
        isn't current."""
        if not await CustomerMeterRepository.from_session(
            session
        ).has_previous_meter_versions(email=email, organization_id=organization_id):
            return None
        customer = await CustomerRepository.from_session(
            session
        ).get_by_email_and_organization(email, organization_id)
        return customer.id if customer is not None else None

    async def _resolve_meter_versions_on_update(
        self,
        session: AsyncSession,
        checkout: Checkout,
        checkout_update: CheckoutUpdate | CheckoutUpdatePublic | CheckoutConfirm,
    ) -> Checkout:
        """Swap the checkout's product for its version on the meter versions of
        the customer, once we know who the customer is."""
        # Only versioned catalogs have meter versions. Upgrading a subscription
        # moves it to the current version, like a product change.
        if (
            not has_product_checkout(checkout)
            or not checkout.organization.is_catalog_versioning_enabled
            or checkout.subscription is not None
        ):
            return checkout
        checkout_product = next(
            checkout_product
            for checkout_product in checkout.checkout_products
            if checkout_product.product_id == checkout.product_id
        )
        if checkout_product.ad_hoc_prices:
            return checkout

        repository = ProductRepository.from_session(session)
        requested = checkout.product
        if not requested.is_current:
            versions = await repository.get_other_published_versions(
                requested, options=repository.get_eager_options()
            )
            if versions and versions[0].is_current:
                requested = versions[0]

        customer_id = checkout.customer_id
        if customer_id is None and checkout.customer_email is not None:
            customer_id = await self._get_customer_id_on_previous_meter_versions(
                session, checkout.organization.id, checkout.customer_email
            )
        version: Product | None = requested
        if customer_id is not None:
            version = await product_service.resolve_meter_versions(
                session,
                requested,
                customer_id,
                options=repository.get_eager_options(),
            )
        if version is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_id"),
                        "msg": (
                            "No version of this product uses the meter versions "
                            "of the customer."
                        ),
                        "input": checkout.product.id,
                    }
                ]
            )
        if version.id == checkout.product.id:
            return checkout
        # The customer must see the price of the version they pay for.
        if isinstance(checkout_update, CheckoutConfirmBase):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "customer_email"),
                        "msg": (
                            "The price changed for this customer. "
                            "Review the checkout before paying."
                        ),
                        "input": checkout.customer_email,
                    }
                ]
            )

        try:
            currency_prices = PriceSet.from_product(version, checkout.currency)
        except NoPricesForCurrencies as e:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "product_id"),
                        "msg": "Product is not available in the checkout currency.",
                        "input": checkout.product.id,
                    }
                ]
            ) from e
        custom_amount = (
            checkout.amount if is_custom_price(checkout.product_price) else None
        )
        checkout_product.product = version
        checkout.product = version
        checkout = await self._update_price(
            checkout, checkout_update, currency_prices, custom_amount=custom_amount
        )
        if checkout.discount is not None and not checkout.discount.is_applicable(
            version, checkout.currency
        ):
            checkout.discount = None
        return checkout

    def _validate_seat_limits(
        self,
        price: SeatPrice | None,
        seats: int,
        loc: tuple[str, ...] = ("body", "seats"),
        *,
        checkout_min_seats: int | None = None,
        checkout_max_seats: int | None = None,
    ) -> None:
        """Validate that a seat count is within the min/max bounds for a seat-based price."""
        if price is None:
            return

        minimum_seats = price.get_minimum_seats()
        maximum_seats = price.get_maximum_seats()

        # Narrow the effective range with checkout-level constraints
        if checkout_min_seats is not None:
            minimum_seats = max(minimum_seats, checkout_min_seats)
        if checkout_max_seats is not None:
            if maximum_seats is not None:
                maximum_seats = min(maximum_seats, checkout_max_seats)
            else:
                maximum_seats = checkout_max_seats

        if seats < minimum_seats:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "greater_than_equal",
                        "loc": loc,
                        "msg": f"Minimum {minimum_seats} seats required.",
                        "input": seats,
                        "ctx": {"ge": minimum_seats},
                    }
                ]
            )

        if maximum_seats is not None and seats > maximum_seats:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "less_than_equal",
                        "loc": loc,
                        "msg": f"Maximum {maximum_seats} seats allowed.",
                        "input": seats,
                        "ctx": {"le": maximum_seats},
                    }
                ]
            )

    def _validate_checkout_seat_constraints(
        self,
        price: SeatPrice | None,
        min_seats: int | None,
        max_seats: int | None,
    ) -> None:
        """Validate min_seats/max_seats against the price's tier bounds."""
        if min_seats is None and max_seats is None:
            return

        if price is None:
            fields: list[ValidationError] = []
            if min_seats is not None:
                fields.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "min_seats"),
                        "msg": "min_seats can only be set for seat-based pricing.",
                        "input": min_seats,
                    }
                )
            if max_seats is not None:
                fields.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "max_seats"),
                        "msg": "max_seats can only be set for seat-based pricing.",
                        "input": max_seats,
                    }
                )
            raise PolarRequestValidationError(fields)

        tier_minimum = price.get_minimum_seats()
        tier_maximum = price.get_maximum_seats()

        if min_seats is not None and min_seats < tier_minimum:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "greater_than_equal",
                        "loc": ("body", "min_seats"),
                        "msg": f"min_seats must be at least {tier_minimum}.",
                        "input": min_seats,
                        "ctx": {"ge": tier_minimum},
                    }
                ]
            )

        if (
            tier_maximum is not None
            and max_seats is not None
            and max_seats > tier_maximum
        ):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "less_than_equal",
                        "loc": ("body", "max_seats"),
                        "msg": f"max_seats must be at most {tier_maximum}.",
                        "input": max_seats,
                        "ctx": {"le": tier_maximum},
                    }
                ]
            )

    def _validate_checkout_unit_constraints(
        self,
        price: UnitPrice | None,
        min_units: int | None,
        max_units: int | None,
    ) -> None:
        """Validate min_units/max_units against the price's bounds."""
        if min_units is None and max_units is None:
            return

        if price is None:
            fields: list[ValidationError] = []
            if min_units is not None:
                fields.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "min_units"),
                        "msg": "min_units can only be set for unit-based pricing.",
                        "input": min_units,
                    }
                )
            if max_units is not None:
                fields.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "max_units"),
                        "msg": "max_units can only be set for unit-based pricing.",
                        "input": max_units,
                    }
                )
            raise PolarRequestValidationError(fields)

        price_minimum = price.get_minimum_purchasable_units()
        price_maximum = price.get_maximum_units()

        if min_units is not None and min_units < price_minimum:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "greater_than_equal",
                        "loc": ("body", "min_units"),
                        "msg": f"min_units must be at least {price_minimum}.",
                        "input": min_units,
                        "ctx": {"ge": price_minimum},
                    }
                ]
            )

        if (
            price_maximum is not None
            and max_units is not None
            and max_units > price_maximum
        ):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "less_than_equal",
                        "loc": ("body", "max_units"),
                        "msg": f"max_units must be at most {price_maximum}.",
                        "input": max_units,
                        "ctx": {"le": price_maximum},
                    }
                ]
            )

    def _get_required_confirm_fields(
        self, checkout: Checkout, checkout_confirm: CheckoutConfirm
    ) -> set[tuple[str, ...]]:
        fields: set[tuple[str, ...]] = set()
        # Email is not required when the customer is already identified
        if checkout.customer_id is None:
            fields.add(("customer_email",))
        # A trial only converts for a customer with a complete billing address
        if checkout.is_payment_form_required or (
            checkout.trial_end is not None
            and isinstance(checkout_confirm, CheckoutConfirmSharedPaymentToken)
        ):
            fields.update({("customer_billing_address",)})
            for (
                address_field,
                required,
            ) in checkout.customer_billing_address_fields.items():
                if required:
                    fields.add(("customer_billing_address", address_field))
        if checkout.is_business_customer:
            fields.update({("customer_billing_name",), ("customer_billing_address",)})
        return fields

    @contextlib.asynccontextmanager
    async def _create_or_update_customer(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Anonymous],
        checkout: Checkout,
    ) -> AsyncGenerator[tuple[Customer, bool]]:
        repository = CustomerRepository.from_session(session)

        created = False
        customer = checkout.customer
        generate_customer_session = True

        if customer is not None and customer.is_deleted:
            raise CheckoutCustomerDeleted(checkout)

        if customer is None:
            assert checkout.customer_email is not None
            customer = await repository.get_by_email_and_organization(
                checkout.customer_email, checkout.organization.id
            )
            if customer is None and checkout.external_customer_id is not None:
                existing = await repository.get_by_external_id_and_organization(
                    checkout.external_customer_id,
                    checkout.organization.id,
                )
                if existing is not None:
                    raise CheckoutCustomerExternalIdMismatch()
            if customer is None:
                customer = Customer(
                    external_id=checkout.external_customer_id,
                    email=checkout.customer_email,
                    email_verified=False,
                    stripe_customer_id=None,
                    organization=checkout.organization,
                    user_metadata={},
                )
                created = True
            else:
                # Don't automatically create a session for customer associated by email.
                # Could be a malicious user trying to take over an existing customer's account by using their email
                generate_customer_session = False

        stripe_customer_id = customer.stripe_customer_id
        customer_name = checkout.customer_billing_name or checkout.customer_name
        if stripe_customer_id is None:
            create_params: CustomerCreateParams = {}
            if customer.email is not None:
                create_params["email"] = customer.email
            if customer_name is not None:
                create_params["name"] = customer_name
            stripe_customer = await stripe_service.create_customer(**create_params)
            stripe_customer_id = stripe_customer.id
        else:
            update_params: CustomerModifyParams = {}
            if customer.email is not None:
                update_params["email"] = customer.email
            if customer_name is not None:
                update_params["name"] = customer_name
            await stripe_service.update_customer(stripe_customer_id, **update_params)

        # Populate customer.name when it's not already set, even for existing
        # customers (linked via customer_id or matched by email). We only avoid
        # *overwriting* an existing name: checkout.customer_name may be the
        # cardholder name on a wallet/payment method — e.g. a CFO or office
        # manager paying on behalf of a company customer — and must not clobber
        # the company's name. But an existing customer with no name at all
        # (e.g. created through the API without one) should still get an initial
        # value so invoices can be generated.
        name_populated = customer.name is None and customer_name is not None
        if name_populated:
            customer.name = customer_name
        if checkout.customer_billing_name is not None:
            customer.billing_name = checkout.customer_billing_name
        if checkout.customer_billing_address is not None:
            customer.billing_address = checkout.customer_billing_address
        if checkout.customer_tax_id is not None:
            customer.tax_id = checkout.customer_tax_id
        if checkout.locale is not None:
            customer.locale = checkout.locale

        customer.stripe_customer_id = stripe_customer_id
        customer.user_metadata = {
            **customer.user_metadata,
            **checkout.customer_metadata,
        }

        if created:
            async with repository.create_context(customer, flush=True) as customer:
                await member_service.create_owner_member(
                    session, customer, checkout.organization
                )
                yield customer, generate_customer_session
        else:
            customer = await repository.update(customer, flush=True)
            if name_populated:
                await member_service.sync_owner(session, customer)
            yield customer, generate_customer_session

    async def _after_checkout_created(
        self, session: AsyncSession, checkout: Checkout
    ) -> None:
        CHECKOUT_CREATED_TOTAL.inc()

        metadata = CheckoutCreatedMetadata(
            checkout_id=str(checkout.id),
            checkout_status=checkout.status,
        )
        if checkout.product_id:
            metadata["product_id"] = str(checkout.product_id)
        await event_service.create_event(
            session,
            build_checkout_event(
                SystemEvent.checkout_created,
                checkout.organization,
                metadata,
            ),
        )
        await webhook_service.send(
            session, checkout.organization, WebhookEventType.checkout_created, checkout
        )

    async def _after_checkout_updated(
        self, session: AsyncSession, checkout: Checkout
    ) -> None:
        await publish_checkout_event(
            checkout.client_secret, CheckoutEvent.updated, {"status": checkout.status}
        )
        events = await webhook_service.send(
            session, checkout.organization, WebhookEventType.checkout_updated, checkout
        )
        if not any(
            event.webhook_endpoint.organization_id is not None for event in events
        ):
            await publish_checkout_event(
                checkout.client_secret,
                CheckoutEvent.webhook_event_delivered,
                {"status": checkout.status},
            )

    async def send_expiration_events(
        self, session: AsyncSession, checkout: Checkout
    ) -> None:
        await publish_checkout_event(
            checkout.client_secret, CheckoutEvent.updated, {"status": checkout.status}
        )
        await webhook_service.send(
            session, checkout.organization, WebhookEventType.checkout_expired, checkout
        )

    async def _eager_load_product(
        self, session: AsyncSession, product: Product
    ) -> Product:
        await session.refresh(
            product,
            {"organization", "prices", "product_medias", "attached_custom_fields"},
        )
        return product


checkout = CheckoutService()
