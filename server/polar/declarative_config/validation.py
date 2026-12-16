import json
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from decimal import Decimal
from typing import Any, cast

from polar_currency import PresentmentCurrency

from polar.benefit.repository import BenefitRepository
from polar.benefit.strategies.custom.schemas import BenefitCustomProperties
from polar.benefit.strategies.license_keys.properties import (
    BenefitLicenseKeysProperties,
)
from polar.benefit.strategies.meter_credit.properties import (
    BenefitMeterCreditProperties,
)
from polar.benefit.strategies.slack_shared_channel.schemas import (
    BenefitSlackSharedChannelProperties,
)
from polar.catalog.members import CatalogMembers
from polar.catalog.members import catalog_members as catalog_members_service
from polar.catalog.repository import (
    CatalogBenefitRepository,
    CatalogProductRepository,
)
from polar.catalog.service import catalog as catalog_service
from polar.custom_field.repository import CustomFieldRepository
from polar.enums import SubscriptionProrationBehavior
from polar.event.system import SystemEvent
from polar.event_type.repository import EventTypeRepository
from polar.meter.filter import Filter, FilterOperator
from polar.meter.repository import MeterRepository
from polar.meter.schemas import MeterCreateBase
from polar.models import (
    Benefit,
    Catalog,
    CustomField,
    Meter,
    Organization,
    Product,
    ProductPrice,
    ProductPriceFixed,
    ProductPriceMeteredTiers,
    ProductPriceMeteredUnit,
    ProductPriceSeatUnit,
    ProductPriceUnit,
)
from polar.models.benefit import BenefitType
from polar.models.catalog import CatalogStatus
from polar.models.product_price import ProductPriceSource
from polar.postgres import AsyncSession
from polar.product.repository import ProductRepository
from polar.product.service import product as product_service

from . import products as config_products
from .schemas import (
    CONFIG_BENEFIT_TYPES,
    Config,
    ConfigAction,
    ConfigBenefit,
    ConfigBenefitFeatureFlag,
    ConfigBenefitMeterCredit,
    ConfigCustomField,
    ConfigFieldChange,
    ConfigIssue,
    ConfigIssueSeverity,
    ConfigIssueType,
    ConfigMeter,
    ConfigProduct,
    ConfigProductPriceMeteredTiers,
    ConfigProductPriceMeteredUnit,
    ConfigResource,
    ConfigSettings,
)

Loc = list[str | int]

_METER_FIELDS = tuple(
    field for field in MeterCreateBase.model_fields if field != "metadata"
)


@dataclass
class ResourceChange[ConfigT, ModelT]:
    index: int
    config: ConfigT
    existing: ModelT | None
    update_dict: dict[str, Any]
    before: dict[str, Any] = dataclass_field(default_factory=dict)
    # The retired version an `external_id` without a current row comes back from.
    previous: ModelT | None = None

    @property
    def action(self) -> ConfigAction:
        if self.existing is None:
            return ConfigAction.created
        if self.update_dict:
            return ConfigAction.updated
        return ConfigAction.unchanged

    @property
    def diff(self) -> list[ConfigFieldChange]:
        return [
            ConfigFieldChange(
                field="metadata" if name == "user_metadata" else name,
                before=self._before(name),
                after=after,
            )
            for name, after in self.update_dict.items()
        ]

    def _before(self, name: str) -> Any:
        if self.existing is None:
            return None
        if name in self.before:
            return self.before[name]
        return getattr(self.existing, name)


SETTINGS_FIELDS = {
    "payments.currency": "default_presentment_currency",
    "payments.tax": "default_tax_behavior",
    "subscriptions.allow_multiple_subscriptions": "allow_multiple_subscriptions",
    "subscriptions.proration_behavior": "proration_behavior",
    "subscriptions.benefit_revocation_grace_period": "benefit_revocation_grace_period",
    "subscriptions.trial_ended_reactivation_period": "trial_ended_reactivation_period",
    "subscriptions.prevent_trial_abuse": "prevent_trial_abuse",
    "customer_portal.allow_plan_changes": "customer_portal_subscription_update_plan",
    "customer_portal.allow_unit_changes": "customer_portal_subscription_update_units",
    "customer_portal.allow_seat_management": (
        "customer_portal_subscription_update_seats"
    ),
    "customer_portal.allow_pausing": "customer_portal_subscription_pause",
    "customer_portal.allow_email_changes": (
        "customer_portal_customer_allow_email_change"
    ),
    "customer_portal.show_metered_usage": "customer_portal_usage_show",
    "customer_notifications.send_order_confirmation": "customer_email_order_confirmation",
    "customer_notifications.send_subscription_confirmation": "customer_email_subscription_confirmation",
    "customer_notifications.send_trial_conversion_reminder": "customer_email_subscription_trial_conversion_reminder",
    "customer_notifications.send_trial_converted": "customer_email_subscription_cycled_after_trial",
    "customer_notifications.send_renewal_reminder": "customer_email_subscription_renewal_reminder",
    "customer_notifications.send_subscription_cycled": "customer_email_subscription_cycled",
    "customer_notifications.send_card_expiring": "customer_email_payment_method_expiration_reminder",
    "customer_notifications.send_subscription_past_due": "customer_email_subscription_past_due",
    "customer_notifications.send_subscription_updated": "customer_email_subscription_updated",
    "customer_notifications.send_subscription_paused": "customer_email_subscription_paused",
    "customer_notifications.send_subscription_resumed": "customer_email_subscription_resumed",
    "customer_notifications.send_subscription_canceled": "customer_email_subscription_cancellation",
    "customer_notifications.send_subscription_uncanceled": "customer_email_subscription_uncanceled",
    "customer_notifications.send_subscription_revoked": "customer_email_subscription_revoked",
}


