import uuid
from collections import Counter
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any, cast, get_args
from uuid import UUID

import pytest
from pydantic import ValidationError
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.auth.models import AuthSubject
from polar.auth.permission import ROLE_PERMISSIONS, OrganizationPermission
from polar.auth.scope import Scope
from polar.benefit.repository import BenefitRepository
from polar.benefit.strategies.meter_credit.properties import (
    BenefitMeterCreditProperties,
)
from polar.catalog.repository import (
    CatalogBenefitRepository,
    CatalogMeterRepository,
    CatalogProductRepository,
    CatalogRepository,
)
from polar.catalog.service import CatalogReducerBillingRequired, compute_version_hash
from polar.catalog.service import catalog as catalog_service
from polar.custom_field.repository import CustomFieldRepository
from polar.declarative_config.schemas import (
    Config,
    ConfigAction,
    ConfigBenefit,
    ConfigCatalog,
    ConfigCatalogChange,
    ConfigCatalogPlan,
    ConfigCustomField,
    ConfigDisable,
    ConfigExportDocument,
    ConfigInit,
    ConfigIssueSeverity,
    ConfigIssueType,
    ConfigProductPrice,
    ConfigProductPriceFixedRead,
    ConfigRemoval,
    ConfigRemovalReason,
    ConfigResource,
    ConfigSkippedReason,
)
from polar.declarative_config.service import (
    ConfigAsCodeNotEnabled,
    ConfigBenefitConflict,
    ConfigCatalogPublished,
    ConfigInvalid,
    ConfigMeterConflict,
    ConfigMultipleSubscriptionsNotSupported,
    ConfigProductConflict,
    ConfigTooManyResources,
    ConfigUnsupportedResources,
    ConfigUsageBillingSwitchRequired,
)
from polar.declarative_config.service import (
    declarative_config as declarative_config_service,
)
from polar.enums import (
    MeterInterval,
    SubscriptionProrationBehavior,
    SubscriptionRecurringInterval,
    TaxBehaviorOption,
)
from polar.exceptions import NotPermitted, PolarRequestValidationError
from polar.kit.trial import TrialInterval
from polar.kit.utils import utc_now
from polar.kit.visibility import Visibility
from polar.meter.aggregation import AggregationFunction, UniqueAggregation
from polar.meter.repository import MeterRepository
from polar.meter.unit import MeterUnit
from polar.models import (
    Agent,
    Benefit,
    Catalog,
    Customer,
    Meter,
    Organization,
    Product,
    ProductCustomField,
    ProductPriceFixed,
    ProductPriceMeteredTiers,
    ProductPriceMeteredUnit,
    ProductPriceUnit,
    SlackApp,
    SubscriptionMeter,
    SubscriptionUpdate,
    User,
    UserOrganization,
)
from polar.models.benefit import BenefitType
from polar.models.catalog import CatalogStatus
from polar.models.custom_field import CustomFieldText, CustomFieldType
from polar.models.discount import DiscountDuration, DiscountType
from polar.models.organization import OrganizationCustomerEmailSettings
from polar.models.product_price import ProductPriceAmountType
from polar.models.subscription import SubscriptionStatus
from polar.models.user_organization import OrganizationRole
from polar.models.webhook_endpoint import WebhookEventType
from polar.oauth2.exceptions import InsufficientScopeError
from polar.postgres import AsyncSession
from polar.product.guard import is_metered_price
from polar.product.repository import ProductRepository
from polar.product.tiers import Tiers
from polar.redis import Redis
from polar.webhook.service import webhook as webhook_service
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_active_subscription,
    create_benefit,
    create_benefit_grant,
    create_checkout_link,
    create_custom_field,
    create_discount,
    create_event,
    create_meter,
    create_product,
    create_product_price_metered_tiers,
    create_product_price_unit_based,
    create_subscription,
    set_product_benefits,
)

TOOL_CALLS_METER = {
    "external_id": "sdk-tool-calls",
    "name": "SDK - Tool Calls",
    "filter": {
        "conjunction": "and",
        "clauses": [
            {
                "conjunction": "or",
                "clauses": [
                    {"property": "name", "operator": "eq", "value": "tool_call"}
                ],
            }
        ],
    },
    "aggregation": {"func": "count"},
    "unit": "custom",
    "custom_label": "call",
    "custom_multiplier": None,
}

FIXTURE_METER = {
    "external_id": "my-meter",
    "name": "My Meter",
    "filter": {
        "conjunction": "and",
        "clauses": [{"property": "name", "operator": "eq", "value": METER_TEST_EVENT}],
    },
    "aggregation": {"func": "count"},
}


CREDITS_BENEFIT = {
    "type": "meter_credit",
    "external_id": "tool-call-credits",
    "description": "1,000 tool calls",
    "properties": {"meter": "sdk-tool-calls", "units": 1000},
}

BETA_BENEFIT = {
    "type": "feature_flag",
    "external_id": "beta",
    "description": "Beta access",
}

CUSTOM_SUPPORT_BENEFIT = {
    "type": "custom",
    "external_id": "support",
    "description": "Priority support",
    "properties": {"note": "Email support@acme.com"},
}

LICENSE_KEY_BENEFIT: dict[str, Any] = {
    "type": "license_keys",
    "external_id": "license",
    "description": "License key",
    "properties": {
        "prefix": "ACME",
        "expires": {"ttl": 1, "timeframe": "year"},
        "activations": {"limit": 3, "enable_customer_admin": True},
        "limit_usage": 100,
    },
}

PRO_PRODUCT = {
    "external_id": "pro",
    "name": "Pro",
    "recurring_interval": "month",
    "prices": [
        {"amount_type": "fixed", "price_amount": 2000},
        {
            "amount_type": "metered_unit",
            "meter": "sdk-tool-calls",
            "unit_amount": "0.5",
        },
    ],
    "benefits": ["tool-call-credits", "beta"],
}

PACK_PRODUCT = {
    "external_id": "pack",
    "name": "Pack",
    "prices": [{"amount_type": "fixed", "price_amount": 1000}],
}

EUR_PACK_PRICE = {
    "amount_type": "fixed",
    "price_amount": 900,
    "price_currency": "eur",
}


TEAM_PRODUCT = {
    "external_id": "team",
    "name": "Team",
    "description": "Description",
    "recurring_interval": "month",
    "prices": [
        {
            "amount_type": "seat_based",
            "tax_behavior": "exclusive",
            "tiers": {
                "type": "volume",
                "tiers": [{"bound": None, "unit_amount": "1000.0"}],
            },
        }
    ],
}


METERED_TIERS_PRICE = {
    "amount_type": "metered_tiers",
    "meter": "sdk-tool-calls",
    "tiers": {
        "type": "graduated",
        "tiers": [
            {"bound": 1000, "unit_amount": "0"},
            {"bound": None, "unit_amount": "0.5"},
        ],
    },
}


ANNUAL_PRODUCT = {
    "external_id": "annual",
    "name": "Annual",
    "recurring_interval": "year",
    "meter_interval": "month",
    "prices": [
        {"amount_type": "fixed", "price_amount": 24000},
        {
            "amount_type": "metered_unit",
            "meter": "sdk-tool-calls",
            "unit_amount": "0.5",
        },
    ],
}
USAGE_PRODUCT = {
    "external_id": "usage",
    "name": "Usage",
    "description": "Description",
    "recurring_interval": "month",
    "prices": [METERED_TIERS_PRICE],
}


UNIT_BASED_PRICE = {
    "amount_type": "unit_based",
    "tax_behavior": "exclusive",
    "tiers": {
        "type": "graduated",
        "tiers": [
            {"bound": 10, "unit_amount": "1000"},
            {"bound": None, "unit_amount": "800"},
        ],
    },
}


DEVICES_PRODUCT = {
    "external_id": "devices",
    "name": "Devices",
    "description": "Description",
    "recurring_interval": "month",
    "prices": [UNIT_BASED_PRICE],
}


COMPANY_FIELD = {
    "type": "text",
    "slug": "company",
    "name": "Company",
    "properties": {"form_label": "Company name"},
}

