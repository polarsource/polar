from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest

from polar.enums import TaxBehavior
from polar.merchant_migration.adapters import lemon_squeezy
from polar.merchant_migration.adapters.lemon_squeezy import (
    API_BASE_URL,
    LemonSqueezyAdapter,
    LemonSqueezyBenefitsUnreadable,
    LemonSqueezyStoreNotFound,
    LemonSqueezyStoreRequired,
    _description,
    license_key_benefit_product_id,
)
from polar.merchant_migration.canonical import (
    CanonicalBenefit,
    CanonicalCustomer,
    CanonicalDiscount,
    CanonicalDiscountDuration,
    CanonicalDiscountType,
    CanonicalLicenseKey,
    CanonicalLicenseKeyActivation,
    CanonicalPaymentMethodType,
    CanonicalPricingScheme,
    CanonicalProduct,
    CanonicalSubscription,
    CanonicalSubscriptionStatus,
)
from polar.merchant_migration.precheck import classify_records
from polar.merchant_migration.schemas import PrecheckEntity, PrecheckRecordStatus

STORE = {
    "type": "stores",
    "id": "1",
    "attributes": {"name": "Acme", "currency": "USD", "country": "US"},
}


def _page(
    data: list[dict[str, Any]],
    included: list[dict[str, Any]] | None = None,
    *,
    last_page: int = 1,
) -> dict[str, Any]:
    return {
        "data": data,
        "included": included or [],
        "meta": {"page": {"currentPage": 1, "lastPage": last_page}},
    }


def _price(
    price_id: str,
    variant_id: int,
    unit_price: int | None,
    created_at: str,
    **overrides: Any,
) -> dict[str, Any]:
    return {
        "type": "prices",
        "id": price_id,
        "attributes": {
            "variant_id": variant_id,
            "category": "subscription",
            "scheme": "standard",
            "usage_aggregation": None,
            "unit_price": unit_price,
            "renewal_interval_unit": "month",
            "renewal_interval_quantity": 1,
            "created_at": created_at,
            **overrides,
        },
    }


def _subscription(**overrides: Any) -> dict[str, Any]:
    return {
        "type": "subscriptions",
        "id": "100",
        "attributes": {
            "store_id": 1,
            "customer_id": 50,
            "order_id": 70,
            "variant_id": 10,
            "status": "active",
            "cancelled": False,
            "pause": None,
            "card_brand": "visa",
            "card_last_four": "4242",
            "payment_processor": "stripe",
            "trial_ends_at": None,
            "billing_anchor": 15,
            "renews_at": "2026-12-15T00:00:00.000000Z",
            "ends_at": None,
            "order_item_id": 80,
            "first_subscription_item": {"id": 1, "price_id": 21, "quantity": 1},
            "created_at": "2026-11-01T00:00:00.000000Z",
            **overrides,
        },
    }


ORDER = {
    "type": "orders",
    "id": "70",
    "attributes": {"tax_inclusive": False, "currency": "USD"},
}

ROUTES: dict[str, dict[str, Any]] = {
    "/v1/stores": _page([STORE]),
    "/v1/prices": _page(
        [
            _price("20", 10, 900, "2025-01-01T00:00:00Z"),
            _price("21", 10, 1200, "2026-01-01T00:00:00Z"),
            _price("99", 999, 500, "2026-01-01T00:00:00Z"),
        ]
    ),
    "/v1/products": _page(
        [
            {
                "type": "products",
                "id": "5",
                "attributes": {"store_id": 1, "name": "App", "status": "published"},
            },
            {
                "type": "products",
                "id": "6",
                "attributes": {"store_id": 2, "name": "Other store"},
            },
        ]
    ),
    "/v1/variants": _page(
        [
            {
                "type": "variants",
                "id": "10",
                "attributes": {"product_id": 5, "name": "Pro", "status": "published"},
            },
            {
                "type": "variants",
                "id": "999",
                "attributes": {"product_id": 6, "name": "Other", "status": "published"},
            },
        ]
    ),
    "/v1/discounts": _page(
        [
            {
                "type": "discounts",
                "id": "30",
                "attributes": {
                    "name": "Launch",
                    "code": "LAUNCH20",
                    "amount": 20,
                    "amount_type": "percent",
                    "duration": "repeating",
                    "duration_in_months": 3,
                    "is_limited_to_products": True,
                    "is_limited_redemptions": True,
                    "max_redemptions": 5,
                    "expires_at": None,
                    "status": "published",
                },
                "relationships": {
                    "variants": {
                        "links": {
                            "related": f"{API_BASE_URL}/discounts/30/variants",
                        }
                    }
                },
            }
        ]
    ),
    "/v1/discounts/30/variants": _page([{"type": "variants", "id": "10"}]),
    "/v1/customers": _page(
        [
            {
                "type": "customers",
                "id": "50",
                "attributes": {
                    "name": "Ada",
                    "email": "ada@example.com",
                    "country": "FR",
                    "stripe_customer_id": "cus_ls_ada",
                },
            }
        ]
    ),
    "/v1/discount-redemptions": _page(
        [
            {
                "type": "discount-redemptions",
                "id": "40",
                "attributes": {
                    "discount_id": 30,
                    "order_id": 70,
                    "created_at": "2026-10-15T00:00:00Z",
                },
            }
        ]
    ),
    "/v1/subscriptions": _page(
        [_subscription(), _subscription(status="expired")], included=[ORDER]
    ),
    "/v1/subscription-invoices": _page([]),
    "/v1/orders": _page([ORDER]),
    "/v1/orders/70": {"data": ORDER},
    "/v1/files": _page([]),
    "/v1/license-keys": _page(
        [
            {
                "type": "license-keys",
                "id": "60",
                "attributes": {
                    "order_item_id": 80,
                    "key": "KEY-SUB",
                    "status": "active",
                },
            },
            {
                "type": "license-keys",
                "id": "61",
                "attributes": {"order_item_id": 81, "key": "KEY-OFF", "disabled": True},
            },
        ]
    ),
}


ONCE_DISCOUNT = {
    "data": {"type": "discounts", "id": "30", "attributes": {"duration": "once"}}
}


def _renewal(
    invoice_id: str, discount_total: int, created_at: str, **overrides: Any
) -> dict[str, Any]:
    return {
        "type": "subscription-invoices",
        "id": invoice_id,
        "attributes": {
            "subscription_id": 100,
            "billing_reason": "renewal",
            "status": "paid",
            "discount_total": discount_total,
            "created_at": created_at,
            **overrides,
        },
    }


ACTIVATION_ID = "16a12ab5-d7b7-442e-a2db-e9dfa14a05de"


def _instance(
    instance_id: str, license_key_id: int, identifier: str, name: str
) -> dict[str, Any]:
    return {
        "type": "license-key-instances",
        "id": instance_id,
        "attributes": {
            "license_key_id": license_key_id,
            "identifier": identifier,
            "name": name,
        },
    }


FILTERED_ROUTES = {
    "/v1/products": "store_id",
    "/v1/variants": "product_id",
    "/v1/files": "variant_id",
}