def _setting(settings: ConfigSettings, field: str) -> Any:
    group, key = field.split(".")
    return getattr(getattr(settings, group), key)


@dataclass
class SettingsChange:
    update_dict: dict[str, Any]
    before: dict[str, Any]

    @property
    def action(self) -> ConfigAction:
        if self.update_dict:
            return ConfigAction.updated
        return ConfigAction.unchanged

    @property
    def diff(self) -> list[ConfigFieldChange]:
        return [
            ConfigFieldChange(
                field=field,
                before=self.before[field],
                after=after,
            )
            for field, after in self.update_dict.items()
        ]

    @property
    def organization_update_dict(self) -> dict[str, Any]:
        return {
            SETTINGS_FIELDS[field]: value for field, value in self.update_dict.items()
        }


def diff_settings(
    current: Mapping[str, Any], settings: ConfigSettings | None
) -> SettingsChange | None:
    if settings is None:
        return None
    before = {field: current[attribute] for field, attribute in SETTINGS_FIELDS.items()}
    update_dict = {
        field: value
        for field in SETTINGS_FIELDS
        if before[field] != (value := _setting(settings, field))
    }
    return SettingsChange(update_dict, before)


MeterChange = ResourceChange[ConfigMeter, Meter]
BenefitChange = ResourceChange[ConfigBenefit, Benefit]
ProductChange = ResourceChange[ConfigProduct, Product]
CustomFieldChange = ResourceChange[ConfigCustomField, CustomField]


@dataclass
class ConfigChanges:
    settings: SettingsChange | None
    meters: list[MeterChange]
    benefits: list[BenefitChange]
    products: list[ProductChange]
    custom_fields: list[CustomFieldChange]


def _loc(resource: ConfigResource, index: int, *path: str | int) -> Loc:
    return ["body", f"{resource}s", index, *path]


def _meter_loc(index: int, *path: str | int) -> Loc:
    return _loc(ConfigResource.meter, index, *path)


def _resource_name(resource: ConfigResource) -> str:
    return resource.replace("_", " ")


def unique_external_ids(
    resource: ConfigResource, external_ids: Sequence[str], key: str = "external_id"
) -> list[ConfigIssue]:
    seen: set[str] = set()
    issues: list[ConfigIssue] = []
    for index, external_id in enumerate(external_ids):
        if external_id in seen:
            issues.append(
                ConfigIssue(
                    severity=ConfigIssueSeverity.error,
                    type=ConfigIssueType.duplicate_slug
                    if key == "slug"
                    else ConfigIssueType.duplicate_external_id,
                    loc=_loc(resource, index, key),
                    msg=f"Another {_resource_name(resource)} in this config "
                    f"has the same {key}.",
                    input=external_id,
                )
            )
        seen.add(external_id)
    return issues


def _unknown_reference(
    resource: ConfigResource, external_id: str, loc: Loc, key: str = "external_id"
) -> ConfigIssue:
    return ConfigIssue(
        severity=ConfigIssueSeverity.error,
        type=ConfigIssueType.unknown_reference,
        loc=loc,
        msg=f"No {_resource_name(resource)} in this config has this {key}.",
        input=external_id,
    )


def _deprecated_reference(
    resource: ConfigResource, external_id: str, loc: Loc
) -> ConfigIssue:
    return ConfigIssue(
        severity=ConfigIssueSeverity.error,
        type=ConfigIssueType.deprecated_reference,
        loc=loc,
        msg=(
            f"This {resource} is deprecated. "
            f"Undeprecate the {resource} or create a new one."
        ),
        input=external_id,
    )


def _reference_issues(
    resource: ConfigResource,
    known: set[str],
    deprecated: set[str],
    external_id: str,
    loc: Loc,
) -> list[ConfigIssue]:
    if external_id not in known:
        return [_unknown_reference(resource, external_id, loc)]
    if external_id in deprecated:
        return [_deprecated_reference(resource, external_id, loc)]
    return []


def invalid_references(config: Config) -> list[ConfigIssue]:
    meters = {meter.external_id for meter in config.meters}
    deprecated_meters = {
        meter.external_id for meter in config.meters if meter.deprecated
    }
    benefits = {benefit.external_id for benefit in config.benefits}
    custom_fields = {custom_field.slug for custom_field in config.custom_fields}
    manage_custom_fields = "custom_fields" in config.model_fields_set
    deprecated_benefits = {
        benefit.external_id for benefit in config.benefits if benefit.deprecated
    }
    issues: list[ConfigIssue] = []
    for index, benefit in enumerate(config.benefits):
        if isinstance(benefit, ConfigBenefitMeterCredit):
            issues.extend(
                _reference_issues(
                    ConfigResource.meter,
                    meters,
                    set() if benefit.deprecated else deprecated_meters,
                    benefit.properties.meter,
                    _loc(ConfigResource.benefit, index, "properties", "meter"),
                )
            )
    for index, product in enumerate(config.products):
        product_deprecated_meters = set() if product.deprecated else deprecated_meters
        product_deprecated_benefits = (
            set() if product.deprecated else deprecated_benefits
        )
        for price_index, price in enumerate(product.prices):
            if isinstance(
                price, (ConfigProductPriceMeteredUnit, ConfigProductPriceMeteredTiers)
            ):
                issues.extend(
                    _reference_issues(
                        ConfigResource.meter,
                        meters,
                        product_deprecated_meters,
                        price.meter,
                        _loc(
                            ConfigResource.product,
                            index,
                            "prices",
                            price_index,
                            "meter",
                        ),
                    )
                )
        listed: set[str] = set()
        for benefit_index, benefit_external_id in enumerate(product.benefits):
            loc = _loc(ConfigResource.product, index, "benefits", benefit_index)
            if benefit_external_id in listed:
                issues.append(
                    ConfigIssue(
                        severity=ConfigIssueSeverity.error,
                        type=ConfigIssueType.duplicate_external_id,
                        loc=loc,
                        msg="This benefit is already listed on the product.",
                        input=benefit_external_id,
                    )
                )
            else:
                issues.extend(
                    _reference_issues(
                        ConfigResource.benefit,
                        benefits,
                        product_deprecated_benefits,
                        benefit_external_id,
                        loc,
                    )
                )
            listed.add(benefit_external_id)
        if not manage_custom_fields:
            continue
        listed_fields: set[str] = set()
        for field_index, attached in enumerate(product.custom_fields):
            loc = _loc(
                ConfigResource.product, index, "custom_fields", field_index, "field"
            )
            if attached.field in listed_fields:
                issues.append(
                    ConfigIssue(
                        severity=ConfigIssueSeverity.error,
                        type=ConfigIssueType.duplicate_slug,
                        loc=loc,
                        msg="This custom field is already listed on the product.",
                        input=attached.field,
                    )
                )
            elif attached.field not in custom_fields:
                issues.append(
                    _unknown_reference(
                        ConfigResource.custom_field, attached.field, loc, key="slug"
                    )
                )
            listed_fields.add(attached.field)
    return issues


