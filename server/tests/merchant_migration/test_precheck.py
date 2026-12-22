from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from polar.enums import TaxBehavior
from polar.merchant_migration.canonical import (
    CanonicalAccount,
    CanonicalCollectionMethod,
    CanonicalCustomer,
    CanonicalDiscount,
    CanonicalDiscountDuration,
    CanonicalDiscountType,
    CanonicalPaymentMethod,
    CanonicalPaymentMethodType,
    CanonicalPrice,
    CanonicalPricingScheme,
    CanonicalProduct,
    CanonicalRecord,
    CanonicalSubscription,
    CanonicalSubscriptionAddOn,
    CanonicalSubscriptionStatus,
    PaymentMethodAssessment,
)
from polar.merchant_migration.precheck import (
    archived_price_keys,
    classify_records,
    imports_archived,
    plan_customer_imports,
    plan_product_imports,
    precheck_engine,
    summarize_records,
)
from polar.merchant_migration.schemas import (
    MerchantMigrationRecordItem,
    PrecheckEntity,
    PrecheckIssueLevel,
    PrecheckReasonLevel,
    PrecheckRecordStatus,
    PrecheckReport,
)
from polar.models import Organization
from polar.models.organization import OrganizationStatus
from tests.merchant_migration._helpers import canonical_add_on, canonical_discount


async def aiter_records(
    records: list[CanonicalRecord],
) -> AsyncIterator[CanonicalRecord]:
    for record in records:
        yield record


def build_organization(
    status: OrganizationStatus = OrganizationStatus.ACTIVE,
    *,
    default_presentment_currency: str = "usd",
    feature_settings: dict[str, bool] | None = None,
) -> Organization:
    return Organization(
        status=status,
        default_presentment_currency=default_presentment_currency,
        feature_settings=feature_settings or {},
    )


def build_account(
    *, country: str | None = "US", has_connected_accounts: bool = False
) -> CanonicalAccount:
    return CanonicalAccount(
        country=country, has_connected_accounts=has_connected_accounts
    )


def build_customer(
    *,
    source_id: str = "cus_1",
    email: str = "a@example.com",
    country: str | None = "US",
) -> CanonicalCustomer:
    return CanonicalCustomer(
        source_id=source_id,
        email=email,
        name="A",
        country=country,
    )


def build_price(
    *,
    source_id: str = "price_1",
    currency: str = "usd",
    amount: int | None = 1000,
    pricing_scheme: CanonicalPricingScheme = CanonicalPricingScheme.fixed,
    is_default: bool = False,
    created_at: datetime | None = None,
    active: bool = True,
) -> CanonicalPrice:
    return CanonicalPrice(
        source_id=source_id,
        currency=currency,
        amount=amount,
        pricing_scheme=pricing_scheme,
        is_default=is_default,
        created_at=created_at,
        active=active,
    )


def build_product(
    *,
    source_id: str | None = None,
    product_source_id: str = "prod_1",
    name: str = "Pro",
    recurring_interval: str | None = "month",
    recurring_interval_count: int = 1,
    prices: list[CanonicalPrice] | None = None,
    archived: bool = False,
) -> CanonicalProduct:
    # A canonical product is keyed per (product, interval); default to a source_id
    # unique to that pair so distinct products don't collide.
    if source_id is None:
        source_id = (
            f"{product_source_id}:{recurring_interval}:{recurring_interval_count}"
        )
    return CanonicalProduct(
        source_id=source_id,
        product_source_id=product_source_id,
        name=name,
        recurring_interval=recurring_interval,
        recurring_interval_count=recurring_interval_count,
        prices=prices if prices is not None else [build_price()],
        archived=archived,
    )


CARD = CanonicalPaymentMethod(source_id="pm_card", type=CanonicalPaymentMethodType.card)


def build_subscription(
    *,
    source_id: str = "sub_1",
    status: CanonicalSubscriptionStatus = CanonicalSubscriptionStatus.active,
    collection_method: CanonicalCollectionMethod = (
        CanonicalCollectionMethod.charge_automatically
    ),
    trialing: bool = False,
    paused_collection: bool = False,
    line_item_count: int = 1,
    quantity: int = 1,
    payment_method: CanonicalPaymentMethod | None = CARD,
    has_discount: bool = False,
    discount_source_ids: list[str] | None = None,
    discount_started_at: datetime | None = None,
    discount_starts: dict[str, datetime] | None = None,
    discount_block: str | None = None,
    currency: str | None = "usd",
    price_tax_behavior: TaxBehavior | None = None,
    add_on: CanonicalSubscriptionAddOn | None = None,
) -> CanonicalSubscription:
    return CanonicalSubscription(
        source_id=source_id,
        customer_source_id="cus_1",
        price_source_id="price_1",
        status=status,
        collection_method=collection_method,
        current_period_start=None,
        current_period_end=None,
        trialing=trialing,
        paused_collection=paused_collection,
        line_item_count=line_item_count,
        quantity=quantity,
        payment_method=payment_method,
        has_discount=has_discount,
        discount_source_ids=discount_source_ids or [],
        discount_started_at=discount_started_at,
        discount_starts=discount_starts or {},
        discount_block=discount_block,
        currency=currency,
        price_tax_behavior=price_tax_behavior,
        add_on=add_on,
    )


def codes(report: PrecheckReport, level: PrecheckIssueLevel) -> set[str]:
    return {issue.code for issue in report.issues if issue.level == level}


async def run(
    records: list[CanonicalRecord],
    *,
    organization: Organization | None = None,
    account: CanonicalAccount | None = None,
    existing_product_names: set[str] | None = None,
) -> PrecheckReport:
    return await precheck_engine.run(
        aiter_records(records),
        organization or build_organization(),
        account or build_account(),
        existing_product_names,
    )


