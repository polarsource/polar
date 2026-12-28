from uuid import UUID

from polar.benefit.strategies.custom.schemas import (
    BenefitCustomCreate,
    BenefitCustomProperties,
    BenefitCustomUpdate,
)
from polar.benefit.strategies.feature_flag.schemas import (
    BenefitFeatureFlagCreate,
    BenefitFeatureFlagCreateProperties,
    BenefitFeatureFlagUpdate,
)
from polar.benefit.strategies.license_keys.schemas import (
    BenefitLicenseKeysCreate,
    BenefitLicenseKeysUpdate,
)
from polar.benefit.strategies.meter_credit.schemas import (
    BenefitMeterCreditCreate,
    BenefitMeterCreditCreateProperties,
    BenefitMeterCreditUpdate,
)
from polar.benefit.strategies.slack_shared_channel.schemas import (
    BenefitSlackSharedChannelCreate,
    BenefitSlackSharedChannelUpdate,
)

from .schemas import (
    ConfigBenefit,
    ConfigBenefitCustom,
    ConfigBenefitLicenseKeys,
    ConfigBenefitMeterCredit,
    ConfigBenefitSlackSharedChannel,
)


def _meter_credit_properties(
    benefit_config: ConfigBenefitMeterCredit, meter_ids: dict[str, UUID]
) -> BenefitMeterCreditCreateProperties:
    properties = benefit_config.properties
    return BenefitMeterCreditCreateProperties(
        meter_id=meter_ids[properties.meter],
        units=properties.units,
        rollover=properties.rollover,
        prorate=properties.prorate,
    )


def benefit_create(
    benefit_config: ConfigBenefit,
    organization_id: UUID | None,
    meter_ids: dict[str, UUID],
) -> (
    BenefitFeatureFlagCreate
    | BenefitMeterCreditCreate
    | BenefitSlackSharedChannelCreate
    | BenefitCustomCreate
    | BenefitLicenseKeysCreate
):
    if isinstance(benefit_config, ConfigBenefitLicenseKeys):
        return BenefitLicenseKeysCreate(
            type=benefit_config.type,
            description=benefit_config.description,
            metadata=benefit_config.metadata,
            visibility=benefit_config.visibility,
            organization_id=organization_id,
            properties=benefit_config.properties,
        )
    if isinstance(benefit_config, ConfigBenefitCustom):
        return BenefitCustomCreate(
            type=benefit_config.type,
            description=benefit_config.description,
            metadata=benefit_config.metadata,
            visibility=benefit_config.visibility,
            organization_id=organization_id,
            properties=benefit_config.properties,
        )
    if isinstance(benefit_config, ConfigBenefitSlackSharedChannel):
        return BenefitSlackSharedChannelCreate(
            type=benefit_config.type,
            description=benefit_config.description,
            metadata=benefit_config.metadata,
            visibility=benefit_config.visibility,
            organization_id=organization_id,
            properties=benefit_config.properties,
        )
    if isinstance(benefit_config, ConfigBenefitMeterCredit):
        return BenefitMeterCreditCreate(
            type=benefit_config.type,
            description=benefit_config.description,
            metadata=benefit_config.metadata,
            visibility=benefit_config.visibility,
            organization_id=organization_id,
            properties=_meter_credit_properties(benefit_config, meter_ids),
        )
    return BenefitFeatureFlagCreate(
        type=benefit_config.type,
        description=benefit_config.description,
        metadata=benefit_config.metadata,
        visibility=benefit_config.visibility,
        organization_id=organization_id,
        properties=BenefitFeatureFlagCreateProperties(),
    )


def benefit_update(
    benefit_config: ConfigBenefit, meter_ids: dict[str, UUID]
) -> (
    BenefitFeatureFlagUpdate
    | BenefitMeterCreditUpdate
    | BenefitSlackSharedChannelUpdate
    | BenefitCustomUpdate
    | BenefitLicenseKeysUpdate
):
    fields = benefit_config.model_dump(
        include={"description", "visibility", "metadata"}
    )
    if isinstance(benefit_config, ConfigBenefitLicenseKeys):
        return BenefitLicenseKeysUpdate(
            type=benefit_config.type, **fields, properties=benefit_config.properties
        )
    if isinstance(benefit_config, ConfigBenefitCustom):
        return BenefitCustomUpdate(
            type=benefit_config.type,
            **fields,
            properties=BenefitCustomProperties(note=benefit_config.properties.note),
        )
    if isinstance(benefit_config, ConfigBenefitSlackSharedChannel):
        return BenefitSlackSharedChannelUpdate(
            type=benefit_config.type, **fields, properties=benefit_config.properties
        )
    if isinstance(benefit_config, ConfigBenefitMeterCredit):
        return BenefitMeterCreditUpdate(
            type=benefit_config.type,
            **fields,
            properties=_meter_credit_properties(benefit_config, meter_ids),
        )
    return BenefitFeatureFlagUpdate(type=benefit_config.type, **fields)