def _filtered(
    body: dict[str, Any], request: httpx2.Request, attribute: str
) -> dict[str, Any]:
    value = request.url.params[f"filter[{attribute}]"]
    data = [
        item for item in body["data"] if str(item["attributes"][attribute]) == value
    ]
    return {**body, "data": data}


def _adapter(
    routes: dict[str, Any] | None = None, store_id: str | None = None
) -> tuple[LemonSqueezyAdapter, list[httpx2.Request]]:
    requests: list[httpx2.Request] = []
    table = {**ROUTES, **(routes or {})}

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        body = table.get(request.url.path)
        if isinstance(body, list):
            return body.pop(0)
        if body is None:
            return httpx2.Response(404, json={"errors": []})
        if request.url.path in FILTERED_ROUTES:
            body = _filtered(body, request, FILTERED_ROUTES[request.url.path])
        return httpx2.Response(200, json=body)

    client = httpx2.AsyncClient(
        base_url=API_BASE_URL, transport=httpx2.MockTransport(handler)
    )
    return LemonSqueezyAdapter("key", store_id, client=client), requests


@pytest.mark.anyio
class TestExtract:
    async def test_maps_store(self) -> None:
        adapter, _ = _adapter()

        records = [record async for record in adapter.extract()]

        products = [r for r in records if isinstance(r, CanonicalProduct)]
        assert len(products) == 1
        product = products[0]
        assert product.name == "App - Pro"
        assert product.recurring_interval == "month"
        assert [
            (p.source_id, p.amount, p.is_default, p.active) for p in product.prices
        ] == [
            ("20", 900, False, False),
            ("21", 1200, True, True),
        ]
        assert product.prices[0].currency == "usd"

        [discount] = [r for r in records if isinstance(r, CanonicalDiscount)]
        assert discount.discount_type == CanonicalDiscountType.percentage
        assert discount.basis_points == 2000
        assert discount.duration == CanonicalDiscountDuration.repeating
        assert discount.product_source_ids == ["10"]
        assert discount.max_redemptions == 4

        [customer] = [r for r in records if isinstance(r, CanonicalCustomer)]
        assert customer.email == "ada@example.com"
        assert customer.country == "FR"
        assert customer.stripe_customer_id == "cus_ls_ada"

        [subscription] = [r for r in records if isinstance(r, CanonicalSubscription)]
        assert subscription.status == CanonicalSubscriptionStatus.active
        assert subscription.price_source_id == "21"
        assert subscription.current_period_end == datetime(2026, 12, 15, tzinfo=UTC)
        assert subscription.current_period_start == datetime(2026, 11, 15, tzinfo=UTC)
        assert subscription.discount_source_ids == ["30"]
        assert subscription.payment_method is not None
        assert subscription.payment_method.type == CanonicalPaymentMethodType.card
        assert subscription.payment_method.last4 == "4242"
        assert subscription.price_tax_behavior == TaxBehavior.exclusive
        assert subscription.import_tax_behavior() == TaxBehavior.exclusive
        assert subscription.order_item_source_id == "80"

    async def test_reads_benefits_last(self) -> None:
        adapter, _ = _adapter({"/v1/files": _page([_file("1", 10)])}, store_id="1")

        records = [record async for record in adapter.extract()]

        [benefit] = [r for r in records if isinstance(r, CanonicalBenefit)]
        assert records[-1] is benefit
        assert benefit.source_id.startswith("1:")
        assert benefit.product_source_ids == ["10"]
        assert [file.name for file in benefit.files] == ["1.zip"]

    async def test_unreadable_benefits_fail_the_precheck(self) -> None:
        adapter, _ = _adapter({"/v1/files": None}, store_id="1")

        with pytest.raises(LemonSqueezyBenefitsUnreadable):
            await adapter.extract_page({"phase": "benefits"})

    async def test_files_failing_together_fail_the_precheck(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/products": _page(
                    [
                        {
                            "type": "products",
                            "id": "5",
                            "attributes": {"store_id": 1, "name": "App"},
                        }
                    ]
                ),
                "/v1/variants": _page([_variant("10", 5), _variant("11", 5)]),
                "/v1/files": [
                    httpx2.Response(200, json=_page([], last_page=3)),
                    httpx2.Response(403, json={"errors": []}),
                    httpx2.Response(403, json={"errors": []}),
                ],
            },
            store_id="1",
        )

        with pytest.raises(LemonSqueezyBenefitsUnreadable):
            await adapter.extract_page({"phase": "benefits"})

    async def test_reads_tax_from_the_included_order_only(self) -> None:
        adapter, requests = _adapter()

        [record async for record in adapter.extract()]

        assert not [r for r in requests if r.url.path.startswith("/v1/orders")]

    async def test_reads_an_order_missing_from_the_page_on_its_own(self) -> None:
        adapter, requests = _adapter(
            {
                "/v1/subscriptions": _page([_subscription()]),
                "/v1/orders/70": {
                    "data": {
                        "type": "orders",
                        "id": "70",
                        "attributes": {"tax_inclusive": True},
                    }
                },
            }
        )

        records = [record async for record in adapter.extract()]

        [subscription] = [r for r in records if isinstance(r, CanonicalSubscription)]
        assert subscription.price_tax_behavior == TaxBehavior.inclusive
        assert [
            r.url.path for r in requests if r.url.path.startswith("/v1/orders")
        ] == ["/v1/orders/70"]

    async def test_subscription_pays_in_its_order_currency(self) -> None:
        php_order = {**ORDER, "attributes": {"tax_inclusive": False, "currency": "PHP"}}
        adapter, _ = _adapter(
            {"/v1/subscriptions": _page([_subscription()], included=[php_order])}
        )

        records = [record async for record in adapter.extract()]

        [subscription] = [r for r in records if isinstance(r, CanonicalSubscription)]
        assert subscription.currency == "php"
        [product] = [r for r in records if isinstance(r, CanonicalProduct)]
        assert {price.currency for price in product.prices} == {"usd"}

    async def test_subscription_on_a_price_from_an_older_store_currency_imports(
        self,
    ) -> None:
        php_order = {
            **ORDER,
            "attributes": {
                "tax_inclusive": False,
                "currency": "PHP",
                "first_order_item": {"price_id": 20, "price": 30000, "quantity": 1},
            },
        }
        subscription = _subscription(
            first_subscription_item={"id": 1, "price_id": 20, "quantity": 1}
        )
        adapter, _ = _adapter(
            {
                "/v1/prices": _page(
                    [
                        _price("20", 10, 30000, "2025-01-01T00:00:00Z"),
                        _price("21", 10, 500, "2026-01-01T00:00:00Z"),
                    ]
                ),
                "/v1/subscriptions": _page([subscription], included=[php_order]),
            }
        )

        records = [record async for record in adapter.extract()]

        [product] = [
            r
            for r in records
            if isinstance(r, CanonicalProduct) and r.source_id == "10"
        ]
        assert {
            (price.source_id, price.currency, price.amount, price.active)
            for price in product.prices
        } == {
            ("20", "usd", 30000, False),
            ("20", "php", 30000, False),
            ("21", "usd", 500, True),
        }
        [item] = classify_records(records, PrecheckEntity.subscriptions, "usd")
        assert item.status == PrecheckRecordStatus.importable
        assert (item.amount, item.currency) == (30000, "php")

    async def test_order_at_another_amount_does_not_confirm_the_price_currency(
        self,
    ) -> None:
        php_order = {
            **ORDER,
            "attributes": {
                "tax_inclusive": False,
                "currency": "PHP",
                "first_order_item": {"price_id": 20, "price": 50000, "quantity": 1},
            },
        }
        subscription = _subscription(
            first_subscription_item={"id": 1, "price_id": 20, "quantity": 1}
        )
        adapter, _ = _adapter(
            {"/v1/subscriptions": _page([subscription], included=[php_order])}
        )

        records = [record async for record in adapter.extract()]

        [product] = [
            r
            for r in records
            if isinstance(r, CanonicalProduct) and r.source_id == "10"
        ]
        assert {price.currency for price in product.prices} == {"usd"}
        [item] = classify_records(records, PrecheckEntity.subscriptions, "usd")
        assert item.status == PrecheckRecordStatus.skipped
        assert item.reason_code == "subscription_currency_mismatch"

    async def test_order_on_another_price_at_the_same_amount_confirms_the_price_currency(
        self,
    ) -> None:
        php_order = {
            **ORDER,
            "attributes": {
                "tax_inclusive": False,
                "currency": "PHP",
                "first_order_item": {"price_id": 22, "price": 30000, "quantity": 1},
            },
        }
        subscription = _subscription(
            first_subscription_item={"id": 1, "price_id": 20, "quantity": 1}
        )
        adapter, _ = _adapter(
            {
                "/v1/prices": _page(
                    [
                        _price("22", 10, 30000, "2025-01-01T00:00:00Z"),
                        _price("20", 10, 30000, "2025-01-01T00:01:00Z"),
                        _price("21", 10, 500, "2026-01-01T00:00:00Z"),
                    ]
                ),
                "/v1/subscriptions": _page([subscription], included=[php_order]),
            }
        )

        records = [record async for record in adapter.extract()]

        [product] = [
            r
            for r in records
            if isinstance(r, CanonicalProduct) and r.source_id == "10"
        ]
        assert {
            (price.source_id, price.currency)
            for price in product.prices
            if price.currency == "php"
        } == {("20", "php")}
        [item] = classify_records(records, PrecheckEntity.subscriptions, "usd")
        assert item.status == PrecheckRecordStatus.importable
        assert (item.amount, item.currency) == (30000, "php")

    async def test_order_on_an_earlier_plan_does_not_confirm_the_price_currency(
        self,
    ) -> None:
        php_order = {
            **ORDER,
            "attributes": {
                "tax_inclusive": False,
                "currency": "PHP",
                "first_order_item": {"price_id": 20, "price": 900, "quantity": 1},
            },
        }
        subscription = _subscription(
            first_subscription_item={"id": 1, "price_id": 21, "quantity": 1}
        )
        adapter, _ = _adapter(
            {"/v1/subscriptions": _page([subscription], included=[php_order])}
        )

        records = [record async for record in adapter.extract()]

        [product] = [
            r
            for r in records
            if isinstance(r, CanonicalProduct) and r.source_id == "10"
        ]
        assert {price.currency for price in product.prices} == {"usd"}

    async def test_renewal_after_a_plan_change_confirms_the_price_currency(
        self,
    ) -> None:
        php_order = {
            **ORDER,
            "attributes": {
                "tax_inclusive": False,
                "currency": "PHP",
                "first_order_item": {"price_id": 20, "price": 30000, "quantity": 1},
            },
        }
        subscription = _subscription(
            first_subscription_item={"id": 1, "price_id": 22, "quantity": 1}
        )
        adapter, _ = _adapter(
            {
                "/v1/prices": _page(
                    [
                        _price("20", 10, 30000, "2025-01-01T00:00:00Z"),
                        _price("22", 10, 59900, "2025-02-01T00:00:00Z"),
                        _price("21", 10, 500, "2026-01-01T00:00:00Z"),
                    ]
                ),
                "/v1/subscriptions": _page([subscription], included=[php_order]),
                "/v1/discount-redemptions": _page([]),
                "/v1/subscription-invoices": _page(
                    [
                        _renewal(
                            "1",
                            0,
                            "2026-10-15T00:00:00Z",
                            currency="PHP",
                            subtotal=30000,
                        ),
                        _renewal(
                            "2",
                            0,
                            "2026-11-15T00:00:00Z",
                            currency="PHP",
                            subtotal=59900,
                        ),
                    ]
                ),
            }
        )

        records = [record async for record in adapter.extract()]

        [product] = [
            r
            for r in records
            if isinstance(r, CanonicalProduct) and r.source_id == "10"
        ]
        assert {
            (price.source_id, price.currency)
            for price in product.prices
            if price.currency == "php"
        } == {("22", "php")}
        [item] = classify_records(records, PrecheckEntity.subscriptions, "usd")
        assert item.status == PrecheckRecordStatus.importable
        assert (item.amount, item.currency) == (59900, "php")

    async def test_renewal_at_another_amount_does_not_confirm_the_price_currency(
        self,
    ) -> None:
        php_order = {
            **ORDER,
            "attributes": {
                "tax_inclusive": False,
                "currency": "PHP",
                "first_order_item": {"price_id": 20, "price": 30000, "quantity": 1},
            },
        }
        subscription = _subscription(
            first_subscription_item={"id": 1, "price_id": 22, "quantity": 1}
        )
        adapter, _ = _adapter(
            {
                "/v1/prices": _page(
                    [
                        _price("20", 10, 30000, "2025-01-01T00:00:00Z"),
                        _price("22", 10, 59900, "2025-02-01T00:00:00Z"),
                        _price("21", 10, 500, "2026-01-01T00:00:00Z"),
                    ]
                ),
                "/v1/subscriptions": _page([subscription], included=[php_order]),
                "/v1/discount-redemptions": _page([]),
                "/v1/subscription-invoices": _page(
                    [
                        _renewal(
                            "1",
                            0,
                            "2026-11-15T00:00:00Z",
                            currency="PHP",
                            subtotal=30000,
                        ),
                        _renewal(
                            "2",
                            0,
                            "2026-11-20T00:00:00Z",
                            currency="USD",
                            subtotal=59900,
                            status="void",
                        ),
                    ]
                ),
            }
        )

        records = [record async for record in adapter.extract()]

        [product] = [
            r
            for r in records
            if isinstance(r, CanonicalProduct) and r.source_id == "10"
        ]
        assert not [price for price in product.prices if price.currency == "php"]
        [item] = classify_records(records, PrecheckEntity.subscriptions, "usd")
        assert item.status == PrecheckRecordStatus.skipped
        assert item.reason_code == "subscription_currency_mismatch"

    async def test_renewal_is_read_only_for_a_variant_on_the_page(self) -> None:
        php_order = {
            **ORDER,
            "attributes": {
                "tax_inclusive": False,
                "currency": "PHP",
                "first_order_item": {"price_id": 20, "price": 30000, "quantity": 1},
            },
        }
        subscription = _subscription(
            variant_id=999,
            first_subscription_item={"id": 1, "price_id": 99, "quantity": 1},
        )
        adapter, requests = _adapter(
            {
                "/v1/subscriptions": _page([subscription], included=[php_order]),
                "/v1/discount-redemptions": _page([]),
            }
        )

        [record async for record in adapter.extract()]

        assert not [r for r in requests if r.url.path == "/v1/subscription-invoices"]

    @pytest.mark.parametrize(
        ("later_currency", "confirmed"),
        [("PHP", True), ("USD", False), (None, False)],
    )
    async def test_price_made_while_the_store_charged_in_a_currency_confirms_it(
        self, later_currency: str | None, confirmed: bool
    ) -> None:
        earlier_order = {
            **ORDER,
            "attributes": {
                "tax_inclusive": False,
                "currency": "PHP",
                "created_at": "2026-04-01T00:00:00.000000Z",
                "first_order_item": {"price_id": 19, "price": 35000, "quantity": 1},
            },
        }
        subscription = _subscription(
            first_subscription_item={"id": 1, "price_id": 20, "quantity": 1}
        )
        subscriptions = [subscription]
        included = [earlier_order]
        if later_currency is not None:
            subscriptions.append(
                {
                    **_subscription(
                        order_id=71,
                        variant_id=999,
                        first_subscription_item={
                            "id": 2,
                            "price_id": 99,
                            "quantity": 1,
                        },
                    ),
                    "id": "101",
                }
            )
            included.append(
                {
                    "type": "orders",
                    "id": "71",
                    "attributes": {
                        "tax_inclusive": False,
                        "currency": later_currency,
                        "created_at": "2026-06-01T00:00:00.000000Z",
                        "first_order_item": {
                            "price_id": 99,
                            "price": 500,
                            "quantity": 1,
                        },
                    },
                }
            )
        adapter, _ = _adapter(
            {
                "/v1/prices": _page(
                    [
                        _price("20", 10, 25000, "2026-05-01T00:00:00Z"),
                        _price("21", 10, 500, "2026-12-08T00:00:00Z"),
                        _price("99", 999, 500, "2026-01-01T00:00:00Z"),
                    ]
                ),
                "/v1/subscriptions": _page(subscriptions, included=included),
            }
        )

        records = [record async for record in adapter.extract()]

        [product] = [
            r
            for r in records
            if isinstance(r, CanonicalProduct) and r.source_id == "10"
        ]
        php_prices = {
            (price.source_id, price.amount)
            for price in product.prices
            if price.currency == "php"
        }
        [item] = [
            item
            for item in classify_records(records, PrecheckEntity.subscriptions, "usd")
            if item.source_id == "100"
        ]
        if confirmed:
            assert php_prices == {("20", 25000)}
            assert item.status == PrecheckRecordStatus.importable
            assert (item.amount, item.currency) == (25000, "php")
        else:
            assert php_prices == set()
            assert item.status == PrecheckRecordStatus.skipped
            assert item.reason_code == "subscription_currency_mismatch"

    async def test_subscription_without_order_currency_has_no_currency(
        self,
    ) -> None:
        order = {**ORDER, "attributes": {"tax_inclusive": False}}
        adapter, _ = _adapter(
            {"/v1/subscriptions": _page([_subscription()], included=[order])}
        )

        records = [record async for record in adapter.extract()]

        [subscription] = [r for r in records if isinstance(r, CanonicalSubscription)]
        assert subscription.currency is None

    async def test_usage_price_reads_decimal_cents(self) -> None:
        usage = {"usage_aggregation": "sum"}
        adapter, _ = _adapter(
            {
                "/v1/prices": _page(
                    [
                        _price(
                            "20",
                            10,
                            None,
                            "2025-01-01T00:00:00Z",
                            **usage,
                            unit_price_decimal="0.5000000000",
                        ),
                        _price(
                            "21",
                            10,
                            None,
                            "2026-01-01T00:00:00Z",
                            **usage,
                            unit_price_decimal="10.0000000000",
                        ),
                    ]
                )
            }
        )

        records = [record async for record in adapter.extract()]

        [product] = [r for r in records if isinstance(r, CanonicalProduct)]
        assert [(p.amount, p.pricing_scheme) for p in product.prices] == [
            (None, CanonicalPricingScheme.metered),
            (10, CanonicalPricingScheme.metered),
        ]

    async def test_one_time_price_is_not_recurring(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/prices": _page(
                    [
                        _price(
                            "21", 10, 1200, "2026-01-01T00:00:00Z", category="one_time"
                        )
                    ]
                )
            }
        )

        records = [record async for record in adapter.extract()]

        [product] = [r for r in records if isinstance(r, CanonicalProduct)]
        assert product.recurring_interval is None
        assert product.recurring_interval_count == 1

    async def test_tiered_price_has_no_single_amount(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/prices": _page(
                    [_price("21", 10, 1200, "2026-01-01T00:00:00Z", scheme="volume")]
                )
            }
        )

        records = [record async for record in adapter.extract()]

        [product] = [r for r in records if isinstance(r, CanonicalProduct)]
        assert product.prices[0].amount is None
        assert product.prices[0].pricing_scheme == CanonicalPricingScheme.tiered

    async def test_package_price_imports_as_fixed(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/prices": _page(
                    [
                        _price(
                            "21",
                            10,
                            1099,
                            "2026-01-01T00:00:00Z",
                            scheme="package",
                            package_size=5,
                        )
                    ]
                )
            }
        )

        records = [record async for record in adapter.extract()]

        [product] = [r for r in records if isinstance(r, CanonicalProduct)]
        assert product.prices[0].amount == 1099
        assert product.prices[0].pricing_scheme == CanonicalPricingScheme.fixed

    async def test_pages_variants_by_the_stores_products(self) -> None:
        adapter, requests = _adapter(
            {
                "/v1/products": [
                    httpx2.Response(
                        200,
                        json=_page(
                            [
                                {
                                    "type": "products",
                                    "id": "5",
                                    "attributes": {"store_id": 1, "name": "App"},
                                }
                            ],
                            last_page=2,
                        ),
                    )
                ]
            },
            store_id="1",
        )

        page = await adapter.extract_page({"phase": "products"})

        [product] = page.records
        assert isinstance(product, CanonicalProduct)
        assert page.next_cursor == {"phase": "products", "page": 2}
        [products_request] = [r for r in requests if r.url.path == "/v1/products"]
        assert products_request.url.params["page[number]"] == "1"

    async def test_restarts_a_cursor_saved_before_products_were_paged(
        self,
    ) -> None:
        adapter, requests = _adapter(store_id="1")

        page = await adapter.extract_page({"phase": "variants", "page": 3})

        [product] = page.records
        assert isinstance(product, CanonicalProduct)
        [products_request] = [r for r in requests if r.url.path == "/v1/products"]
        assert products_request.url.params["page[number]"] == "1"

    async def test_default_variant_is_sold_under_the_product_name(self) -> None:
        variants = ROUTES["/v1/variants"]
        adapter, _ = _adapter(
            {
                "/v1/variants": {
                    **variants,
                    "data": [
                        {
                            "type": "variants",
                            "id": "10",
                            "attributes": {
                                "product_id": 5,
                                "name": "Default",
                                "status": "pending",
                            },
                        }
                    ],
                }
            }
        )

        records = [record async for record in adapter.extract()]

        [product] = [r for r in records if isinstance(r, CanonicalProduct)]
        assert product.name == "App"
        assert product.archived is False

    async def test_coupon_the_latest_renewal_no_longer_applies_is_dropped(
        self,
    ) -> None:
        adapter, requests = _adapter(
            {
                "/v1/subscription-invoices": _page(
                    [
                        _renewal("1", 240, "2026-10-15T00:00:00Z"),
                        _renewal("2", 0, "2026-11-15T00:00:00Z"),
                        _renewal("3", 240, "2026-11-20T00:00:00Z", status="void"),
                        _renewal(
                            "4", 240, "2026-11-21T00:00:00Z", billing_reason="updated"
                        ),
                    ]
                )
            }
        )

        records = [record async for record in adapter.extract()]

        [subscription] = [r for r in records if isinstance(r, CanonicalSubscription)]
        assert subscription.has_discount is False
        assert subscription.discount_source_ids == []
        assert subscription.discount_started_at is None
        [lookup] = [r for r in requests if r.url.path == "/v1/subscription-invoices"]
        assert lookup.url.params["filter[subscription_id]"] == "100"

    async def test_coupon_the_latest_renewal_still_applies_is_kept(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/subscription-invoices": _page(
                    [
                        _renewal("2", 240, "2026-11-15T00:00:00Z"),
                        _renewal("1", 0, "2026-10-15T00:00:00Z"),
                    ]
                )
            }
        )

        records = [record async for record in adapter.extract()]

        [subscription] = [r for r in records if isinstance(r, CanonicalSubscription)]
        assert subscription.discount_source_ids == ["30"]

    @pytest.mark.parametrize(
        ("overrides", "discount_source_ids"),
        [
            pytest.param({}, [], id="first payment made"),
            pytest.param(
                {"status": "on_trial", "trial_ends_at": "2099-12-15T00:00:00Z"},
                ["30"],
                id="on trial",
            ),
            pytest.param(
                {
                    "status": "cancelled",
                    "cancelled": True,
                    "trial_ends_at": "2099-12-15T00:00:00Z",
                    "ends_at": "2099-12-15T00:00:00Z",
                },
                ["30"],
                id="cancelled during the trial",
            ),
            pytest.param(
                {"trial_ends_at": "2026-11-15T00:00:00Z"}, [], id="trial over"
            ),
        ],
    )
    async def test_once_coupon_only_covers_the_first_payment(
        self, overrides: dict[str, Any], discount_source_ids: list[str]
    ) -> None:
        adapter, _ = _adapter(
            {
                "/v1/discounts/30": ONCE_DISCOUNT,
                "/v1/subscriptions": _page(
                    [_subscription(**overrides)], included=[ORDER]
                ),
            }
        )

        records = [record async for record in adapter.extract()]

        [subscription] = [r for r in records if isinstance(r, CanonicalSubscription)]
        assert subscription.discount_source_ids == discount_source_ids
        assert subscription.has_discount is bool(discount_source_ids)

    async def test_coupon_that_cannot_be_read_is_kept(self) -> None:
        adapter, _ = _adapter({"/v1/discounts/30": [httpx2.Response(403, json={})]})

        records = [record async for record in adapter.extract()]

        [subscription] = [r for r in records if isinstance(r, CanonicalSubscription)]
        assert subscription.discount_source_ids == ["30"]

    async def test_subscription_without_coupon_reads_no_invoices(self) -> None:
        adapter, requests = _adapter({"/v1/discount-redemptions": _page([])})

        records = [record async for record in adapter.extract()]

        [subscription] = [r for r in records if isinstance(r, CanonicalSubscription)]
        assert subscription.discount_source_ids == []
        assert not [r for r in requests if r.url.path == "/v1/subscription-invoices"]

    async def test_limited_discount_without_variants_is_unreadable(self) -> None:
        adapter, _ = _adapter({"/v1/discounts/30/variants": _page([])})

        records = [record async for record in adapter.extract()]

        [discount] = [r for r in records if isinstance(r, CanonicalDiscount)]
        assert discount.products_unreadable
        assert discount.product_source_ids == []

    async def test_limited_discount_with_forbidden_variants_is_unreadable(
        self,
    ) -> None:
        adapter, _ = _adapter(
            {
                "/v1/discounts/30/variants": [
                    httpx2.Response(403, json={"errors": [{"detail": "Forbidden"}]})
                ]
            }
        )

        records = [record async for record in adapter.extract()]

        [discount] = [r for r in records if isinstance(r, CanonicalDiscount)]
        assert discount.products_unreadable
        assert [r for r in records if isinstance(r, CanonicalSubscription)]

    async def test_limited_discount_variants_rate_limit_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(lemon_squeezy, "RATE_LIMIT_RETRY_DELAYS", ())
        adapter, _ = _adapter(
            {"/v1/discounts/30/variants": [httpx2.Response(429, json={})]}
        )

        with pytest.raises(httpx2.HTTPStatusError):
            [record async for record in adapter.extract()]

    async def test_limited_discount_variants_server_error_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(lemon_squeezy, "SERVER_ERROR_RETRY_DELAYS", ())
        adapter, _ = _adapter(
            {"/v1/discounts/30/variants": [httpx2.Response(500, json={})]}
        )

        with pytest.raises(httpx2.HTTPStatusError):
            [record async for record in adapter.extract()]