def unsupported_prices(changes: Sequence[ProductChange]) -> list[ConfigIssue]:
    issues: list[ConfigIssue] = []
    for change in changes:
        if change.existing is None or len(change.before["prices"]) == len(
            change.existing.prices
        ):
            continue
        changed = "prices" in change.update_dict
        issues.append(
            ConfigIssue(
                severity=ConfigIssueSeverity.error
                if changed
                else ConfigIssueSeverity.warning,
                type=ConfigIssueType.not_supported,
                loc=_loc(ConfigResource.product, change.index, "prices"),
                msg=(
                    "This product has prices config can't manage yet: custom "
                    "prices, or metered prices on meters not in this config. "
                    + (
                        "Its prices can't be changed from config."
                        if changed
                        else "They are left untouched."
                    )
                ),
                input=None,
            )
        )
    return issues


def _settings_loc(field: str) -> Loc:
    return ["body", "settings", *field.split(".")]


def missing_product_currencies(
    changes: Sequence[ProductChange],
    currency: PresentmentCurrency,
    *,
    currency_changed: bool,
) -> list[ConfigIssue]:
    return [
        ConfigIssue(
            severity=ConfigIssueSeverity.error,
            type=ConfigIssueType.missing_currency,
            loc=_loc(ConfigResource.product, change.index, "prices"),
            msg=(
                "The product must have a price in the organization's "
                f"default currency, {currency.upper()}."
            ),
            input=None,
        )
        for change in changes
        if (
            currency_changed
            or change.existing is None
            or "prices" in change.update_dict
        )
        and all(price.price_currency != currency for price in change.config.prices)
    ]


async def missing_unlisted_product_currencies(
    session: AsyncSession,
    organization: Organization,
    changes: Sequence[ProductChange],
    currency: PresentmentCurrency,
) -> list[ConfigIssue]:
    listed = {change.config.external_id for change in changes}
    products = [
        product
        for product in await ProductRepository.from_session(
            session
        ).get_products_without_currency(organization.id, currency)
        if product.external_id not in listed
    ]
    if not products:
        return []
    return [
        ConfigIssue(
            severity=ConfigIssueSeverity.error,
            type=ConfigIssueType.missing_currency,
            loc=_settings_loc("payments.currency"),
            msg=(
                "Every active product must have a price in this currency. "
                "Missing on products not in this config: "
                + ", ".join(product.name for product in products)
                + "."
            ),
            input=currency,
        )
    ]


def changed_currency(currency: PresentmentCurrency) -> ConfigIssue:
    return ConfigIssue(
        severity=ConfigIssueSeverity.warning,
        type=ConfigIssueType.currency_changed,
        loc=_settings_loc("payments.currency"),
        msg=(
            f"New checkouts will use {currency.upper()} when the product has "
            "no price in the customer's local currency."
        ),
        input=currency,
    )


def reset_proration_not_enabled(
    organization: Organization, settings: SettingsChange | None
) -> list[ConfigIssue]:
    field = "subscriptions.proration_behavior"
    if (
        settings is None
        or settings.update_dict.get(field) != SubscriptionProrationBehavior.reset
        or organization.feature_settings.get("reset_proration_behavior_enabled")
    ):
        return []
    return [
        ConfigIssue(
            severity=ConfigIssueSeverity.error,
            type=ConfigIssueType.not_supported,
            loc=_settings_loc(field),
            msg="The reset proration behavior isn't enabled for this organization.",
            input=SubscriptionProrationBehavior.reset,
        )
    ]


def multiple_subscriptions_not_supported(
    current: Mapping[str, Any], settings: ConfigSettings | None
) -> list[ConfigIssue]:
    field = "subscriptions.allow_multiple_subscriptions"
    allowed = (
        current[SETTINGS_FIELDS[field]]
        if settings is None
        else _setting(settings, field)
    )
    if not allowed:
        return []
    return [
        ConfigIssue(
            severity=ConfigIssueSeverity.error,
            type=ConfigIssueType.not_supported,
            loc=_settings_loc(field),
            msg="Config as code doesn't support multiple subscriptions per customer.",
            input=True,
        )
    ]