SEATS_FIELD = {
    "type": "select",
    "slug": "team-size",
    "name": "Team size",
    "properties": {
        "options": [
            {"value": "small", "label": "1-10"},
            {"value": "large", "label": "50+"},
        ]
    },
}


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
class TestInit:
    async def test_assigned_external_ids_round_trip(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        credits = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            description="Monthly credits",
            properties={"meter_id": str(meter.id), "units": 10, "rollover": False},
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="Pro",
        )
        await set_product_benefits(save_fixture, product=product, benefits=[credits])

        await declarative_config_service.init(
            session,
            auth_subject,
            ConfigInit.model_validate(
                {
                    "external_ids": [
                        {"resource": "meter", "id": meter.id, "external_id": "calls"},
                        {
                            "resource": "benefit",
                            "id": credits.id,
                            "external_id": "credits",
                        },
                        {"resource": "product", "id": product.id, "external_id": "pro"},
                    ]
                }
            ),
        )
        exported = await declarative_config_service.export(session, auth_subject, None)
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(exported.config.model_dump(mode="json")),
        )

        assert exported.skipped == []
        assert [m.external_id for m in exported.config.meters] == ["calls"]
        assert [b.external_id for b in exported.config.benefits] == ["credits"]
        assert [p.external_id for p in exported.config.products] == ["pro"]
        assert exported.config.products[0].benefits == ["credits"]
        assert {change.action for change in plan.changes} == {ConfigAction.unchanged}

    async def test_refuses_benefits_config_cannot_manage(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.feature_flag,
            description="Beta",
            properties={},
        )
        await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.downloadables,
            description="Ebook",
            properties={},
        )

        with pytest.raises(ConfigUnsupportedResources, match="Ebook"):
            await declarative_config_service.init(
                session, auth_subject, ConfigInit.model_validate({})
            )

        assert not organization.is_config_as_code_enabled

    async def test_refuses_products_config_cannot_manage(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            name="Hobby",
            prices=[(0, "usd")],
        )
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            name="Tip jar",
            prices=[(500, None, None, "usd")],
        )
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            name="Old tip jar",
            prices=[(500, None, None, "usd")],
            is_archived=True,
        )

        with pytest.raises(ConfigUnsupportedResources) as raised:
            await declarative_config_service.init(
                session, auth_subject, ConfigInit.model_validate({})
            )

        assert raised.value.message.endswith("Unsupported: product Tip jar.")

    async def test_refuses_sections_over_the_config_limit(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        mocker.patch("polar.declarative_config.service.MAXIMUM_PRODUCTS", 1)
        for _ in range(2):
            await create_product(
                save_fixture, organization=organization, recurring_interval=None
            )

        with pytest.raises(ConfigTooManyResources, match="has 2 products"):
            await declarative_config_service.init(
                session, auth_subject, ConfigInit.model_validate({})
            )

        assert not organization.is_config_as_code_enabled

    async def test_archived_products_do_not_count_toward_the_config_limit(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        mocker.patch("polar.declarative_config.service.MAXIMUM_PRODUCTS", 1)
        await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            is_archived=True,
        )

        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )

        assert organization.is_config_as_code_enabled

    async def test_enables_reducer_billing(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        assert not organization.is_reducer_billing_enabled

        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )

        assert organization.is_config_as_code_enabled
        assert organization.is_reducer_billing_enabled

    async def test_refuses_running_metered_subscriptions_on_old_billing(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(1), None, "usd")],
        )
        await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        with pytest.raises(ConfigUsageBillingSwitchRequired):
            await declarative_config_service.init(
                session, auth_subject, ConfigInit.model_validate({})
            )

        assert not organization.is_config_as_code_enabled
        assert not organization.is_reducer_billing_enabled

    async def test_refuses_unique_meters_the_new_billing_cannot_count(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )

        with pytest.raises(ConfigUsageBillingSwitchRequired):
            await declarative_config_service.init(
                session, auth_subject, ConfigInit.model_validate({})
            )

        assert not organization.is_config_as_code_enabled
        assert not organization.is_reducer_billing_enabled

    async def test_deleted_unique_meters_enable_reducer_billing(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        meter.set_deleted_at()
        await save_fixture(meter)

        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )

        assert organization.is_reducer_billing_enabled

    async def test_unique_meters_with_unique_meter_support(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        organization.feature_settings = {
            **organization.feature_settings,
            "reducer_unique_meters_enabled": True,
        }
        await save_fixture(organization)
        await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )

        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )

        assert organization.is_reducer_billing_enabled

    async def test_running_metered_subscriptions_on_reducer_billing(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
    ) -> None:
        organization.feature_settings = {
            **organization.feature_settings,
            "reducer_billing_enabled": True,
        }
        await save_fixture(organization)
        meter = await create_meter(save_fixture, organization=organization)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(1), None, "usd")],
        )
        await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )

        assert organization.is_config_as_code_enabled

    async def test_ended_metered_subscriptions_enable_reducer_billing(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(1), None, "usd")],
        )
        await create_active_subscription(
            save_fixture, product=product, customer=customer, ended_at=utc_now()
        )

        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )

        assert organization.is_reducer_billing_enabled

    async def test_archived_products_in_use_become_deprecated(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
    ) -> None:
        legacy = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="Legacy",
            is_archived=True,
        )
        await create_active_subscription(
            save_fixture, product=legacy, customer=customer
        )
        unused = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            is_archived=True,
        )

        before = await declarative_config_service.export(session, auth_subject, None)
        await declarative_config_service.init(
            session,
            auth_subject,
            ConfigInit.model_validate(
                {
                    "external_ids": [
                        {
                            "resource": "product",
                            "id": legacy.id,
                            "external_id": "legacy",
                        }
                    ]
                }
            ),
        )
        after = await declarative_config_service.export(session, auth_subject, None)

        assert [(skip.id, skip.reason) for skip in before.skipped] == [
            (legacy.id, ConfigSkippedReason.missing_external_id),
            (unused.id, ConfigSkippedReason.archived),
        ]
        assert (legacy.is_current, unused.is_current) == (False, False)
        assert [(p.external_id, p.deprecated) for p in after.config.products] == [
            ("legacy", True)
        ]
        assert after.skipped == []

    async def test_archived_product_declared_again_is_sold(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        archived = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="Old Pro",
            external_id="pro",
            is_archived=True,
        )
        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({"external_ids": []})
        )

        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
            publish=False,
        )
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        await catalog_service.publish_draft(session, auth_subject, organization, draft)

        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pro"])
        assert product.id != archived.id
        assert (product.name, product.is_archived) == ("Pro", False)

    async def test_refuses_multiple_subscriptions(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "allow_multiple_subscriptions": True,
        }
        await save_fixture(organization)

        with pytest.raises(ConfigMultipleSubscriptionsNotSupported):
            await declarative_config_service.init(
                session, auth_subject, ConfigInit.model_validate({})
            )

        assert not organization.is_config_as_code_enabled

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_allows_unsupported_resources_when_already_enabled(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_benefit(
            save_fixture, organization=organization, description="Priority support"
        )

        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )

        assert organization.is_config_as_code_enabled

    async def test_allows_slack_shared_channel_benefits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.slack_shared_channel,
            description="Slack Channel",
            properties={
                "slack_integration_id": str(uuid.uuid4()),
                "channel_name_template": "acme-{customer_name}",
            },
        )

        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )

        assert organization.is_config_as_code_enabled

    async def test_rejects_taken_and_existing_external_ids(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        keyed = await create_meter(
            save_fixture, organization=organization, external_id="calls"
        )
        unkeyed = await create_meter(
            save_fixture, organization=organization, id=uuid.uuid4()
        )
        product = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )

        with pytest.raises(PolarRequestValidationError) as error:
            await declarative_config_service.init(
                session,
                auth_subject,
                ConfigInit.model_validate(
                    {
                        "external_ids": [
                            {
                                "resource": "product",
                                "id": product.id,
                                "external_id": "pack",
                            },
                            {
                                "resource": "meter",
                                "id": unkeyed.id,
                                "external_id": "calls",
                            },
                            {
                                "resource": "meter",
                                "id": keyed.id,
                                "external_id": "other",
                            },
                        ]
                    }
                ),
            )

        assert [e["loc"] for e in error.value.errors()] == [
            ("body", "external_ids", 1, "external_id"),
            ("body", "external_ids", 2, "external_id"),
        ]
        assert unkeyed.external_id is None

    async def test_rejects_resource_assigned_twice(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)

        with pytest.raises(PolarRequestValidationError) as error:
            await declarative_config_service.init(
                session,
                auth_subject,
                ConfigInit.model_validate(
                    {
                        "external_ids": [
                            {"resource": "meter", "id": meter.id, "external_id": "a"},
                            {"resource": "meter", "id": meter.id, "external_id": "b"},
                        ]
                    }
                ),
            )

        assert [e["loc"] for e in error.value.errors()] == [
            ("body", "external_ids", 1, "external_id"),
        ]
        assert meter.external_id is None

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.organizations_write})
    )
    async def test_requires_read_scopes_to_check_resources(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_benefit(
            save_fixture, organization=organization, description="Priority support"
        )

        with pytest.raises(InsufficientScopeError):
            await declarative_config_service.init(
                session, auth_subject, ConfigInit.model_validate({})
            )

        assert not organization.is_config_as_code_enabled

    @pytest.mark.auth(
        AuthSubjectFixture(
            subject="organization",
            scopes={
                Scope.organizations_write,
                Scope.benefits_read,
                Scope.products_read,
            },
        )
    )
    async def test_requires_section_write_scope(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)

        with pytest.raises(InsufficientScopeError):
            await declarative_config_service.init(
                session,
                auth_subject,
                ConfigInit.model_validate(
                    {
                        "external_ids": [
                            {"resource": "meter", "id": meter.id, "external_id": "m"}
                        ]
                    }
                ),
            )

    async def test_publishes_the_existing_catalog_as_baseline(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        await declarative_config_service.init(
            session,
            auth_subject,
            ConfigInit.model_validate(
                {
                    "external_ids": [
                        {"resource": "product", "id": product.id, "external_id": "pro"}
                    ]
                }
            ),
        )

        live = await CatalogRepository.from_session(session).get_live(organization.id)
        assert live is not None
        assert live.name == "v1"
        assert await CatalogProductRepository.from_session(session).get_external_ids(
            live.id
        ) == {"pro"}

    async def test_publishes_no_catalog_without_products_or_benefits(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )

        assert (
            await CatalogRepository.from_session(session).get_live(organization.id)
            is None
        )


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
class TestDisable:
    async def test_reverts_to_the_catalog_before_init(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        pro = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(2000, "usd")],
            external_id="pro",
        )
        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )
        draft = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO_25]}),
            publish=False,
        )
        assert draft.catalog is not None
        [draft_pro] = await CatalogProductRepository.from_session(
            session
        ).get_products_by_external_ids(draft.catalog.after.id, ["pro"], options=())

        await declarative_config_service.disable(
            session, auth_subject, ConfigDisable.model_validate({})
        )

        catalogs = CatalogRepository.from_session(session)
        assert not organization.is_config_as_code_enabled
        assert await catalogs.get_live(organization.id) is None
        assert await catalogs.get_draft(organization.id) is None
        await session.refresh(pro)
        await session.refresh(draft_pro)
        assert (pro.is_current, pro.catalog_id) == (True, None)
        assert draft_pro.deleted_at is not None

        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )

        live = await catalogs.get_live(organization.id)
        assert live is not None
        assert live.name == "v1"

    async def test_without_a_catalog(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
            publish=False,
        )

        await declarative_config_service.disable(
            session, auth_subject, ConfigDisable.model_validate({})
        )

        assert not organization.is_config_as_code_enabled
        assert (
            await CatalogRepository.from_session(session).get_draft(organization.id)
            is None
        )

    async def test_after_the_first_publish(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
        )

        await declarative_config_service.disable(
            session, auth_subject, ConfigDisable.model_validate({})
        )

        [pro] = await ProductRepository.from_session(session).get_all_by_external_ids(
            organization.id, ["pro"]
        )
        assert not organization.is_config_as_code_enabled
        assert (pro.is_current, pro.catalog_id) == (True, None)

    async def test_refuses_after_a_second_publish(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.init(
            session, auth_subject, ConfigInit.model_validate({})
        )
        for product in (MONTHLY_PRO, MONTHLY_PRO_25):
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate({"products": [product]}),
            )

        with pytest.raises(ConfigCatalogPublished):
            await declarative_config_service.disable(
                session, auth_subject, ConfigDisable.model_validate({})
            )

        assert organization.is_config_as_code_enabled


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
class TestApply:
    async def test_not_enabled(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        with pytest.raises(ConfigAsCodeNotEnabled):
            await declarative_config_service.apply(
                session, redis, auth_subject, Config.model_validate({"meters": []})
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.meters_write})
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_publish_without_catalogs_write(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        with pytest.raises(InsufficientScopeError):
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate({"meters": [TOOL_CALLS_METER]}),
            )

        assert (
            await MeterRepository.from_session(session).get_all_by_external_ids(
                organization.id, ["sdk-tool-calls"]
            )
            == []
        )

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_publish_without_reducer_billing(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        organization.feature_settings = {
            **organization.feature_settings,
            "reducer_billing_enabled": False,
        }
        await save_fixture(organization)

        with pytest.raises(CatalogReducerBillingRequired):
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate({"meters": [TOOL_CALLS_METER]}),
            )

        assert (
            await MeterRepository.from_session(session).get_all_by_external_ids(
                organization.id, ["sdk-tool-calls"]
            )
            == []
        )

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_create(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.meter.service.enqueue_job")

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"meters": [TOOL_CALLS_METER]}),
        )

        assert result.changes[0].action == ConfigAction.created
        [meter] = await MeterRepository.from_session(session).get_all_by_external_ids(
            organization.id, ["sdk-tool-calls"]
        )
        assert meter.name == "SDK - Tool Calls"
        assert meter.unit == MeterUnit.custom
        assert meter.custom_label == "call"
        assert enqueue_job_mock.call_args_list == [
            mocker.call("reducer.invalidate_cache", organization.id),
            mocker.call("meter.backfill_events", meter.id),
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_create_deprecated(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"meters": [{**TOOL_CALLS_METER, "deprecated": True}]}
            ),
        )

        assert result.changes == []
        assert (
            await MeterRepository.from_session(session).get_all_by_external_ids(
                organization.id, ["sdk-tool-calls"]
            )
            == []
        )

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_unchanged(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_meter(
            save_fixture, organization=organization, external_id="my-meter"
        )
        enqueue_job_mock = mocker.patch("polar.meter.service.enqueue_job")

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"meters": [FIXTURE_METER]}),
        )

        assert result.changes[0].action == ConfigAction.unchanged
        enqueue_job_mock.assert_not_called()

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_update(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            external_id="sdk-tool-calls",
            user_metadata={"team": "sdk"},
        )
        mocker.patch("polar.meter.service.enqueue_job")

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"meters": [TOOL_CALLS_METER]}),
        )

        assert result.changes[0].action == ConfigAction.updated
        assert result.catalog is not None
        assert meter.is_current is False
        assert meter.name == "My Meter"
        version = await MeterRepository.from_session(
            session
        ).get_by_external_id_and_organization("sdk-tool-calls", organization.id)
        assert version is not None
        assert version.id != meter.id
        assert version.name == "SDK - Tool Calls"
        assert version.unit == MeterUnit.custom
        assert version.custom_label == "call"
        assert version.filter.model_dump() == TOOL_CALLS_METER["filter"]
        assert version.user_metadata == {}
        assert version.catalog_id == result.catalog.after.id

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_ignores_other_organization_meter(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization_second: Organization,
    ) -> None:
        other_meter = await create_meter(
            save_fixture, organization=organization_second, external_id="sdk-tool-calls"
        )
        mocker.patch("polar.meter.service.enqueue_job")

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"meters": [TOOL_CALLS_METER]}),
        )

        assert result.changes[0].action == ConfigAction.created
        assert other_meter.name == "My Meter"

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_billed_meter_aggregation_change(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        event = await create_event(save_fixture, organization=organization)
        meter = await create_meter(
            save_fixture,
            organization=organization,
            external_id="my-meter",
            last_billed_event=event,
        )
        mocker.patch("polar.meter.service.enqueue_job")

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [
                        {
                            **FIXTURE_METER,
                            "aggregation": {"func": "sum", "property": "tokens"},
                        }
                    ]
                }
            ),
        )

        assert result.changes[0].action == ConfigAction.updated
        assert meter.is_current is False
        assert meter.aggregation.func == AggregationFunction.cnt
        assert meter.last_billed_event == event
        version = await MeterRepository.from_session(
            session
        ).get_by_external_id_and_organization("my-meter", organization.id)
        assert version is not None
        assert version.aggregation.func == AggregationFunction.sum

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_omitted_metadata_clears_existing(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            external_id="my-meter",
            user_metadata={"team": "sdk"},
        )
        mocker.patch("polar.meter.service.enqueue_job")

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"meters": [FIXTURE_METER]}),
        )

        assert result.changes[0].action == ConfigAction.updated
        assert meter.user_metadata == {"team": "sdk"}
        version = await MeterRepository.from_session(
            session
        ).get_by_external_id_and_organization("my-meter", organization.id)
        assert version is not None
        assert (version.id != meter.id, version.user_metadata) == (True, {})

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_metadata_update(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            external_id="my-meter",
            user_metadata={"team": "sdk"},
        )

        mocker.patch("polar.meter.service.enqueue_job")

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"meters": [{**FIXTURE_METER, "metadata": {"team": "billing"}}]}
            ),
        )

        assert result.changes[0].action == ConfigAction.updated
        assert meter.user_metadata == {"team": "sdk"}
        version = await MeterRepository.from_session(
            session
        ).get_by_external_id_and_organization("my-meter", organization.id)
        assert version is not None
        assert version.user_metadata == {"team": "billing"}

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_concurrent_create(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_meter(
            save_fixture, organization=organization, external_id="sdk-tool-calls"
        )
        mocker.patch(
            "polar.declarative_config.service.MeterRepository.get_all_by_external_ids",
            return_value=[],
        )
        mocker.patch("polar.meter.service.enqueue_job")

        with pytest.raises(ConfigMeterConflict):
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate({"meters": [TOOL_CALLS_METER]}),
            )

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_create_benefits(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [TOOL_CALLS_METER],
                    "benefits": [CREDITS_BENEFIT, BETA_BENEFIT],
                }
            ),
        )

        assert [(change.resource, change.action) for change in result.changes] == [
            (ConfigResource.meter, ConfigAction.created),
            (ConfigResource.benefit, ConfigAction.created),
            (ConfigResource.benefit, ConfigAction.created),
        ]
        [meter] = await MeterRepository.from_session(session).get_all_by_external_ids(
            organization.id, ["sdk-tool-calls"]
        )
        benefits = {
            benefit.external_id: benefit
            for benefit in await BenefitRepository.from_session(
                session
            ).get_all_by_external_ids(organization.id, ["tool-call-credits", "beta"])
        }
        assert dict(benefits["tool-call-credits"].properties) == {
            "meter_id": str(meter.id),
            "units": 1000,
            "rollover": False,
        }
        assert benefits["beta"].type == BenefitType.feature_flag
        assert benefits["tool-call-credits"].visibility == Visibility.public
        assert benefits["beta"].visibility == Visibility.public

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_custom_benefit(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        repository = BenefitRepository.from_session(session)
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"benefits": [CUSTOM_SUPPORT_BENEFIT]}),
        )
        [created] = await repository.get_all_by_external_ids(
            organization.id, ["support"]
        )

        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "benefits": [
                        {**CUSTOM_SUPPORT_BENEFIT, "properties": {"note": "Call us"}}
                    ]
                }
            ),
        )
        [updated] = await repository.get_all_by_external_ids(
            organization.id, ["support"]
        )

        assert created.type == BenefitType.custom
        assert dict(created.properties) == {"note": "Email support@acme.com"}
        assert updated.id != created.id
        assert dict(updated.properties) == {"note": "Call us"}

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_update_benefit(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")
        meter = await create_meter(
            save_fixture, organization=organization, external_id="sdk-tool-calls"
        )
        previous = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            description="1,000 tool calls",
            properties={"meter_id": str(meter.id), "units": 10, "rollover": False},
            external_id="tool-call-credits",
        )
        config = Config.model_validate(
            {"meters": [TOOL_CALLS_METER], "benefits": [CREDITS_BENEFIT]}
        )

        result = await declarative_config_service.apply(
            session, redis, auth_subject, config
        )

        [benefit] = await BenefitRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["tool-call-credits"])
        assert benefit.id != previous.id
        assert dict(benefit.properties)["units"] == 1000
        await session.refresh(previous)
        assert (previous.is_current, dict(previous.properties)["units"]) == (
            False,
            10,
        )
        assert result.catalog is not None

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_benefit_visibility(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        private = Config.model_validate(
            {
                "meters": [],
                "benefits": [
                    {**BETA_BENEFIT, "visibility": "private", "metadata": {"tier": 1}}
                ],
            }
        )
        default = Config.model_validate({"meters": [], "benefits": [BETA_BENEFIT]})

        await declarative_config_service.apply(session, redis, auth_subject, private)
        [benefit] = await BenefitRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["beta"])
        assert benefit.visibility == Visibility.private

        plan = await declarative_config_service.plan(session, auth_subject, default)
        assert [
            (change.field, change.before, change.after)
            for change in plan.changes[0].diff
        ] == [
            ("visibility", Visibility.private, Visibility.public),
            ("metadata", {"tier": 1}, {}),
        ]
        assert plan.issues == []

        await declarative_config_service.apply(session, redis, auth_subject, default)
        [current] = await BenefitRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["beta"])
        assert (current.id != benefit.id, current.visibility) == (
            True,
            Visibility.public,
        )
        assert current.user_metadata == {}

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_concurrent_benefit_create(
        self,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.feature_flag,
            properties={},
            external_id="beta",
        )
        mocker.patch(
            "polar.declarative_config.validation.BenefitRepository.get_all_by_external_ids",
            return_value=[],
        )

        with pytest.raises(ConfigBenefitConflict):
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate({"benefits": [BETA_BENEFIT]}),
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.benefits_write})
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_meters_require_meters_scope(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        with pytest.raises(InsufficientScopeError):
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate({"meters": [TOOL_CALLS_METER]}),
            )

    @pytest.mark.parametrize("benefits", [[BETA_BENEFIT], []])
    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.meters_write})
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_benefits_require_benefits_scope(
        self,
        benefits: list[dict[str, Any]],
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        with pytest.raises(InsufficientScopeError):
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate({"benefits": benefits}),
            )

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_create_and_update_product(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")
        config = {
            "meters": [TOOL_CALLS_METER],
            "benefits": [CREDITS_BENEFIT, BETA_BENEFIT],
            "products": [{**PRO_PRODUCT, "description": "The Pro plan"}],
        }

        created = await declarative_config_service.apply(
            session, redis, auth_subject, Config.model_validate(config)
        )
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pro"])
        metered_price = product.prices[1]
        updated = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    **config,
                    "products": [
                        {
                            **PRO_PRODUCT,
                            "name": "Pro Plus",
                            "prices": [
                                {"amount_type": "fixed", "price_amount": 3000},
                                PRO_PRODUCT["prices"][1],
                            ],
                            "benefits": ["beta"],
                        }
                    ],
                }
            ),
        )

        assert created.changes[3].action == ConfigAction.created
        assert updated.changes[3].action == ConfigAction.updated
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pro"])
        assert product.name == "Pro Plus"
        assert product.description is None
        assert [price.amount_type for price in product.prices] == [
            ProductPriceAmountType.fixed,
            ProductPriceAmountType.metered_unit,
        ]
        assert product.prices[1].id != metered_price.id
        assert [benefit.description for benefit in product.benefits] == ["Beta access"]

    @pytest.mark.usefixtures("config_as_code_enabled", "meter_cycling_enabled")
    async def test_product_meter_cycle(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        config = Config.model_validate(
            {"meters": [TOOL_CALLS_METER], "products": [ANNUAL_PRODUCT]}
        )
        plan = await declarative_config_service.plan(session, auth_subject, config)
        assert [
            issue
            for issue in plan.issues
            if issue.severity == ConfigIssueSeverity.error
        ] == []
        product_change = next(
            change
            for change in plan.changes
            if change.resource == ConfigResource.product
        )
        assert [
            (field.field, field.after)
            for field in product_change.diff
            if field.field.startswith("meter_")
        ] == [
            ("meter_interval", MeterInterval.month),
            ("meter_interval_count", 1),
        ]

        await declarative_config_service.apply(session, redis, auth_subject, config)

        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["annual"])
        assert product.recurring_interval == SubscriptionRecurringInterval.year
        assert product.meter_interval == MeterInterval.month
        assert product.meter_interval_count == 1

        unchanged = await declarative_config_service.plan(session, auth_subject, config)
        assert [
            issue
            for issue in unchanged.issues
            if issue.severity == ConfigIssueSeverity.error
        ] == []
        assert {change.action for change in unchanged.changes} == {
            ConfigAction.unchanged
        }

        omitted = Config.model_validate(
            {
                "meters": [TOOL_CALLS_METER],
                "products": [
                    {
                        **{
                            k: v
                            for k, v in ANNUAL_PRODUCT.items()
                            if k != "meter_interval"
                        },
                        "name": "Annual renamed",
                    }
                ],
            }
        )
        await declarative_config_service.apply(session, redis, auth_subject, omitted)

        [renamed] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["annual"])
        assert renamed.id != product.id
        assert renamed.name == "Annual renamed"
        assert renamed.meter_interval == MeterInterval.month
        assert renamed.meter_interval_count == 1

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_deprecated_product_not_created(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [TOOL_CALLS_METER],
                    "benefits": [CREDITS_BENEFIT, BETA_BENEFIT],
                    "products": [{**PRO_PRODUCT, "deprecated": True}],
                }
            ),
        )

        assert [change.resource for change in result.changes] == [
            ConfigResource.meter,
            ConfigResource.benefit,
            ConfigResource.benefit,
        ]
        assert result.removed == []
        assert result.catalog is not None
        assert result.catalog.before is None
        assert (
            await ProductRepository.from_session(session).get_all_by_external_ids(
                organization.id, ["pro"]
            )
            == []
        )

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_trial(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        product_config = {
            "external_id": "pro",
            "name": "Pro",
            "recurring_interval": "month",
            "trial_interval": "day",
            "trial_interval_count": 14,
            "prices": [{"amount_type": "fixed", "price_amount": 2000}],
        }

        config = Config.model_validate({"products": [product_config]})
        plan = await declarative_config_service.plan(session, auth_subject, config)
        assert [
            (field.field, field.after)
            for field in plan.changes[0].diff
            if field.field.startswith("trial_")
        ] == [
            ("trial_interval", TrialInterval.day),
            ("trial_interval_count", 14),
            ("trial_payment_setup_required", True),
        ]

        created = await declarative_config_service.apply(
            session, redis, auth_subject, config
        )
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pro"])
        assert created.changes[0].action == ConfigAction.created
        assert product.trial_interval == TrialInterval.day
        assert product.trial_interval_count == 14

        updated = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "products": [
                        {
                            **product_config,
                            "trial_interval_count": 7,
                            "trial_payment_setup_required": False,
                        }
                    ]
                }
            ),
        )
        assert updated.changes[0].action == ConfigAction.updated
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pro"])
        assert product.trial_interval == TrialInterval.day
        assert product.trial_interval_count == 7
        assert product.trial_payment_setup_required is False

        cleared = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "products": [
                        {
                            "external_id": "pro",
                            "name": "Pro",
                            "recurring_interval": "month",
                            "prices": [{"amount_type": "fixed", "price_amount": 2000}],
                        }
                    ]
                }
            ),
        )
        assert cleared.changes[0].action == ConfigAction.updated
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pro"])
        assert product.trial_interval is None
        assert product.trial_interval_count is None
        assert product.trial_payment_setup_required is True

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_unchanged_product_requires_products_manage(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        user_organization.role = OrganizationRole.finance
        await save_fixture(user_organization)
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pack",
        )
        config = Config.model_validate(
            {
                "organization_id": str(organization.id),
                "products": [
                    {
                        "external_id": "pack",
                        "name": "Product",
                        "description": "Description",
                        "prices": [{"amount_type": "fixed", "price_amount": 1000}],
                    }
                ],
            }
        )

        plan = await declarative_config_service.plan(session, auth_subject, config)
        assert plan.changes[0].action == ConfigAction.unchanged
        with pytest.raises(NotPermitted):
            await declarative_config_service.apply(session, redis, auth_subject, config)

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_concurrent_product_create(
        self,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pack",
        )
        mocker.patch(
            "polar.declarative_config.validation.ProductRepository.get_all_by_external_ids",
            return_value=[],
        )

        with pytest.raises(ConfigProductConflict):
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate(
                    {
                        "products": [
                            {
                                "external_id": "pack",
                                "name": "Pack",
                                "prices": [{"amount_type": "fixed", "price_amount": 0}],
                            }
                        ]
                    }
                ),
            )

    @pytest.mark.auth(
        AuthSubjectFixture(
            subject="organization", scopes={Scope.meters_write, Scope.benefits_write}
        )
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_products_require_products_scope(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        with pytest.raises(InsufficientScopeError):
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate({"products": [PRO_PRODUCT]}),
            )

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_validation_error_location(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")
        metered_price = PRO_PRODUCT["prices"][1]

        with pytest.raises(ConfigInvalid) as exc_info:
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate(
                    {
                        "meters": [TOOL_CALLS_METER],
                        "products": [
                            {
                                **PRO_PRODUCT,
                                "prices": [metered_price, metered_price],
                                "benefits": [],
                            }
                        ],
                    }
                ),
            )

        [issue] = exc_info.value.errors
        assert issue.type == ConfigIssueType.invalid_prices
        assert issue.loc == ["body", "products", 0, "prices", 1, "meter"]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_create_and_update_metered_tiers_price(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")
        config = {"meters": [TOOL_CALLS_METER], "products": [USAGE_PRODUCT]}

        await declarative_config_service.apply(
            session, redis, auth_subject, Config.model_validate(config)
        )
        [meter] = await MeterRepository.from_session(session).get_all_by_external_ids(
            organization.id, ["sdk-tool-calls"]
        )
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["usage"])
        [price] = product.prices
        updated = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {**config, "products": [{**USAGE_PRODUCT, "name": "Usage Plus"}]}
            ),
        )

        assert isinstance(price, ProductPriceMeteredTiers)
        assert price.meter_id == meter.id
        assert updated.changes[1].action == ConfigAction.updated
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["usage"])
        assert product.name == "Usage Plus"
        assert [p.amount_type for p in product.prices] == [
            ProductPriceAmountType.metered_tiers
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_create_and_update_unit_based_price(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        config = {"products": [DEVICES_PRODUCT]}

        await declarative_config_service.apply(
            session, redis, auth_subject, Config.model_validate(config)
        )
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["devices"])
        [price] = product.prices
        updated = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"products": [{**DEVICES_PRODUCT, "name": "Devices Plus"}]}
            ),
        )

        assert isinstance(price, ProductPriceUnit)
        assert price.get_minimum_purchasable_units() == 1
        assert updated.changes[0].action == ConfigAction.updated
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["devices"])
        assert product.name == "Devices Plus"
        assert [p.amount_type for p in product.prices] == [
            ProductPriceAmountType.unit_based
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_create_custom_field(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        config = Config.model_validate({"custom_fields": [COMPANY_FIELD]})

        created = await declarative_config_service.apply(
            session, redis, auth_subject, config
        )
        reapplied = await declarative_config_service.apply(
            session, redis, auth_subject, config
        )

        assert [(c.resource, c.external_id, c.action) for c in created.changes] == [
            (ConfigResource.custom_field, "company", ConfigAction.created)
        ]
        assert created.catalog is not None
        custom_field = await CustomFieldRepository.from_session(
            session
        ).get_by_organization_and_slug(organization.id, "company")
        assert isinstance(custom_field, CustomFieldText)
        assert custom_field.catalog_id == created.catalog.after.id
        assert custom_field.name == "Company"
        assert custom_field.properties == {"form_label": "Company name"}
        assert [change.action for change in reapplied.changes] == [
            ConfigAction.unchanged
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_custom_field_change_creates_version(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        product = {**PACK_PRODUCT, "custom_fields": [{"field": "company"}]}
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"custom_fields": [COMPANY_FIELD], "products": [product]}
            ),
        )
        custom_field_repository = CustomFieldRepository.from_session(session)
        product_repository = ProductRepository.from_session(session)
        first = await custom_field_repository.get_by_organization_and_slug(
            organization.id, "company"
        )
        [first_product] = await product_repository.get_all_by_external_ids(
            organization.id, ["pack"]
        )

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "custom_fields": [{**COMPANY_FIELD, "name": "Company name"}],
                    "products": [product],
                }
            ),
        )

        assert [change.action for change in result.changes] == [
            ConfigAction.updated,
            ConfigAction.updated,
        ]
        second = await custom_field_repository.get_by_organization_and_slug(
            organization.id, "company"
        )
        [second_product] = await product_repository.get_all_by_external_ids(
            organization.id, ["pack"]
        )
        assert first is not None
        assert second is not None
        await session.refresh(first)
        assert (first.is_current, first.name) == (False, "Company")
        assert (second.is_current, second.name) == (True, "Company name")
        assert second_product.id != first_product.id
        attached = await session.execute(
            select(ProductCustomField.product_id, ProductCustomField.custom_field_id)
        )
        assert set(attached.tuples()) == {
            (first_product.id, first.id),
            (second_product.id, second.id),
        }

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_custom_field_change_on_product_outside_config(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "custom_fields": [COMPANY_FIELD],
                    "products": [
                        {**PACK_PRODUCT, "custom_fields": [{"field": "company"}]}
                    ],
                }
            ),
        )

        with pytest.raises(ConfigInvalid) as exc_info:
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate(
                    {"custom_fields": [{**COMPANY_FIELD, "name": "Company name"}]}
                ),
            )

        assert [(issue.type, issue.loc) for issue in exc_info.value.errors] == [
            (ConfigIssueType.not_supported, ["body", "custom_fields", 0])
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_custom_field_draft(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"custom_fields": [COMPANY_FIELD]}),
        )
        repository = CustomFieldRepository.from_session(session)
        live = await repository.get_by_organization_and_slug(organization.id, "company")

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"custom_fields": [{**COMPANY_FIELD, "name": "Company name"}]}
            ),
            publish=False,
        )

        assert result.catalog is not None
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        assert (
            await repository.get_by_organization_and_slug(organization.id, "company")
            == live
        )

        await catalog_service.publish_draft(session, auth_subject, organization, draft)

        current = await repository.get_by_organization_and_slug(
            organization.id, "company"
        )
        assert live is not None
        assert current is not None
        await session.refresh(live)
        assert live.is_current is False
        assert (current.name, current.catalog_id) == ("Company name", draft.id)

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_custom_field_draft_reapplied_in_place(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        def config(name: str) -> Config:
            return Config.model_validate(
                {
                    "custom_fields": [{**COMPANY_FIELD, "name": name}],
                    "products": [
                        {**PACK_PRODUCT, "custom_fields": [{"field": "company"}]}
                    ],
                }
            )

        await declarative_config_service.apply(
            session, redis, auth_subject, config("Company")
        )
        await declarative_config_service.apply(
            session, redis, auth_subject, config("Company name"), publish=False
        )
        catalogs = CatalogRepository.from_session(session)
        draft = await catalogs.get_draft(organization.id)
        assert draft is not None
        [draft_field] = (
            await catalog_service.get_catalog_custom_fields(
                session, organization, draft
            )
        ).values()

        await declarative_config_service.apply(
            session, redis, auth_subject, config("Organization"), publish=False
        )

        assert await catalogs.get_draft(organization.id) == draft
        members = await catalog_service.get_catalog_custom_fields(
            session, organization, draft
        )
        assert (members["company"].id, members["company"].name) == (
            draft_field.id,
            "Organization",
        )
        [pack] = await CatalogProductRepository.from_session(
            session
        ).get_products_by_external_ids(
            draft.id,
            ["pack"],
            options=ProductRepository.from_session(session).get_eager_options(),
        )
        assert [field.custom_field_id for field in pack.attached_custom_fields] == [
            draft_field.id
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_custom_field_type_changed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_custom_field(
            save_fixture,
            type=CustomFieldType.checkbox,
            slug="company",
            organization=organization,
        )

        with pytest.raises(ConfigInvalid) as exc_info:
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate({"custom_fields": [COMPANY_FIELD]}),
            )

        assert [(issue.type, issue.loc) for issue in exc_info.value.errors] == [
            (ConfigIssueType.type_changed, ["body", "custom_fields", 0, "type"])
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_custom_fields(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        config = Config.model_validate(
            {
                "custom_fields": [COMPANY_FIELD, SEATS_FIELD],
                "products": [
                    {
                        **PACK_PRODUCT,
                        "custom_fields": [
                            {"field": "team-size", "required": True},
                            {"field": "company"},
                        ],
                    }
                ],
            }
        )

        await declarative_config_service.apply(session, redis, auth_subject, config)
        reapplied = await declarative_config_service.apply(
            session, redis, auth_subject, config
        )

        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pack"])
        assert [
            (field.custom_field.slug, field.required)
            for field in product.attached_custom_fields
        ] == [
            ("team-size", True),
            ("company", False),
        ]
        assert [change.action for change in reapplied.changes] == [
            ConfigAction.unchanged,
            ConfigAction.unchanged,
            ConfigAction.unchanged,
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_custom_fields_change_creates_version(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        product_repository = ProductRepository.from_session(session)
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "custom_fields": [COMPANY_FIELD],
                    "products": [
                        {**PACK_PRODUCT, "custom_fields": [{"field": "company"}]}
                    ],
                }
            ),
        )
        [first] = await product_repository.get_all_by_external_ids(
            organization.id, ["pack"]
        )

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"custom_fields": [COMPANY_FIELD], "products": [PACK_PRODUCT]}
            ),
        )

        [change] = [c for c in result.changes if c.resource == ConfigResource.product]
        assert change.action == ConfigAction.updated
        assert result.catalog is not None
        [second] = await product_repository.get_all_by_external_ids(
            organization.id, ["pack"]
        )
        assert second.id != first.id
        assert [
            (field.custom_field.slug, field.required)
            for field in second.attached_custom_fields
        ] == []
        assert [
            (field.custom_field.slug, field.required)
            for field in first.attached_custom_fields
        ] == [("company", False)]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_omitted_metadata_clears_product_and_custom_field(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        metadata = {"metadata": {"team": "sdk"}}
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "custom_fields": [{**COMPANY_FIELD, **metadata}],
                    "products": [{**PACK_PRODUCT, **metadata}],
                }
            ),
        )
        omitted = Config.model_validate(
            {"custom_fields": [COMPANY_FIELD], "products": [PACK_PRODUCT]}
        )

        plan = await declarative_config_service.plan(session, auth_subject, omitted)
        await declarative_config_service.apply(session, redis, auth_subject, omitted)

        assert {
            change.resource: [
                (field.field, field.before, field.after) for field in change.diff
            ]
            for change in plan.changes
        } == {
            ConfigResource.custom_field: [("metadata", {"team": "sdk"}, {})],
            ConfigResource.product: [("metadata", {"team": "sdk"}, {})],
        }
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pack"])
        custom_field = await CustomFieldRepository.from_session(
            session
        ).get_by_organization_and_slug(organization.id, "company")
        assert custom_field is not None
        assert (product.user_metadata, custom_field.user_metadata) == ({}, {})

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_unlisted_custom_field_leaves_catalog(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        product_repository = ProductRepository.from_session(session)
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "custom_fields": [COMPANY_FIELD, SEATS_FIELD],
                    "products": [
                        {**PACK_PRODUCT, "custom_fields": [{"field": "company"}]}
                    ],
                }
            ),
        )
        [first] = await product_repository.get_all_by_external_ids(
            organization.id, ["pack"]
        )

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"custom_fields": [SEATS_FIELD], "products": [PACK_PRODUCT]}
            ),
        )

        assert result.removed == [
            ConfigRemoval(
                resource=ConfigResource.custom_field,
                external_id="company",
                reason=ConfigRemovalReason.missing,
            )
        ]
        repository = CustomFieldRepository.from_session(session)
        assert (
            await repository.get_by_organization_and_slug(organization.id, "company")
            is None
        )
        [second] = await product_repository.get_all_by_external_ids(
            organization.id, ["pack"]
        )
        assert [
            (field.custom_field.slug, field.required)
            for field in second.attached_custom_fields
        ] == []
        assert [
            (field.custom_field.slug, field.required)
            for field in first.attached_custom_fields
        ] == [("company", False)]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_omitted_custom_fields_keep_product_attachments(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        product_repository = ProductRepository.from_session(session)
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "custom_fields": [COMPANY_FIELD],
                    "products": [
                        {**PACK_PRODUCT, "custom_fields": [{"field": "company"}]}
                    ],
                }
            ),
        )
        [first] = await product_repository.get_all_by_external_ids(
            organization.id, ["pack"]
        )

        unchanged = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [PACK_PRODUCT]}),
        )
        [change] = [
            c for c in unchanged.changes if c.resource == ConfigResource.product
        ]
        assert change.action == ConfigAction.unchanged

        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "products": [
                        {
                            **PACK_PRODUCT,
                            "name": "Pack 2",
                            "custom_fields": [{"field": "vat", "required": True}],
                        }
                    ]
                }
            ),
        )
        [second] = await product_repository.get_all_by_external_ids(
            organization.id, ["pack"]
        )
        assert second.id != first.id
        assert [
            (field.custom_field.slug, field.required)
            for field in second.attached_custom_fields
        ] == [("company", False)]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_currency_with_new_products(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "settings": {"payments": {"currency": "eur"}},
                    "products": [
                        {
                            **PACK_PRODUCT,
                            "prices": [EUR_PACK_PRICE],
                        }
                    ],
                }
            ),
        )

        assert result.settings is not None
        assert result.settings.action == ConfigAction.updated
        assert organization.default_presentment_currency == "eur"
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pack"])
        assert [price.price_currency for price in product.prices] == ["eur"]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_tax(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            prices=[(1000, "eur")],
        )

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"settings": {"payments": {"tax": "exclusive"}}}),
        )

        assert result.settings is not None
        assert result.settings.action == ConfigAction.updated
        assert organization.default_tax_behavior == TaxBehaviorOption.exclusive
        assert result.catalog is not None
        live = await CatalogRepository.from_session(session).get_live(organization.id)
        assert live is not None
        assert live.settings == {
            "default_presentment_currency": "usd",
            "default_tax_behavior": TaxBehaviorOption.exclusive,
            "allow_multiple_subscriptions": False,
            "proration_behavior": SubscriptionProrationBehavior.prorate,
            "benefit_revocation_grace_period": 0,
            "trial_ended_reactivation_period": 14,
            "prevent_trial_abuse": False,
            "customer_portal_usage_show": True,
            "customer_portal_subscription_update_plan": True,
            "customer_portal_subscription_update_seats": True,
            "customer_portal_subscription_update_units": False,
            "customer_portal_subscription_pause": False,
            "customer_portal_customer_allow_email_change": False,
            "customer_email_order_confirmation": True,
            "customer_email_payment_method_expiration_reminder": True,
            "customer_email_subscription_cancellation": True,
            "customer_email_subscription_confirmation": True,
            "customer_email_subscription_cycled": True,
            "customer_email_subscription_cycled_after_trial": True,
            "customer_email_subscription_past_due": True,
            "customer_email_subscription_paused": True,
            "customer_email_subscription_resumed": True,
            "customer_email_subscription_renewal_reminder": True,
            "customer_email_subscription_revoked": True,
            "customer_email_subscription_trial_conversion_reminder": True,
            "customer_email_subscription_uncanceled": True,
            "customer_email_subscription_updated": True,
        }

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_left_out_reset_to_default(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        organization.default_tax_behavior = TaxBehaviorOption.inclusive
        organization.subscription_settings = {
            **organization.subscription_settings,
            "allow_multiple_subscriptions": True,
        }
        await save_fixture(organization)

        await declarative_config_service.apply(
            session, redis, auth_subject, Config.model_validate({"settings": {}})
        )

        assert organization.default_tax_behavior == TaxBehaviorOption.location
        assert organization.allow_multiple_subscriptions is False

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_currency_switch(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            name="Pack",
            external_id="pack",
        )

        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "settings": {"payments": {"currency": "eur"}},
                    "products": [{**PACK_PRODUCT, "prices": [EUR_PACK_PRICE]}],
                }
            ),
        )

        assert organization.default_presentment_currency == "eur"
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pack"])
        assert [price.price_currency for price in product.prices] == ["eur"]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_currency_missing_on_product(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )

        with pytest.raises(ConfigInvalid) as exc_info:
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate({"settings": {"payments": {"currency": "eur"}}}),
            )

        [issue] = exc_info.value.errors
        assert issue.type == ConfigIssueType.missing_currency
        assert issue.loc == ["body", "settings", "payments", "currency"]

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.meters_write})
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_require_organizations_scope(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        with pytest.raises(InsufficientScopeError):
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate({"settings": {"payments": {"currency": "eur"}}}),
            )

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_require_organization_manage(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        user_organization.role = OrganizationRole.member
        await save_fixture(user_organization)

        with pytest.raises(NotPermitted):
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate(
                    {
                        "organization_id": str(organization.id),
                        "settings": {"payments": {"currency": "usd"}},
                    }
                ),
                publish=False,
            )

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    @pytest.mark.parametrize(
        ("role", "allowed"),
        [
            (OrganizationRole.owner, True),
            (OrganizationRole.admin, True),
            (OrganizationRole.member, False),
        ],
    )
    async def test_publish_requires_catalog_publish(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        organization: Organization,
        role: OrganizationRole,
        allowed: bool,
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")
        user_organization.role = role
        await save_fixture(user_organization)
        config = Config.model_validate(
            {"organization_id": str(organization.id), "meters": [TOOL_CALLS_METER]}
        )

        if allowed:
            result = await declarative_config_service.apply(
                session, redis, auth_subject, config
            )
            assert result.catalog is not None
        else:
            with pytest.raises(NotPermitted):
                await declarative_config_service.apply(
                    session, redis, auth_subject, config
                )
            result = await declarative_config_service.apply(
                session, redis, auth_subject, config, publish=False
            )
            assert result.catalog is not None


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
class TestPlan:
    @pytest.mark.usefixtures("config_as_code_enabled")
    @pytest.mark.parametrize(
        ("prices", "msg"),
        [
            (
                [
                    {
                        "amount_type": "fixed",
                        "price_amount": 2000,
                        "tax_behavior": "exclusive",
                    },
                    {
                        "amount_type": "metered_unit",
                        "meter": "sdk-tool-calls",
                        "unit_amount": "0.5",
                        "tax_behavior": "inclusive",
                    },
                ],
                "All prices for the same currency must have the same tax behavior.",
            ),
            (
                [*PRO_PRODUCT["prices"], EUR_PACK_PRICE],
                "All price currencies must define the same set of price types.",
            ),
            (
                [*PACK_PRODUCT["prices"], *PACK_PRODUCT["prices"]],
                "Only one fixed price is allowed.",
            ),
        ],
    )
    async def test_invalid_prices(
        self,
        prices: list[dict[str, Any]],
        msg: str,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        config = Config.model_validate(
            {
                "meters": [TOOL_CALLS_METER],
                "products": [{**PRO_PRODUCT, "prices": prices, "benefits": []}],
            }
        )

        plan = await declarative_config_service.plan(session, auth_subject, config)

        [issue] = [
            issue
            for issue in plan.issues
            if issue.severity == ConfigIssueSeverity.error
        ]
        assert issue.type == ConfigIssueType.invalid_prices
        assert issue.loc == ["body", "products", 0, "prices"]
        assert issue.msg == msg
        with pytest.raises(ConfigInvalid):
            await declarative_config_service.apply(session, redis, auth_subject, config)

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_changed_product_over_limit(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [PACK_PRODUCT]}),
        )
        organization.products_limit = 1
        config = Config.model_validate(
            {"products": [{**PACK_PRODUCT, "name": "Pack Plus"}]}
        )

        plan = await declarative_config_service.plan(session, auth_subject, config)

        [issue] = plan.issues
        assert issue.severity == ConfigIssueSeverity.error
        assert issue.type == ConfigIssueType.limit_exceeded
        assert issue.loc == ["body", "products", 0]
        with pytest.raises(ConfigInvalid) as exc_info:
            await declarative_config_service.apply(session, redis, auth_subject, config)
        assert exc_info.value.errors == [issue]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_draft_row_update_within_limit(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        organization.products_limit = 2
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
        )
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO_25]}),
            publish=False,
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {"products": [{**MONTHLY_PRO_25, "name": "Pro Plus"}]}
            ),
        )

        assert plan.issues == []

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_draft_product_interval_change_over_limit(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        organization.products_limit = 1
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
            publish=False,
        )
        config = Config.model_validate(
            {"products": [{**MONTHLY_PRO, "recurring_interval": "year"}]}
        )

        plan = await declarative_config_service.plan(session, auth_subject, config)

        [issue] = plan.issues
        assert issue.type == ConfigIssueType.limit_exceeded
        assert issue.loc == ["body", "products", 0]
        with pytest.raises(ConfigInvalid) as exc_info:
            await declarative_config_service.apply(
                session, redis, auth_subject, config, publish=False
            )
        assert exc_info.value.errors == [issue]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_diff(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate({"settings": {"payments": {"currency": "eur"}}}),
        )

        assert plan.settings is not None
        assert plan.settings.action == ConfigAction.updated
        assert [change.model_dump() for change in plan.settings.diff] == [
            {"field": "payments.currency", "before": "usd", "after": "eur"}
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_tax_diff(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate({"settings": {"payments": {"tax": "inclusive"}}}),
        )

        assert plan.settings is not None
        assert [change.model_dump() for change in plan.settings.diff] == [
            {"field": "payments.tax", "before": "location", "after": "inclusive"}
        ]
        assert plan.issues == []
        assert plan.catalog is not None

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_unchanged(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate({"settings": {"payments": {"currency": "usd"}}}),
        )

        assert plan.settings is not None
        assert plan.settings.action == ConfigAction.unchanged
        assert plan.settings.diff == []

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_multiple_subscriptions_not_supported(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {"settings": {"subscriptions": {"allow_multiple_subscriptions": True}}}
            ),
        )

        [issue] = plan.issues
        assert issue.severity == ConfigIssueSeverity.error
        assert issue.type == ConfigIssueType.not_supported
        assert issue.loc == [
            "body",
            "settings",
            "subscriptions",
            "allow_multiple_subscriptions",
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_omitted_with_multiple_subscriptions_enabled(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "allow_multiple_subscriptions": True,
        }
        await save_fixture(organization)

        plan = await declarative_config_service.plan(
            session, auth_subject, Config.model_validate({"meters": []})
        )

        [issue] = plan.issues
        assert issue.severity == ConfigIssueSeverity.error
        assert issue.type == ConfigIssueType.not_supported

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_reset_proration_not_enabled(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {"settings": {"subscriptions": {"proration_behavior": "reset"}}}
            ),
        )

        [issue] = plan.issues
        assert issue.severity == ConfigIssueSeverity.error
        assert issue.type == ConfigIssueType.not_supported
        assert issue.loc == ["body", "settings", "subscriptions", "proration_behavior"]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_left_out_reset_to_default(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        organization.default_tax_behavior = TaxBehaviorOption.inclusive
        organization.subscription_settings = {
            **organization.subscription_settings,
            "allow_multiple_subscriptions": True,
        }
        await save_fixture(organization)

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate({"settings": {"payments": {"currency": "usd"}}}),
        )

        assert plan.settings is not None
        assert [change.model_dump() for change in plan.settings.diff] == [
            {"field": "payments.tax", "before": "inclusive", "after": "location"},
            {
                "field": "subscriptions.allow_multiple_subscriptions",
                "before": True,
                "after": False,
            },
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_settings_omitted(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session, auth_subject, Config.model_validate({"meters": []})
        )

        assert plan.settings is None

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_currency_change_warning(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "settings": {"payments": {"currency": "eur"}},
                    "products": [{**PACK_PRODUCT, "prices": [EUR_PACK_PRICE]}],
                }
            ),
        )

        assert [(issue.severity, issue.type, issue.loc) for issue in plan.issues] == [
            (
                ConfigIssueSeverity.warning,
                ConfigIssueType.currency_changed,
                ["body", "settings", "payments", "currency"],
            )
        ]
        assert plan.issues[0].msg == (
            "New checkouts will use EUR when the product has no price in the "
            "customer's local currency."
        )

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_missing_new_currency(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "settings": {"payments": {"currency": "eur"}},
                    "products": [PACK_PRODUCT],
                }
            ),
        )

        [error] = [
            issue
            for issue in plan.issues
            if issue.severity == ConfigIssueSeverity.error
        ]
        assert error.type == ConfigIssueType.missing_currency
        assert error.loc == ["body", "products", 0, "prices"]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_unlisted_product_missing_new_currency(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            name="Legacy",
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate({"settings": {"payments": {"currency": "eur"}}}),
        )

        [error] = [
            issue
            for issue in plan.issues
            if issue.severity == ConfigIssueSeverity.error
        ]
        assert error.type == ConfigIssueType.missing_currency
        assert error.loc == ["body", "settings", "payments", "currency"]
        assert "Legacy" in error.msg

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_new_product_missing_default_currency(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {"products": [{**PACK_PRODUCT, "prices": [EUR_PACK_PRICE]}]}
            ),
        )

        [error] = plan.issues
        assert error.type == ConfigIssueType.missing_currency
        assert error.loc == ["body", "products", 0, "prices"]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_unchanged_product_missing_default_currency(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            name="Pack",
            external_id="pack",
            prices=[(900, "eur")],
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "products": [
                        {
                            **PACK_PRODUCT,
                            "description": "Description",
                            "prices": [EUR_PACK_PRICE],
                        }
                    ]
                }
            ),
        )

        assert plan.changes[0].action == ConfigAction.unchanged
        assert plan.issues == []

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_custom_fields_ignored_without_section(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "products": [
                        {
                            **PACK_PRODUCT,
                            "custom_fields": [{"field": "vat"}, {"field": "vat"}],
                        }
                    ]
                }
            ),
        )

        assert plan.issues == []
        [change] = plan.changes
        assert "custom_fields" not in {field.field for field in change.diff}

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.meters_read}),
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_custom_fields_require_custom_fields_scope(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        with pytest.raises(InsufficientScopeError):
            await declarative_config_service.plan(
                session,
                auth_subject,
                Config.model_validate({"custom_fields": [COMPANY_FIELD]}),
            )

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_unchanged_custom_field(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="company",
            name="Company",
            properties={"form_label": "Company name"},
            organization=organization,
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate({"custom_fields": [COMPANY_FIELD]}),
        )

        assert plan.issues == []
        assert [
            (change.resource, change.external_id, change.action)
            for change in plan.changes
        ] == [(ConfigResource.custom_field, "company", ConfigAction.unchanged)]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_custom_field_references(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "custom_fields": [COMPANY_FIELD],
                    "products": [
                        {
                            **PACK_PRODUCT,
                            "custom_fields": [
                                {"field": "company"},
                                {"field": "company"},
                                {"field": "vat"},
                            ],
                        }
                    ],
                }
            ),
        )

        assert [
            (issue.type, issue.loc, issue.input, issue.msg)
            for issue in plan.issues
            if issue.type
            in {ConfigIssueType.duplicate_slug, ConfigIssueType.unknown_reference}
        ] == [
            (
                ConfigIssueType.duplicate_slug,
                ["body", "products", 0, "custom_fields", 1, "field"],
                "company",
                "This custom field is already listed on the product.",
            ),
            (
                ConfigIssueType.unknown_reference,
                ["body", "products", 0, "custom_fields", 2, "field"],
                "vat",
                "No custom field in this config has this slug.",
            ),
        ]

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.meters_read})
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_benefits_require_benefits_scope(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        with pytest.raises(InsufficientScopeError):
            await declarative_config_service.plan(
                session,
                auth_subject,
                Config.model_validate({"benefits": [BETA_BENEFIT]}),
            )

    @pytest.mark.auth(
        AuthSubjectFixture(
            subject="organization", scopes={Scope.meters_read, Scope.benefits_read}
        )
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_benefits_read_scope(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session, auth_subject, Config.model_validate({"benefits": [BETA_BENEFIT]})
        )

        [change] = plan.changes
        assert (change.resource, change.action) == (
            ConfigResource.benefit,
            ConfigAction.created,
        )

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_benefit_diff(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, external_id="sdk-tool-calls"
        )
        await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            description="1,000 tool calls",
            properties={"meter_id": str(meter.id), "units": 10, "rollover": False},
            external_id="tool-call-credits",
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {"meters": [TOOL_CALLS_METER], "benefits": [CREDITS_BENEFIT]}
            ),
        )

        [benefit_change] = [
            change
            for change in plan.changes
            if change.resource == ConfigResource.benefit
        ]
        assert benefit_change.action == ConfigAction.updated
        assert [
            (change.field, change.before, change.after)
            for change in benefit_change.diff
        ] == [
            (
                "properties",
                {"meter": "sdk-tool-calls", "units": 10, "rollover": False},
                {"meter": "sdk-tool-calls", "units": 1000, "rollover": False},
            )
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_benefit_type_changed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.feature_flag,
            properties={},
            external_id="beta",
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {"benefits": [{**CREDITS_BENEFIT, "external_id": "beta"}]}
            ),
        )

        assert [
            issue.loc
            for issue in plan.issues
            if issue.type == ConfigIssueType.type_changed
        ] == [["body", "benefits", 0, "type"]]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_benefit_type_not_versioned(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.downloadables,
            properties={},
            external_id="beta",
        )

        plan = await declarative_config_service.plan(
            session, auth_subject, Config.model_validate({"benefits": [BETA_BENEFIT]})
        )

        [issue] = plan.issues
        assert (issue.type, issue.loc) == (
            ConfigIssueType.not_supported,
            ["body", "benefits", 0, "type"],
        )
        assert issue.msg.startswith("This is a Downloadables benefit.")

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_new_resources(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [TOOL_CALLS_METER],
                    "benefits": [CREDITS_BENEFIT, BETA_BENEFIT],
                    "products": [PRO_PRODUCT],
                }
            ),
        )

        assert [
            (change.resource, change.external_id, change.action)
            for change in plan.changes
        ] == [
            (ConfigResource.meter, "sdk-tool-calls", ConfigAction.created),
            (ConfigResource.benefit, "tool-call-credits", ConfigAction.created),
            (ConfigResource.benefit, "beta", ConfigAction.created),
            (ConfigResource.product, "pro", ConfigAction.created),
        ]
        product_diff = {change.field: change.after for change in plan.changes[3].diff}
        assert product_diff["recurring_interval_count"] == 1
        assert product_diff["benefits"] == ["tool-call-credits", "beta"]
        assert [
            issue
            for issue in plan.issues
            if issue.severity == ConfigIssueSeverity.error
        ] == []

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_duplicate_product_benefit(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "benefits": [BETA_BENEFIT],
                    "products": [
                        {
                            "external_id": "pack",
                            "name": "Pack",
                            "prices": [{"amount_type": "fixed", "price_amount": 0}],
                            "benefits": ["beta", "beta"],
                        }
                    ],
                }
            ),
        )

        assert [
            issue.loc
            for issue in plan.issues
            if issue.type == ConfigIssueType.duplicate_external_id
        ] == [["body", "products", 0, "benefits", 1]]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_unsupported_prices(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(500, None, None, "usd")],
            external_id="team",
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "products": [
                        {
                            "external_id": "team",
                            "name": "Team",
                            "recurring_interval": "month",
                            "prices": [{"amount_type": "fixed", "price_amount": 1000}],
                        }
                    ]
                }
            ),
        )

        assert [(issue.severity, issue.loc) for issue in plan.issues] == [
            (ConfigIssueSeverity.error, ["body", "products", 0, "prices"])
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_unsupported_prices_left_untouched(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(1000, "usd"), (500, None, None, "usd")],
            external_id="team",
        )

        config = Config.model_validate(
            {
                "products": [
                    {
                        "external_id": "team",
                        "name": "Team",
                        "description": "Description",
                        "recurring_interval": "month",
                        "prices": [{"amount_type": "fixed", "price_amount": 1000}],
                    }
                ]
            }
        )

        plan = await declarative_config_service.plan(session, auth_subject, config)
        await declarative_config_service.apply(session, redis, auth_subject, config)

        assert [(issue.severity, issue.loc) for issue in plan.issues] == [
            (ConfigIssueSeverity.warning, ["body", "products", 0, "prices"])
        ]
        assert [change.field for change in plan.changes[0].diff] == ["name"]
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["team"])
        assert product.name == "Team"
        assert [price.amount_type for price in product.prices] == [
            ProductPriceAmountType.fixed,
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_seat_based_price_unchanged(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            name="Team",
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
            external_id="team",
        )

        plan = await declarative_config_service.plan(
            session, auth_subject, Config.model_validate({"products": [TEAM_PRODUCT]})
        )

        assert plan.issues == []
        assert plan.changes[0].action == ConfigAction.unchanged

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_seat_based_price_changed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            name="Team",
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
            external_id="team",
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "products": [
                        {
                            **TEAM_PRODUCT,
                            "prices": [
                                {
                                    "amount_type": "seat_based",
                                    "tiers": {
                                        "type": "volume",
                                        "tiers": [{"bound": None, "unit_amount": 800}],
                                    },
                                }
                            ],
                        }
                    ]
                }
            ),
        )

        assert plan.changes[0].action == ConfigAction.updated
        assert [change.field for change in plan.changes[0].diff] == ["prices"]

    @pytest.mark.parametrize(
        "update",
        [
            pytest.param({"maximum_units": 5}, id="maximum_units"),
            pytest.param({"tiers": None}, id="no_tiers"),
        ],
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_seat_based_price_unsupported(
        self,
        update: dict[str, Any],
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            name="Team",
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
            external_id="team",
        )
        price = product.prices[0]
        for name, value in update.items():
            setattr(price, name, value)
        await save_fixture(price)

        plan = await declarative_config_service.plan(
            session, auth_subject, Config.model_validate({"products": [TEAM_PRODUCT]})
        )

        assert [(issue.severity, issue.loc) for issue in plan.issues] == [
            (ConfigIssueSeverity.error, ["body", "products", 0, "prices"])
        ]

    @pytest.mark.parametrize(
        ("price", "action", "diff"),
        [
            pytest.param(UNIT_BASED_PRICE, ConfigAction.unchanged, [], id="unchanged"),
            pytest.param(
                {
                    **UNIT_BASED_PRICE,
                    "tiers": {
                        "type": "graduated",
                        "tiers": [
                            {"bound": 10, "unit_amount": "1000"},
                            {"bound": None, "unit_amount": "700"},
                        ],
                    },
                },
                ConfigAction.updated,
                ["prices"],
                id="tier_rate",
            ),
            pytest.param(
                {**UNIT_BASED_PRICE, "minimum_units": 5},
                ConfigAction.updated,
                ["prices"],
                id="minimum_units",
            ),
            pytest.param(
                {
                    **UNIT_BASED_PRICE,
                    "unit_label": {"en": {"=1": "device", "other": "devices"}},
                },
                ConfigAction.updated,
                ["prices"],
                id="unit_label",
            ),
        ],
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_unit_based_price(
        self,
        price: dict[str, Any],
        action: ConfigAction,
        diff: list[str],
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            name="Devices",
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
            external_id="devices",
        )
        existing_price = await create_product_price_unit_based(
            save_fixture,
            product=product,
            tiers=Tiers.model_validate(UNIT_BASED_PRICE["tiers"]),
        )
        product.prices.append(existing_price)
        product.all_prices.append(existing_price)

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {"products": [{**DEVICES_PRODUCT, "prices": [price]}]}
            ),
        )

        assert plan.issues == []
        assert plan.changes[0].action == action
        assert [change.field for change in plan.changes[0].diff] == diff

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_unit_based_price_unsupported(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            name="Devices",
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
            external_id="devices",
        )
        existing_price = await create_product_price_unit_based(
            save_fixture,
            product=product,
            tiers=Tiers.model_validate(UNIT_BASED_PRICE["tiers"]),
        )
        existing_price.maximum_units = 5
        await save_fixture(existing_price)
        product.prices.append(existing_price)
        product.all_prices.append(existing_price)

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate({"products": [DEVICES_PRODUCT]}),
        )

        assert [(issue.severity, issue.loc) for issue in plan.issues] == [
            (ConfigIssueSeverity.error, ["body", "products", 0, "prices"])
        ]

    @pytest.mark.parametrize(
        ("price", "action", "diff"),
        [
            pytest.param(
                METERED_TIERS_PRICE, ConfigAction.unchanged, [], id="unchanged"
            ),
            pytest.param(
                {
                    **METERED_TIERS_PRICE,
                    "tiers": {
                        "type": "graduated",
                        "tiers": [
                            {"bound": 1000, "unit_amount": "0"},
                            {"bound": None, "unit_amount": "0.4"},
                        ],
                    },
                },
                ConfigAction.updated,
                ["prices"],
                id="tier_rate",
            ),
        ],
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_metered_tiers_price(
        self,
        price: dict[str, Any],
        action: ConfigAction,
        diff: list[str],
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, external_id="sdk-tool-calls"
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            name="Usage",
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
            external_id="usage",
        )
        existing_price = await create_product_price_metered_tiers(
            save_fixture,
            product=product,
            meter=meter,
            tiers=Tiers.model_validate(METERED_TIERS_PRICE["tiers"]),
        )
        product.prices.append(existing_price)
        product.all_prices.append(existing_price)

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [{**FIXTURE_METER, "external_id": "sdk-tool-calls"}],
                    "products": [{**USAGE_PRODUCT, "prices": [price]}],
                }
            ),
        )

        assert [issue for issue in plan.issues if issue.loc[1] == "products"] == []
        [product_change] = [
            change
            for change in plan.changes
            if change.resource == ConfigResource.product
        ]
        assert product_change.action == action
        assert [change.field for change in product_change.diff] == diff

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_metered_price_on_unlisted_meter(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(1), None, "usd")],
            external_id="pro",
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "products": [
                        {
                            **PRO_PRODUCT,
                            "prices": [{"amount_type": "fixed", "price_amount": 0}],
                            "benefits": [],
                        }
                    ]
                }
            ),
        )

        assert [
            issue.loc
            for issue in plan.issues
            if issue.type == ConfigIssueType.not_supported
        ] == [["body", "products", 0, "prices"]]

    @pytest.mark.parametrize(
        ("interval", "field"),
        [
            ({}, "recurring_interval"),
            (
                {"recurring_interval": "month", "recurring_interval_count": 3},
                "recurring_interval_count",
            ),
        ],
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_interval_changed(
        self,
        interval: dict[str, Any],
        field: str,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "products": [
                        {
                            "external_id": "pro",
                            "name": "Pro",
                            "prices": [{"amount_type": "fixed", "price_amount": 1000}],
                            **interval,
                        }
                    ]
                }
            ),
        )

        assert [
            issue.loc
            for issue in plan.issues
            if issue.type == ConfigIssueType.interval_changed
        ] == [["body", "products", 0, field]]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_meter_cycle_not_enabled(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {"meters": [TOOL_CALLS_METER], "products": [ANNUAL_PRODUCT]}
            ),
        )

        assert [
            (issue.type, issue.loc)
            for issue in plan.issues
            if issue.severity == ConfigIssueSeverity.error
        ] == [
            (ConfigIssueType.not_supported, ["body", "products", 0, "meter_interval"])
        ]

    @pytest.mark.parametrize(
        ("benefits", "issues"),
        [
            pytest.param(
                [], [ConfigIssueType.meter_cycle_unused], id="nothing_metered"
            ),
            pytest.param(["tool-call-credits"], [], id="meter_credit"),
        ],
    )
    @pytest.mark.usefixtures("config_as_code_enabled", "meter_cycling_enabled")
    async def test_product_meter_cycle_unused(
        self,
        benefits: list[str],
        issues: list[ConfigIssueType],
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [TOOL_CALLS_METER],
                    "benefits": [CREDITS_BENEFIT],
                    "products": [
                        {
                            **ANNUAL_PRODUCT,
                            "prices": [{"amount_type": "fixed", "price_amount": 24000}],
                            "benefits": benefits,
                        }
                    ],
                }
            ),
        )

        assert [
            issue.type
            for issue in plan.issues
            if issue.severity == ConfigIssueSeverity.error
        ] == issues

    @pytest.mark.parametrize(
        ("existing", "meter_cycle", "field"),
        [
            pytest.param(MeterInterval.month, {}, None, id="omitted"),
            pytest.param(
                MeterInterval.month,
                {"meter_interval": "month", "meter_interval_count": 2},
                "meter_interval_count",
                id="count_changed",
            ),
            pytest.param(
                None, {"meter_interval": "month"}, "meter_interval", id="added"
            ),
            pytest.param(None, {"meter_interval": "year"}, None, id="billing_cycle"),
            pytest.param(
                MeterInterval.month,
                {"meter_interval": "year"},
                "meter_interval",
                id="to_billing_cycle",
            ),
        ],
    )
    @pytest.mark.usefixtures("config_as_code_enabled", "meter_cycling_enabled")
    async def test_product_meter_cycle_changed(
        self,
        existing: MeterInterval | None,
        meter_cycle: dict[str, Any],
        field: str | None,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            meter_interval=existing,
            external_id="pro",
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "products": [
                        {
                            "external_id": "pro",
                            "name": "Pro",
                            "recurring_interval": "year",
                            "prices": [{"amount_type": "fixed", "price_amount": 1000}],
                            **meter_cycle,
                        }
                    ]
                }
            ),
        )

        assert [
            issue.loc
            for issue in plan.issues
            if issue.type == ConfigIssueType.interval_changed
        ] == ([] if field is None else [["body", "products", 0, field]])

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_trial_changed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
            trial_interval=TrialInterval.day,
            trial_interval_count=14,
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "products": [
                        {
                            "external_id": "pro",
                            "name": "Product",
                            "description": "Description",
                            "recurring_interval": "month",
                            "trial_interval": "day",
                            "trial_interval_count": 7,
                            "prices": [{"amount_type": "fixed", "price_amount": 1000}],
                        }
                    ]
                }
            ),
        )

        [change] = plan.changes
        assert change.action == ConfigAction.updated
        assert [(field.field, field.before, field.after) for field in change.diff] == [
            ("trial_interval_count", 14, 7)
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_product_trial_unchanged(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
            trial_interval=TrialInterval.day,
            trial_interval_count=14,
        )

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "products": [
                        {
                            "external_id": "pro",
                            "name": "Product",
                            "description": "Description",
                            "recurring_interval": "month",
                            "trial_interval": "day",
                            "trial_interval_count": 14,
                            "prices": [{"amount_type": "fixed", "price_amount": 1000}],
                        }
                    ]
                }
            ),
        )

        [change] = plan.changes
        assert change.action == ConfigAction.unchanged
        assert change.diff == []

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_unknown_references(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [],
                    "benefits": [CREDITS_BENEFIT],
                    "products": [
                        {
                            **PRO_PRODUCT,
                            "prices": [*PRO_PRODUCT["prices"], METERED_TIERS_PRICE],
                        }
                    ],
                }
            ),
        )

        assert [
            (issue.loc, issue.input)
            for issue in plan.issues
            if issue.type == ConfigIssueType.unknown_reference
        ] == [
            (["body", "benefits", 0, "properties", "meter"], "sdk-tool-calls"),
            (["body", "products", 0, "prices", 1, "meter"], "sdk-tool-calls"),
            (["body", "products", 0, "prices", 2, "meter"], "sdk-tool-calls"),
            (["body", "products", 0, "benefits", 1], "beta"),
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_deprecated_references(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [{**TOOL_CALLS_METER, "deprecated": True}],
                    "benefits": [CREDITS_BENEFIT],
                    "products": [
                        {
                            **PRO_PRODUCT,
                            "prices": [*PRO_PRODUCT["prices"], METERED_TIERS_PRICE],
                        }
                    ],
                }
            ),
        )

        assert [
            (issue.loc, issue.input)
            for issue in plan.issues
            if issue.type == ConfigIssueType.deprecated_reference
        ] == [
            (["body", "benefits", 0, "properties", "meter"], "sdk-tool-calls"),
            (["body", "products", 0, "prices", 1, "meter"], "sdk-tool-calls"),
            (["body", "products", 0, "prices", 2, "meter"], "sdk-tool-calls"),
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_deprecated_benefit_references(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [{**TOOL_CALLS_METER, "deprecated": True}],
                    "benefits": [
                        {**CREDITS_BENEFIT, "deprecated": True},
                        {**BETA_BENEFIT, "deprecated": True},
                    ],
                    "products": [PRO_PRODUCT],
                }
            ),
        )

        assert [
            (issue.loc, issue.input)
            for issue in plan.issues
            if issue.type == ConfigIssueType.deprecated_reference
        ] == [
            (["body", "products", 0, "prices", 1, "meter"], "sdk-tool-calls"),
            (["body", "products", 0, "benefits", 0], "tool-call-credits"),
            (["body", "products", 0, "benefits", 1], "beta"),
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_deprecated_product_references(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [{**TOOL_CALLS_METER, "deprecated": True}],
                    "benefits": [
                        {**CREDITS_BENEFIT, "deprecated": True},
                        {**BETA_BENEFIT, "deprecated": True},
                    ],
                    "products": [{**PRO_PRODUCT, "deprecated": True}],
                }
            ),
        )

        assert [issue for issue in plan.issues if issue.severity == "error"] == []

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_duplicate_external_ids_per_resource(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "custom_fields": [COMPANY_FIELD, COMPANY_FIELD],
                    "benefits": [BETA_BENEFIT, BETA_BENEFIT],
                    "products": [
                        {
                            "external_id": "beta",
                            "name": "Beta",
                            "prices": [{"amount_type": "fixed", "price_amount": 0}],
                        }
                    ],
                }
            ),
        )

        assert [
            issue.loc
            for issue in plan.issues
            if issue.type == ConfigIssueType.duplicate_external_id
        ] == [
            ["body", "benefits", 1, "external_id"],
        ]
        assert [
            (issue.loc, issue.msg)
            for issue in plan.issues
            if issue.type == ConfigIssueType.duplicate_slug
        ] == [
            (
                ["body", "custom_fields", 1, "slug"],
                "Another custom field in this config has the same slug.",
            )
        ]