@pytest.mark.anyio
class TestGetSourceAccount:
    async def test_ignores_store_country(self) -> None:
        india_store = {
            **STORE,
            "attributes": {"name": "Acme", "currency": "INR", "country": "IN"},
        }
        adapter, _ = _adapter({"/v1/stores": _page([india_store])})

        account = await adapter.get_source_account()

        assert account.country is None
        assert account.has_connected_accounts is False

    async def test_several_stores_require_a_choice(self) -> None:
        adapter, _ = _adapter({"/v1/stores": _page([STORE, {**STORE, "id": "2"}])})

        with pytest.raises(LemonSqueezyStoreRequired):
            await adapter.get_source_account()

    async def test_unknown_store(self) -> None:
        adapter, _ = _adapter(store_id="2")

        with pytest.raises(LemonSqueezyStoreNotFound):
            await adapter.get_source_account()

    async def test_retries_when_rate_limited(self) -> None:
        adapter, requests = _adapter(
            {
                "/v1/stores": [
                    httpx2.Response(429, headers={"Retry-After": "0"}),
                    httpx2.Response(200, json=_page([STORE])),
                ]
            }
        )

        await adapter.get_source_account()

        assert len(requests) == 2

    async def test_retries_when_rate_limited_with_http_date(self) -> None:
        adapter, requests = _adapter(
            {
                "/v1/stores": [
                    httpx2.Response(
                        429, headers={"Retry-After": "Thu, 01 Jan 1970 00:00:00 GMT"}
                    ),
                    httpx2.Response(200, json=_page([STORE])),
                ]
            }
        )

        await adapter.get_source_account()

        assert len(requests) == 2

    async def test_retries_reads_on_server_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(lemon_squeezy, "SERVER_ERROR_RETRY_DELAYS", (0,))
        adapter, requests = _adapter(
            {
                "/v1/stores": [
                    httpx2.Response(500),
                    httpx2.Response(200, json=_page([STORE])),
                ]
            }
        )

        await adapter.get_source_account()

        assert len(requests) == 2

    async def test_gives_up_after_server_error_retries(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(lemon_squeezy, "SERVER_ERROR_RETRY_DELAYS", (0,))
        adapter, requests = _adapter(
            {"/v1/stores": [httpx2.Response(500), httpx2.Response(500)]}
        )

        with pytest.raises(httpx2.HTTPStatusError):
            await adapter.get_source_account()

        assert len(requests) == 2


@pytest.mark.anyio
class TestIsLiveKey:
    @pytest.mark.parametrize(("test_mode", "expected"), [(True, False), (False, True)])
    async def test_reads_the_keys_mode(self, test_mode: bool, expected: bool) -> None:
        adapter, _ = _adapter(
            {"/v1/users/me": {"data": {}, "meta": {"test_mode": test_mode}}}
        )

        assert await adapter.is_live_key() is expected


@pytest.mark.anyio
class TestGetSubscription:
    async def test_reads_the_subscriptions_license_key(self) -> None:
        adapter, requests = _adapter(
            {
                "/v1/subscriptions/100": {"data": _subscription()},
                "/v1/license-keys": _page(
                    [
                        {
                            "type": "license-keys",
                            "id": "60",
                            "attributes": {
                                "order_item_id": 80,
                                "key": "KEY-SUB",
                                "status": "active",
                                "instances_count": 2,
                            },
                        }
                    ]
                ),
                "/v1/license-key-instances": _page(
                    [
                        _instance("1", 60, ACTIVATION_ID, "Ada's laptop"),
                        _instance("2", 60, "not-a-uuid", "Old device"),
                    ]
                ),
            }
        )

        subscription = await adapter.get_subscription("100")
        assert subscription is not None

        assert await adapter.get_license_key(subscription) == CanonicalLicenseKey(
            key="KEY-SUB",
            activations=[
                CanonicalLicenseKeyActivation(id=ACTIVATION_ID, label="Ada's laptop")
            ],
        )
        [lookup] = [r for r in requests if r.url.path == "/v1/license-keys"]
        assert lookup.url.params["filter[order_item_id]"] == "80"
        [instances] = [r for r in requests if r.url.path == "/v1/license-key-instances"]
        assert instances.url.params["filter[license_key_id]"] == "60"

    async def test_pays_in_its_order_currency(self) -> None:
        php_order = {**ORDER, "attributes": {"tax_inclusive": True, "currency": "PHP"}}
        adapter, _ = _adapter(
            {
                "/v1/subscriptions/100": {
                    "data": _subscription(),
                    "included": [php_order],
                }
            }
        )

        subscription = await adapter.get_subscription("100")

        assert subscription is not None
        assert subscription.currency == "php"
        assert subscription.price_tax_behavior == TaxBehavior.inclusive

    async def test_skips_activations_of_a_key_without_any(self) -> None:
        adapter, requests = _adapter(
            {"/v1/subscriptions/100": {"data": _subscription()}}
        )

        subscription = await adapter.get_subscription("100")
        assert subscription is not None

        assert await adapter.get_license_key(subscription) == CanonicalLicenseKey(
            key="KEY-SUB"
        )
        assert not [r for r in requests if r.url.path == "/v1/license-key-instances"]

    async def test_drops_a_coupon_that_ran_out(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/subscriptions/100": {"data": _subscription()},
                "/v1/subscription-invoices": _page(
                    [_renewal("1", 0, "2026-11-15T00:00:00Z")]
                ),
            }
        )

        subscription = await adapter.get_subscription("100")

        assert subscription is not None
        assert subscription.discount_source_ids == []

    async def test_period_start_keeps_month_end_anchor(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/subscriptions/100": {
                    "data": _subscription(
                        billing_anchor=31, renews_at="2027-02-28T00:00:00Z"
                    )
                }
            }
        )

        subscription = await adapter.get_subscription("100")

        assert subscription is not None
        assert subscription.current_period_start == datetime(2027, 1, 31, tzinfo=UTC)
        assert subscription.anchor_day == 31

    async def test_renewal_date_wins_over_a_stale_anchor(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/subscriptions/100": {
                    "data": _subscription(
                        billing_anchor=29, renews_at="2027-01-04T00:00:00Z"
                    )
                }
            }
        )

        subscription = await adapter.get_subscription("100")

        assert subscription is not None
        assert subscription.current_period_start == datetime(2026, 12, 4, tzinfo=UTC)
        assert subscription.current_period_end == datetime(2027, 1, 4, tzinfo=UTC)
        assert subscription.anchor_day == 4

    async def test_pending_end_ignores_a_stale_anchor(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/subscriptions/100": {
                    "data": _subscription(
                        status="cancelled",
                        cancelled=True,
                        billing_anchor=27,
                        ends_at="2027-01-06T00:00:00Z",
                    )
                }
            }
        )

        subscription = await adapter.get_subscription("100")

        assert subscription is not None
        assert subscription.current_period_start == datetime(2026, 12, 6, tzinfo=UTC)
        assert subscription.anchor_day == 6

    async def test_cancelled_is_a_pending_end(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/subscriptions/100": {
                    "data": _subscription(
                        status="cancelled",
                        cancelled=True,
                        ends_at="2026-12-15T00:00:00Z",
                    )
                }
            }
        )

        subscription = await adapter.get_subscription("100")

        assert subscription is not None
        assert subscription.status == CanonicalSubscriptionStatus.active
        assert subscription.cancel_at_period_end is True
        assert subscription.current_period_end == datetime(2026, 12, 15, tzinfo=UTC)

    async def test_trial_without_item_uses_current_price(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/subscriptions/100": {
                    "data": _subscription(
                        status="on_trial",
                        first_subscription_item=None,
                        trial_ends_at="2026-12-01T00:00:00Z",
                    )
                }
            }
        )

        subscription = await adapter.get_subscription("100")

        assert subscription is not None
        assert subscription.trialing is True
        assert subscription.price_source_id == "21"
        assert subscription.current_period_start == datetime(2026, 11, 1, tzinfo=UTC)
        assert subscription.current_period_end == datetime(2026, 12, 1, tzinfo=UTC)

    async def test_paypal_must_be_reentered(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/subscriptions/100": {
                    "data": _subscription(
                        payment_processor="paypal", card_brand="", card_last_four=""
                    )
                }
            }
        )

        subscription = await adapter.get_subscription("100")

        assert subscription is not None
        assert subscription.payment_method is not None
        assert subscription.payment_method.type == CanonicalPaymentMethodType.paypal
        assert subscription.payment_method.last4 is None

    async def test_non_card_on_stripe_must_be_reentered(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/subscriptions/100": {
                    "data": _subscription(card_brand="", card_last_four="")
                }
            }
        )

        subscription = await adapter.get_subscription("100")

        assert subscription is not None
        assert subscription.payment_method is not None
        assert subscription.payment_method.type == CanonicalPaymentMethodType.other

    async def test_card_carries_the_customer_country(self) -> None:
        adapter, requests = _adapter(
            {
                "/v1/subscriptions/100": {
                    "data": _subscription(),
                    "included": [
                        {
                            "type": "customers",
                            "id": "50",
                            "attributes": {"country": "IN"},
                        }
                    ],
                }
            }
        )

        subscription = await adapter.get_subscription("100")

        assert subscription is not None
        assert subscription.payment_method is not None
        assert subscription.payment_method.billing_country == "IN"
        assert requests[0].url.params["include"] == "customer,order"

    async def test_missing(self) -> None:
        adapter, _ = _adapter()

        assert await adapter.get_subscription("404") is None