def _changed_interval(
    change: ProductChange,
    product: Product,
    label: str,
    names: tuple[str, str],
    stored: tuple[Any, Any],
) -> ConfigIssue | None:
    for name, value in zip(names, stored):
        if getattr(product, name) != value:
            return ConfigIssue(
                severity=ConfigIssueSeverity.error,
                type=ConfigIssueType.interval_changed,
                loc=_loc(ConfigResource.product, change.index, name),
                msg=f"The {label} of an existing product can't be changed.",
                input=getattr(change.config, name),
            )
    return None


def changed_intervals(changes: Sequence[ProductChange]) -> list[ConfigIssue]:
    issues: list[ConfigIssue] = []
    for change in changes:
        product = change.existing or change.previous
        if product is None:
            continue
        config = change.config
        billing_cycle = (config.recurring_interval, config.recurring_interval_count)
        intervals: list[tuple[str, tuple[str, str], tuple[Any, Any]]] = [
            (
                "billing interval",
                ("recurring_interval", "recurring_interval_count"),
                billing_cycle,
            )
        ]
        if config.meter_interval is not None:
            meter_cycle: tuple[Any, Any] = (
                config.meter_interval,
                config.meter_interval_count,
            )
            # The product stores a meter cycle equal to the billing cycle as none.
            if meter_cycle == billing_cycle:
                meter_cycle = (None, None)
            intervals.append(
                ("meter cycle", ("meter_interval", "meter_interval_count"), meter_cycle)
            )
        for label, names, stored in intervals:
            issue = _changed_interval(change, product, label, names, stored)
            if issue is not None:
                issues.append(issue)
    return issues


async def exceeded_limits(
    session: AsyncSession,
    organization: Organization,
    changes: ConfigChanges,
    draft_rows: CatalogMembers,
) -> list[ConfigIssue]:
    """Every row applying creates counts toward the organization's limit: a new
    product or benefit, and a changed one's new version, unless it updates its
    draft row in place."""
    benefits = [
        change.index
        for change in changes.benefits
        if (change.existing is None or change.update_dict)
        and change.config.external_id not in draft_rows.benefits
    ]
    products = [
        change.index
        for change in changes.products
        if (change.existing is None or change.update_dict)
        and change.config.external_id not in draft_rows.products
    ]
    issues: list[ConfigIssue] = []
    for resource, created, count, limit in (
        (
            ConfigResource.benefit,
            benefits,
            await BenefitRepository.from_session(session).count_by_organization_id(
                organization.id
            ),
            organization.benefits_limit,
        ),
        (
            ConfigResource.product,
            products,
            await ProductRepository.from_session(session).count_by_organization_id(
                organization.id
            ),
            organization.products_limit,
        ),
    ):
        available = max(limit - count, 0)
        if len(created) > available:
            issues.append(
                ConfigIssue(
                    severity=ConfigIssueSeverity.error,
                    type=ConfigIssueType.limit_exceeded,
                    loc=_loc(resource, created[available]),
                    msg=f"This {resource} goes over the organization's limit of "
                    f"{limit} {resource}s. Past versions of changed {resource}s "
                    "count toward the limit.",
                    input=None,
                )
            )
    return issues


def new_meter_cycles(
    organization: Organization, config: Config, changes: Sequence[ProductChange]
) -> list[ConfigIssue]:
    meter_credit_benefits = {
        benefit.external_id
        for benefit in config.benefits
        if isinstance(benefit, ConfigBenefitMeterCredit)
    }
    enabled = organization.feature_settings.get("meter_cycling_enabled", False)
    issues: list[ConfigIssue] = []
    for change in changes:
        product = change.config
        if change.existing is not None or product.meter_interval is None:
            continue
        loc = _loc(ConfigResource.product, change.index, "meter_interval")
        if not enabled:
            issues.append(
                ConfigIssue(
                    severity=ConfigIssueSeverity.error,
                    type=ConfigIssueType.not_supported,
                    loc=loc,
                    msg="Separate meter cycles aren't enabled for this organization.",
                    input=product.meter_interval,
                )
            )
        elif not any(
            isinstance(
                price, (ConfigProductPriceMeteredUnit, ConfigProductPriceMeteredTiers)
            )
            for price in product.prices
        ) and meter_credit_benefits.isdisjoint(product.benefits):
            issues.append(
                ConfigIssue(
                    severity=ConfigIssueSeverity.error,
                    type=ConfigIssueType.meter_cycle_unused,
                    loc=loc,
                    msg=(
                        "A meter cycle needs a metered price "
                        "or a meter credit benefit on the product."
                    ),
                    input=product.meter_interval,
                )
            )
    return issues


def _event_name_references(filter: Filter, loc: Loc) -> list[tuple[str, Loc]]:
    references: list[tuple[str, Loc]] = []
    for index, clause in enumerate(filter.clauses):
        clause_loc = [*loc, "clauses", index]
        if isinstance(clause, Filter):
            references.extend(_event_name_references(clause, clause_loc))
        elif (
            clause.property == "name"
            and clause.operator == FilterOperator.eq
            and isinstance(clause.value, str)
            and clause.value not in SystemEvent
        ):
            references.append((clause.value, [*clause_loc, "value"]))
    return references


async def unknown_events(
    session: AsyncSession, organization: Organization, changes: list[MeterChange]
) -> list[ConfigIssue]:
    references = [
        reference
        for change in changes
        for reference in _event_name_references(
            change.config.filter, _meter_loc(change.index, "filter")
        )
    ]
    repository = EventTypeRepository.from_session(session)
    known = await repository.get_by_names_and_organization(
        sorted({name for name, _ in references}), organization.id
    )
    return [
        ConfigIssue(
            severity=ConfigIssueSeverity.warning,
            type=ConfigIssueType.unknown_event,
            loc=loc,
            msg="No events with this name have been received yet.",
            input=name,
        )
        for name, loc in references
        if (organization.id, name) not in known
    ]


