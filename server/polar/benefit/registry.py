from typing import Any
from uuid import UUID

from polar.models.benefit import BenefitType
from polar.postgres import AsyncSession
from polar.redis import Redis

from .strategies import (
    BenefitActionRequiredError,
    BenefitGrantProperties,
    BenefitProperties,
    BenefitPropertiesValidationError,
    BenefitRetriableError,
    BenefitServiceError,
    BenefitServiceProtocol,
)
from .strategies.custom.service import BenefitCustomService
from .strategies.discord.service import BenefitDiscordService
from .strategies.downloadables.service import BenefitDownloadablesService
from .strategies.feature_flag.service import BenefitFeatureFlagService
from .strategies.github_repository.service import BenefitGitHubRepositoryService
from .strategies.license_keys.service import BenefitLicenseKeysService
from .strategies.meter_credit.service import BenefitMeterCreditService
from .strategies.slack_shared_channel.service import BenefitSlackSharedChannelService

_STRATEGY_CLASS_MAP: dict[
    BenefitType,
    type[BenefitServiceProtocol[Any, Any]],
] = {
    BenefitType.custom: BenefitCustomService,
    BenefitType.discord: BenefitDiscordService,
    BenefitType.github_repository: BenefitGitHubRepositoryService,
    BenefitType.downloadables: BenefitDownloadablesService,
    BenefitType.license_keys: BenefitLicenseKeysService,
    BenefitType.meter_credit: BenefitMeterCreditService,
    BenefitType.feature_flag: BenefitFeatureFlagService,
    BenefitType.slack_shared_channel: BenefitSlackSharedChannelService,
}


def get_benefit_strategy(
    type: BenefitType,
    session: AsyncSession,
    redis: Redis,
    *,
    plan_change_id: UUID | None = None,
) -> BenefitServiceProtocol[BenefitProperties, BenefitGrantProperties]:
    return _STRATEGY_CLASS_MAP[type](session, redis, plan_change_id=plan_change_id)


def grant_follows_versions(type: BenefitType) -> bool:
    return _STRATEGY_CLASS_MAP[type].grant_follows_versions


__all__ = [
    "BenefitActionRequiredError",
    "BenefitPropertiesValidationError",
    "BenefitRetriableError",
    "BenefitServiceError",
    "BenefitServiceProtocol",
    "get_benefit_strategy",
    "grant_follows_versions",
]