@pytest.mark.anyio
class TestStopSourceSubscription:
    async def test_cancels(self) -> None:
        adapter, requests = _adapter(
            {"/v1/subscriptions/100": {"data": _subscription()}}
        )

        await adapter.stop_source_subscription("100", reference="mig")

        assert (requests[-1].method, requests[-1].url.path) == (
            "DELETE",
            "/v1/subscriptions/100",
        )

    async def test_already_cancelled_is_left_alone(self) -> None:
        adapter, requests = _adapter(
            {
                "/v1/subscriptions/100": {
                    "data": _subscription(status="cancelled", cancelled=True)
                }
            }
        )

        await adapter.stop_source_subscription("100", reference="mig")

        assert [request.method for request in requests] == ["GET"]


def _variant(variant_id: str, product_id: int, **attributes: Any) -> dict[str, Any]:
    return {
        "type": "variants",
        "id": variant_id,
        "attributes": {
            "product_id": product_id,
            "name": variant_id,
            "status": "published",
            **attributes,
        },
    }


def _file(file_id: str, variant_id: int, **attributes: Any) -> dict[str, Any]:
    return {
        "type": "files",
        "id": file_id,
        "attributes": {
            "variant_id": variant_id,
            "name": f"{file_id}.zip",
            "size": 1024,
            "status": "published",
            **attributes,
        },
    }


