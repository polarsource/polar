from datetime import UTC, datetime
from typing import Any

import pytest
import stripe as stripe_lib
from pytest_mock import MockerFixture

from polar.enums import TaxBehavior
from polar.merchant_migration.adapters.stripe import (
    CANCELLATION_COMMENT_PREFIX,
    StripeAdapter,
    StripeMissingScope,
)
from polar.merchant_migration.canonical import (
    CanonicalCustomer,
    CanonicalDiscount,
    CanonicalDiscountDuration,
    CanonicalDiscountType,
    CanonicalPaymentMethod,
    CanonicalPaymentMethodType,
    CanonicalPricingScheme,
    CanonicalProduct,
    CanonicalSubscription,
    CanonicalSubscriptionStatus,
)
from polar.tax.tax_id import TaxIDFormat


def _adapter(mocker: MockerFixture) -> tuple[StripeAdapter, Any]:
    adapter = StripeAdapter("rk_test")
    client: Any = mocker.MagicMock()
    client.v1.invoice_items.list_async = mocker.AsyncMock(
        return_value=mocker.MagicMock(data=[], has_more=False)
    )
    adapter._client = client
    return adapter, client


def _pending_invoice_item(
    *, customer: str = "cus_1", subscription: str | None = None
) -> stripe_lib.InvoiceItem:
    return stripe_lib.InvoiceItem.construct_from(
        {
            "id": "ii_1",
            "customer": customer,
            "parent": {
                "type": "subscription_details",
                "subscription_details": {"subscription": subscription},
            }
            if subscription is not None
            else None,
        },
        None,
    )


def _all_scopes_present(mocker: MockerFixture, client: Any) -> None:
    for resource in (
        "customers",
        "products",
        "prices",
        "subscriptions",
        "subscription_schedules",
        "invoices",
        "payment_methods",
        "coupons",
        "promotion_codes",
    ):
        getattr(client.v1, resource).list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(data=[])
        )
    # The write probe hits a non-existent subscription: with the permission it
    # fails "no such subscription", which is not a PermissionError.
    client.v1.subscriptions.cancel_async = mocker.AsyncMock(
        side_effect=stripe_lib.InvalidRequestError("no such subscription", "id")
    )
    client.v1.accounts.retrieve_current_async = mocker.AsyncMock(
        return_value=mocker.MagicMock(id="acct_123", country="US")
    )