def _get_meter_update_dict(
    meter: Meter | None, meter_config: ConfigMeter
) -> dict[str, Any]:
    update_dict: dict[str, Any] = {}
    for field in _METER_FIELDS:
        value = getattr(meter_config, field)
        if getattr(meter, field, None) != value:
            update_dict[field] = value
    if getattr(meter, "user_metadata", {}) != meter_config.metadata:
        update_dict["user_metadata"] = meter_config.metadata
    return update_dict


def meter_update_dict(meter: Meter, meter_config: ConfigMeter) -> dict[str, Any]:
    return _get_meter_update_dict(meter, meter_config)


async def diff_meters(
    session: AsyncSession,
    organization: Organization,
    meter_configs: Sequence[ConfigMeter],
    *,
    for_update: bool,
    catalog: Catalog | None = None,
) -> list[MeterChange]:
    external_ids = {config.external_id for config in meter_configs}
    existing_meters: dict[str | None, Meter]
    if catalog is not None and await catalog_members_service.lists_meters(
        session, catalog
    ):
        existing_meters = {
            external_id: meter
            for external_id, meter in (
                await catalog_members_service.get_catalog_meters(
                    session, organization, catalog
                )
            ).items()
            if external_id in external_ids
        }
    else:
        existing_meters = {
            meter.external_id: meter
            for meter in await MeterRepository.from_session(
                session
            ).get_all_by_external_ids(
                organization.id, list(external_ids), for_update=for_update
            )
        }
    changes: list[MeterChange] = []
    for index, meter_config in enumerate(meter_configs):
        meter = existing_meters.get(meter_config.external_id)
        if meter is None and meter_config.deprecated:
            continue
        changes.append(
            MeterChange(
                index,
                meter_config,
                meter,
                # A deprecated meter leaves the catalog instead of getting a new row.
                {}
                if meter_config.deprecated
                else _get_meter_update_dict(meter, meter_config),
            )
        )
    return changes


def _create_update_dict(
    config: ConfigBenefit | ConfigProduct,
) -> dict[str, Any]:
    update_dict: dict[str, Any] = {}
    for field in type(config).model_fields:
        value = getattr(config, field)
        if field in ("external_id", "deprecated") or value in (None, [], {}):
            continue
        update_dict["user_metadata" if field == "metadata" else field] = value
    return update_dict


def benefit_properties(
    benefit: Benefit, meter_external_ids: dict[str, str]
) -> dict[str, Any]:
    if benefit.type == BenefitType.slack_shared_channel:
        # Fills the defaults of properties added after the benefit was created.
        return BenefitSlackSharedChannelProperties.model_validate(
            benefit.properties
        ).model_dump(mode="json")
    if benefit.type == BenefitType.custom:
        return BenefitCustomProperties.model_validate(benefit.properties).model_dump(
            mode="json"
        )
    if benefit.type == BenefitType.license_keys:
        license_keys = cast(BenefitLicenseKeysProperties, benefit.properties)
        return {
            "prefix": license_keys.get("prefix"),
            "expires": license_keys.get("expires"),
            "activations": license_keys.get("activations"),
            "limit_usage": license_keys.get("limit_usage"),
        }
    if benefit.type != BenefitType.meter_credit:
        return {}
    properties = cast(BenefitMeterCreditProperties, benefit.properties)
    meter_id = str(properties["meter_id"])
    return {
        "meter": meter_external_ids.get(meter_id, meter_id),
        "units": properties["units"],
        "rollover": properties["rollover"],
        "prorate": properties.get("prorate", False),
    }


def _config_benefit_properties(benefit_config: ConfigBenefit) -> dict[str, Any]:
    if isinstance(benefit_config, ConfigBenefitFeatureFlag):
        return {}
    return benefit_config.properties.model_dump(mode="json")


def _get_benefit_update_dict(
    benefit: Benefit, benefit_config: ConfigBenefit, properties: dict[str, Any]
) -> dict[str, Any]:
    update_dict: dict[str, Any] = {}
    if benefit.description != benefit_config.description:
        update_dict["description"] = benefit_config.description
    if benefit.visibility != benefit_config.visibility:
        update_dict["visibility"] = benefit_config.visibility
    config_properties = _config_benefit_properties(benefit_config)
    if properties != config_properties:
        update_dict["properties"] = config_properties
    if benefit.user_metadata != benefit_config.metadata:
        update_dict["user_metadata"] = benefit_config.metadata
    return update_dict


def benefit_update_dict(
    benefit: Benefit, benefit_config: ConfigBenefit, external_ids: dict[str, str]
) -> dict[str, Any]:
    return _get_benefit_update_dict(
        benefit, benefit_config, benefit_properties(benefit, external_ids)
    )