DEPRECATED_CONFIG = {
    "meters": [{**FIXTURE_METER, "external_id": "apples", "deprecated": True}],
    "benefits": [{**BETA_BENEFIT, "deprecated": True}],
    "products": [
        {
            "external_id": "legacy",
            "name": "Legacy",
            "recurring_interval": "month",
            "prices": [
                {"amount_type": "metered_unit", "meter": "apples", "unit_amount": "1"}
            ],
            "benefits": ["beta"],
            "deprecated": True,
        }
    ],
}


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
class TestPrune:
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_unused(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        result = await declarative_config_service.prune(
            session, auth_subject, Config.model_validate(DEPRECATED_CONFIG)
        )

        assert [entry.model_dump() for entry in result.entries] == [
            {
                "resource": ConfigResource.meter,
                "external_id": "apples",
                "customers_count": 0,
                "referenced_by": [],
            },
            {
                "resource": ConfigResource.benefit,
                "external_id": "beta",
                "customers_count": 0,
                "referenced_by": [],
            },
            {
                "resource": ConfigResource.product,
                "external_id": "legacy",
                "customers_count": 0,
                "referenced_by": [],
            },
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    @pytest.mark.parametrize(
        "status", [SubscriptionStatus.active, SubscriptionStatus.past_due]
    )
    async def test_kept_by_subscribed_product(
        self,
        status: SubscriptionStatus,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        await create_meter(
            save_fixture, organization=organization, external_id="apples"
        )
        beta = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.feature_flag,
            properties={},
            external_id="beta",
        )
        legacy = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="legacy",
        )
        await create_subscription(
            save_fixture,
            product=legacy,
            customer=customer,
            status=status,
        )
        await create_subscription(
            save_fixture,
            product=legacy,
            customer=customer,
        )
        await create_subscription(
            save_fixture,
            product=legacy,
            customer=customer_second,
            revoke=True,
        )
        await create_benefit_grant(save_fixture, customer, beta, granted=True)
        await create_benefit_grant(save_fixture, customer_second, beta, granted=False)

        result = await declarative_config_service.prune(
            session, auth_subject, Config.model_validate(DEPRECATED_CONFIG)
        )

        assert [
            (
                entry.external_id,
                entry.customers_count,
                [(ref.resource, ref.external_id) for ref in entry.referenced_by],
            )
            for entry in result.entries
        ] == [
            ("apples", 0, [(ConfigResource.product, "legacy")]),
            ("beta", 1, [(ConfigResource.product, "legacy")]),
            ("legacy", 1, []),
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_references_sharing_an_external_id(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        config = {
            "meters": [{**FIXTURE_METER, "external_id": "calls", "deprecated": True}],
            "benefits": [
                {
                    **CREDITS_BENEFIT,
                    "external_id": "calls",
                    "properties": {"meter": "calls", "units": 1000},
                }
            ],
            "products": [
                {
                    "external_id": "calls",
                    "name": "Calls",
                    "recurring_interval": "month",
                    "prices": [
                        {
                            "amount_type": "metered_unit",
                            "meter": "calls",
                            "unit_amount": "1",
                        }
                    ],
                }
            ],
        }

        result = await declarative_config_service.prune(
            session, auth_subject, Config.model_validate(config)
        )

        assert [
            (ref.resource, ref.external_id) for ref in result.entries[0].referenced_by
        ] == [(ConfigResource.product, "calls"), (ConfigResource.benefit, "calls")]

    @pytest.mark.usefixtures("config_as_code_enabled")
    @pytest.mark.parametrize(
        "status", [SubscriptionStatus.active, SubscriptionStatus.past_due]
    )
    async def test_meter_in_use_by_subscription(
        self,
        status: SubscriptionStatus,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, external_id="apples"
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=status,
        )
        await save_fixture(SubscriptionMeter(subscription=subscription, meter=meter))

        result = await declarative_config_service.prune(
            session,
            auth_subject,
            Config.model_validate({"meters": DEPRECATED_CONFIG["meters"]}),
        )

        assert [
            (entry.external_id, entry.customers_count) for entry in result.entries
        ] == [("apples", 1)]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_meter_in_use_by_credits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, external_id="apples"
        )
        credits = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 10, "rollover": False},
        )
        await create_benefit_grant(save_fixture, customer, credits, granted=True)

        result = await declarative_config_service.prune(
            session,
            auth_subject,
            Config.model_validate({"meters": DEPRECATED_CONFIG["meters"]}),
        )

        assert [
            (entry.external_id, entry.customers_count) for entry in result.entries
        ] == [("apples", 1)]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_meters_count_each_customer_once(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, external_id="apples"
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        await save_fixture(SubscriptionMeter(subscription=subscription, meter=meter))
        credits = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 10, "rollover": False},
        )
        await create_benefit_grant(save_fixture, customer, credits, granted=True)
        await create_benefit_grant(save_fixture, customer_second, credits, granted=True)
        pears = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="pears",
        )
        other_subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer_second,
            status=SubscriptionStatus.active,
        )
        await save_fixture(
            SubscriptionMeter(subscription=other_subscription, meter=pears)
        )

        result = await declarative_config_service.prune(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [
                        *DEPRECATED_CONFIG["meters"],
                        {**FIXTURE_METER, "external_id": "pears", "deprecated": True},
                    ]
                }
            ),
        )

        assert [
            (entry.external_id, entry.customers_count) for entry in result.entries
        ] == [
            ("apples", 2),
            ("pears", 1),
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_benefit_in_use_by_previous_version(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
    ) -> None:
        previous = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.feature_flag,
            properties={},
            external_id="beta",
            is_current=False,
        )
        await create_benefit_grant(save_fixture, customer, previous, granted=True)

        result = await declarative_config_service.prune(
            session,
            auth_subject,
            Config.model_validate({"benefits": [{**BETA_BENEFIT, "deprecated": True}]}),
        )

        assert [
            (entry.external_id, entry.customers_count) for entry in result.entries
        ] == [("beta", 1)]

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.products_read})
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_requires_section_scope(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        with pytest.raises(InsufficientScopeError):
            await declarative_config_service.prune(
                session,
                auth_subject,
                Config.model_validate({"meters": DEPRECATED_CONFIG["meters"]}),
            )

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_active_entries_are_skipped(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        result = await declarative_config_service.prune(
            session,
            auth_subject,
            Config.model_validate(
                {"meters": [TOOL_CALLS_METER], "benefits": [BETA_BENEFIT]}
            ),
        )

        assert result.entries == []


MONTHLY_PRO = {
    "external_id": "pro",
    "name": "Pro",
    "recurring_interval": "month",
    "prices": [{"amount_type": "fixed", "price_amount": 2000}],
}
MONTHLY_PRO_25 = {
    **MONTHLY_PRO,
    "prices": [{"amount_type": "fixed", "price_amount": 2500}],
}


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
@pytest.mark.usefixtures("config_as_code_enabled")
class TestCatalogVersioning:
    async def test_catalog_name(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        unnamed = Config.model_validate({"products": [MONTHLY_PRO]})
        name_only = Config.model_validate(
            {"products": [MONTHLY_PRO], "catalog_name": "Ignored"}
        )
        named = Config.model_validate(
            {"products": [MONTHLY_PRO_25], "catalog_name": "Spring pricing"}
        )
        catalogs_repo = CatalogRepository.from_session(session)

        await declarative_config_service.apply(session, redis, auth_subject, unnamed)
        first = await catalogs_repo.get_live(organization.id)
        assert first is not None
        assert first.name == "v1"

        await declarative_config_service.apply(session, redis, auth_subject, name_only)
        assert await catalogs_repo.get_live(organization.id) == first
        assert first.name == "v1"

        plan = await declarative_config_service.plan(session, auth_subject, named)
        assert plan.catalog == ConfigCatalogPlan(
            before=ConfigCatalog(id=first.id, name="v1"), name="Spring pricing"
        )
        assert "catalog" not in [field.field for field in plan.changes[0].diff]

        result = await declarative_config_service.apply(
            session, redis, auth_subject, named
        )
        live = await catalogs_repo.get_live(organization.id)
        assert live is not None
        assert live.id != first.id
        assert live.name == "Spring pricing"
        assert result.catalog == ConfigCatalogChange(
            before=ConfigCatalog(id=first.id, name="v1"),
            after=ConfigCatalog(id=live.id, name="Spring pricing"),
        )

        await declarative_config_service.apply(session, redis, auth_subject, unnamed)
        third = await catalogs_repo.get_live(organization.id)
        assert third is not None
        assert third.name == "v3"

    async def test_lifecycle(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
    ) -> None:
        initial_config = Config.model_validate({"products": [MONTHLY_PRO]})
        updated_config = Config.model_validate({"products": [MONTHLY_PRO_25]})
        products_repo = ProductRepository.from_session(session)
        catalogs_repo = CatalogRepository.from_session(session)
        members_repo = CatalogProductRepository.from_session(session)

        create_plan = await declarative_config_service.plan(
            session, auth_subject, initial_config
        )
        assert create_plan.catalog == ConfigCatalogPlan(before=None, name="v1")
        assert "catalog" not in [field.field for field in create_plan.changes[0].diff]

        created = await declarative_config_service.apply(
            session, redis, auth_subject, initial_config
        )
        [old_product] = await products_repo.get_all_by_external_ids(
            organization.id, ["pro"]
        )
        first = await catalogs_repo.get_live(organization.id)
        assert first is not None
        assert first.version_hash is not None
        assert (len(first.version_hash), old_product.catalog_id) == (64, first.id)
        assert created.catalog == ConfigCatalogChange(
            before=None, after=ConfigCatalog(id=first.id, name="v1")
        )
        assert [
            m.product_id for m in await members_repo.get_all_by_catalog(first.id)
        ] == [old_product.id]

        unchanged = await declarative_config_service.apply(
            session, redis, auth_subject, initial_config
        )
        assert unchanged.changes[0].action == ConfigAction.unchanged
        assert unchanged.catalog is None
        assert (await catalogs_repo.get_live(organization.id)) == first

        subscription = await create_active_subscription(
            save_fixture, product=old_product, customer=customer
        )
        checkout_link = await create_checkout_link(save_fixture, products=[old_product])
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=1000,
            duration=DiscountDuration.once,
            organization=organization,
            products=[old_product],
        )

        update_plan = await declarative_config_service.plan(
            session, auth_subject, updated_config
        )
        assert [field.field for field in update_plan.changes[0].diff] == ["prices"]
        assert update_plan.catalog == ConfigCatalogPlan(
            before=ConfigCatalog(id=first.id, name="v1"), name="v2"
        )

        updated = await declarative_config_service.apply(
            session, redis, auth_subject, updated_config
        )
        [new_product] = await products_repo.get_all_by_external_ids(
            organization.id, ["pro"]
        )
        assert new_product.id != old_product.id
        assert isinstance(new_product.prices[0], ProductPriceFixed)
        assert new_product.prices[0].price_amount == 2500

        await session.refresh(old_product)
        assert (old_product.is_current, old_product.is_archived) == (False, False)
        assert isinstance(old_product.prices[0], ProductPriceFixed)
        assert old_product.prices[0].price_amount == 2000

        live = await catalogs_repo.get_live(organization.id)
        assert live is not None
        assert live.id != first.id
        assert live.version_hash not in (None, first.version_hash)
        assert (live.parent_id, new_product.catalog_id) == (first.id, live.id)
        assert updated.catalog == ConfigCatalogChange(
            before=ConfigCatalog(id=first.id, name="v1"),
            after=ConfigCatalog(id=live.id, name="v2"),
        )
        assert [
            m.product_id for m in await members_repo.get_all_by_catalog(live.id)
        ] == [new_product.id]

        await session.refresh(subscription)
        assert subscription.product_id == old_product.id
        await session.refresh(checkout_link, ["checkout_link_products"])
        assert [p.product_id for p in checkout_link.checkout_link_products] == [
            new_product.id
        ]
        await session.refresh(discount, ["discount_products"])
        assert {p.product_id for p in discount.discount_products} == {old_product.id}

    async def test_baseline_from_existing_products(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        existing = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
            name="Pro",
            is_tax_applicable=False,
        )
        config = Config.model_validate({"products": [MONTHLY_PRO_25]})

        plan = await declarative_config_service.plan(session, auth_subject, config)
        assert plan.catalog == ConfigCatalogPlan(before=None, name="v2")
        assert "catalog" not in [field.field for field in plan.changes[0].diff]

        result = await declarative_config_service.apply(
            session, redis, auth_subject, config
        )

        repository = CatalogRepository.from_session(session)
        live = await repository.get_live(organization.id)
        assert live is not None
        [new_product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pro"])
        assert (new_product.catalog_id, new_product.is_tax_applicable) == (
            live.id,
            False,
        )
        await session.refresh(existing)
        assert existing.is_current is False
        assert existing.catalog_id is not None
        assert existing.catalog_id != live.id
        assert result.catalog == ConfigCatalogChange(
            before=ConfigCatalog(id=existing.catalog_id, name="v1"),
            after=ConfigCatalog(id=live.id, name="v2"),
        )
        assert (await repository.get_version_hashes([existing.catalog_id])) == {
            existing.catalog_id: compute_version_hash(None, {"pro": str(existing.id)})
        }

    async def test_reapply_older_config_takes_next_number(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        initial_config = Config.model_validate({"products": [MONTHLY_PRO]})
        updated_config = Config.model_validate({"products": [MONTHLY_PRO_25]})
        catalogs_repo = CatalogRepository.from_session(session)

        await declarative_config_service.apply(
            session, redis, auth_subject, initial_config
        )
        first = await catalogs_repo.get_live(organization.id)
        assert first is not None
        await declarative_config_service.apply(
            session, redis, auth_subject, updated_config
        )
        await catalogs_repo.soft_delete(first)

        result = await declarative_config_service.apply(
            session, redis, auth_subject, initial_config
        )

        live = await catalogs_repo.get_live(organization.id)
        assert live is not None
        assert live.version_hash != first.version_hash
        assert result.catalog is not None
        assert result.catalog.after == ConfigCatalog(id=live.id, name="v3")

    async def test_archived_product_is_unarchived(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
            name="Pro",
            is_archived=True,
        )

        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO_25]}),
        )

        [new_product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pro"])
        assert new_product.is_archived is False
        assert isinstance(new_product.prices[0], ProductPriceFixed)
        assert new_product.prices[0].price_amount == 2500
        assert (
            await CatalogRepository.from_session(session).get_live(organization.id)
            is not None
        )


SUPPORT_BENEFIT = {
    "type": "feature_flag",
    "external_id": "support",
    "description": "Priority support",
}


@pytest.fixture
async def slack_integration(
    save_fixture: SaveFixture, organization: Organization
) -> SlackApp:
    organization.feature_settings = {
        **organization.feature_settings,
        "slack_benefit_enabled": True,
    }
    await save_fixture(organization)
    integration = SlackApp(
        organization=organization,
        display_name="Support",
        slack_app_id="A0TESTAPPID",
        client_id="100.200",
        team_id="T1",
    )
    integration.id = SlackApp.generate_id()
    integration.bot_token_encrypted = await SlackApp.encrypt_bot_token(
        integration.id, "xoxb-test-token"
    )
    await save_fixture(integration)
    return integration


@pytest.fixture
def slack_benefit(slack_integration: SlackApp) -> dict[str, Any]:
    return {
        "type": "slack_shared_channel",
        "external_id": "slack",
        "description": "Slack Channel",
        "properties": {
            "slack_integration_id": str(slack_integration.id),
            "channel_name_template": "acme-{customer_name}",
        },
    }


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
@pytest.mark.usefixtures("config_as_code_enabled")
class TestBenefitVersioning:
    async def test_change_cascades_to_granting_products(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        pro = {**MONTHLY_PRO, "benefits": ["beta"]}
        products_repo = ProductRepository.from_session(session)
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"benefits": [BETA_BENEFIT], "products": [pro, PACK_PRODUCT]}
            ),
        )
        [old_pro] = await products_repo.get_all_by_external_ids(
            organization.id, ["pro"]
        )
        changed = Config.model_validate(
            {
                "benefits": [{**BETA_BENEFIT, "description": "Early access"}],
                "products": [pro, PACK_PRODUCT],
            }
        )

        plan = await declarative_config_service.plan(session, auth_subject, changed)
        assert {
            change.external_id: [(f.field, f.before, f.after) for f in change.diff]
            for change in plan.changes
        } == {
            "beta": [("description", "Beta access", "Early access")],
            "pro": [("benefits", ["beta"], ["beta"])],
            "pack": [],
        }

        await declarative_config_service.apply(session, redis, auth_subject, changed)
        [new_pro] = await products_repo.get_all_by_external_ids(
            organization.id, ["pro"]
        )
        await session.refresh(old_pro, ["product_benefits"])
        assert new_pro.id != old_pro.id
        assert [
            [b.description for b in product.benefits] for product in (old_pro, new_pro)
        ] == [["Beta access"], ["Early access"]]

    async def test_export_and_plan_previous_catalog(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        pro = {**MONTHLY_PRO, "benefits": ["beta"]}
        initial = Config.model_validate({"benefits": [BETA_BENEFIT], "products": [pro]})
        await declarative_config_service.apply(session, redis, auth_subject, initial)
        first = await CatalogRepository.from_session(session).get_live(organization.id)
        assert first is not None
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "benefits": [{**BETA_BENEFIT, "description": "Early access"}],
                    "products": [pro],
                }
            ),
        )

        exported = await declarative_config_service.export(
            session, auth_subject, None, catalog_id=first.id
        )
        [benefit] = exported.config.benefits
        [product] = exported.config.products
        assert (benefit.description, product.benefits) == ("Beta access", ["beta"])

        plan = await declarative_config_service.plan(
            session, auth_subject, initial, catalog_id=first.id
        )
        assert (plan.issues, plan.removed, plan.catalog) == ([], [], None)
        assert {change.action for change in plan.changes} == {ConfigAction.unchanged}

    async def test_removes_benefits_left_out(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        pro = {**MONTHLY_PRO, "benefits": ["beta"]}
        benefits_repo = BenefitRepository.from_session(session)
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"benefits": [BETA_BENEFIT, SUPPORT_BENEFIT], "products": [pro]}
            ),
        )
        [support] = await benefits_repo.get_all_by_external_ids(
            organization.id, ["support"]
        )
        deprecated = {**SUPPORT_BENEFIT, "external_id": "legacy", "deprecated": True}

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"benefits": [BETA_BENEFIT, deprecated], "products": [pro]}
            ),
        )

        assert result.removed == [
            ConfigRemoval(
                resource=ConfigResource.benefit,
                external_id="support",
                reason=ConfigRemovalReason.missing,
            )
        ]
        await session.refresh(support)
        assert support.is_current is False
        assert (
            await benefits_repo.get_all_by_external_ids(organization.id, ["legacy"])
            == []
        )
        assert result.catalog is not None
        assert [
            member.external_id
            for member in await CatalogBenefitRepository.from_session(
                session
            ).get_all_by_catalog(result.catalog.after.id)
        ] == ["beta"]

    async def test_unlisted_products_block_changed_and_removed_benefits(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "benefits": [BETA_BENEFIT, SUPPORT_BENEFIT],
                    "products": [
                        {**MONTHLY_PRO, "benefits": ["beta"]},
                        {**PACK_PRODUCT, "benefits": ["support"]},
                    ],
                }
            ),
        )
        benefits_only = Config.model_validate(
            {"benefits": [{**BETA_BENEFIT, "description": "Early access"}]}
        )

        plan = await declarative_config_service.plan(
            session, auth_subject, benefits_only
        )

        assert sorted((issue.input, issue.loc) for issue in plan.issues) == [
            ("beta", ["body", "benefits", 0]),
            ("support", ["body", "benefits"]),
        ]
        with pytest.raises(ConfigInvalid):
            await declarative_config_service.apply(
                session, redis, auth_subject, benefits_only
            )

    async def test_slack_shared_channel_cannot_change(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        slack_benefit: dict[str, Any],
    ) -> None:
        repository = BenefitRepository.from_session(session)
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"benefits": [slack_benefit]}),
        )
        [created] = await repository.get_all_by_external_ids(organization.id, ["slack"])

        with pytest.raises(ConfigInvalid) as raised:
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate(
                    {"benefits": [{**slack_benefit, "description": "Shared Slack"}]}
                ),
            )
        unchanged = await declarative_config_service.plan(
            session, auth_subject, Config.model_validate({"benefits": [slack_benefit]})
        )
        [current] = await repository.get_all_by_external_ids(organization.id, ["slack"])

        assert [(issue.type, issue.loc) for issue in raised.value.errors] == [
            (ConfigIssueType.not_supported, ["body", "benefits", 0])
        ]
        assert unchanged.issues == []
        assert current.id == created.id

    async def test_license_keys_cannot_change(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        repository = BenefitRepository.from_session(session)
        config = Config.model_validate({"benefits": [LICENSE_KEY_BENEFIT]})
        await declarative_config_service.apply(session, redis, auth_subject, config)
        [created] = await repository.get_all_by_external_ids(
            organization.id, ["license"]
        )

        with pytest.raises(ConfigInvalid) as raised:
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate(
                    {
                        "benefits": [
                            {
                                **LICENSE_KEY_BENEFIT,
                                "properties": {
                                    **LICENSE_KEY_BENEFIT["properties"],
                                    "limit_usage": 200,
                                },
                            }
                        ]
                    }
                ),
            )
        unchanged = await declarative_config_service.plan(session, auth_subject, config)
        [current] = await repository.get_all_by_external_ids(
            organization.id, ["license"]
        )

        assert created.type == BenefitType.license_keys
        assert dict(created.properties) == LICENSE_KEY_BENEFIT["properties"]
        assert [
            (issue.type, issue.loc, issue.msg) for issue in raised.value.errors
        ] == [
            (
                ConfigIssueType.not_supported,
                ["body", "benefits", 0],
                "A license key benefit can't be changed from the config yet.",
            )
        ]
        assert unchanged.issues == []
        assert current.id == created.id

    async def test_slack_shared_channel_is_always_public(
        self, slack_benefit: dict[str, Any]
    ) -> None:
        with pytest.raises(ValidationError):
            Config.model_validate(
                {"benefits": [{**slack_benefit, "visibility": "private"}]}
            )

    async def test_slack_shared_channel_stored_without_newer_properties(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        slack_integration: SlackApp,
    ) -> None:
        await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.slack_shared_channel,
            description="Slack Channel",
            external_id="slack",
            properties={
                "slack_integration_id": str(slack_integration.id),
                "channel_name_template": "acme-{customer_name}",
            },
        )

        exported = await declarative_config_service.export(session, auth_subject, None)
        plan = await declarative_config_service.plan(
            session, auth_subject, Config.model_validate(exported.config.model_dump())
        )

        assert [benefit.external_id for benefit in exported.config.benefits] == [
            "slack"
        ]
        assert [change.action for change in plan.changes] == [ConfigAction.unchanged]