@pytest.mark.anyio
class TestListBenefits:
    async def test_variants_giving_the_same_access_share_a_benefit(self) -> None:
        license = {
            "has_license_keys": True,
            "license_activation_limit": 3,
            "license_length_value": 1,
            "license_length_unit": "years",
        }
        adapter, _ = _adapter(
            {
                "/v1/products": _page(
                    [
                        {
                            "type": "products",
                            "id": "5",
                            "attributes": {"store_id": 1, "name": "App"},
                        },
                        {
                            "type": "products",
                            "id": "6",
                            "attributes": {"store_id": 2, "name": "Other"},
                        },
                        {
                            "type": "products",
                            "id": "8",
                            "attributes": {"store_id": 1, "name": "Plugin"},
                        },
                    ]
                ),
                "/v1/variants": _page(
                    [
                        _variant("10", 5, **license),
                        _variant(
                            "11",
                            5,
                            links=[{"title": "Docs", "url": "https://example.com"}],
                            **license,
                        ),
                        _variant(
                            "12",
                            5,
                            has_license_keys=True,
                            is_license_limit_unlimited=True,
                            is_license_length_unlimited=True,
                        ),
                        _variant("14", 8, **license),
                        _variant("999", 6, **license),
                    ]
                ),
                "/v1/files": _page(
                    [
                        _file("1", 10),
                        _file("1", 11),
                        _file("2", 12, status="draft"),
                        _file("3", 999),
                    ]
                ),
            },
            store_id="1",
        )

        benefits = await adapter.list_benefits()

        limited, unlimited, other_product, files, links = benefits
        assert limited.product_source_ids == ["10", "11"]
        assert limited.license_keys is not None
        assert limited.license_keys.activation_limit == 3
        assert not limited.for_one_time
        assert (
            limited.license_keys.expires_ttl,
            limited.license_keys.expires_timeframe,
        ) == (1, "year")
        assert other_product.product_source_ids == ["14"]
        assert other_product.source_id != limited.source_id
        assert limited.source_id.startswith("1:")
        assert unlimited.product_source_ids == ["12"]
        assert unlimited.license_keys is not None
        assert unlimited.license_keys.activation_limit is None
        assert unlimited.license_keys.expires_ttl is None
        assert files.product_source_ids == ["10", "11"]
        assert [file.name for file in files.files] == ["1.zip"]
        assert links.product_source_ids == ["11"]
        assert [(link.title, link.url) for link in links.links] == [
            ("Docs", "https://example.com")
        ]

    async def test_variant_once_sold_one_time_is_for_one_time(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/products": _page(
                    [
                        {
                            "type": "products",
                            "id": "5",
                            "attributes": {"store_id": 1, "name": "App"},
                        },
                        {
                            "type": "products",
                            "id": "8",
                            "attributes": {"store_id": 1, "name": "Plugin"},
                        },
                    ]
                ),
                "/v1/variants": _page(
                    [
                        _variant("10", 5, has_license_keys=True),
                        _variant("14", 8, has_license_keys=True),
                    ]
                ),
                "/v1/files": _page([]),
                "/v1/prices": _page(
                    [
                        _price(
                            "20", 10, 9900, "2025-01-01T00:00:00Z", category="one_time"
                        ),
                        _price("21", 10, 1000, "2025-06-01T00:00:00Z"),
                        _price("22", 14, 1000, "2025-01-01T00:00:00Z"),
                    ]
                ),
            },
            store_id="1",
        )

        switched, subscription_only = await adapter.list_benefits()

        assert switched.product_source_ids == ["10"]
        assert switched.for_one_time
        assert subscription_only.product_source_ids == ["14"]
        assert not subscription_only.for_one_time

    @pytest.mark.parametrize(
        ("professional_billing", "expected"),
        [
            pytest.param(
                {},
                [
                    ("1:license_keys:5:10:3:never:never", ["10"], "App - Personal"),
                    ("1:license_keys:5:11:3:never:never", ["11"], "App - Pro"),
                ],
                id="tiers billed alike split",
            ),
            pytest.param(
                {"renewal_interval_unit": "year"},
                [("1:license_keys:5:3:never:never", ["10", "11"], "App")],
                id="billing options share",
            ),
        ],
    )
    async def test_variants_billed_alike_get_a_license_benefit_each(
        self,
        professional_billing: dict[str, Any],
        expected: list[tuple[str, list[str], str]],
    ) -> None:
        license = {"has_license_keys": True, "license_activation_limit": 3}
        adapter, _ = _adapter(
            {
                "/v1/products": _page(
                    [
                        {
                            "type": "products",
                            "id": "5",
                            "attributes": {"store_id": 1, "name": "App"},
                        }
                    ]
                ),
                "/v1/variants": _page(
                    [
                        _variant("10", 5, name="Personal", **license),
                        _variant("11", 5, name="Pro", **license),
                    ]
                ),
                "/v1/files": _page([]),
                "/v1/prices": _page(
                    [
                        _price("20", 10, 1000, "2025-01-01T00:00:00Z"),
                        _price(
                            "21",
                            11,
                            2000,
                            "2025-01-01T00:00:00Z",
                            **professional_billing,
                        ),
                    ]
                ),
            },
            store_id="1",
        )

        benefits = await adapter.list_benefits()

        assert [
            (benefit.source_id, benefit.product_source_ids, benefit.description)
            for benefit in benefits
        ] == [
            (source_id, variants, f"{name} license key")
            for source_id, variants, name in expected
        ]

    async def test_files_are_listed_in_small_pages(self) -> None:
        adapter, requests = _adapter(store_id="1")

        await adapter.list_benefits()

        [files_request] = [r for r in requests if r.url.path == "/v1/files"]
        assert files_request.url.params["page[size]"] == "10"
        assert files_request.url.params["filter[variant_id]"] == "10"

    async def test_files_pages_are_all_read(self) -> None:
        adapter, requests = _adapter(
            {
                "/v1/products": _page(
                    [
                        {
                            "type": "products",
                            "id": "5",
                            "attributes": {"store_id": 1, "name": "App"},
                        }
                    ]
                ),
                "/v1/variants": _page([_variant("10", 5)]),
                "/v1/files": [
                    httpx2.Response(200, json=_page([_file("1", 10)], last_page=3)),
                    httpx2.Response(200, json=_page([_file("2", 10)], last_page=3)),
                    httpx2.Response(200, json=_page([_file("3", 10)], last_page=3)),
                ],
            },
            store_id="1",
        )

        benefits = await adapter.list_benefits()

        assert sorted(
            file.source_id for benefit in benefits for file in benefit.files
        ) == ["1", "2", "3"]
        assert sorted(
            r.url.params["page[number]"] for r in requests if r.url.path == "/v1/files"
        ) == ["1", "2", "3"]

    async def test_reads_only_the_stores_products(self) -> None:
        adapter, requests = _adapter(store_id="1")

        benefits = await adapter.list_benefits()

        assert benefits == []
        [products_request] = [r for r in requests if r.url.path == "/v1/products"]
        assert products_request.url.params["filter[store_id]"] == "1"
        variants_requests = [r for r in requests if r.url.path == "/v1/variants"]
        assert [r.url.params.get("filter[product_id]") for r in variants_requests] == [
            "5"
        ]
        assert all("include" not in r.url.params for r in variants_requests)

    async def test_reads_every_page_of_a_products_variants(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/variants": [
                    httpx2.Response(
                        200,
                        json=_page(
                            [_variant("10", 5, has_license_keys=True)], last_page=2
                        ),
                    ),
                    httpx2.Response(
                        200,
                        json=_page(
                            [_variant("11", 5, has_license_keys=True)], last_page=2
                        ),
                    ),
                ],
            },
            store_id="1",
        )

        [benefit] = await adapter.list_benefits()

        assert benefit.product_source_ids == ["10", "11"]