@pytest.mark.anyio
class TestPrecheckEngine:
    async def test_clean_catalog_can_start(self) -> None:
        report = await run([build_product(), build_customer(), build_subscription()])
        assert report.can_start is True
        assert report.issues == []

    async def test_consumes_stream_without_losing_record_types(self) -> None:
        # Regression: a one-shot stream must not be exhausted before customers.
        report = await run(
            [
                build_product(
                    prices=[build_price(pricing_scheme=CanonicalPricingScheme.tiered)]
                ),
                build_customer(source_id="cus_1", email="dup@example.com"),
                build_customer(source_id="cus_2", email="dup@example.com"),
            ]
        )
        warnings = codes(report, PrecheckIssueLevel.warning)
        assert "unsupported_pricing_scheme" in warnings
        assert "duplicate_customer_email" in warnings

    async def test_a_product_extracted_in_parts_is_judged_once(self) -> None:
        report = await run(
            [
                build_product(prices=[build_price(source_id="price_new")]),
                build_product(
                    prices=[
                        build_price(source_id="price_old", amount=800, active=False)
                    ]
                ),
            ]
        )

        products = next(
            summary
            for summary in report.entities
            if summary.entity == PrecheckEntity.products
        )
        assert (products.total, products.importable) == (1, 1)

    async def test_organization_not_renewal_enabled_blocks(self) -> None:
        report = await run(
            [build_product()],
            organization=build_organization(OrganizationStatus.CREATED),
        )
        assert "organization_not_renewal_enabled" in codes(
            report, PrecheckIssueLevel.blocker
        )

    async def test_catalog_versioning_blocks(self) -> None:
        report = await run(
            [build_product()],
            organization=build_organization(
                feature_settings={"catalog_versioning_enabled": True}
            ),
        )
        assert "catalog_versioning_enabled" in codes(report, PrecheckIssueLevel.blocker)

    async def test_india_account_blocks(self) -> None:
        report = await run([build_product()], account=build_account(country="IN"))
        assert "india_account" in codes(report, PrecheckIssueLevel.blocker)

    async def test_connected_accounts_do_not_block(self) -> None:
        report = await run(
            [build_product(), build_customer(), build_subscription()],
            account=build_account(has_connected_accounts=True),
        )
        assert report.can_start is True
        assert report.issues == []

    async def test_non_fixed_pricing_warns_and_can_start(self) -> None:
        report = await run(
            [
                build_product(
                    prices=[build_price(pricing_scheme=CanonicalPricingScheme.tiered)]
                )
            ]
        )
        assert "unsupported_pricing_scheme" in codes(report, PrecheckIssueLevel.warning)
        assert report.can_start is True

    async def test_one_time_product_warns(self) -> None:
        report = await run([build_product(recurring_interval=None)])
        assert "one_time_product" in codes(report, PrecheckIssueLevel.warning)

    async def test_short_product_name_warns(self) -> None:
        report = await run([build_product(name="AB")])
        assert "product_name_too_short" in codes(report, PrecheckIssueLevel.warning)

    async def test_long_product_name_warns_but_imports(self) -> None:
        product = build_product(name="A" * 87)
        report = await run([product])
        assert "product_name_too_long" in codes(report, PrecheckIssueLevel.warning)
        assert plan_product_imports([product], "usd")[product.source_id].skip is None

    async def test_name_too_short_once_cut_is_dropped(self) -> None:
        product = build_product(name="AB" + " " * 65 + "CD")
        report = await run([product])
        assert "product_name_too_short" in codes(report, PrecheckIssueLevel.warning)
        assert plan_product_imports([product], "usd")[product.source_id].skip

    async def test_short_name_does_not_double_report_with_one_time(self) -> None:
        # A one-time product is already dropped for a more fundamental reason;
        # the name check must not add a redundant warning.
        report = await run([build_product(name="X", recurring_interval=None)])
        warnings = codes(report, PrecheckIssueLevel.warning)
        assert "one_time_product" in warnings
        assert "product_name_too_short" not in warnings

    async def test_unsupported_interval_count_warns(self) -> None:
        report = await run([build_product(recurring_interval_count=1000)])
        assert "unsupported_recurring_interval" in codes(
            report, PrecheckIssueLevel.warning
        )

    async def test_unsupported_currency_warns(self) -> None:
        report = await run([build_product(prices=[build_price(currency="xyz")])])
        assert "unsupported_currency" in codes(report, PrecheckIssueLevel.warning)

    async def test_product_without_default_currency_price_warns(self) -> None:
        report = await run(
            [
                build_product(product_source_id="prod_1", name="Pro"),
                build_product(
                    product_source_id="prod_2",
                    name="Team",
                    prices=[build_price(source_id="price_eur", currency="eur")],
                ),
            ]
        )
        assert "missing_default_currency_price" in codes(
            report, PrecheckIssueLevel.warning
        )
        # One product still imports, so the catalog is worth importing.
        assert report.can_start is True

    async def test_catalog_priced_in_another_currency_blocks(self) -> None:
        report = await run(
            [build_product(prices=[build_price(currency="eur")])],
        )
        assert "no_default_currency_prices" in codes(report, PrecheckIssueLevel.blocker)
        assert report.can_start is False

    async def test_blocker_names_only_the_currencies_polar_would_take(self) -> None:
        # A price Polar drops anyway isn't a currency the merchant can switch to.
        report = await run(
            [
                build_product(
                    prices=[
                        build_price(source_id="price_eur", currency="eur"),
                        build_price(source_id="price_bad", currency="xyz"),
                    ]
                )
            ]
        )
        blocker = next(
            issue
            for issue in report.issues
            if issue.code == "no_default_currency_prices"
        )
        assert "EUR" in blocker.message
        assert "XYZ" not in blocker.message

    async def test_blocker_does_not_claim_dropped_products_lack_the_currency(
        self,
    ) -> None:
        # The one-time product does have a USD price; it just can't be imported.
        report = await run(
            [
                build_product(
                    product_source_id="prod_1", name="Legacy", recurring_interval=None
                ),
                build_product(
                    product_source_id="prod_2",
                    name="Pro",
                    prices=[build_price(source_id="price_eur", currency="eur")],
                ),
            ]
        )
        blocker = next(
            issue
            for issue in report.issues
            if issue.code == "no_default_currency_prices"
        )
        assert "No product can be imported." in blocker.message
        assert "EUR" in blocker.message

    async def test_default_currency_matching_the_catalog_does_not_warn(self) -> None:
        report = await run(
            [build_product(prices=[build_price(currency="eur")])],
            organization=build_organization(default_presentment_currency="eur"),
        )
        assert report.issues == []
        assert report.can_start is True

    async def test_product_with_a_price_in_each_currency_does_not_warn(self) -> None:
        report = await run(
            [
                build_product(
                    prices=[
                        build_price(source_id="price_usd", currency="usd"),
                        build_price(source_id="price_eur", currency="eur"),
                    ]
                )
            ]
        )
        assert report.issues == []

    async def test_product_without_importable_price_keeps_its_own_reason(self) -> None:
        report = await run(
            [build_product(prices=[build_price(currency="eur", amount=None)])]
        )
        warnings = codes(report, PrecheckIssueLevel.warning)
        assert "unsupported_price_amount" in warnings
        assert "missing_default_currency_price" not in warnings

    async def test_price_below_minimum_warns(self) -> None:
        report = await run([build_product(prices=[build_price(amount=1)])])
        assert "price_out_of_bounds" in codes(report, PrecheckIssueLevel.warning)

    async def test_free_price_is_allowed(self) -> None:
        report = await run([build_product(prices=[build_price(amount=0)])])
        assert "price_out_of_bounds" not in codes(report, PrecheckIssueLevel.warning)

    async def test_price_without_amount_warns(self) -> None:
        report = await run([build_product(prices=[build_price(amount=None)])])
        assert "unsupported_price_amount" in codes(report, PrecheckIssueLevel.warning)

    async def test_duplicate_product_names_warn(self) -> None:
        report = await run(
            [
                build_product(source_id="prod_1:month:1", product_source_id="prod_1"),
                build_product(source_id="prod_2:month:1", product_source_id="prod_2"),
            ]
        )
        assert "duplicate_product_name" in codes(report, PrecheckIssueLevel.warning)
        assert report.can_start is True

    async def test_names_that_match_once_cut_warn_as_duplicates(self) -> None:
        report = await run(
            [
                build_product(
                    source_id="prod_1:month:1",
                    product_source_id="prod_1",
                    name="A" * 64 + " monthly",
                ),
                build_product(
                    source_id="prod_2:month:1",
                    product_source_id="prod_2",
                    name="A" * 64 + " yearly",
                ),
            ]
        )
        assert "duplicate_product_name" in codes(report, PrecheckIssueLevel.warning)

    async def test_existing_polar_product_warns_without_blocking(self) -> None:
        report = await run(
            [build_product(name="Pro")],
            existing_product_names={"pro"},
        )
        assert "product_exists_in_polar" in codes(report, PrecheckIssueLevel.warning)
        assert report.can_start is True
        # the collision is a warning only: the product still imports.
        products = next(
            e for e in report.entities if e.entity == PrecheckEntity.products
        )
        assert products.importable == 1

    async def test_no_existing_products_no_warning(self) -> None:
        report = await run([build_product(name="Pro")])
        assert "product_exists_in_polar" not in codes(
            report, PrecheckIssueLevel.warning
        )

    async def test_same_product_different_intervals_is_not_a_duplicate(self) -> None:
        report = await run(
            [
                build_product(
                    source_id="prod_1:month:1",
                    product_source_id="prod_1",
                    recurring_interval="month",
                ),
                build_product(
                    source_id="prod_1:year:1",
                    product_source_id="prod_1",
                    recurring_interval="year",
                ),
            ]
        )
        assert "duplicate_product_name" not in codes(report, PrecheckIssueLevel.warning)

    async def test_duplicate_emails_warn(self) -> None:
        report = await run(
            [
                build_customer(source_id="cus_1", email="a@example.com"),
                build_customer(source_id="cus_2", email="A@Example.com"),
            ]
        )
        assert "duplicate_customer_email" in codes(report, PrecheckIssueLevel.warning)

    async def test_missing_country_warns(self) -> None:
        report = await run(
            [
                build_customer(source_id="cus_1", country=None),
                build_customer(source_id="cus_2", country="US"),
            ]
        )
        assert "customer_missing_country" in codes(report, PrecheckIssueLevel.warning)

    async def test_missing_email_warns(self) -> None:
        report = await run(
            [
                build_customer(source_id="cus_1", email=""),
                build_customer(source_id="cus_2", email="a@example.com"),
            ]
        )
        assert "customer_missing_email" in codes(report, PrecheckIssueLevel.warning)

    async def test_subscription_warnings_do_not_block(self) -> None:
        report = await run(
            [
                build_subscription(source_id="sub_multi", line_item_count=2),
                build_subscription(source_id="sub_qty", quantity=5),
                build_subscription(
                    source_id="sub_invoice",
                    collection_method=CanonicalCollectionMethod.send_invoice,
                ),
                build_subscription(
                    source_id="sub_past_due",
                    status=CanonicalSubscriptionStatus.past_due,
                ),
                build_subscription(source_id="sub_paused", paused_collection=True),
                build_subscription(source_id="sub_trial", trialing=True),
                build_subscription(source_id="sub_no_pm", payment_method=None),
                build_subscription(
                    source_id="sub_bank",
                    payment_method=CanonicalPaymentMethod(
                        source_id="pm_bank",
                        type=CanonicalPaymentMethodType.us_bank_account,
                    ),
                ),
                build_subscription(
                    source_id="sub_link",
                    payment_method=CanonicalPaymentMethod(
                        source_id="pm_1", type=CanonicalPaymentMethodType.link
                    ),
                ),
            ]
        )
        warnings = codes(report, PrecheckIssueLevel.warning)
        assert "multiple_line_items" in warnings
        assert "unsupported_quantity" in warnings
        assert "send_invoice_collection" in warnings
        assert "subscription_not_importable" in warnings
        assert "subscription_paused_collection" in warnings
        assert "subscription_trialing" in warnings
        assert "payment_method_requires_reentry" in warnings
        assert "payment_method_missing" in warnings
        assert report.can_start is True

    async def test_schedule_that_cancels_warns_once(self) -> None:
        subscription = replace(
            build_subscription(),
            cancel_at=datetime(2030, 3, 1, tzinfo=UTC),
            has_scheduled_changes=True,
        )

        report = await run([build_product(), build_customer(), subscription])

        warnings = codes(report, PrecheckIssueLevel.warning)
        assert "subscription_scheduled_end" in warnings
        assert "subscription_scheduled_change" not in warnings

    async def test_copyable_payment_method_does_not_warn(self) -> None:
        report = await run(
            [
                build_subscription(
                    payment_method=CanonicalPaymentMethod(
                        source_id="pm_1", type=CanonicalPaymentMethodType.card
                    )
                )
            ]
        )
        assert "payment_method_requires_reentry" not in codes(
            report, PrecheckIssueLevel.warning
        )

    async def test_product_restricted_discount_warns_in_report(self) -> None:
        report = await run(
            [
                build_product(
                    product_source_id="prod_1",
                    prices=[
                        build_price(pricing_scheme=CanonicalPricingScheme.tiered),
                    ],
                ),
                canonical_discount(product_source_ids=["prod_1"]),
            ]
        )

        assert "discount_products_not_importable" in codes(
            report, PrecheckIssueLevel.warning
        )