async def diff_benefits(
    session: AsyncSession,
    organization: Organization,
    benefit_configs: Sequence[ConfigBenefit],
    meters: Sequence[MeterChange],
    *,
    for_update: bool,
    catalog: Catalog | None = None,
) -> list[BenefitChange]:
    repository = BenefitRepository.from_session(session)
    catalog_benefit_repository = CatalogBenefitRepository.from_session(session)
    external_ids = [config.external_id for config in benefit_configs]
    if catalog is not None and await catalog_members_service.lists_benefits(
        session, catalog
    ):
        benefits = await catalog_benefit_repository.get_benefits_by_external_ids(
            catalog.id, external_ids, options=repository.get_eager_options()
        )
    else:
        benefits = await repository.get_all_by_external_ids(
            organization.id, external_ids, for_update=for_update
        )
    existing_benefits = {benefit.external_id: benefit for benefit in benefits}
    retired_benefits = {
        benefit.external_id: benefit
        for benefit in await repository.get_retired_by_external_ids(
            organization.id, [id for id in external_ids if id not in existing_benefits]
        )
    }
    meter_external_ids = _external_ids_by_id(meters)
    changes: list[BenefitChange] = []
    for index, benefit_config in enumerate(benefit_configs):
        benefit = existing_benefits.get(benefit_config.external_id)
        if benefit is None:
            if benefit_config.deprecated:
                continue
            create_dict = _create_update_dict(benefit_config)
            if "properties" in create_dict:
                create_dict["properties"] = create_dict["properties"].model_dump(
                    mode="json"
                )
            changes.append(
                BenefitChange(
                    index,
                    benefit_config,
                    None,
                    create_dict,
                    previous=retired_benefits.get(benefit_config.external_id),
                )
            )
            continue
        properties = benefit_properties(benefit, meter_external_ids)
        changes.append(
            BenefitChange(
                index,
                benefit_config,
                benefit,
                # A deprecated benefit leaves the catalog instead of getting a new row.
                {}
                if benefit_config.deprecated
                else _get_benefit_update_dict(benefit, benefit_config, properties),
                {"properties": properties},
            )
        )
    return changes


def benefit_type_changes(changes: Sequence[BenefitChange]) -> list[ConfigIssue]:
    issues: list[ConfigIssue] = []
    for change in changes:
        existing = change.existing
        if existing is None:
            continue
        if existing.type not in CONFIG_BENEFIT_TYPES:
            issues.append(
                ConfigIssue(
                    severity=ConfigIssueSeverity.error,
                    type=ConfigIssueType.not_supported,
                    loc=_loc(ConfigResource.benefit, change.index, "type"),
                    msg=(
                        f"This is a {existing.type.get_display_name()} benefit. "
                        "Only feature flag, meter credit, Slack shared channel, "
                        "custom and license key benefits can be managed in the "
                        "config."
                    ),
                    input=change.config.type,
                )
            )
        elif existing.type != change.config.type:
            issues.append(
                ConfigIssue(
                    severity=ConfigIssueSeverity.error,
                    type=ConfigIssueType.type_changed,
                    loc=_loc(ConfigResource.benefit, change.index, "type"),
                    msg="The type of an existing benefit can't be changed.",
                    input=change.config.type,
                )
            )
    return issues


def changed_slack_integrations(
    changes: Sequence[BenefitChange],
) -> list[ConfigIssue]:
    """A customer moved to a new row keeps their channel, which only the original
    Slack integration can manage. A draft's own row is updated in place."""
    return [
        ConfigIssue(
            severity=ConfigIssueSeverity.error,
            type=ConfigIssueType.not_supported,
            loc=_loc(
                ConfigResource.benefit,
                change.index,
                "properties",
                "slack_integration_id",
            ),
            msg=(
                "The Slack integration of a Slack shared channel benefit "
                "can't be changed from the config yet."
            ),
            input=change.config.external_id,
        )
        for change in changes
        if change.existing is not None
        and change.existing.is_current
        and change.existing.type
        == change.config.type
        == BenefitType.slack_shared_channel
        and "properties" in change.update_dict
        and change.update_dict["properties"]["slack_integration_id"]
        != change.before["properties"]["slack_integration_id"]
    ]


_PRODUCT_FIELDS = ("name", "description", "visibility")
_TRIAL_FIELDS = (
    "trial_interval",
    "trial_interval_count",
    "trial_payment_setup_required",
)


def is_expressible_price(price: ProductPrice) -> bool:
    if isinstance(price, ProductPriceFixed | ProductPriceMeteredUnit):
        return True
    if isinstance(price, ProductPriceMeteredTiers):
        return price.tiers is not None
    if isinstance(price, ProductPriceSeatUnit):
        return (
            price.tiers is not None
            and price.get_maximum_seats() == price.tiers.last_bound
        )
    if isinstance(price, ProductPriceUnit):
        return (
            price.tiers is not None
            and price.get_maximum_units() == price.tiers.last_bound
        )
    return False


def is_expressible_product(product: Product) -> bool:
    return all(is_expressible_price(price) for price in product.prices)


def price_config(
    price: ProductPrice, meter_external_ids: dict[str, str]
) -> dict[str, Any] | None:
    if not is_expressible_price(price):
        return None
    config: dict[str, Any] = {
        "amount_type": price.amount_type,
        "price_currency": price.price_currency,
        "tax_behavior": price.tax_behavior,
    }
    if isinstance(price, ProductPriceFixed):
        return {**config, "price_amount": price.price_amount}
    if isinstance(price, ProductPriceMeteredUnit):
        meter_id = str(price.meter_id)
        if meter_id not in meter_external_ids:
            return None
        return {
            **config,
            "meter": meter_external_ids[meter_id],
            "unit_amount": price.unit_amount,
            "cap_amount": price.cap_amount,
        }

    if isinstance(price, ProductPriceMeteredTiers):
        meter_id = str(price.meter_id)
        if meter_id not in meter_external_ids:
            return None
        assert price.tiers is not None
        return {
            **config,
            "meter": meter_external_ids[meter_id],
            "tiers": price.tiers.model_dump(),
            "cap_amount": price.cap_amount,
        }

    if isinstance(price, ProductPriceSeatUnit):
        assert price.tiers is not None
        return {
            **config,
            "tiers": price.tiers.model_dump(),
            "minimum_units": price.get_minimum_seats(),
        }

    if isinstance(price, ProductPriceUnit):
        assert price.tiers is not None
        return {
            **config,
            "tiers": price.tiers.model_dump(),
            "minimum_units": price.get_minimum_purchasable_units(),
            "unit_label": price.unit_label,
        }

    return None