@pytest.mark.anyio
class TestListPurchases:
    async def test_keeps_paid_one_time_orders(self) -> None:
        def order(
            order_id: str, variant_id: int, item_id: int, **attributes: Any
        ) -> dict[str, Any]:
            return {
                "type": "orders",
                "id": order_id,
                "attributes": {
                    "status": "paid",
                    "refunded": False,
                    "user_email": "ada@example.com",
                    "user_name": "Ada",
                    "first_order_item": {"id": item_id, "variant_id": variant_id},
                    **attributes,
                },
            }

        adapter, _ = _adapter(
            {
                "/v1/prices": _page(
                    [
                        _price(
                            "20", 10, 900, "2025-01-01T00:00:00Z", category="one_time"
                        ),
                        _price("21", 10, 1200, "2026-01-01T00:00:00Z"),
                        _price(
                            "22", 12, 1900, "2026-01-01T00:00:00Z", category="one_time"
                        ),
                    ]
                ),
                "/v1/orders": _page(
                    [
                        order("70", 10, 80),
                        order("71", 12, 81),
                        order("72", 12, 82, status="refunded"),
                        order("73", 12, 83, status="pending"),
                        order("74", 12, 84),
                        order("75", 12, 85, status="partial_refund"),
                        # Bought once, before the variant became a subscription.
                        order(
                            "76",
                            10,
                            86,
                            first_order_item={
                                "id": 86,
                                "variant_id": 10,
                                "price_id": 20,
                            },
                        ),
                    ]
                ),
                "/v1/license-keys": _page(
                    [
                        {
                            "type": "license-keys",
                            "id": "60",
                            "attributes": {
                                "order_item_id": 84,
                                "key": "KEY-LIFETIME",
                                "instances_count": 1,
                                "expires_at": "2027-03-01T00:00:00Z",
                            },
                        },
                        {
                            "type": "license-keys",
                            "id": "61",
                            "attributes": {
                                "order_item_id": 81,
                                "key": "KEY-EXPIRED",
                                "status": "expired",
                            },
                        },
                    ]
                ),
                "/v1/license-key-instances": _page(
                    [_instance("1", 60, ACTIVATION_ID, "Studio Mac")]
                ),
            },
            store_id="1",
        )

        purchases, has_more = await adapter.list_purchases(1)

        assert not has_more
        assert [
            (p.source_id, p.license_key, p.license_key_disabled) for p in purchases
        ] == [
            ("71", None, True),
            (
                "74",
                CanonicalLicenseKey(
                    key="KEY-LIFETIME",
                    expires_at=datetime(2027, 3, 1, tzinfo=UTC),
                    activations=[
                        CanonicalLicenseKeyActivation(
                            id=ACTIVATION_ID, label="Studio Mac"
                        )
                    ],
                ),
                False,
            ),
            ("75", None, False),
            ("76", None, False),
        ]

    async def test_keeps_the_product_of_the_order(self) -> None:
        adapter, _ = _adapter(
            {
                "/v1/prices": _page([]),
                "/v1/license-keys": _page([]),
                "/v1/orders": _page(
                    [
                        {
                            "type": "orders",
                            "id": "70",
                            "attributes": {
                                "status": "paid",
                                "user_email": "ada@example.com",
                                "first_order_item": {
                                    "id": 80,
                                    "variant_id": 898889,
                                    "product_id": 5,
                                },
                            },
                        }
                    ]
                ),
            },
            store_id="1",
        )

        [purchase], _ = await adapter.list_purchases(1)

        assert purchase.product_source_id == "898889"
        assert purchase.source_product_id == "5"


