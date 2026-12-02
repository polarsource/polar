import uuid
from datetime import datetime
from typing import Any, Unpack, cast

from polar.auth.models import Agent, AuthSubject
from polar.authz.types import AccessibleOrganizationID
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.event.repository import EventRepository
from polar.event.service import event as event_service
from polar.event.system import SystemEvent, build_system_event
from polar.kit.utils import utc_now
from polar.meter.aggregation import UniqueAggregation
from polar.meter.repository import MeterRepository
from polar.meter.service import UNIQUE_AGGREGATION_DEPRECATED_MESSAGE
from polar.models import Benefit, Customer, Member, Organization, User
from polar.models.benefit_grant import BenefitGrantScopeArgs

from ..base.service import BenefitPropertiesValidationError, BenefitServiceProtocol
from .properties import BenefitGrantMeterCreditProperties, BenefitMeterCreditProperties


class BenefitMeterCreditService(
    BenefitServiceProtocol[
        BenefitMeterCreditProperties, BenefitGrantMeterCreditProperties
    ]
):
    should_revoke_individually = True

    async def grant(
        self,
        benefit: Benefit,
        customer: Customer,
        grant_properties: BenefitGrantMeterCreditProperties,
        *,
        update: bool = False,
        attempt: int = 1,
        member: Member | None = None,
        **scope: Unpack[BenefitGrantScopeArgs],
    ) -> BenefitGrantMeterCreditProperties:
        properties = self._get_properties(benefit)
        meter_id = uuid.UUID(properties["meter_id"])
        return await self._create_event(
            customer,
            benefit.organization,
            meter_id=meter_id,
            units=properties["units"],
            rollover=properties["rollover"],
        )

    async def cycle(
        self,
        benefit: Benefit,
        customer: Customer,
        grant_properties: BenefitGrantMeterCreditProperties,
        *,
        attempt: int = 1,
        member: Member | None = None,
    ) -> BenefitGrantMeterCreditProperties:
        properties = self._get_properties(benefit)
        meter_id = uuid.UUID(properties["meter_id"])

        return await self._create_event(
            customer,
            benefit.organization,
            meter_id=meter_id,
            units=properties["units"],
            rollover=properties["rollover"],
        )

    async def revoke(
        self,
        benefit: Benefit,
        customer: Customer,
        grant_properties: BenefitGrantMeterCreditProperties,
        *,
        attempt: int = 1,
        member: Member | None = None,
    ) -> BenefitGrantMeterCreditProperties:
        properties = self._get_properties(benefit)

        # Skip if not granted before
        meter_id = grant_properties.get("last_credited_meter_id")
        if meter_id is None:
            return grant_properties

        # Credits are forward-looking: once the meter was reset after the last
        # credit, that period is closed and its credits aren't clawed back.
        last_credited_at = grant_properties.get("last_credited_at")
        event_repository = EventRepository.from_session(self.session)
        if (
            last_credited_at is not None
            and await event_repository.has_meter_reset_ingested_after(
                customer,
                uuid.UUID(meter_id),
                datetime.fromisoformat(last_credited_at),
            )
        ):
            return grant_properties

        units = -grant_properties.get("last_credited_units", properties["units"])
        return await self._create_event(
            customer,
            benefit.organization,
            meter_id=uuid.UUID(meter_id),
            units=units,
            rollover=properties["rollover"],
        )

    async def requires_update(
        self, benefit: Benefit, previous_properties: BenefitMeterCreditProperties
    ) -> bool:
        return False

    async def validate_properties(
        self,
        auth_subject: AuthSubject[User | Organization | Agent],
        organization: Organization,
        properties: dict[str, Any],
    ) -> BenefitMeterCreditProperties:
        meter_repository = MeterRepository.from_session(self.session)
        meter = await meter_repository.get_readable_by_id(
            properties["meter_id"], {AccessibleOrganizationID(organization.id)}
        )
        if meter is None:
            raise BenefitPropertiesValidationError(
                [
                    {
                        "type": "value_error",
                        "msg": "This meter does not exist.",
                        "loc": ("meter_id",),
                        "input": properties["meter_id"],
                    }
                ]
            )

        return cast(BenefitMeterCreditProperties, properties)

    async def validate_properties_change(
        self,
        properties: BenefitMeterCreditProperties,
        previous_properties: BenefitMeterCreditProperties | None,
    ) -> None:
        if (
            previous_properties is not None
            and previous_properties["meter_id"] == properties["meter_id"]
        ):
            return

        meter_repository = MeterRepository.from_session(self.session)
        meter = await meter_repository.get_by_id(uuid.UUID(properties["meter_id"]))
        if meter is not None and isinstance(meter.aggregation, UniqueAggregation):
            raise BenefitPropertiesValidationError(
                [
                    {
                        "type": "value_error",
                        "msg": UNIQUE_AGGREGATION_DEPRECATED_MESSAGE,
                        "loc": ("meter_id",),
                        "input": properties["meter_id"],
                    }
                ]
            )

    async def _create_event(
        self,
        customer: Customer,
        organization: Organization,
        *,
        meter_id: uuid.UUID,
        units: int,
        rollover: bool,
    ) -> BenefitGrantMeterCreditProperties:
        await event_service.create_event(
            self.session,
            build_system_event(
                SystemEvent.meter_credited,
                customer=customer,
                organization=organization,
                metadata={
                    "meter_id": str(meter_id),
                    "units": units,
                    "rollover": rollover,
                    "reason": "benefit",
                },
            ),
        )

        meter_repository = MeterRepository.from_session(self.session)
        meter = await meter_repository.get_by_id(meter_id)
        if meter is not None:
            await customer_meter_service.update_customer_meter(
                self.session, self.redis, customer, meter, activate_meter=True
            )

        return {
            "last_credited_meter_id": str(meter_id),
            "last_credited_units": units,
            "last_credited_at": utc_now().isoformat(),
        }