@pytest.mark.anyio
class TestVerifyScopes:
    async def test_all_scopes_present(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        _all_scopes_present(mocker, client)

        assert await adapter.verify_scopes() == []

    async def test_missing_read_scope_reported(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        _all_scopes_present(mocker, client)
        client.v1.prices.list_async = mocker.AsyncMock(
            side_effect=stripe_lib.PermissionError("missing price scope")
        )

        assert await adapter.verify_scopes() == ["Prices"]

    @pytest.mark.parametrize(
        ("resource", "label"),
        [
            ("subscription_schedules", "Subscriptions"),
            ("invoices", "Invoices"),
        ],
    )
    async def test_missing_expanded_object_scope_reported(
        self, mocker: MockerFixture, resource: str, label: str
    ) -> None:
        adapter, client = _adapter(mocker)
        _all_scopes_present(mocker, client)
        getattr(client.v1, resource).list_async = mocker.AsyncMock(
            side_effect=stripe_lib.PermissionError(f"missing {resource} scope")
        )

        assert await adapter.verify_scopes() == [label]

    async def test_missing_write_scope_reported(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        _all_scopes_present(mocker, client)
        client.v1.subscriptions.cancel_async = mocker.AsyncMock(
            side_effect=stripe_lib.PermissionError("missing write scope")
        )

        assert await adapter.verify_scopes() == ["Subscriptions (write)"]

    async def test_missing_account_read_scope_reported(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        _all_scopes_present(mocker, client)
        client.v1.accounts.retrieve_current_async = mocker.AsyncMock(
            side_effect=stripe_lib.PermissionError("missing account scope")
        )

        assert await adapter.verify_scopes() == ["Accounts"]

    async def test_missing_subscriptions_read_reported_once(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        _all_scopes_present(mocker, client)
        for resource in ("subscriptions", "subscription_schedules"):
            getattr(client.v1, resource).list_async = mocker.AsyncMock(
                side_effect=stripe_lib.PermissionError(f"missing {resource} scope")
            )

        assert await adapter.verify_scopes() == ["Subscriptions"]

    async def test_account_probe_caches_for_get_account_id(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        _all_scopes_present(mocker, client)

        assert await adapter.verify_scopes() == []
        assert await adapter.get_account_id() == "acct_123"
        client.v1.accounts.retrieve_current_async.assert_awaited_once()

    async def test_invalid_key_raises(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        _all_scopes_present(mocker, client)
        client.v1.customers.list_async = mocker.AsyncMock(
            side_effect=stripe_lib.AuthenticationError("bad key")
        )

        with pytest.raises(stripe_lib.AuthenticationError):
            await adapter.verify_scopes()

    async def test_transient_error_propagates(self, mocker: MockerFixture) -> None:
        # A non-permission error must NOT be swallowed as "scope granted" — it
        # propagates so the caller fails closed instead of accepting the key.
        adapter, client = _adapter(mocker)
        _all_scopes_present(mocker, client)
        client.v1.prices.list_async = mocker.AsyncMock(
            side_effect=stripe_lib.RateLimitError("rate limited")
        )

        with pytest.raises(stripe_lib.StripeError):
            await adapter.verify_scopes()


@pytest.mark.anyio
class TestGetAccountId:
    async def test_returns_account_id(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        client.v1.accounts.retrieve_current_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(id="acct_123")
        )

        assert await adapter.get_account_id() == "acct_123"

    async def test_scope_gap_returns_none(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        client.v1.accounts.retrieve_current_async = mocker.AsyncMock(
            side_effect=stripe_lib.PermissionError("missing scope")
        )

        assert await adapter.get_account_id() is None

    async def test_account_is_read_once(self, mocker: MockerFixture) -> None:
        # Creating a migration needs both the id and the country; one read serves
        # both.
        adapter, client = _adapter(mocker)
        client.v1.accounts.retrieve_current_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(id="acct_123", country="US")
        )
        client.v1.accounts.list_async = mocker.AsyncMock(
            side_effect=stripe_lib.PermissionError("not a platform")
        )

        assert (await adapter.get_source_account()).country == "US"
        assert await adapter.get_account_id() == "acct_123"

        client.v1.accounts.retrieve_current_async.assert_awaited_once()

    async def test_failed_read_is_not_cached(self, mocker: MockerFixture) -> None:
        # A rate limit on the first read must not cost the account id for the
        # rest of the adapter's life.
        adapter, client = _adapter(mocker)
        client.v1.accounts.retrieve_current_async = mocker.AsyncMock(
            side_effect=[
                stripe_lib.RateLimitError("rate limited"),
                mocker.MagicMock(id="acct_123"),
            ]
        )

        assert await adapter.get_account_id() is None
        assert await adapter.get_account_id() == "acct_123"


@pytest.mark.anyio
class TestGetSourceAccount:
    async def test_platform_with_connected_accounts_is_flagged(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.accounts.retrieve_current_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(country="US")
        )
        client.v1.accounts.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(data=[mocker.MagicMock(id="acct_123")])
        )

        account = await adapter.get_source_account()

        assert account.has_connected_accounts is True

    async def test_empty_account_list_is_not_flagged(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.accounts.retrieve_current_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(country="US")
        )
        client.v1.accounts.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(data=[])
        )

        account = await adapter.get_source_account()

        assert account.has_connected_accounts is False
        assert account.country == "US"

    async def test_missing_connect_scope_is_not_flagged(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.accounts.retrieve_current_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(country="US")
        )
        client.v1.accounts.list_async = mocker.AsyncMock(
            side_effect=stripe_lib.PermissionError("no connect access")
        )

        account = await adapter.get_source_account()

        assert account.has_connected_accounts is False
        assert account.country == "US"

    async def test_scope_gap_is_tolerated(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        client.v1.accounts.retrieve_current_async = mocker.AsyncMock(
            side_effect=stripe_lib.PermissionError("missing scope")
        )
        client.v1.accounts.list_async = mocker.AsyncMock(
            side_effect=stripe_lib.PermissionError("missing scope")
        )

        account = await adapter.get_source_account()

        assert account.country is None
        assert account.has_connected_accounts is False


def _stripe_subscription(
    *,
    id: str = "sub_1",
    status: str = "active",
    cancel_at_period_end: bool = False,
    trial_end: int | None = None,
    billing_cycle_anchor: int | None = 1_700_000_000,
    cancellation_comment: str | None = None,
    cancellation_feedback: str | None = None,
    canceled_at: int | None = None,
    currency: str = "usd",
    items: list[dict[str, Any]] | None = None,
    payment_method: dict[str, Any] | None = None,
    automatic_tax: dict[str, Any] | None = None,
    default_tax_rates: list[dict[str, Any]] | None = None,
    item_tax_rates: list[dict[str, Any]] | None = None,
    price_tax_behavior: str | None = None,
    customer: str | dict[str, Any] = "cus_1",
    managed_payments: dict[str, Any] | None = None,
) -> stripe_lib.Subscription:
    price: dict[str, Any] = {"id": "price_1", "currency": "usd"}
    if price_tax_behavior is not None:
        price["tax_behavior"] = price_tax_behavior
    return stripe_lib.Subscription.construct_from(
        {
            "id": id,
            "customer": customer,
            "currency": currency,
            "automatic_tax": automatic_tax,
            "status": status,
            "collection_method": "charge_automatically",
            "cancel_at_period_end": cancel_at_period_end,
            "cancel_at": None,
            "canceled_at": canceled_at,
            "pause_collection": None,
            "managed_payments": managed_payments,
            "trial_end": trial_end,
            "billing_cycle_anchor": billing_cycle_anchor,
            "default_payment_method": payment_method,
            "default_tax_rates": default_tax_rates or [],
            "discounts": [],
            "cancellation_details": (
                {"comment": cancellation_comment, "feedback": cancellation_feedback}
                if cancellation_comment or cancellation_feedback
                else None
            ),
            "items": {
                "data": items
                if items is not None
                else [
                    {
                        "price": price,
                        "quantity": 1,
                        "tax_rates": item_tax_rates or [],
                        "current_period_start": 1_700_000_000,
                        "current_period_end": 1_702_000_000,
                    }
                ]
            },
        },
        None,
    )


def _stripe_discount(
    coupon_id: str,
    *,
    id: str = "di_1",
    start: int = 1_700_000_000,
) -> dict[str, Any]:
    return {
        "id": id,
        "object": "discount",
        "start": start,
        "source": {"type": "coupon", "coupon": coupon_id},
    }


def _stripe_item(
    *,
    price_id: str = "price_1",
    product_id: str = "prod_1",
    discounts: list[dict[str, Any] | str] | None = None,
    quantity: int = 1,
    price_tax_behavior: str | None = None,
    interval: str = "month",
    transform_quantity: dict[str, Any] | None = None,
    tax_rates: list[dict[str, Any]] | None = None,
    billing_scheme: str = "per_unit",
) -> dict[str, Any]:
    price: dict[str, Any] = {
        "id": price_id,
        "currency": "usd",
        "product": product_id,
        "unit_amount": 1000 if billing_scheme == "per_unit" else None,
        "billing_scheme": billing_scheme,
        "recurring": {
            "interval": interval,
            "interval_count": 1,
            "usage_type": "licensed",
        },
        "tax_behavior": price_tax_behavior,
        "transform_quantity": transform_quantity,
    }
    return {
        "price": price,
        "quantity": quantity,
        "tax_rates": tax_rates or [],
        "current_period_start": 1_700_000_000,
        "current_period_end": 1_702_000_000,
        "discounts": discounts or [],
    }


def _coupon_restricted_to(
    products: list[str] | None,
) -> stripe_lib.Coupon:
    data: dict[str, Any] = {"id": "coupon_cust", "object": "coupon"}
    if products is not None:
        data["applies_to"] = {"products": products}
    return stripe_lib.Coupon.construct_from(data, None)


async def _extracted_subscription(
    mocker: MockerFixture,
    subscription: stripe_lib.Subscription,
    *,
    coupon: stripe_lib.Coupon | None = None,
) -> CanonicalSubscription:
    adapter, client = _adapter(mocker)
    client.v1.subscriptions.list_async = mocker.AsyncMock(
        return_value=mocker.MagicMock(data=[subscription], has_more=False)
    )
    if coupon is not None:
        client.v1.coupons.retrieve_async = mocker.AsyncMock(return_value=coupon)
    page = await adapter.extract_page({"phase": "subscriptions"})
    record = page.records[0]
    assert isinstance(record, CanonicalSubscription)
    return record


def _stripe_price(
    *,
    id: str = "price_1",
    currency: str = "usd",
    unit_amount: int | None = 1000,
    currency_options: dict[str, Any] | None = None,
    product_id: str = "prod_1",
    product_active: bool = True,
    price_active: bool = True,
    product_name: str = "Pro",
    transform_quantity: dict[str, Any] | None = None,
    default_price: str | None = None,
    created: int | None = None,
) -> stripe_lib.Price:
    price: dict[str, Any] = {
        "transform_quantity": transform_quantity,
        "id": id,
        "object": "price",
        "active": price_active,
        "currency": currency,
        "unit_amount": unit_amount,
        "billing_scheme": "per_unit",
        "created": created,
        "recurring": {
            "interval": "month",
            "interval_count": 1,
            "usage_type": "licensed",
        },
        "product": {
            "id": product_id,
            "object": "product",
            "active": product_active,
            "name": product_name,
            "default_price": default_price,
        },
    }
    if currency_options is not None:
        price["currency_options"] = currency_options
    return stripe_lib.Price.construct_from(price, None)


def _listed_prices(
    mocker: MockerFixture,
    client: Any,
    *prices: stripe_lib.Price,
    has_more: bool = False,
) -> None:
    async def list_async(*, params: dict[str, Any]) -> Any:
        active = params.get("active", True)
        matching = [
            price for price in prices if bool(getattr(price, "active", None)) is active
        ]
        return mocker.MagicMock(data=matching, has_more=has_more)

    client.v1.prices.list_async = mocker.AsyncMock(side_effect=list_async)


_PRICE_PHASES = frozenset({"prices", "inactive_prices"})


async def _extracted_products(adapter: StripeAdapter) -> list[CanonicalProduct]:
    products: list[CanonicalProduct] = []
    cursor: dict[str, Any] | None = None
    while True:
        page = await adapter.extract_page(cursor)
        products.extend(
            record for record in page.records if isinstance(record, CanonicalProduct)
        )
        cursor = page.next_cursor
        if cursor is None or cursor.get("phase") not in _PRICE_PHASES:
            return products


@pytest.mark.anyio
class TestExtractProducts:
    async def test_single_currency_price_keeps_the_source_id(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        _listed_prices(mocker, client, _stripe_price())

        products = await _extracted_products(adapter)

        assert len(products) == 1
        price = products[0].prices[0]
        assert (price.source_id, price.currency, price.amount) == (
            "price_1",
            "usd",
            1000,
        )
        assert price.pricing_scheme == CanonicalPricingScheme.fixed

    @pytest.mark.parametrize(
        ("rounding", "expected"),
        [
            ("down", CanonicalPricingScheme.package),
            ("up", CanonicalPricingScheme.fixed),
        ],
    )
    async def test_package_rounding_selects_the_scheme(
        self, mocker: MockerFixture, rounding: str, expected: CanonicalPricingScheme
    ) -> None:
        adapter, client = _adapter(mocker)
        _listed_prices(
            mocker,
            client,
            _stripe_price(transform_quantity={"divide_by": 10, "round": rounding}),
        )

        products = await _extracted_products(adapter)

        assert products[0].prices[0].pricing_scheme == expected

    async def test_multi_currency_price_yields_one_price_per_currency(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        _listed_prices(
            mocker,
            client,
            _stripe_price(
                currency="eur",
                unit_amount=900,
                currency_options={
                    "eur": {"unit_amount": 900},
                    "usd": {"unit_amount": 1000},
                },
            ),
        )

        products = await _extracted_products(adapter)

        assert len(products) == 1
        assert [
            (price.source_id, price.currency, price.amount)
            for price in products[0].prices
        ] == [("price_1", "eur", 900), ("price_1", "usd", 1000)]

    async def test_only_maps_configured_currency_options(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        _listed_prices(
            mocker,
            client,
            _stripe_price(
                currency="eur",
                unit_amount=900,
                currency_options={
                    "eur": {"unit_amount": 900},
                    "gbp": {"unit_amount": 800},
                },
            ),
        )

        products = await _extracted_products(adapter)

        assert {price.currency for price in products[0].prices} == {"eur", "gbp"}

    async def test_currency_options_are_expanded(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        _listed_prices(mocker, client)

        await _extracted_products(adapter)

        _, kwargs = client.v1.prices.list_async.call_args
        assert "data.currency_options" in kwargs["params"]["expand"]

    async def test_page_cursor_resumes_after_last_price(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        _listed_prices(
            mocker,
            client,
            _stripe_price(id="price_2"),
            has_more=True,
        )

        page = await adapter.extract_page(
            {"phase": "prices", "starting_after": "price_1"}
        )

        assert page.next_cursor == {
            "phase": "prices",
            "starting_after": "price_2",
        }
        client.v1.prices.list_async.assert_awaited_once_with(
            params={
                "limit": 100,
                "expand": ["data.product", "data.currency_options"],
                "active": True,
                "starting_after": "price_1",
            }
        )

    async def test_last_active_price_page_advances_to_inactive_prices(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        _listed_prices(mocker, client, _stripe_price())

        page = await adapter.extract_page()

        assert page.next_cursor == {
            "phase": "inactive_prices",
            "starting_after": None,
        }

    async def test_last_inactive_price_page_advances_to_coupons(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        _listed_prices(
            mocker,
            client,
            _stripe_price(id="price_archived", price_active=False),
        )

        page = await adapter.extract_page({"phase": "inactive_prices"})

        assert page.next_cursor == {
            "phase": "coupons",
            "starting_after": None,
        }
        client.v1.prices.list_async.assert_awaited_once_with(
            params={
                "limit": 100,
                "expand": ["data.product", "data.currency_options"],
                "active": False,
            }
        )

    async def test_archived_catalog_product_is_extracted(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        _listed_prices(
            mocker,
            client,
            _stripe_price(
                id="price_archived",
                product_id="prod_archived",
                product_active=False,
                price_active=False,
                product_name="Legacy",
                currency_options={"eur": {"unit_amount": 900}},
            ),
        )

        products = await _extracted_products(adapter)

        assert len(products) == 1
        assert products[0].product_source_id == "prod_archived"
        assert products[0].source_id == "prod_archived:month:1"
        assert products[0].archived is True
        assert products[0].name == "Legacy"
        assert {(p.source_id, p.currency, p.amount) for p in products[0].prices} == {
            ("price_archived", "usd", 1000),
            ("price_archived", "eur", 900),
        }

    async def test_archived_price_on_live_product_joins_its_product(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        _listed_prices(
            mocker,
            client,
            _stripe_price(),
            _stripe_price(id="price_archived", price_active=False, unit_amount=500),
        )

        products = await _extracted_products(adapter)

        assert [product.source_id for product in products] == [
            "prod_1:month:1",
            "prod_1:month:1",
        ]
        assert all(product.archived is False for product in products)
        assert {
            (price.source_id, price.amount, price.active)
            for product in products
            for price in product.prices
        } == {("price_1", 1000, True), ("price_archived", 500, False)}

    async def test_prices_carry_the_product_default_and_their_creation(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        _listed_prices(
            mocker,
            client,
            _stripe_price(
                id="price_new", default_price="price_new", created=1767225600
            ),
            _stripe_price(id="price_old", default_price="price_new", unit_amount=500),
        )

        [product] = await _extracted_products(adapter)

        by_id = {price.source_id: price for price in product.prices}
        assert by_id["price_new"].is_default is True
        assert by_id["price_new"].created_at == datetime(2026, 1, 1, tzinfo=UTC)
        assert by_id["price_old"].is_default is False
        assert by_id["price_old"].created_at is None

    async def test_deleted_catalog_product_is_not_extracted(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        price = _stripe_price(product_id="prod_deleted")
        price["product"]["deleted"] = True
        _listed_prices(mocker, client, price)

        products = await _extracted_products(adapter)

        assert products == []


def _customer_with_tax_ids(
    *tax_ids: dict[str, Any],
    country: str | None = None,
    tax_exempt: str = "none",
) -> stripe_lib.Customer:
    payload: dict[str, Any] = {
        "id": "cus_1",
        "email": "a@example.com",
        "name": "A",
        "tax_exempt": tax_exempt,
        "tax_ids": {
            "object": "list",
            "data": list(tax_ids),
            "has_more": False,
        },
    }
    if country is not None:
        payload["address"] = {"country": country}
    return stripe_lib.Customer.construct_from(payload, None)


_EIN = {
    "id": "txi_ein",
    "object": "tax_id",
    "type": "us_ein",
    "value": "12-3456789",
}
_EU_VAT = {
    "id": "txi_vat",
    "object": "tax_id",
    "type": "eu_vat",
    "value": "FR61954506077",
}


class TestMapTaxId:
    def test_country_match_prefers_map_order_over_eu_vat(self) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(
            _customer_with_tax_ids(_EIN, _EU_VAT, country="US")
        )

        assert mapped.tax_id == ("12-3456789", TaxIDFormat.us_ein)

    def test_country_match_picks_eu_vat_for_eu_address(self) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(
            _customer_with_tax_ids(_EIN, _EU_VAT, country="FR")
        )

        assert mapped.tax_id == ("FR61954506077", TaxIDFormat.eu_vat)

    def test_known_country_no_matching_type_is_none(self) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(
            _customer_with_tax_ids(_EIN, country="FR")
        )

        assert mapped.tax_id is None
        assert mapped.tax_id_dropped is True

    def test_missing_country_prefers_eu_vat(self) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(
            _customer_with_tax_ids(_EIN, _EU_VAT)
        )

        assert mapped.country is None
        assert mapped.tax_id == ("FR61954506077", TaxIDFormat.eu_vat)

    def test_unknown_country_prefers_eu_vat(self) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(
            _customer_with_tax_ids(_EIN, _EU_VAT, country="ZZ")
        )

        assert mapped.tax_id == ("FR61954506077", TaxIDFormat.eu_vat)

    def test_missing_country_without_eu_vat_is_none(self) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(_customer_with_tax_ids(_EIN))

        assert mapped.country is None
        assert mapped.tax_id is None

    def test_skips_unknown_type_for_matching_country(self) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(
            _customer_with_tax_ids(
                {
                    "id": "txi_unknown",
                    "object": "tax_id",
                    "type": "not_a_tax_id",
                    "value": "XX123",
                },
                {
                    "id": "txi_gb",
                    "object": "tax_id",
                    "type": "gb_vat",
                    "value": "GB123456789",
                },
                country="GB",
            )
        )

        assert mapped.tax_id == ("GB123456789", TaxIDFormat.gb_vat)

    def test_ca_map_order_prefers_qst_over_bn(self) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(
            _customer_with_tax_ids(
                {
                    "id": "txi_bn",
                    "object": "tax_id",
                    "type": "ca_bn",
                    "value": "123456789",
                },
                {
                    "id": "txi_qst",
                    "object": "tax_id",
                    "type": "ca_qst",
                    "value": "1234567890TQ1234",
                },
                country="CA",
            )
        )

        assert mapped.tax_id == ("1234567890TQ1234", TaxIDFormat.ca_qst)

    def test_lowercase_country_still_matches_map(self) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(
            _customer_with_tax_ids(_EIN, _EU_VAT, country="us")
        )

        assert mapped.country == "us"
        assert mapped.tax_id == ("12-3456789", TaxIDFormat.us_ein)

    def test_mapped_tax_id_is_not_dropped(self) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(
            _customer_with_tax_ids(_EU_VAT, country="FR", tax_exempt="reverse")
        )

        assert mapped.tax_id_dropped is False

    def test_no_tax_id_is_not_dropped(self) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(
            _customer_with_tax_ids(country="FR")
        )

        assert mapped.tax_id_dropped is False

    def test_reverse_charge_without_tax_id_is_dropped(self) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(
            _customer_with_tax_ids(country="FR", tax_exempt="reverse")
        )

        assert mapped.tax_id is None
        assert mapped.tax_id_dropped is True


@pytest.mark.anyio
class TestExtractPages:
    async def test_customer_page_resumes_and_advances_to_subscriptions(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        customer = stripe_lib.Customer.construct_from(
            {
                "id": "cus_2",
                "email": "customer@example.com",
                "name": "Customer",
                "address": {"country": "US"},
            },
            None,
        )
        client.v1.customers.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(data=[customer], has_more=False)
        )

        page = await adapter.extract_page(
            {"phase": "customers", "starting_after": "cus_1"}
        )

        assert [record.source_id for record in page.records] == ["cus_2"]
        assert page.next_cursor == {
            "phase": "subscriptions",
            "starting_after": None,
        }
        client.v1.customers.list_async.assert_awaited_once_with(
            params={
                "limit": 100,
                "expand": [
                    "data.invoice_settings.default_payment_method",
                    "data.tax_ids",
                ],
                "starting_after": "cus_1",
            }
        )

    async def test_copies_vat_id_onto_canonical_customer(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        customer = stripe_lib.Customer.construct_from(
            {
                "id": "cus_vat",
                "email": "b2b@example.com",
                "name": "B2B",
                "address": {"country": "FR"},
                "tax_ids": {
                    "object": "list",
                    "data": [
                        {
                            "id": "txi_1",
                            "object": "tax_id",
                            "type": "eu_vat",
                            "value": "FR61954506077",
                        }
                    ],
                    "has_more": False,
                },
            },
            None,
        )
        client.v1.customers.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(data=[customer], has_more=False)
        )

        page = await adapter.extract_page({"phase": "customers"})

        record = page.records[0]
        assert isinstance(record, CanonicalCustomer)
        assert record.tax_id == ("FR61954506077", TaxIDFormat.eu_vat)

    async def test_no_tax_ids_maps_to_none(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        customer = stripe_lib.Customer.construct_from(
            {
                "id": "cus_2",
                "email": "customer@example.com",
                "name": "Customer",
                "address": {"country": "US"},
            },
            None,
        )
        client.v1.customers.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(data=[customer], has_more=False)
        )

        page = await adapter.extract_page({"phase": "customers"})

        record = page.records[0]
        assert isinstance(record, CanonicalCustomer)
        assert record.tax_id is None

    async def test_skipped_subscription_still_advances_the_page_cursor(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        subscription = _stripe_subscription(id="sub_2", status="incomplete")
        client.v1.subscriptions.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(
                data=[subscription],
                has_more=True,
            )
        )

        page = await adapter.extract_page(
            {"phase": "subscriptions", "starting_after": "sub_1"}
        )

        assert page.records == []
        assert page.next_cursor == {
            "phase": "subscriptions",
            "starting_after": "sub_2",
        }

    async def test_import_page_leaves_the_latest_invoice_unread(
        self, mocker: MockerFixture
    ) -> None:
        stripe_subscription = _stripe_subscription()
        stripe_subscription["latest_invoice"] = "in_1"
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(data=[stripe_subscription], has_more=False)
        )

        page = await adapter.extract_page({"phase": "subscriptions"})

        [subscription] = [
            record
            for record in page.records
            if isinstance(record, CanonicalSubscription)
        ]
        assert subscription.latest_invoice_unpaid is False
        kwargs = client.v1.subscriptions.list_async.await_args.kwargs
        assert "data.latest_invoice" not in kwargs["params"]["expand"]

    @pytest.mark.parametrize(
        ("item", "expected"),
        [
            pytest.param(
                {"subscription": "sub_1"}, True, id="proration-on-this-subscription"
            ),
            pytest.param({}, True, id="customer-item-lands-on-any-subscription"),
            pytest.param(
                {"subscription": "sub_other"}, False, id="another-subscription"
            ),
            pytest.param({"customer": "cus_other"}, False, id="another-customer"),
        ],
    )
    async def test_flags_pending_invoice_items(
        self, mocker: MockerFixture, item: dict[str, Any], expected: bool
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(data=[_stripe_subscription()], has_more=False)
        )
        client.v1.invoice_items.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(
                data=[_pending_invoice_item(**item)], has_more=False
            )
        )

        page = await adapter.extract_page({"phase": "subscriptions"})

        [subscription] = page.records
        assert isinstance(subscription, CanonicalSubscription)
        assert subscription.has_pending_invoice_items is expected
        client.v1.invoice_items.list_async.assert_awaited_once_with(
            params={"pending": True, "limit": 100}
        )

    async def test_last_subscription_page_finishes_extraction(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(
                data=[_stripe_subscription()],
                has_more=False,
            )
        )

        page = await adapter.extract_page(
            {"phase": "subscriptions", "starting_after": None}
        )

        assert len(page.records) == 1
        assert page.next_cursor is None

    async def test_live_subscription_does_not_stage_a_catalog_product(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        subscription = _stripe_subscription(
            items=[
                {
                    "price": _stripe_price(),
                    "quantity": 1,
                    "current_period_start": 1_700_000_000,
                    "current_period_end": 1_702_000_000,
                }
            ]
        )
        client.v1.subscriptions.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(
                data=[subscription],
                has_more=False,
            )
        )

        page = await adapter.extract_page({"phase": "subscriptions"})

        assert [
            record for record in page.records if isinstance(record, CanonicalProduct)
        ] == []
        assert len(page.records) == 1
        assert isinstance(page.records[0], CanonicalSubscription)


def _stripe_coupon(
    *,
    id: str = "coupon_1",
    name: str = "Launch",
    percent_off: float | None = 10,
    amount_off: int | None = None,
    currency: str | None = None,
    duration: str = "forever",
    duration_in_months: int | None = None,
    max_redemptions: int | None = None,
    times_redeemed: int = 0,
    redeem_by: int | None = None,
    applies_to: dict[str, Any] | None = None,
) -> stripe_lib.Coupon:
    payload: dict[str, Any] = {
        "id": id,
        "name": name,
        "percent_off": percent_off,
        "amount_off": amount_off,
        "currency": currency,
        "duration": duration,
        "duration_in_months": duration_in_months,
        "max_redemptions": max_redemptions,
        "times_redeemed": times_redeemed,
        "redeem_by": redeem_by,
        "currency_options": None,
        "applies_to": applies_to,
    }
    return stripe_lib.Coupon.construct_from(payload, None)


def _stripe_promotion_code(
    *,
    id: str = "promo_1",
    code: str = "LAUNCH-10",
    coupon: stripe_lib.Coupon | None = None,
    active: bool = True,
    max_redemptions: int | None = None,
    times_redeemed: int = 0,
    expires_at: int | None = None,
    customer: str | None = None,
    first_time_transaction: bool = False,
    minimum_amount: int | None = None,
) -> stripe_lib.PromotionCode:
    return stripe_lib.PromotionCode.construct_from(
        {
            "id": id,
            "code": code,
            "active": active,
            "max_redemptions": max_redemptions,
            "times_redeemed": times_redeemed,
            "expires_at": expires_at,
            "customer": customer,
            "promotion": {"coupon": coupon or _stripe_coupon()},
            "restrictions": {
                "first_time_transaction": first_time_transaction,
                "minimum_amount": minimum_amount,
            },
        },
        None,
    )


@pytest.mark.anyio
class TestExtractCoupons:
    async def test_coupon_page_maps_remaining_and_advances(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.coupons.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(
                data=[
                    _stripe_coupon(),
                    _stripe_coupon(
                        id="coupon_exhausted", max_redemptions=10, times_redeemed=10
                    ),
                ],
                has_more=False,
            )
        )

        page = await adapter.extract_page({"phase": "coupons"})

        launch, exhausted = page.records
        assert isinstance(launch, CanonicalDiscount)
        assert launch.discount_type == CanonicalDiscountType.percentage
        assert launch.basis_points == 1000
        assert isinstance(exhausted, CanonicalDiscount)
        assert exhausted.max_redemptions == 0
        assert page.next_cursor == {
            "phase": "promotion_codes",
            "starting_after": None,
        }

    async def test_promotion_code_caps_remaining_and_advances(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.promotion_codes.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(
                data=[
                    _stripe_promotion_code(
                        code="LAUNCH-10",
                        coupon=_stripe_coupon(max_redemptions=100, times_redeemed=0),
                        max_redemptions=10,
                        times_redeemed=7,
                    )
                ],
                has_more=False,
            )
        )

        page = await adapter.extract_page({"phase": "promotion_codes"})

        discount = page.records[0]
        assert isinstance(discount, CanonicalDiscount)
        assert discount.source_id == "coupon_1"
        assert discount.code == "LAUNCH10"
        assert discount.max_redemptions == 3
        assert page.next_cursor == {
            "phase": "customers",
            "starting_after": None,
        }

    async def test_restricted_promotion_codes_are_not_staged(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.promotion_codes.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(
                data=[
                    _stripe_promotion_code(id="promo_customer", customer="cus_1"),
                    _stripe_promotion_code(
                        id="promo_first", first_time_transaction=True
                    ),
                    _stripe_promotion_code(id="promo_min", minimum_amount=1000),
                ],
                has_more=False,
            )
        )

        page = await adapter.extract_page({"phase": "promotion_codes"})

        assert page.records == []

    async def test_spent_promotion_code_is_staged_at_its_limit(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.promotion_codes.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(
                data=[
                    _stripe_promotion_code(
                        code="MIGRATIONS",
                        coupon=_stripe_coupon(
                            percent_off=100,
                            duration="repeating",
                            duration_in_months=6,
                            times_redeemed=1,
                        ),
                        active=False,
                        max_redemptions=1,
                        times_redeemed=1,
                    )
                ],
                has_more=False,
            )
        )

        page = await adapter.extract_page({"phase": "promotion_codes"})

        params = client.v1.promotion_codes.list_async.call_args.kwargs["params"]
        assert "active" not in params
        discount = page.records[0]
        assert isinstance(discount, CanonicalDiscount)
        assert discount.code == "MIGRATIONS"
        assert discount.max_redemptions == 0
        assert discount.duration == CanonicalDiscountDuration.repeating
        assert discount.duration_in_months == 6
        assert discount.ends_at is None

    async def test_spent_restricted_promotion_code_is_staged_at_its_limit(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.promotion_codes.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(
                data=[
                    _stripe_promotion_code(
                        id="promo_customer", customer="cus_1", active=False
                    ),
                    _stripe_promotion_code(
                        id="promo_first", first_time_transaction=True, active=False
                    ),
                ],
                has_more=False,
            )
        )

        page = await adapter.extract_page({"phase": "promotion_codes"})

        assert len(page.records) == 1
        discount = page.records[0]
        assert isinstance(discount, CanonicalDiscount)
        assert discount.code == "LAUNCH10"
        assert discount.max_redemptions == 0

    async def test_invalid_promotion_code_is_not_staged(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.promotion_codes.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(
                data=[
                    _stripe_promotion_code(
                        id="promo_short",
                        code="AB",
                        coupon=_stripe_coupon(max_redemptions=100),
                        max_redemptions=1,
                        expires_at=1_700_000_000,
                    ),
                    _stripe_promotion_code(
                        id="promo_ok",
                        code="LAUNCH-10",
                        coupon=_stripe_coupon(max_redemptions=100),
                        max_redemptions=10,
                    ),
                ],
                has_more=False,
            )
        )

        page = await adapter.extract_page({"phase": "promotion_codes"})

        assert len(page.records) == 1
        discount = page.records[0]
        assert isinstance(discount, CanonicalDiscount)
        assert discount.code == "LAUNCH10"
        assert discount.max_redemptions == 10

    async def test_promotion_code_caps_ends_at_with_expires_at(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.promotion_codes.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(
                data=[
                    _stripe_promotion_code(
                        coupon=_stripe_coupon(redeem_by=2_000_000_000),
                        expires_at=1_800_000_000,
                    )
                ],
                has_more=False,
            )
        )

        page = await adapter.extract_page({"phase": "promotion_codes"})

        discount = page.records[0]
        assert isinstance(discount, CanonicalDiscount)
        assert discount.ends_at == datetime(2027, 1, 15, 8, 0, tzinfo=UTC)

    async def test_subscription_page_blocks_several_distinct_coupons(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        subscription = _stripe_subscription()
        subscription["discounts"] = [
            *stripe_lib.convert_to_stripe_object(
                [
                    {
                        "id": "di_1",
                        "start": 1_700_000_000,
                        "source": {"coupon": {"id": "coupon_old"}},
                    },
                    {
                        "id": "di_2",
                        "start": 1_710_000_000,
                        "source": {"coupon": {"id": "coupon_kept"}},
                    },
                ]
            ),
            "di_unexpanded",
        ]
        client.v1.subscriptions.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(data=[subscription], has_more=False)
        )

        page = await adapter.extract_page({"phase": "subscriptions"})

        kwargs = client.v1.subscriptions.list_async.await_args.kwargs
        expand = kwargs["params"]["expand"]
        assert "data.discounts" in expand
        assert "data.customer.discount" in expand
        assert "data.items.data.discounts" in expand
        assert "data.schedule" in expand
        record = page.records[0]
        assert isinstance(record, CanonicalSubscription)
        assert record.discount_block == "subscription_stacked_discounts"
        assert record.has_discount is True
        assert record.discount_source_ids == []
        assert record.discount_started_at is None
        assert record.discount_starts == {}

    async def test_missing_coupon_scope_is_named(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        client.v1.coupons.list_async = mocker.AsyncMock(
            side_effect=stripe_lib.PermissionError("missing coupon scope")
        )

        with pytest.raises(StripeMissingScope) as exc:
            await adapter.extract_page({"phase": "coupons"})

        assert exc.value.label == "Coupons"
        assert exc.value.status_code == 400


@pytest.mark.anyio
class TestGetSubscription:
    async def test_reads_the_current_state(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(cancel_at_period_end=True)
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.status == CanonicalSubscriptionStatus.active
        assert subscription.cancel_at_period_end is True
        assert subscription.current_period_end is not None

    async def test_reads_the_customer_pending_invoice_items(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription()
        )
        client.v1.invoice_items.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(
                data=[_pending_invoice_item(subscription="sub_1")], has_more=False
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.has_pending_invoice_items is True
        client.v1.invoice_items.list_async.assert_awaited_once_with(
            params={"pending": True, "limit": 100, "customer": "cus_1"}
        )

    async def test_reads_a_set_end_date(self, mocker: MockerFixture) -> None:
        stripe_subscription = _stripe_subscription()
        stripe_subscription["cancel_at"] = 1_705_000_000
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=stripe_subscription
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.cancel_at == datetime.fromtimestamp(1_705_000_000, UTC)
        assert subscription.cancel_at_period_end is False

    async def test_reads_an_end_date_on_the_period_end_as_period_end(
        self, mocker: MockerFixture
    ) -> None:
        stripe_subscription = _stripe_subscription(
            canceled_at=1_701_000_000, cancellation_feedback="too_expensive"
        )
        stripe_subscription["cancel_at"] = 1_702_000_000
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=stripe_subscription
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.cancel_at_period_end is True
        assert subscription.canceled_at == datetime.fromtimestamp(1_701_000_000, UTC)
        assert subscription.cancellation_reason == "too_expensive"

    @pytest.mark.parametrize(
        ("schedule", "expected"),
        [
            pytest.param(None, False, id="no-schedule"),
            pytest.param("sub_sched_1", True, id="unexpanded"),
            pytest.param(
                {
                    "status": "active",
                    "end_behavior": "release",
                    "current_phase": {"start_date": 100, "end_date": 200},
                    "phases": [{"start_date": 100, "end_date": 200}],
                },
                True,
                id="only-the-current-phase",
            ),
        ],
    )
    async def test_flags_any_attached_schedule(
        self, mocker: MockerFixture, schedule: Any, expected: bool
    ) -> None:
        stripe_subscription = _stripe_subscription()
        stripe_subscription["schedule"] = stripe_lib.convert_to_stripe_object(schedule)
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=stripe_subscription
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.has_scheduled_changes is expected

    @pytest.mark.parametrize(
        ("latest_invoice", "expected"),
        [
            pytest.param(None, False, id="no-invoice"),
            pytest.param("in_1", True, id="unexpanded"),
            pytest.param({"status": "paid", "amount_due": 1000}, False, id="paid"),
            pytest.param({"status": "draft", "amount_due": 1000}, True, id="draft"),
            pytest.param({"status": "open", "amount_due": 1000}, True, id="open"),
            pytest.param({"status": "open", "amount_due": 0}, False, id="nothing-due"),
        ],
    )
    async def test_reads_whether_the_latest_invoice_is_unpaid(
        self, mocker: MockerFixture, latest_invoice: Any, expected: bool
    ) -> None:
        stripe_subscription = _stripe_subscription()
        stripe_subscription["latest_invoice"] = stripe_lib.convert_to_stripe_object(
            latest_invoice
        )
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=stripe_subscription
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.latest_invoice_unpaid is expected
        kwargs = client.v1.subscriptions.retrieve_async.await_args.kwargs
        assert "latest_invoice" in kwargs["params"]["expand"]

    async def test_reads_when_and_why_a_pending_end_was_asked_for(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(
                cancel_at_period_end=True,
                canceled_at=1_700_500_000,
                cancellation_feedback="too_expensive",
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.canceled_at == datetime.fromtimestamp(1_700_500_000, tz=UTC)
        assert subscription.cancellation_reason == "too_expensive"

    async def test_ignores_the_date_of_our_own_stop(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(
                status="canceled",
                canceled_at=1_700_500_000,
                cancellation_comment=(
                    "Migrated to Polar (migration m_1; cancel at period end)"
                ),
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.cancel_at_period_end is True
        assert subscription.canceled_at is None
        assert subscription.cancellation_reason is None

    async def test_reads_the_price_it_is_billed_in(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(
                currency="usd",
                items=[
                    {
                        "price": {"id": "price_1", "currency": "eur"},
                        "quantity": 1,
                        "current_period_start": 1_700_000_000,
                        "current_period_end": 1_702_000_000,
                    }
                ],
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.price_source_id == "price_1"
        assert subscription.currency == "usd"

    @pytest.mark.parametrize(("quantity", "expected"), [(0, 0), (None, 1)])
    async def test_reads_the_item_quantity(
        self, mocker: MockerFixture, quantity: int | None, expected: int
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(
                items=[
                    {
                        "price": {"id": "price_1", "currency": "usd"},
                        "quantity": quantity,
                        "current_period_start": 1_700_000_000,
                        "current_period_end": 1_702_000_000,
                    }
                ],
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.quantity == expected

    async def test_default_currency_keeps_the_bare_price_id(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(currency="usd")
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.price_source_id == "price_1"
        assert subscription.currency == "usd"

    async def test_carries_the_card_details_the_copy_keeps(
        self, mocker: MockerFixture
    ) -> None:
        """A copy re-mints the `pm_…` id, so these are what identifies the card
        the subscription was actually charging once it lands on our account."""
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(
                payment_method={
                    "id": "pm_source",
                    "object": "payment_method",
                    "type": "card",
                    "card": {
                        "last4": "4242",
                        "brand": "visa",
                        "exp_month": 4,
                        "exp_year": 2030,
                    },
                }
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.payment_method == CanonicalPaymentMethod(
            source_id="pm_source",
            type=CanonicalPaymentMethodType.card,
            last4="4242",
            brand="visa",
            exp_month=4,
            exp_year=2030,
        )

    async def test_card_countries_are_hints_not_billing_country(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(
                payment_method={
                    "id": "pm_source",
                    "object": "payment_method",
                    "type": "card",
                    "billing_details": {"address": {"country": "DE"}},
                    "card": {
                        "last4": "4242",
                        "brand": "visa",
                        "country": "US",
                        "exp_month": 4,
                        "exp_year": 2030,
                    },
                }
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.payment_method is not None
        assert subscription.payment_method.billing_country == "DE"
        assert subscription.payment_method.card_country == "US"

    async def test_reads_whether_the_source_calculated_tax(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(automatic_tax={"enabled": True})
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.automatic_tax is True

    async def test_unreported_tax_stays_unknown(self, mocker: MockerFixture) -> None:
        # A restricted key can read a subscription without `automatic_tax`;
        # absent is not the same as "no tax was charged".
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription()
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.automatic_tax is None

    @pytest.mark.parametrize(
        ("kwargs", "expected"),
        [
            (
                {
                    "automatic_tax": {"enabled": True},
                    "price_tax_behavior": "exclusive",
                },
                TaxBehavior.exclusive,
            ),
            (
                {
                    "automatic_tax": {"enabled": True},
                    "price_tax_behavior": "unspecified",
                },
                TaxBehavior.inclusive,
            ),
            (
                {
                    "default_tax_rates": [{"id": "txr_1", "inclusive": False}],
                    "price_tax_behavior": "inclusive",
                },
                TaxBehavior.exclusive,
            ),
            (
                {
                    "default_tax_rates": [{"id": "txr_1", "inclusive": True}],
                    "price_tax_behavior": "exclusive",
                },
                TaxBehavior.inclusive,
            ),
            (
                {
                    "default_tax_rates": [{"id": "txr_1", "inclusive": False}],
                    "item_tax_rates": [{"id": "txr_2", "inclusive": True}],
                },
                TaxBehavior.inclusive,
            ),
            (
                {
                    "default_tax_rates": [
                        {"id": "txr_1", "inclusive": True},
                        {"id": "txr_2", "inclusive": False},
                    ],
                    "price_tax_behavior": "exclusive",
                },
                TaxBehavior.exclusive,
            ),
        ],
    )
    async def test_maps_source_tax_into_import_default(
        self,
        mocker: MockerFixture,
        kwargs: dict[str, Any],
        expected: TaxBehavior,
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(**kwargs)
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.import_tax_behavior() == expected

    @pytest.mark.parametrize(
        ("managed_payments", "expected"),
        [
            pytest.param({"enabled": True}, True, id="enabled"),
            pytest.param({"enabled": False}, False, id="disabled"),
            pytest.param(None, False, id="absent"),
        ],
    )
    async def test_reads_managed_payments(
        self,
        mocker: MockerFixture,
        managed_payments: dict[str, Any] | None,
        expected: bool,
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(managed_payments=managed_payments)
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.managed_payments is expected

    async def test_reads_the_customer_balance(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(
                customer={
                    "id": "cus_1",
                    "object": "customer",
                    "balance": -500,
                    "invoice_settings": None,
                    "default_source": None,
                }
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.customer_source_id == "cus_1"
        assert subscription.customer_balance == -500

    async def test_reads_a_running_trial(self, mocker: MockerFixture) -> None:
        """The cutover keeps the trial running rather than billing at once, so
        it needs the end date back as an aware datetime."""
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(
                status="trialing", trial_end=1_702_000_000
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.status == CanonicalSubscriptionStatus.trialing
        assert subscription.trial_end == datetime(2023, 12, 8, 1, 46, 40, tzinfo=UTC)

    async def test_deleted_subscription_is_gone(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            side_effect=stripe_lib.InvalidRequestError(
                "No such subscription", "id", code="resource_missing"
            )
        )

        assert await adapter.get_subscription("sub_1") is None

    async def test_other_errors_propagate(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            side_effect=stripe_lib.InvalidRequestError("nope", "id", code="other")
        )

        with pytest.raises(stripe_lib.InvalidRequestError):
            await adapter.get_subscription("sub_1")

    async def test_our_own_cancellation_is_recognised(
        self, mocker: MockerFixture
    ) -> None:
        """Otherwise a retry would read it as the customer having churned."""
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(
                status="canceled",
                cancellation_comment="Migrated to Polar (migration abc)",
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.stopped_for_migration is True

    async def test_a_customer_cancellation_is_not(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(
                status="canceled", cancellation_comment="Too expensive"
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.stopped_for_migration is False

    async def test_our_stop_keeps_a_period_end_cancellation(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(
                status="canceled",
                cancel_at_period_end=False,
                cancellation_comment=(
                    "Migrated to Polar (migration abc; cancel at period end)"
                ),
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.stopped_for_migration is True
        assert subscription.cancel_at_period_end is True
        assert subscription.cancel_at_period_end_known is True

    async def test_our_stop_records_that_it_still_renews(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(
                status="canceled",
                cancellation_comment="Migrated to Polar (migration abc; renews)",
            )
        )

        subscription = await adapter.get_subscription("sub_1")

        assert subscription is not None
        assert subscription.cancel_at_period_end is False
        assert subscription.cancel_at_period_end_known is True


@pytest.mark.anyio
class TestStopSourceSubscription:
    async def test_cancels_with_a_traceable_comment(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.cancel_async = mocker.AsyncMock()

        await adapter.stop_source_subscription("sub_1", reference="abc")

        _, kwargs = client.v1.subscriptions.cancel_async.call_args
        comment = kwargs["params"]["cancellation_details"]["comment"]
        assert comment.startswith(CANCELLATION_COMMENT_PREFIX)
        assert "abc" in comment
        assert "renews" in comment

    async def test_records_a_period_end_cancellation(
        self, mocker: MockerFixture
    ) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.cancel_async = mocker.AsyncMock()

        await adapter.stop_source_subscription(
            "sub_1", reference="abc", cancel_at_period_end=True
        )

        _, kwargs = client.v1.subscriptions.cancel_async.call_args
        comment = kwargs["params"]["cancellation_details"]["comment"]
        assert comment.startswith(CANCELLATION_COMMENT_PREFIX)
        assert "cancel at period end" in comment

    async def test_already_cancelled_is_done(self, mocker: MockerFixture) -> None:
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.cancel_async = mocker.AsyncMock(
            side_effect=stripe_lib.InvalidRequestError("already canceled", "id")
        )
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(status="canceled")
        )

        await adapter.stop_source_subscription("sub_1", reference="abc")

    async def test_a_real_failure_propagates(self, mocker: MockerFixture) -> None:
        """The caller must not activate on Polar while the source keeps billing."""
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.cancel_async = mocker.AsyncMock(
            side_effect=stripe_lib.InvalidRequestError("bad request", "id")
        )
        client.v1.subscriptions.retrieve_async = mocker.AsyncMock(
            return_value=_stripe_subscription(status="active")
        )

        with pytest.raises(stripe_lib.InvalidRequestError):
            await adapter.stop_source_subscription("sub_1", reference="abc")


class TestMapCustomer:
    def test_customer_country_takes_priority(self, mocker: MockerFixture) -> None:
        adapter, _ = _adapter(mocker)
        customer = stripe_lib.Customer.construct_from(
            {
                "id": "cus_1",
                "email": "a@example.com",
                "name": "A",
                "address": {"country": "FR"},
                "invoice_settings": {
                    "default_payment_method": {
                        "id": "pm_1",
                        "object": "payment_method",
                        "type": "card",
                        "billing_details": {"address": {"country": "DE"}},
                        "card": {"country": "US", "last4": "4242", "brand": "visa"},
                    }
                },
            },
            None,
        )

        mapped = adapter._map_customer(customer)

        assert mapped.country == "FR"
        assert mapped.country_hint is None
        assert mapped.billing_address is not None
        assert mapped.billing_address.country == "FR"

    @pytest.mark.parametrize(
        ("fields", "expected"),
        [
            (
                {
                    "invoice_settings": {
                        "default_payment_method": {
                            "id": "pm_1",
                            "object": "payment_method",
                            "type": "card",
                            "billing_details": {"address": {"country": "DE"}},
                            "card": {"country": "US"},
                        }
                    }
                },
                "DE",
            ),
            (
                {
                    "invoice_settings": {
                        "default_payment_method": {
                            "id": "pm_1",
                            "object": "payment_method",
                            "type": "card",
                            "billing_details": {"address": None},
                            "card": {"country": "US"},
                        }
                    }
                },
                "US",
            ),
            (
                {
                    "default_source": {
                        "id": "card_1",
                        "object": "card",
                        "address_country": "IE",
                        "country": "US",
                    }
                },
                "IE",
            ),
            (
                {
                    "tax": {
                        "automatic_tax": "supported",
                        "location": {"country": "IE", "source": "ip_address"},
                    }
                },
                None,
            ),
        ],
    )
    def test_country_fallbacks(
        self,
        mocker: MockerFixture,
        fields: dict[str, object],
        expected: str | None,
    ) -> None:
        adapter, _ = _adapter(mocker)
        customer = stripe_lib.Customer.construct_from(
            {
                "id": "cus_1",
                "email": "a@example.com",
                "name": "A",
                "address": None,
                **fields,
            },
            None,
        )

        mapped = adapter._map_customer(customer)

        assert mapped.country is None
        assert mapped.country_hint == expected

    @pytest.mark.parametrize(
        ("tax_exempt", "expected"),
        [("exempt", True), ("none", False), ("reverse", False)],
    )
    def test_reads_a_tax_exemption(self, tax_exempt: str, expected: bool) -> None:
        mapped = StripeAdapter("rk_test")._map_customer(
            _customer_with_tax_ids(country="US", tax_exempt=tax_exempt)
        )

        assert mapped.tax_exempt is expected


@pytest.mark.anyio
class TestDiscountAttachments:
    async def test_item_discount_on_one_item_folds_into_the_subscription(
        self, mocker: MockerFixture
    ) -> None:
        record = await _extracted_subscription(
            mocker,
            _stripe_subscription(
                items=[_stripe_item(discounts=[_stripe_discount("coupon_item")])]
            ),
        )

        assert record.discount_block is None
        assert record.has_discount is True
        assert record.discount_source_ids == ["coupon_item"]
        assert record.discount_started_at == datetime(
            2023, 11, 14, 22, 13, 20, tzinfo=UTC
        )

    async def test_item_and_subscription_discounts_stack(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription(
            items=[_stripe_item(discounts=[_stripe_discount("coupon_item")])]
        )
        subscription["discounts"] = stripe_lib.convert_to_stripe_object(
            [_stripe_discount("coupon_sub", id="di_sub")]
        )

        record = await _extracted_subscription(mocker, subscription)

        assert record.discount_block == "subscription_stacked_discounts"
        assert record.has_discount is True

    async def test_several_subscription_discounts_stack(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription()
        subscription["discounts"] = stripe_lib.convert_to_stripe_object(
            [
                _stripe_discount("coupon_a"),
                _stripe_discount("coupon_b", id="di_2"),
            ]
        )

        record = await _extracted_subscription(mocker, subscription)

        assert record.discount_block == "subscription_stacked_discounts"
        assert record.has_discount is True
        assert record.discount_source_ids == []

    async def test_same_subscription_coupon_listed_twice_is_one_discount(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription()
        subscription["discounts"] = stripe_lib.convert_to_stripe_object(
            [
                _stripe_discount("coupon_a"),
                _stripe_discount("coupon_a", id="di_2"),
            ]
        )

        record = await _extracted_subscription(mocker, subscription)

        assert record.discount_block is None
        assert record.discount_source_ids == ["coupon_a"]

    async def test_several_coupons_on_one_item_stack(
        self, mocker: MockerFixture
    ) -> None:
        record = await _extracted_subscription(
            mocker,
            _stripe_subscription(
                items=[
                    _stripe_item(
                        discounts=[
                            _stripe_discount("coupon_a"),
                            _stripe_discount("coupon_b", id="di_2"),
                        ]
                    )
                ]
            ),
        )

        assert record.discount_block == "subscription_stacked_discounts"
        assert record.discount_source_ids == []

    async def test_item_discount_on_one_of_several_items_is_blocked(
        self, mocker: MockerFixture
    ) -> None:
        record = await _extracted_subscription(
            mocker,
            _stripe_subscription(
                items=[
                    _stripe_item(discounts=[_stripe_discount("coupon_item")]),
                    _stripe_item(price_id="price_2"),
                ]
            ),
        )

        assert record.line_item_count == 2
        assert record.discount_block == "subscription_item_discount"
        assert record.discount_source_ids == []

    async def test_same_coupon_on_every_item_is_not_a_discount_block(
        self, mocker: MockerFixture
    ) -> None:
        coupon = _stripe_discount("coupon_shared")
        record = await _extracted_subscription(
            mocker,
            _stripe_subscription(
                items=[
                    _stripe_item(discounts=[coupon]),
                    _stripe_item(price_id="price_2", discounts=[coupon]),
                ]
            ),
        )

        assert record.discount_block is None
        assert record.has_discount is True
        assert record.line_item_count == 2

    async def test_unresolved_item_discount_is_left_for_the_coupon_skip(
        self, mocker: MockerFixture
    ) -> None:
        record = await _extracted_subscription(
            mocker,
            _stripe_subscription(items=[_stripe_item(discounts=["di_bare"])]),
        )

        assert record.discount_block is None
        assert record.has_discount is True
        assert record.discount_source_ids == []

    async def test_unrestricted_customer_coupon_blocks(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription(items=[_stripe_item(product_id="prod_1")])
        subscription["customer"] = stripe_lib.convert_to_stripe_object(
            {
                "id": "cus_1",
                "object": "customer",
                "invoice_settings": None,
                "default_source": None,
                "discount": _stripe_discount("coupon_cust", id="di_customer"),
            }
        )
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(data=[subscription], has_more=False)
        )
        client.v1.coupons.retrieve_async = mocker.AsyncMock(
            return_value=_coupon_restricted_to(None)
        )

        page = await adapter.extract_page({"phase": "subscriptions"})
        record = page.records[0]

        assert isinstance(record, CanonicalSubscription)
        assert record.discount_block == "subscription_customer_discount"
        assert record.has_discount is True
        assert record.discount_source_ids == []
        assert client.v1.coupons.retrieve_async.await_args.kwargs["params"][
            "expand"
        ] == ["applies_to"]

    async def test_customer_coupon_limited_to_this_product_folds(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription(items=[_stripe_item(product_id="prod_1")])
        subscription["customer"] = stripe_lib.convert_to_stripe_object(
            {
                "id": "cus_1",
                "object": "customer",
                "invoice_settings": None,
                "default_source": None,
                "discount": _stripe_discount("coupon_cust", id="di_customer"),
            }
        )

        record = await _extracted_subscription(
            mocker, subscription, coupon=_coupon_restricted_to(["prod_1"])
        )

        assert record.discount_block is None
        assert record.discount_source_ids == ["coupon_cust"]
        assert record.customer_discount_source_id is None
        assert record.discount_started_at == datetime(
            2023, 11, 14, 22, 13, 20, tzinfo=UTC
        )

    async def test_customer_coupon_limited_to_the_add_on_blocks(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription(
            items=[
                _stripe_item(product_id="prod_plan"),
                _stripe_item(price_id="price_slot", product_id="prod_slot", quantity=2),
            ]
        )
        subscription["customer"] = stripe_lib.convert_to_stripe_object(
            {
                "id": "cus_1",
                "object": "customer",
                "invoice_settings": None,
                "default_source": None,
                "discount": _stripe_discount("coupon_cust", id="di_customer"),
            }
        )

        record = await _extracted_subscription(
            mocker, subscription, coupon=_coupon_restricted_to(["prod_slot"])
        )

        assert record.discount_block == "subscription_item_discount"
        assert record.has_discount is True
        assert record.discount_source_ids == []

    async def test_customer_coupon_for_another_product_is_ignored(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription(items=[_stripe_item(product_id="prod_1")])
        subscription["customer"] = stripe_lib.convert_to_stripe_object(
            {
                "id": "cus_1",
                "object": "customer",
                "invoice_settings": None,
                "default_source": None,
                "discount": _stripe_discount("coupon_cust", id="di_customer"),
            }
        )

        record = await _extracted_subscription(
            mocker, subscription, coupon=_coupon_restricted_to(["prod_other"])
        )

        assert record.discount_block is None
        assert record.has_discount is False
        assert record.discount_source_ids == []

    async def test_customer_coupon_that_also_lists_another_product_blocks(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription(items=[_stripe_item(product_id="prod_1")])
        subscription["customer"] = stripe_lib.convert_to_stripe_object(
            {
                "id": "cus_1",
                "object": "customer",
                "invoice_settings": None,
                "default_source": None,
                "discount": _stripe_discount("coupon_cust", id="di_customer"),
            }
        )

        record = await _extracted_subscription(
            mocker,
            subscription,
            coupon=_coupon_restricted_to(["prod_1", "prod_other"]),
        )

        assert record.discount_block == "subscription_customer_discount"

    async def test_subscription_coupon_overrides_the_customer_coupon(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription(items=[_stripe_item(product_id="prod_1")])
        subscription["discounts"] = stripe_lib.convert_to_stripe_object(
            [_stripe_discount("coupon_sub")]
        )
        subscription["customer"] = stripe_lib.convert_to_stripe_object(
            {
                "id": "cus_1",
                "object": "customer",
                "invoice_settings": None,
                "default_source": None,
                "discount": _stripe_discount("coupon_cust", id="di_customer"),
            }
        )
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(data=[subscription], has_more=False)
        )
        client.v1.coupons.retrieve_async = mocker.AsyncMock()

        page = await adapter.extract_page({"phase": "subscriptions"})
        record = page.records[0]

        assert isinstance(record, CanonicalSubscription)
        assert record.discount_block is None
        assert record.discount_source_ids == ["coupon_sub"]
        assert record.customer_discount_source_id is None
        client.v1.coupons.retrieve_async.assert_not_called()

    async def test_item_discount_and_customer_coupon_stack(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription(
            items=[_stripe_item(discounts=[_stripe_discount("coupon_item")])]
        )
        subscription["customer"] = stripe_lib.convert_to_stripe_object(
            {
                "id": "cus_1",
                "object": "customer",
                "invoice_settings": None,
                "default_source": None,
                "discount": _stripe_discount("coupon_cust", id="di_customer"),
            }
        )
        adapter, client = _adapter(mocker)
        client.v1.subscriptions.list_async = mocker.AsyncMock(
            return_value=mocker.MagicMock(data=[subscription], has_more=False)
        )
        client.v1.coupons.retrieve_async = mocker.AsyncMock()

        page = await adapter.extract_page({"phase": "subscriptions"})
        record = page.records[0]

        assert isinstance(record, CanonicalSubscription)
        assert record.discount_block == "subscription_stacked_discounts"
        client.v1.coupons.retrieve_async.assert_not_called()

    async def test_future_phase_with_a_different_coupon_is_blocked(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription()
        subscription["discounts"] = stripe_lib.convert_to_stripe_object(
            [_stripe_discount("coupon_now")]
        )
        subscription["schedule"] = stripe_lib.convert_to_stripe_object(
            {
                "id": "sub_sched_1",
                "status": "active",
                "current_phase": {
                    "start_date": 1_700_000_000,
                    "end_date": 1_800_000_000,
                },
                "phases": [
                    {
                        "start_date": 1_700_000_000,
                        "end_date": 1_800_000_000,
                        "discounts": [{"discount": "di_1"}],
                        "items": [{"price": "price_1", "discounts": []}],
                        "add_invoice_items": [],
                    },
                    {
                        "start_date": 1_800_000_000,
                        "end_date": 1_900_000_000,
                        "discounts": [{"coupon": "coupon_later"}],
                        "items": [{"price": "price_1", "discounts": []}],
                        "add_invoice_items": [],
                    },
                ],
            }
        )

        record = await _extracted_subscription(mocker, subscription)

        assert record.discount_block == "subscription_scheduled_discount"
        assert record.discount_source_ids == ["coupon_now"]

    async def test_future_phase_reusing_the_same_discount_is_kept(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription()
        subscription["discounts"] = stripe_lib.convert_to_stripe_object(
            [_stripe_discount("coupon_now")]
        )
        subscription["schedule"] = stripe_lib.convert_to_stripe_object(
            {
                "id": "sub_sched_1",
                "status": "active",
                "current_phase": {
                    "start_date": 1_700_000_000,
                    "end_date": 1_800_000_000,
                },
                "phases": [
                    {
                        "start_date": 1_800_000_000,
                        "end_date": 1_900_000_000,
                        "discounts": [{"discount": "di_1"}],
                        "items": [{"price": "price_1", "discounts": []}],
                        "add_invoice_items": [],
                    }
                ],
            }
        )

        record = await _extracted_subscription(mocker, subscription)

        assert record.discount_block is None
        assert record.discount_source_ids == ["coupon_now"]

    async def test_invoice_item_discount_blocks(self, mocker: MockerFixture) -> None:
        subscription = _stripe_subscription()
        subscription["schedule"] = stripe_lib.convert_to_stripe_object(
            {
                "id": "sub_sched_1",
                "status": "active",
                "current_phase": {
                    "start_date": 1_700_000_000,
                    "end_date": 1_800_000_000,
                },
                "phases": [
                    {
                        "start_date": 1_700_000_000,
                        "end_date": 1_800_000_000,
                        "discounts": [],
                        "items": [{"price": "price_1", "discounts": []}],
                        "add_invoice_items": [
                            {
                                "price": "price_fee",
                                "discounts": [{"coupon": "coupon_fee"}],
                            }
                        ],
                    }
                ],
            }
        )

        record = await _extracted_subscription(mocker, subscription)

        assert record.discount_block == "subscription_invoice_item_discount"
        assert record.has_discount is True

    async def test_unexpanded_schedule_blocks(self, mocker: MockerFixture) -> None:
        subscription = _stripe_subscription()
        subscription["schedule"] = "sub_sched_1"

        record = await _extracted_subscription(mocker, subscription)

        assert record.discount_block == "subscription_scheduled_discount"

    async def test_released_schedule_does_not_block(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription()
        subscription["discounts"] = stripe_lib.convert_to_stripe_object(
            [_stripe_discount("coupon_now")]
        )
        subscription["schedule"] = stripe_lib.convert_to_stripe_object(
            {
                "id": "sub_sched_1",
                "status": "released",
                "phases": [
                    {
                        "start_date": 1_800_000_000,
                        "discounts": [{"coupon": "coupon_later"}],
                        "items": [],
                        "add_invoice_items": [],
                    }
                ],
            }
        )

        record = await _extracted_subscription(mocker, subscription)

        assert record.discount_block is None
        assert record.discount_source_ids == ["coupon_now"]


@pytest.mark.anyio
class TestAddOn:
    async def test_second_item_maps_as_add_on(self, mocker: MockerFixture) -> None:
        record = await _extracted_subscription(
            mocker,
            _stripe_subscription(
                items=[
                    _stripe_item(price_tax_behavior="exclusive"),
                    _stripe_item(
                        price_id="price_slot",
                        product_id="prod_slot",
                        quantity=2,
                        price_tax_behavior="exclusive",
                    ),
                ]
            ),
        )

        assert record.price_source_id == "price_1"
        assert record.quantity == 1
        assert record.line_item_count == 2
        assert record.add_on is not None
        assert record.add_on.price_source_id == "price_slot"
        assert record.add_on.quantity == 2
        assert record.add_on.pricing_scheme == CanonicalPricingScheme.fixed
        assert record.add_on.price_tax_behavior == TaxBehavior.exclusive
        assert record.add_on.tax_rates_differ is False

    async def test_item_bought_in_quantity_is_the_add_on_wherever_it_sits(
        self, mocker: MockerFixture
    ) -> None:
        record = await _extracted_subscription(
            mocker,
            _stripe_subscription(
                items=[
                    _stripe_item(price_id="price_slot", quantity=3),
                    _stripe_item(),
                ]
            ),
        )

        assert record.price_source_id == "price_1"
        assert record.quantity == 1
        assert record.add_on is not None
        assert record.add_on.price_source_id == "price_slot"
        assert record.add_on.quantity == 3

    async def test_plan_with_its_own_tax_rates_is_taxed_apart_from_the_add_on(
        self, mocker: MockerFixture
    ) -> None:
        subscription = _stripe_subscription(
            default_tax_rates=[{"id": "txr_default", "inclusive": False}],
            items=[
                _stripe_item(tax_rates=[{"id": "txr_plan", "inclusive": True}]),
                _stripe_item(price_id="price_slot", quantity=2),
            ],
        )

        record = await _extracted_subscription(mocker, subscription)

        assert record.add_on is not None
        assert record.add_on.tax_rates_differ is True

    @pytest.mark.parametrize(
        ("price_fields", "scheme"),
        [
            pytest.param(
                {"transform_quantity": {"divide_by": 10, "round": "up"}},
                CanonicalPricingScheme.package,
                id="package",
            ),
            pytest.param(
                {"billing_scheme": "tiered"}, CanonicalPricingScheme.tiered, id="tiered"
            ),
        ],
    )
    async def test_add_on_not_priced_per_unit_keeps_its_scheme(
        self,
        mocker: MockerFixture,
        price_fields: dict[str, Any],
        scheme: CanonicalPricingScheme,
    ) -> None:
        record = await _extracted_subscription(
            mocker,
            _stripe_subscription(
                items=[
                    _stripe_item(),
                    _stripe_item(price_id="price_extra", quantity=25, **price_fields),
                ]
            ),
        )

        assert record.add_on is not None
        assert record.add_on.pricing_scheme == scheme

    async def test_items_on_different_intervals_have_no_add_on(
        self, mocker: MockerFixture
    ) -> None:
        record = await _extracted_subscription(
            mocker,
            _stripe_subscription(
                items=[
                    _stripe_item(),
                    _stripe_item(price_id="price_slot", quantity=2, interval="year"),
                ]
            ),
        )

        assert record.line_item_count == 2
        assert record.add_on is None