USAGE_WITH_CREDITS = {**USAGE_PRODUCT, "benefits": ["tool-call-credits"]}
RENAMED_TOOL_CALLS_METER = {**TOOL_CALLS_METER, "name": "Tool calls"}


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
@pytest.mark.usefixtures("config_as_code_enabled")
class TestMeterVersioning:
    async def test_change_cascades_to_benefits_and_products(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")
        meters_repo = MeterRepository.from_session(session)
        products_repo = ProductRepository.from_session(session)
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [TOOL_CALLS_METER],
                    "benefits": [CREDITS_BENEFIT],
                    "products": [USAGE_WITH_CREDITS, PACK_PRODUCT],
                }
            ),
        )
        [old_meter] = await meters_repo.get_all_by_external_ids(
            organization.id, ["sdk-tool-calls"]
        )
        [old_usage] = await products_repo.get_all_by_external_ids(
            organization.id, ["usage"]
        )
        changed = Config.model_validate(
            {
                "meters": [RENAMED_TOOL_CALLS_METER],
                "benefits": [CREDITS_BENEFIT],
                "products": [USAGE_WITH_CREDITS, PACK_PRODUCT],
            }
        )

        plan = await declarative_config_service.plan(session, auth_subject, changed)
        assert {
            change.external_id: [field.field for field in change.diff]
            for change in plan.changes
        } == {
            "sdk-tool-calls": ["name"],
            "tool-call-credits": ["properties"],
            "usage": ["prices", "benefits"],
            "pack": [],
        }

        await declarative_config_service.apply(session, redis, auth_subject, changed)
        [new_meter] = await meters_repo.get_all_by_external_ids(
            organization.id, ["sdk-tool-calls"]
        )
        [new_usage] = await products_repo.get_all_by_external_ids(
            organization.id, ["usage"]
        )
        await session.refresh(old_usage, ["product_benefits"])
        assert (old_meter.is_current, new_meter.name) == (False, "Tool calls")
        assert [
            (
                [price.meter_id for price in product.prices if is_metered_price(price)],
                [
                    cast(BenefitMeterCreditProperties, benefit.properties)["meter_id"]
                    for benefit in product.benefits
                ],
            )
            for product in (old_usage, new_usage)
        ] == [
            ([old_meter.id], [str(old_meter.id)]),
            ([new_meter.id], [str(new_meter.id)]),
        ]

    async def test_unlisted_products_and_benefits_block_changed_meters(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "meters": [TOOL_CALLS_METER],
                    "benefits": [CREDITS_BENEFIT],
                    "products": [USAGE_PRODUCT],
                }
            ),
        )
        meters_only = Config.model_validate({"meters": [RENAMED_TOOL_CALLS_METER]})

        plan = await declarative_config_service.plan(session, auth_subject, meters_only)

        errors = [
            issue
            for issue in plan.issues
            if issue.severity == ConfigIssueSeverity.error
        ]
        assert [(issue.input, issue.loc) for issue in errors] == [
            ("sdk-tool-calls", ["body", "meters", 0]),
            ("sdk-tool-calls", ["body", "meters", 0]),
        ]
        assert sorted(issue.msg.split(" uses")[0] for issue in errors) == [
            "The benefit 'tool-call-credits'",
            "The product 'usage'",
        ]
        with pytest.raises(ConfigInvalid):
            await declarative_config_service.apply(
                session, redis, auth_subject, meters_only
            )

    async def test_removes_meters_left_out(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")
        meters_repo = MeterRepository.from_session(session)
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"meters": [TOOL_CALLS_METER, FIXTURE_METER]}),
        )
        [fixture_meter] = await meters_repo.get_all_by_external_ids(
            organization.id, ["my-meter"]
        )

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"meters": [TOOL_CALLS_METER]}),
        )

        assert result.removed == [
            ConfigRemoval(
                resource=ConfigResource.meter,
                external_id="my-meter",
                reason=ConfigRemovalReason.missing,
            )
        ]
        await session.refresh(fixture_meter)
        assert fixture_meter.is_current is False
        assert fixture_meter.archived_at is None
        assert result.catalog is not None
        assert [
            member.external_id
            for member in await CatalogMeterRepository.from_session(
                session
            ).get_all_by_catalog(result.catalog.after.id)
        ] == ["sdk-tool-calls"]


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
@pytest.mark.usefixtures("config_as_code_enabled")
class TestProductRemoval:
    async def test_unlisted_product_without_subscriptions(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO, PACK_PRODUCT]}),
        )
        products_repo = ProductRepository.from_session(session)
        [pack] = await products_repo.get_all_by_external_ids(organization.id, ["pack"])
        [pro] = await products_repo.get_all_by_external_ids(organization.id, ["pro"])
        pack_link = await create_checkout_link(save_fixture, products=[pack])
        shared_link = await create_checkout_link(save_fixture, products=[pro, pack])
        config = Config.model_validate({"products": [MONTHLY_PRO]})

        plan = await declarative_config_service.plan(session, auth_subject, config)
        assert [change.external_id for change in plan.changes] == ["pro"]
        assert plan.removed == [
            ConfigRemoval(
                resource=ConfigResource.product,
                external_id="pack",
                reason=ConfigRemovalReason.missing,
            )
        ]
        assert plan.issues == []
        assert plan.catalog is not None

        result = await declarative_config_service.apply(
            session, redis, auth_subject, config
        )
        assert result.removed == plan.removed
        await session.refresh(pack)
        assert pack.is_current is False
        live = await CatalogRepository.from_session(session).get_live(organization.id)
        assert live is not None
        assert result.catalog is not None
        assert (result.catalog.after.id, live.name) == (live.id, plan.catalog.name)
        members = await CatalogProductRepository.from_session(
            session
        ).get_all_by_catalog(live.id)
        assert [member.product_id for member in members] == [pro.id]

        await session.refresh(pack_link)
        assert pack_link.deleted_at is not None
        await session.refresh(shared_link, ["checkout_link_products"])
        assert shared_link.deleted_at is None
        assert [p.product_id for p in shared_link.checkout_link_products] == [pro.id]

        again = await declarative_config_service.plan(session, auth_subject, config)
        assert (again.removed, again.catalog) == ([], None)

    async def test_products_section_omitted(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
        )

        plan = await declarative_config_service.plan(
            session, auth_subject, Config.model_validate({"meters": []})
        )

        assert (plan.removed, plan.catalog) == ([], None)

    async def test_unlisted_product_with_subscriptions(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO, PACK_PRODUCT]}),
        )
        [old_pro] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pro"])
        await create_active_subscription(
            save_fixture, product=old_pro, customer=customer
        )
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO_25, PACK_PRODUCT]}),
        )
        config = Config.model_validate({"products": [PACK_PRODUCT]})

        plan = await declarative_config_service.plan(session, auth_subject, config)

        [issue] = plan.issues
        assert (issue.severity, issue.type, issue.loc, issue.input) == (
            ConfigIssueSeverity.error,
            ConfigIssueType.removed_in_use,
            ["body", "products"],
            "pro",
        )
        assert (plan.removed, plan.catalog) == ([], None)
        with pytest.raises(ConfigInvalid) as e:
            await declarative_config_service.apply(session, redis, auth_subject, config)
        assert e.value.errors == [issue]

    async def test_unlisted_product_with_scheduled_change(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
    ) -> None:
        team = {**MONTHLY_PRO, "external_id": "team", "name": "Team"}
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO, team]}),
        )
        products_repo = ProductRepository.from_session(session)
        [pro] = await products_repo.get_all_by_external_ids(organization.id, ["pro"])
        [team_product] = await products_repo.get_all_by_external_ids(
            organization.id, ["team"]
        )
        subscription = await create_active_subscription(
            save_fixture, product=pro, customer=customer
        )
        await save_fixture(
            SubscriptionUpdate(
                subscription=subscription,
                product=team_product,
                proration_behavior=SubscriptionProrationBehavior.next_period,
                applies_at=utc_now(),
            )
        )

        plan = await declarative_config_service.plan(
            session, auth_subject, Config.model_validate({"products": [MONTHLY_PRO]})
        )

        assert [(issue.type, issue.input) for issue in plan.issues] == [
            (ConfigIssueType.removed_in_use, "team")
        ]

    async def test_unlisted_archived_product(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO, PACK_PRODUCT]}),
        )
        [pack] = await ProductRepository.from_session(session).get_all_by_external_ids(
            organization.id, ["pack"]
        )
        pack.is_archived = True
        await save_fixture(pack)

        plan = await declarative_config_service.plan(
            session, auth_subject, Config.model_validate({"products": [MONTHLY_PRO]})
        )

        assert (plan.removed, plan.issues, plan.catalog) == ([], [], None)

    async def test_deprecated_product_with_subscriptions(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO, PACK_PRODUCT]}),
        )
        [pro] = await ProductRepository.from_session(session).get_all_by_external_ids(
            organization.id, ["pro"]
        )
        subscription = await create_active_subscription(
            save_fixture, product=pro, customer=customer
        )
        config = Config.model_validate(
            {"products": [{**MONTHLY_PRO_25, "deprecated": True}, PACK_PRODUCT]}
        )

        result = await declarative_config_service.apply(
            session, redis, auth_subject, config
        )

        assert [change.external_id for change in result.changes] == ["pack"]
        assert result.removed == [
            ConfigRemoval(
                resource=ConfigResource.product,
                external_id="pro",
                reason=ConfigRemovalReason.deprecated,
            )
        ]
        assert result.catalog is not None
        await session.refresh(pro)
        assert (pro.is_current, pro.is_archived) == (False, False)
        assert isinstance(pro.prices[0], ProductPriceFixed)
        assert pro.prices[0].price_amount == 2000
        await session.refresh(subscription)
        assert subscription.product_id == pro.id

        again = await declarative_config_service.apply(
            session, redis, auth_subject, config
        )
        assert (again.removed, again.catalog) == ([], None)

    async def test_undeprecated_keeps_settings(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        async def apply(**entry: Any) -> None:
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate(
                    {
                        "products": [{**MONTHLY_PRO, **entry}],
                        "benefits": [{**BETA_BENEFIT, **entry}],
                    }
                ),
            )

        products = ProductRepository.from_session(session)
        benefits = BenefitRepository.from_session(session)
        await apply()
        [old_product] = await products.get_all_by_external_ids(organization.id, ["pro"])
        [old_benefit] = await benefits.get_all_by_external_ids(
            organization.id, ["beta"]
        )
        old_product.is_tax_applicable = False
        old_benefit.user_metadata = {"tier": "gold"}
        await save_fixture(old_product)
        await save_fixture(old_benefit)
        await apply(deprecated=True)

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {"products": [{**MONTHLY_PRO, "recurring_interval": "year"}]}
            ),
        )
        await apply()

        assert [issue.type for issue in plan.issues] == [
            ConfigIssueType.interval_changed
        ]
        [product] = await products.get_all_by_external_ids(organization.id, ["pro"])
        [benefit] = await benefits.get_all_by_external_ids(organization.id, ["beta"])
        assert (product.id, benefit.id) != (old_product.id, old_benefit.id)
        assert product.is_tax_applicable is False
        assert benefit.user_metadata == {}