@pytest.mark.anyio
class TestVariantExists:
    async def test_reads_each_variant_once(self) -> None:
        adapter, requests = _adapter(
            {"/v1/variants/10": {"data": _variant("10", 5)}}, store_id="1"
        )

        assert await adapter.variant_exists("10")
        assert not await adapter.variant_exists("898889")
        assert not await adapter.variant_exists("898889")

        assert [request.url.path for request in requests] == [
            "/v1/variants/10",
            "/v1/variants/898889",
        ]


def test_license_key_benefit_product_id() -> None:
    benefit = CanonicalBenefit(
        source_id="1:license_keys:5:3:1:year",
        kind="license_keys",
        description="Pro license key",
        product_source_ids=["10"],
    )

    assert license_key_benefit_product_id(benefit) == "5"


@pytest.mark.parametrize(
    ("product_name", "suffix", "description"),
    [
        ("Icon Links", "links", "Icon Links"),
        ("Pro License Keys", "license key", "Pro License Keys"),
        ("Files", "files", "Files"),
        ("Profile", "files", "Profile files"),
        ("Uplink", "links", "Uplink links"),
    ],
)
def test_description_adds_the_suffix_once(
    product_name: str, suffix: str, description: str
) -> None:
    assert _description(product_name, suffix) == description
