from datetime import datetime
from typing import Any, Unpack, cast

from polar.auth.models import Agent, AuthSubject
from polar.models import Benefit, Customer, Member, Organization, Platform, User
from polar.models.benefit_grant import BenefitGrantScopeArgs

from ..base.service import BenefitServiceProtocol
from .properties import BenefitCustomProperties, BenefitGrantCustomProperties


class BenefitCustomService(
    BenefitServiceProtocol[BenefitCustomProperties, BenefitGrantCustomProperties]
):
    async def grant(
        self,
        benefit: Benefit,
        customer: Customer,
        grant_properties: BenefitGrantCustomProperties,
        *,
        update: bool = False,
        attempt: int = 1,
        member: Member | None = None,
        plan_changed_at: datetime | None = None,
        **scope: Unpack[BenefitGrantScopeArgs],
    ) -> BenefitGrantCustomProperties:
        return {}

    async def cycle(
        self,
        benefit: Benefit,
        customer: Customer,
        grant_properties: BenefitGrantCustomProperties,
        *,
        attempt: int = 1,
        member: Member | None = None,
    ) -> BenefitGrantCustomProperties:
        return {}

    async def revoke(
        self,
        benefit: Benefit,
        customer: Customer,
        grant_properties: BenefitGrantCustomProperties,
        *,
        attempt: int = 1,
        member: Member | None = None,
        plan_changed_at: datetime | None = None,
        **scope: Unpack[BenefitGrantScopeArgs],
    ) -> BenefitGrantCustomProperties:
        return {}

    async def requires_update(
        self, benefit: Benefit, previous_properties: BenefitCustomProperties
    ) -> bool:
        return False

    async def validate_properties(
        self,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        organization: Organization,
        properties: dict[str, Any],
    ) -> BenefitCustomProperties:
        return cast(BenefitCustomProperties, properties)