@pytest.fixture
async def catalog_versions(
    session: AsyncSession,
    redis: Redis,
    auth_subject: AuthSubject[Organization],
    organization: Organization,
    config_as_code_enabled: None,
) -> tuple[UUID, UUID]:
    catalog_repository = CatalogRepository.from_session(session)
    await declarative_config_service.apply(
        session,
        redis,
        auth_subject,
        Config.model_validate({"products": [MONTHLY_PRO]}),
    )
    first = await catalog_repository.get_live(organization.id)
    await declarative_config_service.apply(
        session,
        redis,
        auth_subject,
        Config.model_validate({"products": [MONTHLY_PRO_25]}),
    )
    second = await catalog_repository.get_live(organization.id)
    assert first is not None
    assert second is not None
    return first.id, second.id


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
class TestCatalogSelector:
    async def test_export_archived_version_deprecates_later_products_in_use(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
        config_as_code_enabled: None,
    ) -> None:
        team = {**MONTHLY_PRO, "external_id": "team", "name": "Team"}
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
        )
        first = await CatalogRepository.from_session(session).get_live(organization.id)
        assert first is not None
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO, team, PACK_PRODUCT]}),
        )
        [team_product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["team"])
        await create_active_subscription(
            save_fixture, product=team_product, customer=customer
        )

        exported = await declarative_config_service.export(
            session, auth_subject, None, first.id
        )

        assert [
            (product.external_id, product.deprecated)
            for product in exported.config.products
        ] == [("pro", None), ("team", True)]

    async def test_plan_archived_version_removes_relative_to_it(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        config_as_code_enabled: None,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO, PACK_PRODUCT]}),
        )
        first = await CatalogRepository.from_session(session).get_live(organization.id)
        assert first is not None
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
        )
        config = Config.model_validate({"products": [MONTHLY_PRO]})

        against_first = await declarative_config_service.plan(
            session, auth_subject, config, first.id
        )
        against_live = await declarative_config_service.plan(
            session, auth_subject, config
        )

        assert against_first.removed == [
            ConfigRemoval(
                resource=ConfigResource.product,
                external_id="pack",
                reason=ConfigRemovalReason.missing,
            )
        ]
        assert (against_first.issues, against_first.catalog) == ([], None)
        assert against_live.removed == []

    async def test_export_archived_version(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        catalog_versions: tuple[UUID, UUID],
    ) -> None:
        first, _ = catalog_versions

        exported = await declarative_config_service.export(
            session, auth_subject, None, first
        )

        [product] = exported.config.products
        assert isinstance(product.prices[0], ConfigProductPriceFixedRead)
        assert product.prices[0].price_amount == 2000
        assert exported.catalog is not None
        assert (exported.catalog.id, exported.catalog.status) == (
            first,
            CatalogStatus.archived,
        )

    async def test_settings_of_archived_version(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        config_as_code_enabled: None,
    ) -> None:
        exclusive = Config.model_validate(
            {"settings": {"payments": {"tax": "exclusive"}}}
        )
        await declarative_config_service.apply(session, redis, auth_subject, exclusive)
        first = await CatalogRepository.from_session(session).get_live(organization.id)
        assert first is not None
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"settings": {"payments": {"tax": "inclusive"}}}),
        )

        exported = await declarative_config_service.export(
            session, auth_subject, None, first.id
        )
        against_first = await declarative_config_service.plan(
            session, auth_subject, exclusive, first.id
        )
        against_live = await declarative_config_service.plan(
            session, auth_subject, exclusive
        )

        assert exported.config.settings.payments.tax == TaxBehaviorOption.exclusive
        assert against_first.settings is None
        assert against_live.settings is not None
        assert against_live.settings.action == ConfigAction.updated

    async def test_export_live(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        catalog_versions: tuple[UUID, UUID],
    ) -> None:
        _, second = catalog_versions

        exported = await declarative_config_service.export(session, auth_subject, None)

        assert exported.catalog is not None
        assert (exported.catalog.id, exported.catalog.status) == (
            second,
            CatalogStatus.live,
        )

    async def test_plan_archived_version_unchanged(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        catalog_versions: tuple[UUID, UUID],
    ) -> None:
        first, _ = catalog_versions

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
            first,
        )

        assert plan.issues == []
        assert {change.action for change in plan.changes} == {ConfigAction.unchanged}
        assert plan.catalog is None

    async def test_plan_archived_version_changed(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        catalog_versions: tuple[UUID, UUID],
    ) -> None:
        first, _ = catalog_versions

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO_25]}),
            first,
        )

        [change] = plan.changes
        assert change.action == ConfigAction.updated
        assert [field.field for field in change.diff] == ["prices"]
        assert plan.catalog is None

    async def test_plan_archived_version_new_currency_listed_product(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        catalog_versions: tuple[UUID, UUID],
    ) -> None:
        first, _ = catalog_versions

        plan = await declarative_config_service.plan(
            session,
            auth_subject,
            Config.model_validate(
                {
                    "settings": {"payments": {"currency": "eur"}},
                    "products": [{**MONTHLY_PRO, "prices": [EUR_PACK_PRICE]}],
                }
            ),
            first,
        )

        assert [
            issue
            for issue in plan.issues
            if issue.severity == ConfigIssueSeverity.error
        ] == []