type PriceKey = tuple[tuple[str, str], ...]


def _comparable(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        default=lambda v: str(v.normalize()) if isinstance(v, Decimal) else str(v),
    )


def price_key(price: dict[str, Any]) -> PriceKey:
    return tuple(sorted((key, _comparable(value)) for key, value in price.items()))


def _get_product_update_dict(
    product: Product,
    product_config: ConfigProduct,
    prices: list[dict[str, Any] | None],
    benefits: list[str],
    custom_fields: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    update_dict: dict[str, Any] = {}
    for name in (*_PRODUCT_FIELDS, *_TRIAL_FIELDS):
        value = getattr(product_config, name)
        if getattr(product, name) != value:
            update_dict[name] = value
    config_prices = [price.model_dump() for price in product_config.prices]
    if sorted(map(price_key, config_prices)) != sorted(
        price_key(price) for price in prices if price is not None
    ):
        update_dict["prices"] = config_prices
    if benefits != product_config.benefits:
        update_dict["benefits"] = product_config.benefits
    config_custom_fields = [
        field.model_dump() for field in product_config.custom_fields
    ]
    if custom_fields is not None and custom_fields != config_custom_fields:
        update_dict["custom_fields"] = config_custom_fields
    if product.user_metadata != product_config.metadata:
        update_dict["user_metadata"] = product_config.metadata
    return update_dict


def product_update_dict(
    product: Product,
    product_config: ConfigProduct,
    external_ids: dict[str, str],
    custom_field_slugs: dict[str, str] | None,
) -> dict[str, Any]:
    return _get_product_update_dict(
        product,
        product_config,
        [price_config(price, external_ids) for price in product.prices],
        [external_ids.get(str(b.id), str(b.id)) for b in product.benefits],
        None
        if custom_field_slugs is None
        else [
            {
                "field": custom_field_slugs.get(
                    str(attached.custom_field_id), str(attached.custom_field_id)
                ),
                "required": attached.required,
            }
            for attached in product.attached_custom_fields
        ],
    )


async def diff_products(
    session: AsyncSession,
    organization: Organization,
    product_configs: Sequence[ConfigProduct],
    meters: Sequence[MeterChange],
    benefits: Sequence[BenefitChange],
    *,
    for_update: bool,
    catalog: Catalog | None,
    manage_custom_fields: bool,
) -> list[ProductChange]:
    repository = ProductRepository.from_session(session)
    external_ids = [config.external_id for config in product_configs]
    if catalog is None:
        products = await repository.get_all_by_external_ids(
            organization.id, external_ids, for_update=for_update
        )
    else:
        products = await CatalogProductRepository.from_session(
            session
        ).get_products_by_external_ids(
            catalog.id, external_ids, options=repository.get_eager_options()
        )
    existing_products = {product.external_id: product for product in products}
    retired_products = {
        product.external_id: product
        for product in await repository.get_retired_by_external_ids(
            organization.id, [id for id in external_ids if id not in existing_products]
        )
    }
    meter_external_ids = _external_ids_by_id(meters)
    benefit_external_ids = _external_ids_by_id(benefits)
    changes: list[ProductChange] = []
    for index, product_config in enumerate(product_configs):
        if product_config.deprecated:
            continue
        product = existing_products.get(product_config.external_id)
        if product is None:
            create_dict = _create_update_dict(product_config)
            if product_config.trial_interval is None:
                del create_dict["trial_payment_setup_required"]
            create_dict["prices"] = [
                price.model_dump() for price in product_config.prices
            ]
            if not manage_custom_fields:
                create_dict.pop("custom_fields", None)
            elif "custom_fields" in create_dict:
                create_dict["custom_fields"] = [
                    field.model_dump() for field in product_config.custom_fields
                ]
            changes.append(
                ProductChange(
                    index,
                    product_config,
                    None,
                    create_dict,
                    previous=retired_products.get(product_config.external_id),
                )
            )
            continue
        prices = [price_config(price, meter_external_ids) for price in product.prices]
        product_benefits = [
            benefit_external_ids.get(str(benefit.id), str(benefit.id))
            for benefit in product.benefits
        ]
        product_custom_fields = [
            {"field": attached.custom_field.slug, "required": attached.required}
            for attached in product.attached_custom_fields
        ]
        changes.append(
            ProductChange(
                index,
                product_config,
                product,
                _get_product_update_dict(
                    product,
                    product_config,
                    prices,
                    product_benefits,
                    product_custom_fields if manage_custom_fields else None,
                ),
                {
                    "prices": [price for price in prices if price is not None],
                    "benefits": product_benefits,
                    "custom_fields": product_custom_fields,
                },
            )
        )
    return changes


def custom_field_update_dict(
    custom_field: CustomField | None, custom_field_config: ConfigCustomField
) -> dict[str, Any]:
    update_dict: dict[str, Any] = {}
    if custom_field is None:
        update_dict["type"] = custom_field_config.type
    for name in ("name", "properties"):
        value = getattr(custom_field_config, name)
        if getattr(custom_field, name, None) != value:
            update_dict[name] = value
    if getattr(custom_field, "user_metadata", {}) != custom_field_config.metadata:
        update_dict["user_metadata"] = custom_field_config.metadata
    return update_dict


async def diff_custom_fields(
    session: AsyncSession,
    organization: Organization,
    custom_field_configs: Sequence[ConfigCustomField],
    *,
    for_update: bool,
    catalog: Catalog | None,
) -> list[CustomFieldChange]:
    slugs = [config.slug for config in custom_field_configs]
    existing_fields: dict[str, CustomField]
    if catalog is not None and await catalog_members_service.lists_custom_fields(
        session, catalog
    ):
        existing_fields = {
            slug: custom_field
            for slug, custom_field in (
                await catalog_members_service.get_catalog_custom_fields(
                    session, organization, catalog
                )
            ).items()
            if slug in slugs
        }
    else:
        existing_fields = {
            custom_field.slug: custom_field
            for custom_field in await CustomFieldRepository.from_session(
                session
            ).get_current_by_slugs(organization.id, slugs, for_update=for_update)
        }
    return [
        CustomFieldChange(
            index,
            config,
            existing_fields.get(config.slug),
            custom_field_update_dict(existing_fields.get(config.slug), config),
        )
        for index, config in enumerate(custom_field_configs)
    ]


def custom_field_type_changes(
    changes: Sequence[CustomFieldChange],
) -> list[ConfigIssue]:
    return [
        ConfigIssue(
            severity=ConfigIssueSeverity.error,
            type=ConfigIssueType.type_changed,
            loc=_loc(ConfigResource.custom_field, change.index, "type"),
            msg="The type of an existing custom field can't be changed.",
            input=change.config.type,
        )
        for change in changes
        if change.existing is not None and change.existing.type != change.config.type
    ]


def _external_ids_by_id(
    changes: Sequence[ResourceChange[Any, Any]],
) -> dict[str, str]:
    return {
        str(change.existing.id): change.config.external_id
        for change in changes
        if change.existing is not None
    }


def invalid_prices(
    changes: Sequence[ProductChange], meters: Sequence[MeterChange]
) -> list[ConfigIssue]:
    # Meters that don't exist yet get a placeholder id: only identity matters here.
    meter_ids = defaultdict(
        uuid.uuid4,
        {m.config.external_id: m.existing.id for m in meters if m.existing is not None},
    )
    issues: list[ConfigIssue] = []
    for change in changes:
        if change.existing is not None and not change.update_dict:
            continue
        prices_per_currency = defaultdict[str, list[tuple[ProductPrice, int]]](list)
        for index, price_config in enumerate(change.config.prices):
            price = product_service.build_price(
                config_products.price_create(price_config, meter_ids),
                None,
                ProductPriceSource.catalog,
            )
            prices_per_currency[price.price_currency].append((price, index))
        issues.extend(
            ConfigIssue(
                severity=ConfigIssueSeverity.error,
                type=ConfigIssueType.invalid_prices,
                loc=_loc(
                    ConfigResource.product,
                    change.index,
                    *("meter" if part == "meter_id" else part for part in error["loc"]),
                ),
                msg=error["msg"],
                input=None,
            )
            for error in product_service.validate_price_structure(
                prices_per_currency, None, ("prices",)
            )
        )
    return issues


async def check(
    session: AsyncSession,
    organization: Organization,
    config: Config,
    *,
    for_update: bool,
    catalog: Catalog | None = None,
) -> tuple[ConfigChanges, list[ConfigIssue]]:
    custom_fields = await diff_custom_fields(
        session,
        organization,
        config.custom_fields,
        for_update=for_update,
        catalog=catalog,
    )
    meters = await diff_meters(
        session, organization, config.meters, for_update=for_update, catalog=catalog
    )
    benefits = await diff_benefits(
        session,
        organization,
        config.benefits,
        meters,
        for_update=for_update,
        catalog=catalog,
    )
    products = await diff_products(
        session,
        organization,
        config.products,
        meters,
        benefits,
        for_update=for_update,
        catalog=catalog,
        manage_custom_fields="custom_fields" in config.model_fields_set,
    )
    issues = [
        *unique_external_ids(
            ConfigResource.meter, [meter.external_id for meter in config.meters]
        ),
        *unique_external_ids(
            ConfigResource.custom_field,
            [custom_field.slug for custom_field in config.custom_fields],
            key="slug",
        ),
        *unique_external_ids(
            ConfigResource.benefit, [benefit.external_id for benefit in config.benefits]
        ),
        *unique_external_ids(
            ConfigResource.product, [product.external_id for product in config.products]
        ),
        *invalid_references(config),
        *custom_field_type_changes(custom_fields),
        *await unknown_events(session, organization, meters),
        *benefit_type_changes(benefits),
        *changed_slack_integrations(benefits),
        *unsupported_prices(products),
        *invalid_prices(products, meters),
        *changed_intervals(products),
        *new_meter_cycles(organization, config, products),
    ]
    # Archived snapshots are history, not something to plan against
    archived = catalog is not None and catalog.status == CatalogStatus.archived
    current_settings = catalog_service.get_settings(
        organization, None if archived else catalog
    )
    settings = diff_settings(current_settings, config.settings)
    issues.extend(reset_proration_not_enabled(organization, settings))
    issues.extend(
        multiple_subscriptions_not_supported(current_settings, config.settings)
    )
    new_currency = (
        None if settings is None else settings.update_dict.get("payments.currency")
    )
    currency = new_currency or current_settings["default_presentment_currency"]
    issues.extend(
        missing_product_currencies(
            products, currency, currency_changed=new_currency is not None
        )
    )
    if new_currency is not None:
        issues.extend(
            await missing_unlisted_product_currencies(
                session, organization, products, new_currency
            )
        )
        issues.append(changed_currency(new_currency))
    return (
        ConfigChanges(
            None if archived else settings,
            meters,
            benefits,
            products,
            custom_fields,
        ),
        issues,
    )