class TestClassifyRecords:
    def test_products_importable_and_skipped(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(product_source_id="prod_1", name="Pro"),
            build_product(
                product_source_id="prod_2", name="Legacy", recurring_interval=None
            ),
        ]

        items = classify_records(records, PrecheckEntity.products, "usd")

        by_id = {item.source_id: item for item in items}
        assert by_id["prod_1"].status == PrecheckRecordStatus.importable
        assert by_id["prod_2"].status == PrecheckRecordStatus.skipped
        assert by_id["prod_2"].reason_code == "one_time_product"

    def test_one_time_product_importable_with_everything(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_2", name="Lifetime", recurring_interval=None
            ),
        ]

        items = classify_records(
            records, PrecheckEntity.products, "usd", include_one_time=True
        )

        assert items[0].status == PrecheckRecordStatus.importable

    def test_inactive_one_time_price_skipped(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_2",
                name="Lifetime",
                recurring_interval=None,
                prices=[
                    build_price(source_id="price_live"),
                    build_price(source_id="price_checkout", active=False),
                ],
            ),
        ]

        items = classify_records(
            records, PrecheckEntity.prices, "usd", include_one_time=True
        )

        by_id = {item.source_id: item for item in items}
        assert by_id["price_live"].status == PrecheckRecordStatus.importable
        assert by_id["price_checkout"].status == PrecheckRecordStatus.skipped
        assert by_id["price_checkout"].reason_code == "inactive_one_time_price"

    def test_discount_for_one_time_product_importable_with_everything(
        self,
    ) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_2", name="Lifetime", recurring_interval=None
            ),
            canonical_discount(product_source_ids=["prod_2"]),
        ]

        subscriptions_only = classify_records(records, PrecheckEntity.discounts, "usd")
        everything = classify_records(
            records, PrecheckEntity.discounts, "usd", include_one_time=True
        )

        assert subscriptions_only[0].reason_code == "discount_products_not_importable"
        assert everything[0].status == PrecheckRecordStatus.importable

    def test_product_without_importable_price_skipped(self) -> None:
        # The classifier must agree with the importer: a product whose only price
        # can't be imported is skipped, not promised as importable.
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[
                    build_price(pricing_scheme=CanonicalPricingScheme.tiered),
                ],
            ),
        ]

        items = classify_records(records, PrecheckEntity.products, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "no_importable_price"

    def test_unreadable_discount_and_its_subscriptions_skipped(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            canonical_discount(products_unreadable=True),
            build_subscription(
                source_id="sub_1",
                has_discount=True,
                discount_source_ids=["coupon_1"],
            ),
        ]

        [discount] = classify_records(records, PrecheckEntity.discounts, "usd")
        [subscription] = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert discount.status == PrecheckRecordStatus.skipped
        assert discount.reason_code == "discount_products_unreadable"
        assert subscription.status == PrecheckRecordStatus.skipped
        assert subscription.reason_code == "subscription_discount_not_importable"

    def test_subscription_with_importable_discount_imports(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            canonical_discount(),
            build_subscription(
                source_id="sub_1",
                has_discount=True,
                discount_source_ids=["coupon_1"],
            ),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].reason_code is None
        assert items[0].discount_name == "Launch"
        assert items[0].discount_code == "LAUNCH"
        assert items[0].cancels_at_period_end is False

    @pytest.mark.parametrize(
        ("discount", "amount", "expected"),
        [
            pytest.param(canonical_discount(basis_points=5000), 299, 149, id="half"),
            pytest.param(canonical_discount(basis_points=10000), 299, 0, id="free"),
            pytest.param(
                canonical_discount(
                    discount_type=CanonicalDiscountType.fixed, amounts={"usd": 500}
                ),
                1000,
                500,
                id="fixed",
            ),
            pytest.param(
                canonical_discount(
                    discount_type=CanonicalDiscountType.fixed, amounts={"usd": 2000}
                ),
                1000,
                0,
                id="fixed_above_price",
            ),
        ],
    )
    def test_subscription_shows_renewal_amount_after_discount(
        self, discount: CanonicalDiscount, amount: int, expected: int
    ) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[build_price(source_id="price_1", amount=amount)],
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            discount,
            build_subscription(
                source_id="sub_1",
                has_discount=True,
                discount_source_ids=["coupon_1"],
            ),
        ]

        [item] = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert item.amount == amount
        assert item.discounted_amount == expected
        assert item.discount_duration == discount.duration

    @pytest.mark.parametrize(
        ("renews_at", "expected"),
        [
            pytest.param(datetime(2026, 2, 1, tzinfo=UTC), 900, id="within"),
            pytest.param(datetime(2026, 4, 1, tzinfo=UTC), None, id="ended"),
        ],
    )
    def test_repeating_discount_renewal_amount(
        self, renews_at: datetime, expected: int | None
    ) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            canonical_discount(
                duration=CanonicalDiscountDuration.repeating, duration_in_months=3
            ),
            replace(
                build_subscription(
                    source_id="sub_1",
                    has_discount=True,
                    discount_source_ids=["coupon_1"],
                    discount_started_at=datetime(2026, 1, 1, tzinfo=UTC),
                ),
                current_period_end=renews_at,
            ),
        ]

        [item] = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert item.discount_duration_in_months == 3
        assert item.discounted_amount == expected

    def test_repeating_discount_ending_before_trial_end_has_no_renewal_amount(
        self,
    ) -> None:
        trial_end = datetime.now(UTC) + timedelta(days=200)
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            canonical_discount(
                duration=CanonicalDiscountDuration.repeating, duration_in_months=3
            ),
            replace(
                build_subscription(
                    source_id="sub_1",
                    has_discount=True,
                    discount_source_ids=["coupon_1"],
                    discount_started_at=datetime.now(UTC),
                ),
                current_period_end=datetime.now(UTC) + timedelta(days=30),
                trial_end=trial_end,
            ),
        ]

        [item] = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert item.discounted_amount is None

    def test_subscription_without_discount_has_no_discounted_amount(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(),
        ]

        [item] = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert item.discounted_amount is None
        assert item.discount_duration is None

    def test_cancel_at_period_end_stays_importable(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            replace(build_subscription(), cancel_at_period_end=True),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].cancels_at_period_end is True

    def test_subscription_keeps_first_importable_coupon(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            canonical_discount(source_id="coupon_bad", name="Bad", basis_points=0),
            canonical_discount(source_id="coupon_ok", name="Keep", code="KEEP"),
            build_subscription(
                source_id="sub_1",
                has_discount=True,
                discount_source_ids=["coupon_bad", "coupon_ok"],
            ),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].discount_name == "Keep"
        assert items[0].discount_code == "KEEP"

    def test_discount_classifies_as_importable(self) -> None:
        records: list[CanonicalRecord] = [
            canonical_discount(),
        ]

        items = classify_records(records, PrecheckEntity.discounts, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].title == "Launch"
        assert items[0].subtitle == "LAUNCH"

    def test_product_restricted_discount_skipped_when_products_are_not_importable(
        self,
    ) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[
                    build_price(pricing_scheme=CanonicalPricingScheme.tiered),
                ],
            ),
            canonical_discount(product_source_ids=["prod_1"]),
        ]

        items = classify_records(records, PrecheckEntity.discounts, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "discount_products_not_importable"

    def test_kept_repeating_coupon_without_its_own_start_is_skipped(self) -> None:
        first_start = datetime(2023, 11, 14, 22, 13, 20, tzinfo=UTC)
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            canonical_discount(source_id="coupon_bad", name="Bad", basis_points=0),
            canonical_discount(
                source_id="coupon_ok",
                name="Keep",
                code="KEEP",
                duration=CanonicalDiscountDuration.repeating,
                duration_in_months=3,
            ),
            build_subscription(
                source_id="sub_1",
                has_discount=True,
                discount_source_ids=["coupon_bad", "coupon_ok"],
                discount_started_at=first_start,
                discount_starts={"coupon_bad": first_start},
            ),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "subscription_discount_missing_start"

    def test_subscription_with_unresolved_discount_skipped(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(source_id="sub_1", has_discount=True),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "subscription_discount_not_importable"

    @pytest.mark.parametrize(
        ("block", "snippet"),
        [
            (
                "subscription_stacked_discounts",
                "stacks discounts Polar can't combine",
            ),
            (
                "subscription_customer_discount",
                "also applies to other purchases",
            ),
            (
                "subscription_item_discount",
                "one item of this subscription",
            ),
            (
                "subscription_scheduled_discount",
                "future phase of this subscription",
            ),
            (
                "subscription_invoice_item_discount",
                "invoice item on this subscription",
            ),
        ],
    )
    def test_discount_block_skips_before_other_subscription_reasons(
        self, block: str, snippet: str
    ) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            canonical_discount(),
            build_subscription(
                source_id="sub_1",
                has_discount=True,
                discount_source_ids=["coupon_1"],
                discount_block=block,
                line_item_count=2,
            ),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == block
        assert items[0].reason is not None
        assert snippet in items[0].reason
        assert "stays on Stripe" in items[0].reason

    def test_fixed_amount_in_another_currency_stays_on_stripe(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            canonical_discount(
                discount_type=CanonicalDiscountType.fixed,
                amounts={"usd": 500},
            ),
            build_subscription(
                source_id="sub_1",
                has_discount=True,
                discount_source_ids=["coupon_1"],
                currency="eur",
            ),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "subscription_discount_currency"
        assert items[0].reason is not None
        assert "fixed amount off in a currency" in items[0].reason

    def test_fixed_amount_in_the_subscription_currency_imports(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            canonical_discount(
                discount_type=CanonicalDiscountType.fixed,
                amounts={"usd": 500},
            ),
            build_subscription(
                source_id="sub_1",
                has_discount=True,
                discount_source_ids=["coupon_1"],
                currency="usd",
            ),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].reason_code is None

    def test_prices_drop_unsupported_scheme(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[build_price(source_id="price_ok")],
            ),
            build_product(
                product_source_id="prod_2",
                name="Metered",
                prices=[
                    build_price(
                        source_id="price_metered",
                        pricing_scheme=CanonicalPricingScheme.metered,
                    )
                ],
            ),
        ]

        items = classify_records(records, PrecheckEntity.prices, "usd")

        by_id = {item.source_id: item for item in items}
        assert by_id["price_ok"].status == PrecheckRecordStatus.importable
        assert by_id["price_metered"].status == PrecheckRecordStatus.skipped
        assert by_id["price_metered"].reason_code == "unsupported_pricing_scheme"

    def test_missing_country_is_importable_with_info(self) -> None:
        records: list[CanonicalRecord] = [
            build_customer(source_id="cus_1", email="a@example.com", country=None)
        ]

        items = classify_records(records, PrecheckEntity.customers, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].reason_code == "customer_missing_country"
        assert items[0].reason_level == PrecheckReasonLevel.info
        assert items[0].customer_country is None
        assert items[0].customer_country_hint is None

    def test_dropped_tax_id_requires_action(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            replace(build_customer(country="FR"), tax_id_dropped=True),
            build_subscription(source_id="sub_1"),
        ]

        customer_items = classify_records(records, PrecheckEntity.customers, "usd")
        subscription_items = classify_records(
            records, PrecheckEntity.subscriptions, "usd"
        )

        for item in (customer_items[0], subscription_items[0]):
            assert item.status == PrecheckRecordStatus.importable
            assert item.reason_code == "customer_tax_id_dropped"
            assert item.reason_level == PrecheckReasonLevel.action_required

    def test_tax_exempt_customer_requires_action(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            replace(build_customer(country="US"), tax_exempt=True),
            build_subscription(source_id="sub_1"),
        ]

        customer_items = classify_records(records, PrecheckEntity.customers, "usd")
        subscription_items = classify_records(
            records, PrecheckEntity.subscriptions, "usd"
        )

        for item in (customer_items[0], subscription_items[0]):
            assert item.status == PrecheckRecordStatus.importable
            assert item.reason_code == "customer_tax_exempt"
            assert item.reason_level == PrecheckReasonLevel.action_required

    def test_payment_method_country_is_used_with_info(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            CanonicalCustomer(
                source_id="cus_1",
                email="a@example.com",
                name="A",
                country=None,
                country_hint="DE",
            ),
            build_subscription(
                source_id="sub_1",
                payment_method=CanonicalPaymentMethod(
                    source_id="pm_1",
                    type=CanonicalPaymentMethodType.card,
                    billing_country="FR",
                    card_country="US",
                ),
            ),
        ]

        customer_items = classify_records(records, PrecheckEntity.customers, "usd")
        subscription_items = classify_records(
            records, PrecheckEntity.subscriptions, "usd"
        )

        assert customer_items[0].customer_country == "DE"
        assert customer_items[0].customer_country_hint == "DE"
        assert customer_items[0].reason_code == "customer_country_from_payment_method"
        assert customer_items[0].reason_level == PrecheckReasonLevel.info
        assert subscription_items[0].customer_country == "DE"
        assert subscription_items[0].customer_country_hint == "DE"
        assert (
            subscription_items[0].reason_code == "customer_country_from_payment_method"
        )

    def test_trialing_subscription_is_importable_with_info(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(source_id="sub_1", trialing=True),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].reason_code == "subscription_trialing"
        assert items[0].reason_level == PrecheckReasonLevel.info

    def test_missing_payment_method_is_importable_with_info(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(source_id="sub_1", payment_method=None),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].reason_code == "payment_method_missing"
        assert items[0].reason_level == PrecheckReasonLevel.info
        assert items[0].payment_method_type is None

    @pytest.mark.parametrize(
        "payment_method_type",
        [
            CanonicalPaymentMethodType.link,
            CanonicalPaymentMethodType.sepa_debit,
            CanonicalPaymentMethodType.us_bank_account,
            CanonicalPaymentMethodType.paypal,
        ],
    )
    def test_payment_method_reentry_is_importable_with_info(
        self, payment_method_type: CanonicalPaymentMethodType
    ) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(
                source_id="sub_1",
                payment_method=CanonicalPaymentMethod(
                    source_id="pm_1", type=payment_method_type
                ),
            ),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].reason_code == "payment_method_requires_reentry"
        assert items[0].reason is not None
        assert "another card copied" in items[0].reason
        assert items[0].reason_level == PrecheckReasonLevel.info
        assert items[0].payment_method_type == payment_method_type
        assert items[0].payment_method_assessment == (
            PaymentMethodAssessment.paypal
            if payment_method_type == CanonicalPaymentMethodType.paypal
            else PaymentMethodAssessment.not_copyable
        )

    @pytest.mark.parametrize(
        ("card_country", "billing_country", "assessment", "reason_code"),
        [
            (
                "IN",
                "US",
                PaymentMethodAssessment.india_card,
                "payment_method_india_card",
            ),
            (
                None,
                "IN",
                PaymentMethodAssessment.india_card,
                "payment_method_india_card",
            ),
            ("US", "IN", PaymentMethodAssessment.copyable, None),
            (None, None, PaymentMethodAssessment.copyable, None),
        ],
    )
    def test_india_card_is_importable_with_info(
        self,
        card_country: str | None,
        billing_country: str | None,
        assessment: PaymentMethodAssessment,
        reason_code: str | None,
    ) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(
                source_id="sub_1",
                payment_method=CanonicalPaymentMethod(
                    source_id="pm_1",
                    type=CanonicalPaymentMethodType.card,
                    card_country=card_country,
                    billing_country=billing_country,
                ),
            ),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].payment_method_assessment == assessment
        assert items[0].reason_code == reason_code

    def test_skipped_record_carries_its_level(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(
                source_id="sub_1",
                collection_method=CanonicalCollectionMethod.send_invoice,
            ),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_level == PrecheckReasonLevel.action_required

    @pytest.mark.parametrize(("old_is_default", "shown"), [(False, 1200), (True, 1000)])
    def test_two_prices_in_one_currency_import_on_one_product(
        self, old_is_default: bool, shown: int
    ) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[
                    build_price(
                        source_id="price_old",
                        amount=1000,
                        is_default=old_is_default,
                        created_at=datetime(2026, 1, 1, tzinfo=UTC),
                    ),
                    build_price(
                        source_id="price_new",
                        amount=1200,
                        created_at=datetime(2026, 2, 1, tzinfo=UTC),
                    ),
                ],
            )
        ]

        items = classify_records(records, PrecheckEntity.products, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].reason_code is None
        assert items[0].amount == shown

    def test_subscription_on_a_legacy_price_imports(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[
                    build_price(source_id="price_old", amount=1000),
                    build_price(source_id="price_new", amount=1200, is_default=True),
                ],
            ),
            build_customer(),
            replace(build_subscription(), price_source_id="price_old"),
        ]

        [subscription] = classify_records(records, PrecheckEntity.subscriptions, "usd")
        prices = {
            item.source_id: item
            for item in classify_records(records, PrecheckEntity.prices, "usd")
        }

        assert subscription.status == PrecheckRecordStatus.importable
        assert subscription.amount == 1000
        assert prices["price_old"].status == PrecheckRecordStatus.importable
        assert prices["price_old"].reason_code == "legacy_price"
        assert prices["price_old"].reason_level == PrecheckReasonLevel.info
        assert prices["price_new"].reason_code is None

    def test_one_price_per_currency_imports(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[
                    build_price(source_id="price_usd", currency="usd"),
                    build_price(source_id="price_eur", currency="eur"),
                ],
            )
        ]

        items = classify_records(records, PrecheckEntity.products, "usd")

        assert items[0].status == PrecheckRecordStatus.importable

    def test_a_dropped_price_does_not_count_as_a_collision(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[
                    build_price(source_id="price_ok", amount=1000),
                    build_price(
                        source_id="price_tiered",
                        amount=1200,
                        pricing_scheme=CanonicalPricingScheme.tiered,
                    ),
                ],
            )
        ]

        items = classify_records(records, PrecheckEntity.products, "usd")

        assert items[0].status == PrecheckRecordStatus.importable

    def test_product_row_shows_a_price_that_will_import(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[
                    build_price(
                        source_id="price_tiered",
                        amount=99,
                        pricing_scheme=CanonicalPricingScheme.tiered,
                    ),
                    build_price(source_id="price_ok", amount=1000),
                ],
            )
        ]

        items = classify_records(records, PrecheckEntity.products, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].amount == 1000

    def test_subscription_skipped_when_its_customer_was_not_extracted(self) -> None:
        subscription = replace(
            build_subscription(source_id="sub_1"), customer_source_id="cus_gone"
        )
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            subscription,
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "subscription_customer_not_importable"

    def test_product_without_default_currency_price_skipped(self) -> None:
        # Polar requires a price in the organization's default currency, so the
        # classifier must not promise a product the importer would reject.
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[build_price(source_id="price_eur", currency="eur")],
            )
        ]

        items = classify_records(records, PrecheckEntity.products, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "missing_default_currency_price"
        assert items[0].reason_level == PrecheckReasonLevel.action_required

    def test_short_product_name_skipped(self) -> None:
        # The classifier must agree with the importer: a name Polar's schema
        # rejects is skipped, not promised as importable (which would crash).
        records: list[CanonicalRecord] = [
            build_product(product_source_id="prod_1", name="AB"),
        ]

        items = classify_records(records, PrecheckEntity.products, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "product_name_too_short"
        assert items[0].reason_level == PrecheckReasonLevel.action_required

    def test_subscription_of_product_without_default_currency_price_skipped(
        self,
    ) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[build_price(source_id="price_1", currency="eur")],
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(source_id="sub_1"),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "missing_default_currency_price"

    def test_product_already_in_polar_is_annotated_not_skipped(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(product_source_id="prod_1", name="Pro")
        ]

        items = classify_records(records, PrecheckEntity.products, "usd", {"pro"})

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].reason_code == "product_exists_in_polar"
        assert items[0].reason_level == PrecheckReasonLevel.info

    def test_duplicate_customer_email_skipped(self) -> None:
        records: list[CanonicalRecord] = [
            build_customer(source_id="cus_1", email="same@example.com"),
            build_customer(source_id="cus_2", email="same@example.com"),
        ]

        items = classify_records(records, PrecheckEntity.customers, "usd")

        by_id = {item.source_id: item for item in items}
        assert by_id["cus_1"].status == PrecheckRecordStatus.importable
        assert by_id["cus_2"].status == PrecheckRecordStatus.skipped
        assert by_id["cus_2"].reason_code == "duplicate_customer_email"
        assert by_id["cus_2"].reason_level == PrecheckReasonLevel.action_required

    def test_customer_without_email_skipped(self) -> None:
        # The classifier must agree with the importer: a customer with no email
        # is skipped, not promised as importable.
        records: list[CanonicalRecord] = [build_customer(source_id="cus_1", email="")]

        items = classify_records(records, PrecheckEntity.customers, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "customer_missing_email"

    def test_subscription_status_drop(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(source_id="sub_1"),
            build_subscription(
                source_id="sub_2", status=CanonicalSubscriptionStatus.past_due
            ),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        by_id = {item.source_id: item for item in items}
        assert by_id["sub_1"].status == PrecheckRecordStatus.importable
        assert by_id["sub_1"].title == "a@example.com"
        assert by_id["sub_2"].status == PrecheckRecordStatus.skipped
        assert by_id["sub_2"].reason_code == "subscription_not_importable"

    def test_paused_collection_drops_subscription(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(source_id="sub_1", paused_collection=True),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "subscription_paused_collection"

    @pytest.mark.parametrize(
        ("fields", "reason_code"),
        [
            pytest.param(
                {"cancel_at": datetime(2030, 3, 1, tzinfo=UTC)},
                "subscription_scheduled_end",
                id="ends-on-a-set-date",
            ),
            pytest.param(
                {
                    "cancel_at": datetime(2030, 3, 1, tzinfo=UTC),
                    "cancel_at_period_end": True,
                },
                None,
                id="ends-with-the-period",
            ),
            pytest.param(
                {"has_scheduled_changes": True},
                "subscription_scheduled_change",
                id="schedule-changes-it-later",
            ),
            pytest.param(
                {"managed_payments": True},
                "subscription_managed_payments",
                id="sold-through-managed-payments",
            ),
            pytest.param(
                {"has_pending_invoice_items": True},
                "subscription_pending_invoice_items",
                id="pending-invoice-items",
            ),
        ],
    )
    def test_scheduled_end_drops_subscription(
        self, fields: dict[str, Any], reason_code: str | None
    ) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            replace(build_subscription(source_id="sub_1"), **fields),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].reason_code == reason_code
        assert items[0].status == (
            PrecheckRecordStatus.importable
            if reason_code is None
            else PrecheckRecordStatus.skipped
        )

    def test_schedule_needs_the_merchant_to_release_it(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(),
            build_customer(),
            replace(build_subscription(), has_scheduled_changes=True),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].reason_code == "subscription_scheduled_change"
        assert items[0].reason_level == PrecheckReasonLevel.action_required

    def test_zero_quantity_drops_subscription(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(source_id="sub_1", quantity=0),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "unsupported_quantity"

    @pytest.mark.parametrize(
        ("balance", "wording"), [(-500, "credit balance"), (500, "owes a balance")]
    )
    def test_customer_balance_drops_subscription(
        self, balance: int, wording: str
    ) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            replace(build_subscription(source_id="sub_1"), customer_balance=balance),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "subscription_customer_balance"
        assert items[0].reason_level == PrecheckReasonLevel.action_required
        assert wording in (items[0].reason or "")


def classify_subscription(
    subscription: CanonicalSubscription, *extra: CanonicalRecord
) -> list[MerchantMigrationRecordItem]:
    records: list[CanonicalRecord] = [
        build_product(prices=[build_price(source_id="price_1")]),
        build_product(
            product_source_id="prod_slot",
            name="+ 1 Project",
            prices=[
                build_price(source_id="price_slot", amount=250),
                build_price(source_id="price_slot_cent", amount=1),
            ],
        ),
        build_customer(),
        *extra,
        subscription,
    ]
    return classify_records(records, PrecheckEntity.subscriptions, "usd")


class TestClassifyAddOns:
    def test_plan_with_add_on_and_unrestricted_coupon_imports(self) -> None:
        items = classify_subscription(
            build_subscription(
                line_item_count=2,
                add_on=canonical_add_on(),
                has_discount=True,
                discount_source_ids=["coupon_1"],
            ),
            canonical_discount(),
        )

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].reason_code == "subscription_add_on"
        assert items[0].reason_level == PrecheckReasonLevel.info
        assert "2 × '+ 1 Project'" in (items[0].reason or "")
        assert items[0].discount_name == "Launch"

    @pytest.mark.parametrize(
        ("subscription_fields", "add_on_fields", "code"),
        [
            pytest.param(
                {},
                {"pricing_scheme": CanonicalPricingScheme.tiered},
                "unsupported_add_on_price",
                id="tiered",
            ),
            pytest.param(
                {},
                {"price_source_id": "price_gone"},
                "subscription_add_on_price_missing",
                id="price-not-in-the-catalog",
            ),
            pytest.param(
                {},
                {"price_source_id": "price_slot_cent"},
                "subscription_add_on_price_missing",
                id="price-the-catalog-rejects",
            ),
            pytest.param(
                {"price_tax_behavior": TaxBehavior.exclusive},
                {"price_tax_behavior": TaxBehavior.inclusive},
                "add_on_tax_mismatch",
                id="taxed-differently",
            ),
            pytest.param(
                {}, {"tax_rates_differ": True}, "add_on_tax_mismatch", id="tax-rates"
            ),
            pytest.param(
                {}, {"quantity": 0}, "unsupported_add_on_quantity", id="zero-units"
            ),
        ],
    )
    def test_add_on_polar_cannot_bill_the_same_stays_on_the_source(
        self,
        subscription_fields: dict[str, Any],
        add_on_fields: dict[str, Any],
        code: str,
    ) -> None:
        items = classify_subscription(
            build_subscription(
                line_item_count=2,
                add_on=replace(canonical_add_on(), **add_on_fields),
                **subscription_fields,
            )
        )

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == code

    def test_coupon_restricted_to_some_products_stays_on_the_source(self) -> None:
        items = classify_subscription(
            build_subscription(
                line_item_count=2,
                add_on=canonical_add_on(),
                has_discount=True,
                discount_source_ids=["coupon_1"],
            ),
            canonical_discount(product_source_ids=["prod_1"]),
        )

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "subscription_add_on_discount"


class TestSummarizeRecords:
    def test_counts_match_classification(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(product_source_id="prod_1", name="Pro"),
            build_product(
                product_source_id="prod_2", name="Legacy", recurring_interval=None
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
        ]

        summaries = {s.entity: s for s in summarize_records(records, "usd")}

        assert summaries[PrecheckEntity.products].total == 2
        assert summaries[PrecheckEntity.products].importable == 1
        assert summaries[PrecheckEntity.products].skipped == 1
        assert summaries[PrecheckEntity.customers].total == 1
        assert summaries[PrecheckEntity.subscriptions].total == 0

        for entity, summary in summaries.items():
            items = classify_records(records, entity, "usd")
            importable = sum(
                1 for i in items if i.status == PrecheckRecordStatus.importable
            )
            assert summary.total == len(items)
            assert summary.importable == importable
            assert summary.skipped == len(items) - importable


class TestClassifyCascade:
    def test_same_product_multiple_intervals_not_duplicate(self) -> None:
        # One source product split into two interval rows keeps its source id and
        # must not be flagged as a duplicate name.
        records: list[CanonicalRecord] = [
            build_product(
                source_id="prod_1:month:1",
                product_source_id="prod_1",
                name="Pro",
                recurring_interval="month",
            ),
            build_product(
                source_id="prod_1:year:1",
                product_source_id="prod_1",
                name="Pro",
                recurring_interval="year",
            ),
        ]

        items = classify_records(records, PrecheckEntity.products, "usd")

        assert len(items) == 2
        assert all(i.status == PrecheckRecordStatus.importable for i in items)

    def test_distinct_products_same_name_both_import(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(product_source_id="prod_1", name="Pro"),
            build_product(product_source_id="prod_2", name="Pro"),
        ]

        items = classify_records(records, PrecheckEntity.products, "usd")

        by_id = {item.source_id: item for item in items}
        for source_id in ("prod_1", "prod_2"):
            assert by_id[source_id].status == PrecheckRecordStatus.importable
            assert by_id[source_id].reason_code == "duplicate_product_name"
            assert by_id[source_id].reason_level == PrecheckReasonLevel.info

    def test_price_skipped_when_parent_product_skipped(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                name="Legacy",
                recurring_interval=None,
                prices=[build_price(source_id="price_1")],
            ),
        ]

        items = classify_records(records, PrecheckEntity.prices, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "one_time_product"

    def test_subscription_skipped_when_product_skipped(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                name="Legacy",
                recurring_interval=None,
                prices=[build_price(source_id="price_1")],
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(source_id="sub_1"),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "one_time_product"

    def test_subscription_skipped_when_customer_skipped(self) -> None:
        duplicate_customer_subscription = replace(
            build_subscription(source_id="sub_2"), customer_source_id="cus_2"
        )
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="dup@example.com"),
            build_customer(source_id="cus_2", email="dup@example.com"),
            duplicate_customer_subscription,
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "duplicate_customer_email"

    def test_subscription_imports_when_its_product_shares_a_name(self) -> None:
        subscription = replace(
            build_subscription(source_id="sub_2"), price_source_id="price_2"
        )
        records: list[CanonicalRecord] = [
            build_product(
                source_id="prod_1:month:1",
                product_source_id="prod_1",
                name="Pro",
                prices=[build_price(source_id="price_1")],
            ),
            build_product(
                source_id="prod_2:month:1",
                product_source_id="prod_2",
                name="Pro",
                prices=[build_price(source_id="price_2")],
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            subscription,
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.importable

    def test_subscription_skipped_when_price_not_extracted(self) -> None:
        # The subscription runs on a price Stripe no longer has a catalog row
        # for (deleted product). Archived products are extracted.
        subscription = replace(
            build_subscription(source_id="sub_1"),
            price_source_id="price_deleted",
        )
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1", prices=[build_price(source_id="price_1")]
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            subscription,
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "subscription_product_not_importable"
        assert items[0].reason is not None
        assert "deleted" in items[0].reason
        assert items[0].product_name is None

    def test_subscription_skipped_when_it_pays_in_another_currency(self) -> None:
        subscription = replace(
            build_subscription(source_id="sub_1"),
            price_source_id="price_1",
            currency="php",
        )
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[build_price(source_id="price_1", amount=30000)],
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            subscription,
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "subscription_currency_mismatch"
        assert items[0].reason is not None
        assert "pays in PHP" in items[0].reason
        assert items[0].amount is None

    def test_subscription_skipped_when_its_currency_is_unknown(self) -> None:
        subscription = replace(
            build_subscription(source_id="sub_1"),
            price_source_id="price_1",
            currency=None,
        )
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                prices=[build_price(source_id="price_1")],
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            subscription,
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.skipped
        assert items[0].reason_code == "subscription_currency_unknown"

    def test_subscription_on_archived_catalog_product_imports(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                source_id="prod_archived:month:1",
                product_source_id="prod_archived",
                prices=[build_price(source_id="price_archived")],
                archived=True,
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            replace(
                build_subscription(source_id="sub_1"),
                price_source_id="price_archived",
            ),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].product_name == "Pro"

    def test_archived_price_sibling_does_not_drop_live_product(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                source_id="prod_1:month:1",
                prices=[build_price(source_id="price_1", amount=1000)],
            ),
            build_product(
                source_id="prod_1:month:1:archived",
                prices=[build_price(source_id="price_archived", amount=500)],
                archived=True,
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            build_subscription(source_id="sub_live"),
            replace(
                build_subscription(source_id="sub_legacy"),
                price_source_id="price_archived",
            ),
        ]

        products = classify_records(records, PrecheckEntity.products, "usd")
        subscriptions = classify_records(records, PrecheckEntity.subscriptions, "usd")
        by_sub = {item.source_id: item for item in subscriptions}

        assert len(products) == 2
        assert all(item.status == PrecheckRecordStatus.importable for item in products)
        assert by_sub["sub_live"].status == PrecheckRecordStatus.importable
        assert by_sub["sub_legacy"].status == PrecheckRecordStatus.importable

    def test_subscription_uses_currency_option_on_shared_price_id(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(
                prices=[
                    build_price(source_id="price_1", currency="eur", amount=900),
                    build_price(source_id="price_1", currency="usd", amount=1000),
                ]
            ),
            build_customer(),
            build_subscription(currency="usd"),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].currency == "usd"
        assert items[0].amount == 1000

    def test_subscription_carries_its_product_and_customer_detail(self) -> None:
        subscription = replace(
            build_subscription(),
            automatic_tax=True,
            price_tax_behavior=TaxBehavior.exclusive,
        )
        records: list[CanonicalRecord] = [
            build_product(
                product_source_id="prod_1",
                name="Pro",
                recurring_interval="month",
                recurring_interval_count=3,
            ),
            build_customer(source_id="cus_1", email="a@example.com"),
            subscription,
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].product_name == "Pro"
        assert items[0].product_source_id == "prod_1"
        assert items[0].recurring_interval == "month"
        assert items[0].recurring_interval_count == 3
        assert items[0].customer_name == "A"
        assert items[0].customer_email == "a@example.com"
        assert items[0].customer_source_id == "cus_1"
        assert items[0].customer_country == "US"
        assert items[0].automatic_tax is True
        assert items[0].tax_behavior == TaxBehavior.exclusive

    @pytest.mark.parametrize(
        ("fields", "expected_code"),
        [
            ({"automatic_tax": True}, "subscription_tax_behavior_unspecified"),
            (
                {"automatic_tax": True, "price_tax_behavior": TaxBehavior.exclusive},
                None,
            ),
            (
                {"automatic_tax": True, "tax_behavior": TaxBehavior.exclusive},
                None,
            ),
            ({"automatic_tax": False}, None),
        ],
    )
    def test_unspecified_price_tax_behavior_requires_action(
        self, fields: dict[str, Any], expected_code: str | None
    ) -> None:
        records: list[CanonicalRecord] = [
            build_product(),
            build_customer(),
            replace(build_subscription(), **fields),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].reason_code == expected_code
        if expected_code is not None:
            assert items[0].reason_level == PrecheckReasonLevel.action_required

    def test_unspecified_price_tax_behavior_outranks_customer_notes(self) -> None:
        records: list[CanonicalRecord] = [
            build_product(),
            replace(build_customer(), tax_id_dropped=True),
            replace(build_subscription(), automatic_tax=True),
        ]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].reason_code == "subscription_tax_behavior_unspecified"

    def test_subscription_keeps_its_customer_id_when_the_customer_is_missing(
        self,
    ) -> None:
        records: list[CanonicalRecord] = [build_product(), build_subscription()]

        items = classify_records(records, PrecheckEntity.subscriptions, "usd")

        assert items[0].customer_source_id == "cus_1"
        assert items[0].customer_name is None


class TestPlanProductImports:
    def test_importable_product_lists_its_prices(self) -> None:
        product = build_product(prices=[build_price(source_id="price_1")])

        plans = plan_product_imports([product], "usd")

        plan = plans[product.source_id]
        assert plan.importable is True
        assert plan.importable_prices == {("price_1", "usd")}

    def test_one_time_product_is_skipped(self) -> None:
        product = build_product(source_id="prod_1:one_time", recurring_interval=None)

        plan = plan_product_imports([product], "usd")[product.source_id]

        assert plan.importable is False
        assert plan.skip is not None
        assert plan.skip.code == "one_time_product"

    def test_one_time_product_imports_with_everything(self) -> None:
        product = build_product(
            source_id="prod_1:one_time",
            recurring_interval=None,
            prices=[
                build_price(source_id="price_live"),
                build_price(source_id="price_checkout", active=False),
            ],
        )

        plan = plan_product_imports([product], "usd", include_one_time=True)[
            product.source_id
        ]

        assert plan.importable is True
        assert plan.importable_prices == {("price_live", "usd")}

    @pytest.mark.parametrize(
        ("archived", "active"),
        [(True, True), (False, False)],
    )
    def test_one_time_product_not_for_sale_is_skipped(
        self, archived: bool, active: bool
    ) -> None:
        product = build_product(
            source_id="prod_1:one_time",
            recurring_interval=None,
            prices=[build_price(active=active)],
            archived=archived,
        )

        plan = plan_product_imports([product], "usd", include_one_time=True)[
            product.source_id
        ]

        assert plan.skip is not None
        assert plan.skip.code == "one_time_product_not_for_sale"

    def test_drops_unsupported_prices_but_keeps_the_rest(self) -> None:
        product = build_product(
            prices=[
                build_price(source_id="price_ok"),
                build_price(
                    source_id="price_bad",
                    pricing_scheme=CanonicalPricingScheme.tiered,
                ),
            ]
        )

        plan = plan_product_imports([product], "usd")[product.source_id]

        assert plan.importable is True
        assert plan.importable_prices == {("price_ok", "usd")}

    def test_product_with_no_importable_price_is_skipped(self) -> None:
        product = build_product(
            prices=[
                build_price(
                    source_id="price_bad",
                    pricing_scheme=CanonicalPricingScheme.metered,
                )
            ]
        )

        plan = plan_product_imports([product], "usd")[product.source_id]

        assert plan.importable is False
        assert plan.skip is not None
        assert plan.skip.code == "no_importable_price"

    def test_product_without_default_currency_price_is_skipped(self) -> None:
        product = build_product(
            prices=[build_price(source_id="price_eur", currency="eur")]
        )

        plan = plan_product_imports([product], "usd")[product.source_id]

        assert plan.importable is False
        assert plan.skip is not None
        assert plan.skip.code == "missing_default_currency_price"

    def test_short_product_name_is_skipped(self) -> None:
        product = build_product(name="AB")

        plan = plan_product_imports([product], "usd")[product.source_id]

        assert plan.importable is False
        assert plan.skip is not None
        assert plan.skip.code == "product_name_too_short"
        assert plan.importable_prices == set()

    def test_default_currency_price_keeps_the_other_currencies(self) -> None:
        product = build_product(
            prices=[
                build_price(source_id="price_usd", currency="usd"),
                build_price(source_id="price_eur", currency="eur"),
            ]
        )

        plan = plan_product_imports([product], "usd")[product.source_id]

        assert plan.importable is True
        assert plan.importable_prices == {
            ("price_usd", "usd"),
            ("price_eur", "eur"),
        }

    def test_products_sharing_a_name_both_import(self) -> None:
        first = build_product(source_id="prod_1:month:1", product_source_id="prod_1")
        second = build_product(source_id="prod_2:month:1", product_source_id="prod_2")

        plans = plan_product_imports([first, second], "usd")

        assert plans[first.source_id].importable is True
        assert plans[second.source_id].importable is True


class TestArchivedPriceKeys:
    def test_other_amounts_in_a_sold_currency_are_archived(self) -> None:
        product = build_product(
            prices=[
                build_price(source_id="price_sold", amount=1200, is_default=True),
                build_price(source_id="price_same", amount=1200),
                build_price(source_id="price_old", amount=1000),
                build_price(
                    source_id="price_tiered",
                    amount=500,
                    pricing_scheme=CanonicalPricingScheme.tiered,
                ),
                build_price(source_id="price_eur", currency="eur", amount=900),
            ]
        )

        assert archived_price_keys(product, "usd") == {("price_old", "usd")}

    def test_a_default_multi_currency_price_is_sold_in_every_currency(self) -> None:
        product = build_product(
            prices=[
                build_price(source_id="price_new", amount=1200, is_default=True),
                build_price(
                    source_id="price_new", currency="eur", amount=1100, is_default=True
                ),
                build_price(source_id="price_old", amount=1000),
                build_price(source_id="price_old", currency="eur", amount=900),
            ]
        )

        assert archived_price_keys(product, "usd") == {
            ("price_old", "usd"),
            ("price_old", "eur"),
        }

    def test_a_live_product_never_sells_an_inactive_price(self) -> None:
        product = build_product(
            prices=[
                build_price(
                    source_id="price_live",
                    amount=1000,
                    created_at=datetime(2026, 1, 1, tzinfo=UTC),
                ),
                build_price(
                    source_id="price_stopped",
                    amount=1200,
                    is_default=True,
                    created_at=datetime(2026, 2, 1, tzinfo=UTC),
                    active=False,
                ),
                build_price(
                    source_id="price_eur_stopped",
                    currency="eur",
                    amount=900,
                    active=False,
                ),
            ]
        )

        assert imports_archived(product, "usd") is False
        assert archived_price_keys(product, "usd") == {
            ("price_stopped", "usd"),
            ("price_eur_stopped", "eur"),
        }


class TestImportsArchived:
    def test_a_live_product_no_longer_sold_in_the_default_currency(self) -> None:
        product = build_product(
            prices=[
                build_price(source_id="price_old", amount=1000, active=False),
                build_price(source_id="price_eur", currency="eur", amount=900),
            ]
        )

        [item] = classify_records([product], PrecheckEntity.products, "usd")

        assert imports_archived(product, "usd") is True
        assert archived_price_keys(product, "usd") == set()
        assert item.status == PrecheckRecordStatus.importable
        assert item.reason_code == "product_not_sold_in_default_currency"
        assert item.reason_level == PrecheckReasonLevel.action_required

    def test_a_live_product_sold_in_the_default_currency(self) -> None:
        product = build_product(
            prices=[
                build_price(source_id="price_new", amount=1000),
                build_price(source_id="price_old", amount=800, active=False),
            ]
        )

        [item] = classify_records([product], PrecheckEntity.products, "usd")

        assert imports_archived(product, "usd") is False
        assert item.reason_code is None


class TestPlanCustomerImports:
    def test_unique_customers_are_importable(self) -> None:
        customer = build_customer(source_id="cus_1", email="a@example.com")

        assert plan_customer_imports([customer])[customer.source_id] is None

    def test_duplicate_email_skips_the_later_customer(self) -> None:
        first = build_customer(source_id="cus_1", email="a@example.com")
        second = build_customer(source_id="cus_2", email="a@example.com")

        plans = plan_customer_imports([first, second])
        skip = plans["cus_2"]

        assert plans["cus_1"] is None
        assert skip is not None
        assert skip.code == "duplicate_customer_email"

    def test_customer_without_email_is_skipped(self) -> None:
        customer = build_customer(source_id="cus_1", email="")

        skip = plan_customer_imports([customer])["cus_1"]

        assert skip is not None
        assert skip.code == "customer_missing_email"