ROUND_TRIP_CONFIG: dict[str, Any] = {
    "settings": {
        "payments": {"currency": "usd", "tax": "inclusive"},
        "subscriptions": {
            "allow_multiple_subscriptions": False,
            "proration_behavior": "next_period",
            "benefit_revocation_grace_period": 2,
            "trial_ended_reactivation_period": 7,
            "prevent_trial_abuse": True,
        },
        "customer_portal": {
            "allow_plan_changes": False,
            "allow_unit_changes": True,
            "allow_seat_management": False,
            "allow_pausing": True,
            "allow_email_changes": True,
            "show_metered_usage": False,
        },
        "customer_notifications": {
            "send_order_confirmation": False,
            "send_subscription_confirmation": True,
            "send_trial_conversion_reminder": False,
            "send_trial_converted": True,
            "send_renewal_reminder": False,
            "send_subscription_cycled": True,
            "send_card_expiring": False,
            "send_subscription_past_due": True,
            "send_subscription_updated": False,
            "send_subscription_paused": True,
            "send_subscription_resumed": False,
            "send_subscription_canceled": True,
            "send_subscription_uncanceled": False,
            "send_subscription_revoked": True,
        },
    },
    "meters": [{**TOOL_CALLS_METER, "metadata": {"team": "billing"}}],
    "custom_fields": [
        {**COMPANY_FIELD, "metadata": {"source": "crm"}},
        SEATS_FIELD,
        {
            "type": "number",
            "slug": "employees",
            "name": "Employees",
            "properties": {"ge": 1, "le": 100000},
        },
        {"type": "date", "slug": "start", "name": "Start date", "properties": {}},
        {
            "type": "checkbox",
            "slug": "terms",
            "name": "Terms",
            "properties": {"form_label": "I accept the terms"},
        },
    ],
    "benefits": [
        {
            **CREDITS_BENEFIT,
            "properties": {"meter": "sdk-tool-calls", "units": 1000, "rollover": True},
        },
        {**BETA_BENEFIT, "visibility": "private", "metadata": {"tier": 1}},
        CUSTOM_SUPPORT_BENEFIT,
        LICENSE_KEY_BENEFIT,
    ],
    "products": [
        {
            **PRO_PRODUCT,
            "description": "The Pro plan",
            "visibility": "private",
            "recurring_interval_count": 3,
            "trial_interval": "day",
            "trial_interval_count": 14,
            "trial_payment_setup_required": False,
            "prices": [
                {"amount_type": "fixed", "price_amount": 2000},
                {
                    "amount_type": "metered_unit",
                    "meter": "sdk-tool-calls",
                    "unit_amount": "0.5",
                    "cap_amount": 10000,
                },
            ],
            "metadata": {"plan": "pro"},
        },
        TEAM_PRODUCT,
        USAGE_PRODUCT,
        ANNUAL_PRODUCT,
        {
            "external_id": "devices",
            "name": "Devices",
            "recurring_interval": "month",
            "prices": [
                {
                    **UNIT_BASED_PRICE,
                    "minimum_units": 2,
                    "unit_label": {"en": {"=1": "device", "other": "devices"}},
                }
            ],
        },
        {
            "external_id": "lifetime",
            "name": "Lifetime",
            "prices": [{"amount_type": "fixed", "price_amount": 0}],
            "benefits": ["beta"],
            "custom_fields": [
                {"field": "terms", "required": True},
                {"field": "company"},
            ],
        },
    ],
}


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
class TestExport:
    @pytest.mark.auth(
        AuthSubjectFixture(
            subject="organization",
            scopes={
                Scope.organizations_read,
                Scope.meters_read,
                Scope.benefits_read,
                Scope.products_read,
            },
        ),
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_skips_custom_fields_without_scope(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="company",
            organization=organization,
        )

        exported = await declarative_config_service.export(session, auth_subject, None)

        assert exported.config.custom_fields is None

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_skips_custom_fields_without_permission(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"organization_id": str(organization.id), "products": [PACK_PRODUCT]}
            ),
        )
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pack"])
        custom_field = await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="company",
            organization=organization,
        )
        await save_fixture(
            ProductCustomField(product=product, custom_field=custom_field, order=0)
        )
        session.expunge_all()
        mocker.patch.dict(
            ROLE_PERMISSIONS,
            {
                user_organization.role: ROLE_PERMISSIONS[user_organization.role]
                - {OrganizationPermission.custom_fields_read}
            },
        )

        exported = await declarative_config_service.export(
            session, auth_subject, organization.id
        )

        document = exported.config.model_dump(mode="json")
        assert "custom_fields" not in document
        [exported_product] = document["products"]
        assert exported_product["external_id"] == "pack"
        assert "custom_fields" not in exported_product

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_default_settings_are_a_new_organizations(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        exported = await declarative_config_service.export(session, auth_subject, None)

        assert exported.default_settings == exported.config.settings

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_default_settings_ignore_the_organizations_settings(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        organization.default_tax_behavior = TaxBehaviorOption.inclusive
        await save_fixture(organization)

        exported = await declarative_config_service.export(session, auth_subject, None)

        assert exported.config.settings.payments.tax == TaxBehaviorOption.inclusive
        assert exported.default_settings.payments.tax == TaxBehaviorOption.location

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_round_trips_custom_fields(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [PACK_PRODUCT]}),
        )
        [product] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pack"])
        company = await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="company",
            name="Company",
            properties={"form_label": "Company name"},
            organization=organization,
        )
        industry = await create_custom_field(
            save_fixture,
            type=CustomFieldType.select,
            slug="industry",
            name="Industry",
            properties={"options": [{"value": "saas", "label": "SaaS"}]},
            organization=organization,
        )
        await save_fixture(
            ProductCustomField(
                product=product, custom_field=company, order=0, required=True
            )
        )
        await save_fixture(
            ProductCustomField(product=product, custom_field=industry, order=1)
        )
        session.expunge_all()

        exported = await declarative_config_service.export(session, auth_subject, None)
        config = Config.model_validate(exported.config.model_dump(mode="json"))
        plan = await declarative_config_service.plan(session, auth_subject, config)
        again = await declarative_config_service.export(session, auth_subject, None)

        assert [custom_field.slug for custom_field in config.custom_fields] == [
            "company",
            "industry",
        ]
        [config_product] = config.products
        assert [
            (attached.field, attached.required)
            for attached in config_product.custom_fields
        ] == [("company", True), ("industry", False)]
        assert exported.skipped == []
        assert plan.issues == []
        assert {change.action for change in plan.changes} == {ConfigAction.unchanged}
        assert again.config == exported.config

    @pytest.mark.usefixtures("config_as_code_enabled", "meter_cycling_enabled")
    async def test_round_trips_through_apply(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        slack_benefit: dict[str, Any],
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")
        round_trip_config = {
            **ROUND_TRIP_CONFIG,
            "benefits": [*ROUND_TRIP_CONFIG["benefits"], slack_benefit],
        }
        await declarative_config_service.apply(
            session, redis, auth_subject, Config.model_validate(round_trip_config)
        )

        exported = await declarative_config_service.export(session, auth_subject, None)
        config = Config.model_validate(exported.config.model_dump(mode="json"))
        plan = await declarative_config_service.plan(session, auth_subject, config)
        applied = await declarative_config_service.apply(
            session, redis, auth_subject, config
        )
        again = await declarative_config_service.export(session, auth_subject, None)

        assert set(ROUND_TRIP_CONFIG) == set(ConfigExportDocument.model_fields)
        assert set(ConfigExportDocument.model_fields) == set(Config.model_fields) - {
            "organization_id",
            "catalog_name",
        }
        assert {type(benefit) for benefit in config.benefits} == set(
            get_args(get_args(ConfigBenefit)[0])
        )
        assert {type(custom_field) for custom_field in config.custom_fields} == set(
            get_args(get_args(ConfigCustomField)[0])
        )
        assert {
            type(price) for product in config.products for price in product.prices
        } == set(get_args(get_args(ConfigProductPrice)[0]))
        assert exported.skipped == []
        assert config == Config.model_validate(round_trip_config)
        assert [
            issue
            for issue in plan.issues
            if issue.type != ConfigIssueType.unknown_event
        ] == []
        assert {change.action for change in plan.changes} == {ConfigAction.unchanged}
        assert plan.settings is not None
        assert plan.settings.action == ConfigAction.unchanged
        assert {change.action for change in applied.changes} == {ConfigAction.unchanged}
        assert again.config == exported.config

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_exports_only_current_versions(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
        )
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO_25]}),
        )

        exported = await declarative_config_service.export(session, auth_subject, None)
        config = Config.model_validate(exported.config.model_dump(mode="json"))
        plan = await declarative_config_service.plan(session, auth_subject, config)

        [product] = exported.config.products
        assert product.external_id == "pro"
        assert isinstance(product.prices[0], ConfigProductPriceFixedRead)
        assert product.prices[0].price_amount == 2500
        assert plan.issues == []
        assert {change.action for change in plan.changes} == {ConfigAction.unchanged}

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_exports_deprecated_products_while_in_use(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        customer: Customer,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO, PACK_PRODUCT]}),
        )
        [old_pro] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pro"])
        subscription = await create_active_subscription(
            save_fixture, product=old_pro, customer=customer
        )
        for products in (
            [MONTHLY_PRO_25, PACK_PRODUCT],
            [{**MONTHLY_PRO_25, "deprecated": True}, PACK_PRODUCT],
        ):
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate({"products": products}),
            )

        exported = await declarative_config_service.export(session, auth_subject, None)
        document = exported.config.model_dump(mode="json")
        plan = await declarative_config_service.plan(
            session, auth_subject, Config.model_validate(document)
        )

        prune = await declarative_config_service.prune(
            session, auth_subject, Config.model_validate(document)
        )

        pack, pro = document["products"]
        assert (pack["external_id"], pro["external_id"]) == ("pack", "pro")
        assert (pack["deprecated"], pro["deprecated"]) == (None, True)
        assert pro["prices"][0]["price_amount"] == 2500
        assert (plan.issues, plan.removed, plan.catalog) == ([], [], None)
        assert [(change.external_id, change.action) for change in plan.changes] == [
            ("pack", ConfigAction.unchanged)
        ]
        assert [
            (entry.external_id, entry.customers_count) for entry in prune.entries
        ] == [("pro", 1)]

        subscription.status = SubscriptionStatus.canceled
        await save_fixture(subscription)
        again = await declarative_config_service.export(session, auth_subject, None)
        assert [product.external_id for product in again.config.products] == ["pack"]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_skips_what_config_cannot_express(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        unlisted_meter = await create_meter(save_fixture, organization=organization)
        credits = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={
                "meter_id": str(unlisted_meter.id),
                "units": 10,
                "rollover": False,
            },
            external_id="credits",
        )
        custom_price = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(500, None, None, "usd")],
            external_id="pay-what-you-want",
        )
        archived = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            is_archived=True,
            external_id="archived",
        )
        archived_unkeyed = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            is_archived=True,
        )

        exported = await declarative_config_service.export(session, auth_subject, None)

        assert exported.config.meters == []
        assert exported.config.benefits == []
        assert exported.config.products == []
        assert [(skip.id, skip.reason) for skip in exported.skipped] == [
            (unlisted_meter.id, ConfigSkippedReason.missing_external_id),
            (credits.id, ConfigSkippedReason.invalid),
            (custom_price.id, ConfigSkippedReason.invalid),
            (archived.id, ConfigSkippedReason.archived),
            (archived_unkeyed.id, ConfigSkippedReason.archived),
        ]

    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_skipped_products_carry_their_interval(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        yearly = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
        )
        one_time = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )

        exported = await declarative_config_service.export(session, auth_subject, None)

        assert {
            skip.id: (skip.recurring_interval, skip.recurring_interval_count)
            for skip in exported.skipped
        } == {
            yearly.id: (SubscriptionRecurringInterval.year, 1),
            one_time.id: (None, None),
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_agent(
        self, session: AsyncSession, auth_subject: AuthSubject[Agent]
    ) -> None:
        exported = await declarative_config_service.export(session, auth_subject, None)

        assert exported.skipped == []

    @pytest.mark.auth(
        AuthSubjectFixture(
            subject="organization", scopes={Scope.meters_read, Scope.benefits_read}
        )
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_requires_every_section_scope(
        self, session: AsyncSession, auth_subject: AuthSubject[Organization]
    ) -> None:
        with pytest.raises(InsufficientScopeError):
            await declarative_config_service.export(session, auth_subject, None)


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
@pytest.mark.usefixtures("config_as_code_enabled")
class TestCatalogDrafts:
    async def test_draft_benefit_type_changed(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"benefits": [BETA_BENEFIT]}),
            publish=False,
        )

        with pytest.raises(ConfigInvalid) as exc_info:
            await declarative_config_service.apply(
                session,
                redis,
                auth_subject,
                Config.model_validate(
                    {
                        "meters": [TOOL_CALLS_METER],
                        "benefits": [{**CREDITS_BENEFIT, "external_id": "beta"}],
                    }
                ),
                publish=False,
            )

        assert [(issue.type, issue.loc) for issue in exc_info.value.errors] == [
            (ConfigIssueType.type_changed, ["body", "benefits", 0, "type"])
        ]

    async def test_draft_license_keys_can_change(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"benefits": [LICENSE_KEY_BENEFIT]}),
            publish=False,
        )
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        [drafted] = (
            await catalog_service.get_catalog_benefits(session, organization, draft)
        ).values()
        changed = Config.model_validate(
            {"benefits": [{**LICENSE_KEY_BENEFIT, "description": "Pro license"}]}
        )

        plan = await declarative_config_service.plan(
            session, auth_subject, changed, draft.id
        )
        await declarative_config_service.apply(
            session, redis, auth_subject, changed, publish=False
        )

        assert plan.issues == []
        assert (drafted.description, drafted.is_current) == ("Pro license", False)

    async def test_apply_saves_and_replaces_the_draft(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        pro = {**MONTHLY_PRO, "benefits": ["beta"]}
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"benefits": [BETA_BENEFIT], "products": [pro]}),
        )
        catalogs_repo = CatalogRepository.from_session(session)
        products_repo = ProductRepository.from_session(session)
        live = await catalogs_repo.get_live(organization.id)
        [live_pro] = await products_repo.get_all_by_external_ids(
            organization.id, ["pro"]
        )

        first = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"benefits": [BETA_BENEFIT], "products": [MONTHLY_PRO_25]}
            ),
            publish=False,
        )
        second = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "benefits": [{**BETA_BENEFIT, "description": "Early access"}],
                    "products": [{**MONTHLY_PRO_25, "benefits": ["beta"]}],
                }
            ),
            publish=False,
        )

        draft = await catalogs_repo.get_draft(organization.id)
        assert draft is not None
        assert live is not None
        assert first.catalog is not None
        assert second.catalog is not None
        assert first.catalog.after.id == second.catalog.after.id == draft.id
        assert await catalogs_repo.get_live(organization.id) == live
        assert await products_repo.get_all_by_external_ids(
            organization.id, ["pro"]
        ) == [live_pro]
        members = {
            member.external_id: member.product
            for member in await CatalogProductRepository.from_session(
                session
            ).get_all_by_catalog(draft.id)
        }
        assert (members["pro"].is_current, members["pro"].catalog_id) == (
            False,
            draft.id,
        )
        assert [b.description for b in members["pro"].benefits] == ["Early access"]

        published = await catalog_service.publish_draft(
            session, auth_subject, organization, draft
        )

        await session.refresh(live_pro)
        [current_pro] = await products_repo.get_all_by_external_ids(
            organization.id, ["pro"]
        )
        assert (published.status, published.name) == (CatalogStatus.live, "v2")
        assert (live_pro.is_current, current_pro.id) == (False, members["pro"].id)
        await session.refresh(live)
        assert live.status == CatalogStatus.archived

    async def _draft_members(
        self, session: AsyncSession, organization: Organization
    ) -> tuple[dict[str, Benefit], dict[str, Product]]:
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        products = {
            member.external_id: member.product
            for member in await CatalogProductRepository.from_session(
                session
            ).get_all_by_catalog(draft.id)
        }
        benefits = await catalog_service.get_catalog_benefits(
            session, organization, draft
        )
        return benefits, products

    async def test_reapply_updates_the_draft_rows_in_place(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "benefits": [BETA_BENEFIT],
                    "products": [{**MONTHLY_PRO, "benefits": ["beta"]}],
                }
            ),
        )
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "benefits": [{**BETA_BENEFIT, "description": "Early access"}],
                    "products": [{**MONTHLY_PRO_25, "benefits": ["beta"]}],
                }
            ),
            publish=False,
        )
        first_benefits, first_products = await self._draft_members(
            session, organization
        )

        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "benefits": [{**BETA_BENEFIT, "description": "Earliest access"}],
                    "products": [
                        {**MONTHLY_PRO_25, "name": "Pro Plus", "benefits": ["beta"]}
                    ],
                }
            ),
            publish=False,
        )

        benefits, products = await self._draft_members(session, organization)
        beta, pro = benefits["beta"], products["pro"]
        assert (beta.id, pro.id) == (
            first_benefits["beta"].id,
            first_products["pro"].id,
        )
        assert (beta.description, beta.deleted_at) == ("Earliest access", None)
        assert (pro.name, pro.deleted_at) == ("Pro Plus", None)
        assert [b.id for b in pro.benefits] == [beta.id]
        [price] = pro.prices
        assert isinstance(price, ProductPriceFixed)
        assert price.price_amount == 2500

    async def test_reapply_updates_a_draft_product_loaded_in_another_request(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
        )
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO_25]}),
            publish=False,
        )
        _, first_products = await self._draft_members(session, organization)
        session.expire(first_products["pro"], ["is_deletable"])

        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"products": [{**MONTHLY_PRO_25, "name": "Pro Plus"}]}
            ),
            publish=False,
        )

        _, products = await self._draft_members(session, organization)
        assert products["pro"].name == "Pro Plus"

    async def test_reapply_reverting_a_resource_drops_its_draft_row(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "benefits": [BETA_BENEFIT],
                    "products": [{**MONTHLY_PRO, "benefits": ["beta"]}],
                }
            ),
        )
        [live_beta] = await BenefitRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["beta"])
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "benefits": [{**BETA_BENEFIT, "description": "Early access"}],
                    "products": [{**MONTHLY_PRO_25, "benefits": ["beta"]}],
                }
            ),
            publish=False,
        )
        first_benefits, first_products = await self._draft_members(
            session, organization
        )

        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "benefits": [BETA_BENEFIT],
                    "products": [{**MONTHLY_PRO_25, "benefits": ["beta"]}],
                }
            ),
            publish=False,
        )

        benefits, products = await self._draft_members(session, organization)
        assert benefits["beta"].id == live_beta.id
        assert products["pro"].id == first_products["pro"].id
        assert [b.id for b in products["pro"].benefits] == [live_beta.id]
        await session.refresh(first_benefits["beta"])
        assert first_benefits["beta"].deleted_at is not None

    async def _apply_metered(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        meter: dict[str, Any],
        product: dict[str, Any],
        *,
        publish: bool,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"meters": [meter], "products": [product]}),
            publish=publish,
        )

    async def _draft_meter_and_price(
        self, session: AsyncSession, organization: Organization
    ) -> tuple[Meter, Product, ProductPriceMeteredUnit]:
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        meters = await catalog_service.get_catalog_meters(session, organization, draft)
        _, products = await self._draft_members(session, organization)
        [price] = [
            p for p in products["pro"].prices if isinstance(p, ProductPriceMeteredUnit)
        ]
        return meters["sdk-tool-calls"], products["pro"], price

    async def test_reapply_updates_the_draft_meter_in_place(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        product = {**MONTHLY_PRO, "prices": PRO_PRODUCT["prices"]}
        draft_product = {**product, "name": "Pro Plus"}
        await self._apply_metered(
            session, redis, auth_subject, TOOL_CALLS_METER, product, publish=True
        )
        await self._apply_metered(
            session,
            redis,
            auth_subject,
            {**TOOL_CALLS_METER, "name": "Tool calls v2"},
            draft_product,
            publish=False,
        )
        first_meter, first_pro, _ = await self._draft_meter_and_price(
            session, organization
        )

        await self._apply_metered(
            session,
            redis,
            auth_subject,
            {**TOOL_CALLS_METER, "name": "Tool calls v3"},
            draft_product,
            publish=False,
        )

        meter, pro, price = await self._draft_meter_and_price(session, organization)
        assert (meter.id, pro.id) == (first_meter.id, first_pro.id)
        assert (meter.name, meter.deleted_at, meter.is_current) == (
            "Tool calls v3",
            None,
            False,
        )
        assert price.meter_id == meter.id

    async def test_reapply_reverting_a_meter_relinks_the_draft_product(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        product = {**MONTHLY_PRO, "prices": PRO_PRODUCT["prices"]}
        draft_product = {**product, "name": "Pro Plus"}
        await self._apply_metered(
            session, redis, auth_subject, TOOL_CALLS_METER, product, publish=True
        )
        [live_meter] = await MeterRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["sdk-tool-calls"])
        await self._apply_metered(
            session,
            redis,
            auth_subject,
            {**TOOL_CALLS_METER, "name": "Tool calls v2"},
            draft_product,
            publish=False,
        )
        first_meter, first_pro, _ = await self._draft_meter_and_price(
            session, organization
        )

        await self._apply_metered(
            session,
            redis,
            auth_subject,
            TOOL_CALLS_METER,
            draft_product,
            publish=False,
        )

        meter, pro, price = await self._draft_meter_and_price(session, organization)
        assert (meter.id, pro.id) == (live_meter.id, first_pro.id)
        assert price.meter_id == live_meter.id
        await session.refresh(first_meter)
        assert first_meter.deleted_at is not None

    async def test_export_the_draft(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"benefits": [BETA_BENEFIT], "products": [MONTHLY_PRO]}
            ),
        )
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {"benefits": [BETA_BENEFIT], "products": [MONTHLY_PRO_25]}
            ),
            publish=False,
        )
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None

        exported = await declarative_config_service.export(
            session, auth_subject, None, catalog_id=draft.id
        )

        assert exported.catalog is not None
        assert (exported.catalog.id, exported.catalog.status) == (
            draft.id,
            CatalogStatus.draft,
        )
        [product] = exported.config.products
        [price] = product.prices
        assert price.model_dump(include={"price_amount"}) == {"price_amount": 2500}

    async def test_draft_meter_goes_live_on_publish(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.meter.service.enqueue_job")
        meters_repo = MeterRepository.from_session(session)
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"meters": [TOOL_CALLS_METER]}),
        )
        [live_meter] = await meters_repo.get_all_by_external_ids(
            organization.id, ["sdk-tool-calls"]
        )
        enqueue_job_mock.reset_mock()

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"meters": [RENAMED_TOOL_CALLS_METER]}),
            publish=False,
        )

        assert result.catalog is not None
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        [member] = await CatalogMeterRepository.from_session(
            session
        ).get_all_by_catalog(draft.id)
        drafted = member.meter
        assert (drafted.is_current, drafted.catalog_id) == (False, draft.id)
        assert [
            meter.id
            for meter in await meters_repo.get_all(meters_repo.get_active_statement())
        ] == [live_meter.id]
        enqueue_job_mock.assert_not_called()

        await catalog_service.publish_draft(session, auth_subject, organization, draft)

        await session.refresh(live_meter)
        assert (live_meter.is_current, drafted.is_current) == (False, True)
        assert mocker.call("meter.backfill_events", drafted.id) in (
            enqueue_job_mock.call_args_list
        )

    async def test_discarded_draft_keeps_live_meters(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")
        # Published before meters were versioned, so it lists none.
        await save_fixture(
            Catalog(
                organization=organization,
                status=CatalogStatus.live,
                published_at=utc_now(),
            )
        )
        legacy = await create_meter(
            save_fixture, organization=organization, external_id="my-meter"
        )
        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"meters": [FIXTURE_METER, TOOL_CALLS_METER]}),
            publish=False,
        )
        assert result.catalog is not None
        [drafted] = [
            member.meter
            for member in await CatalogMeterRepository.from_session(
                session
            ).get_all_by_catalog(result.catalog.after.id)
            if member.meter_id != legacy.id
        ]

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        await catalog_service.discard_draft(session, draft)

        await session.refresh(legacy)
        await session.refresh(drafted)
        assert (legacy.deleted_at, legacy.is_current, legacy.catalog_id) == (
            None,
            True,
            None,
        )
        assert drafted.deleted_at is not None

    async def test_apply_without_catalog_sections_keeps_the_draft(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
            publish=False,
        )

        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"meters": [TOOL_CALLS_METER]}),
            publish=False,
        )

        assert (
            await CatalogRepository.from_session(session).get_draft(organization.id)
            is not None
        )

    async def test_draft_holds_settings_until_publish(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [PACK_PRODUCT]}),
        )

        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "settings": {"payments": {"currency": "eur"}},
                    "products": [{**PACK_PRODUCT, "prices": [EUR_PACK_PRICE]}],
                }
            ),
            publish=False,
        )

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        assert result.catalog is not None
        assert result.catalog.after.id == draft.id
        assert organization.default_presentment_currency == "usd"

        await catalog_service.publish_draft(session, auth_subject, organization, draft)

        assert organization.default_presentment_currency == "eur"

    async def test_settings_change_alone_saves_a_draft(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        result = await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"settings": {"payments": {"tax": "exclusive"}}}),
            publish=False,
        )

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        assert result.catalog is not None
        assert draft.settings == {"default_tax_behavior": TaxBehaviorOption.exclusive}
        assert organization.default_tax_behavior == TaxBehaviorOption.location
        exported = await declarative_config_service.export(
            session, auth_subject, None, catalog_id=draft.id
        )
        assert exported.config.settings.payments.tax == TaxBehaviorOption.exclusive

    async def test_subscription_settings_go_live_on_publish(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "settings": {
                        "subscriptions": {
                            "allow_multiple_subscriptions": False,
                            "proration_behavior": "invoice",
                            "benefit_revocation_grace_period": 7,
                            "trial_ended_reactivation_period": 21,
                        }
                    }
                }
            ),
            publish=False,
        )

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        assert draft.settings == {
            "proration_behavior": SubscriptionProrationBehavior.invoice,
            "benefit_revocation_grace_period": 7,
            "trial_ended_reactivation_period": 21,
        }
        assert organization.proration_behavior == SubscriptionProrationBehavior.prorate
        exported = await declarative_config_service.export(
            session, auth_subject, None, catalog_id=draft.id
        )
        assert exported.config.settings.subscriptions.model_dump() == {
            "allow_multiple_subscriptions": False,
            "proration_behavior": SubscriptionProrationBehavior.invoice,
            "benefit_revocation_grace_period": 7,
            "trial_ended_reactivation_period": 21,
            "prevent_trial_abuse": False,
        }

        await catalog_service.publish_draft(session, auth_subject, organization, draft)

        assert organization.subscription_settings == {
            "allow_multiple_subscriptions": False,
            "allow_customer_updates": True,
            "proration_behavior": SubscriptionProrationBehavior.invoice,
            "benefit_revocation_grace_period": 7,
            "trial_ended_reactivation_period": 21,
            "prevent_trial_abuse": False,
        }

    async def test_portal_settings_go_live_on_publish(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "settings": {
                        "customer_portal": {
                            "show_metered_usage": False,
                            "allow_pausing": True,
                        }
                    }
                }
            ),
            publish=False,
        )

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        assert draft.settings == {
            "customer_portal_usage_show": False,
            "customer_portal_subscription_pause": True,
        }
        assert organization.customer_portal_subscription_pause is False

        await catalog_service.publish_draft(session, auth_subject, organization, draft)

        assert organization.customer_portal_settings == {
            "usage": {"show": False},
            "subscription": {
                "update_seats": True,
                "update_plan": True,
                "pause": True,
            },
            "customer": {"allow_email_change": False},
        }

    async def test_email_settings_go_live_on_publish(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "settings": {
                        "customer_notifications": {
                            "send_order_confirmation": False,
                            "send_card_expiring": False,
                        }
                    }
                }
            ),
            publish=False,
        )

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        assert draft.settings == {
            "customer_email_order_confirmation": False,
            "customer_email_payment_method_expiration_reminder": False,
        }
        assert organization.customer_email_settings["order_confirmation"] is True

        await catalog_service.publish_draft(session, auth_subject, organization, draft)

        assert organization.customer_email_settings["order_confirmation"] is False
        assert (
            organization.customer_email_settings["payment_method_expiration_reminder"]
            is False
        )
        assert organization.customer_email_settings["subscription_cycled"] is True

    async def test_publish_stores_the_inherited_card_expiring_setting(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        stored = dict(organization.customer_email_settings)
        del stored["payment_method_expiration_reminder"]
        organization.customer_email_settings = cast(
            OrganizationCustomerEmailSettings, stored
        )
        await save_fixture(organization)

        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate(
                {
                    "settings": {
                        "customer_notifications": {"send_subscription_cycled": False}
                    }
                }
            ),
            publish=False,
        )
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None

        await catalog_service.publish_draft(session, auth_subject, organization, draft)

        assert organization.customer_email_settings["subscription_cycled"] is False
        assert (
            organization.customer_email_settings["payment_method_expiration_reminder"]
            is True
        )

    async def test_reverting_settings_drops_the_draft(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"settings": {"payments": {"tax": "exclusive"}}}),
            publish=False,
        )

        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"settings": {"payments": {"tax": "location"}}}),
            publish=False,
        )

        assert (
            await CatalogRepository.from_session(session).get_draft(organization.id)
            is None
        )

    async def test_plan_against_the_draft_settings(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        exclusive = Config.model_validate(
            {"settings": {"payments": {"tax": "exclusive"}}}
        )
        await declarative_config_service.apply(
            session, redis, auth_subject, exclusive, publish=False
        )
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None

        plan = await declarative_config_service.plan(
            session, auth_subject, exclusive, draft.id
        )

        assert plan.settings is not None
        assert plan.settings.action == ConfigAction.unchanged

    async def test_draft_keeps_settings_changed_outside_config(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO]}),
        )
        organization.default_tax_behavior = TaxBehaviorOption.inclusive
        await save_fixture(organization)

        await declarative_config_service.apply(
            session,
            redis,
            auth_subject,
            Config.model_validate({"products": [MONTHLY_PRO_25]}),
            publish=False,
        )

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        assert draft.settings == {}

    async def test_publish_discards_the_draft(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        config = Config.model_validate({"products": [MONTHLY_PRO]})
        await declarative_config_service.apply(
            session, redis, auth_subject, config, publish=False
        )

        result = await declarative_config_service.apply(
            session, redis, auth_subject, config, publish=True
        )

        assert result.catalog is not None
        assert (
            await CatalogRepository.from_session(session).get_draft(organization.id)
            is None
        )


_CATALOG_EVENTS = {
    WebhookEventType.product_created,
    WebhookEventType.product_updated,
    WebhookEventType.benefit_created,
    WebhookEventType.benefit_updated,
}

type SentWebhook = tuple[WebhookEventType, UUID, str | None, bool]


@pytest.fixture
def sent_webhooks(mocker: MockerFixture) -> list[SentWebhook]:
    """Catalog webhooks with `external_id` and `is_current` as they were when sent."""
    sent: list[SentWebhook] = []
    send: Callable[..., Awaitable[Any]] = webhook_service.send

    async def record(
        session: AsyncSession,
        target: Organization,
        event: WebhookEventType,
        data: Any,
        **payload_fields: object,
    ) -> Any:
        if event in _CATALOG_EVENTS:
            sent.append((event, data.id, data.external_id, data.is_current))
        return await send(session, target, event, data, **payload_fields)

    mocker.patch.object(webhook_service, "send", side_effect=record)
    return sent


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(subject="organization"))
@pytest.mark.usefixtures("config_as_code_enabled")
class TestCatalogWebhooks:
    initial = Config.model_validate(
        {
            "benefits": [BETA_BENEFIT],
            "products": [{**MONTHLY_PRO, "benefits": ["beta"]}, PACK_PRODUCT],
        }
    )
    changed = Config.model_validate(
        {
            "benefits": [{**BETA_BENEFIT, "description": "Early access"}],
            "products": [{**MONTHLY_PRO, "benefits": ["beta"]}],
        }
    )

    async def _current(
        self, session: AsyncSession, organization: Organization
    ) -> tuple[UUID, UUID, UUID]:
        [beta] = await BenefitRepository.from_session(session).get_all_by_external_ids(
            organization.id, ["beta"]
        )
        products = {
            product.external_id: product.id
            for product in await ProductRepository.from_session(
                session
            ).get_all_by_external_ids(organization.id, ["pro", "pack"])
        }
        return beta.id, products["pro"], products["pack"]

    async def test_apply_publish(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        sent_webhooks: list[SentWebhook],
    ) -> None:
        await declarative_config_service.apply(
            session, redis, auth_subject, self.initial
        )
        old_beta, old_pro, pack = await self._current(session, organization)
        sent_webhooks.clear()

        await declarative_config_service.apply(
            session, redis, auth_subject, self.changed
        )

        [new_beta] = await BenefitRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["beta"])
        [new_pro] = await ProductRepository.from_session(
            session
        ).get_all_by_external_ids(organization.id, ["pro"])
        assert Counter(sent_webhooks) == Counter(
            [
                (WebhookEventType.benefit_created, new_beta.id, "beta", True),
                (WebhookEventType.benefit_updated, old_beta, "beta", False),
                (WebhookEventType.product_created, new_pro.id, "pro", True),
                (WebhookEventType.product_updated, old_pro, "pro", False),
                (WebhookEventType.product_updated, pack, "pack", False),
            ]
        )

    async def test_draft_save_and_publish(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        sent_webhooks: list[SentWebhook],
    ) -> None:
        await declarative_config_service.apply(
            session, redis, auth_subject, self.initial
        )
        old_beta, old_pro, pack = await self._current(session, organization)
        sent_webhooks.clear()

        result = await declarative_config_service.apply(
            session, redis, auth_subject, self.changed, publish=False
        )

        assert result.catalog is not None
        draft = await catalog_service.resolve(
            session, organization, result.catalog.after.id
        )
        assert draft is not None
        new_beta = (
            await catalog_service.get_catalog_benefits(session, organization, draft)
        )["beta"]
        [new_pro] = [
            member.product
            for member in await CatalogProductRepository.from_session(
                session
            ).get_all_by_catalog(draft.id)
        ]
        assert Counter(sent_webhooks) == Counter(
            [
                (WebhookEventType.benefit_created, new_beta.id, "beta", False),
                (WebhookEventType.product_created, new_pro.id, "pro", False),
            ]
        )
        sent_webhooks.clear()

        await catalog_service.publish_draft(session, auth_subject, organization, draft)

        assert Counter(sent_webhooks) == Counter(
            [
                (WebhookEventType.benefit_updated, old_beta, "beta", False),
                (WebhookEventType.product_updated, old_pro, "pro", False),
                (WebhookEventType.product_updated, pack, "pack", False),
            ]
        )

    async def test_unchanged_sends_nothing(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        sent_webhooks: list[SentWebhook],
    ) -> None:
        await declarative_config_service.apply(
            session, redis, auth_subject, self.initial
        )
        sent_webhooks.clear()

        await declarative_config_service.apply(
            session, redis, auth_subject, self.initial
        )

        assert sent_webhooks == []
