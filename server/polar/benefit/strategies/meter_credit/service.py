import uuid
from datetime import datetime
from typing import Any, Unpack, cast

from sqlalchemy.exc import DBAPIError

from polar.auth.models import Agent, AuthSubject
from polar.authz.types import AccessibleOrganizationID
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.event.repository import EventRepository
from polar.event.service import event as event_service
from polar.event.system import SystemEvent, build_system_event
from polar.kit.db.locking import is_lock_not_available_error
from polar.kit.utils import utc_now
from polar.meter.repository import MeterRepository
from polar.models import Benefit, Customer, Member, Meter, Organization, User
from polar.models.benefit_grant import BenefitGrantScopeArgs

from ..base.service import (
    BenefitPropertiesValidationError,
    BenefitRetriableError,
    BenefitServiceProtocol,
)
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

        meter_uuid = uuid.UUID(meter_id)
        meter = await MeterRepository.from_session(self.session).get_by_id(meter_uuid)
        if meter is None:
            return grant_properties

        try:
            async with self.session.begin_nested():
                await CustomerMeterRepository.from_session(self.session).get_or_create(
                    customer, meter
                )
        except DBAPIError as e:
            if not is_lock_not_available_error(e):
                raise
            raise BenefitRetriableError() from e

        # Credits are forward-looking: once the meter was reset after the last
        # credit, that period is closed and its credits aren't clawed back.
        last_credited_at = grant_properties.get("last_credited_at")
        event_repository = EventRepository.from_session(self.session)
        if (
            last_credited_at is not None
            and await event_repository.has_meter_reset_ingested_after(
                customer,
                meter.id,
                datetime.fromisoformat(last_credited_at),
            )
        ):
            return grant_properties

        requested_units = grant_properties.get(
            "last_credited_units", properties["units"]
        )
        rollover = grant_properties.get(
            "last_credited_rollover", properties["rollover"]
        )
        debit_units = await customer_meter_service.clamp_credit_debit(
            self.session,
            customer,
            meter,
            requested_units,
            rollover=rollover,
        )
        if debit_units == 0:
            return grant_properties

        return await self._create_event(
            customer,
            benefit.organization,
            meter_id=meter.id,
            units=-debit_units,
            rollover=rollover,
            meter=meter,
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

    async def _create_event(
        self,
        customer: Customer,
        organization: Organization,
        *,
        meter_id: uuid.UUID,
        units: int,
        rollover: bool,
        meter: Meter | None = None,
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

        if meter is None:
            meter = await MeterRepository.from_session(self.session).get_by_id(meter_id)
        if meter is not None:
            await customer_meter_service.update_customer_meter(
                self.session, self.redis, customer, meter, activate_meter=True
            )

        return {
            "last_credited_meter_id": str(meter_id),
            "last_credited_units": units,
            "last_credited_at": utc_now().isoformat(),
            "last_credited_rollover": rollover,
        }
