from datetime import datetime
from typing import Any, Unpack, cast

from polar.auth.models import Agent, AuthSubject
from polar.models import Benefit, Customer, Member, Organization, Platform, User
from polar.models.benefit_grant import BenefitGrantScopeArgs

from ..base.service import BenefitServiceProtocol
from .properties import BenefitFeatureFlagProperties, BenefitGrantFeatureFlagProperties


class BenefitFeatureFlagService(
    BenefitServiceProtocol[
        BenefitFeatureFlagProperties, BenefitGrantFeatureFlagProperties
    ]
):
    async def grant(
        self,
        benefit: Benefit,
        customer: Customer,
        grant_properties: BenefitGrantFeatureFlagProperties,
        *,
        update: bool = False,
        attempt: int = 1,
        member: Member | None = None,
        plan_changed_at: datetime | None = None,
        **scope: Unpack[BenefitGrantScopeArgs],
    ) -> BenefitGrantFeatureFlagProperties:
        return {}

    async def cycle(
        self,
        benefit: Benefit,
        customer: Customer,
        grant_properties: BenefitGrantFeatureFlagProperties,
        *,
        attempt: int = 1,
        member: Member | None = None,
    ) -> BenefitGrantFeatureFlagProperties:
        return {}

    async def revoke(
        self,
        benefit: Benefit,
        customer: Customer,
        grant_properties: BenefitGrantFeatureFlagProperties,
        *,
        attempt: int = 1,
        member: Member | None = None,
        plan_changed_at: datetime | None = None,
        **scope: Unpack[BenefitGrantScopeArgs],
    ) -> BenefitGrantFeatureFlagProperties:
        return {}

    async def requires_update(
        self, benefit: Benefit, previous_properties: BenefitFeatureFlagProperties
    ) -> bool:
        return False

    async def validate_properties(
        self,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        organization: Organization,
        properties: dict[str, Any],
    ) -> BenefitFeatureFlagProperties:
        return cast(BenefitFeatureFlagProperties, properties)
