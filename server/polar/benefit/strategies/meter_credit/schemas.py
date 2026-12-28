from typing import Annotated, Literal

from annotated_types import Gt
from pydantic import MISSING
from pydantic.types import UUID4

from polar.kit.schemas import Int32, Schema
from polar.kit.versioning import Omissible, Version
from polar.models.benefit import BenefitType
from polar.version import V2027_01

from ..base.schemas import (
    BenefitBase,
    BenefitCreateBase,
    BenefitPublicBase,
    BenefitSubscriberBase,
    BenefitUpdateBase,
    BenefitUpdateVisibilityMixin,
)


class BenefitMeterCreditProperties(Schema):
    """
    Properties for a benefit of type `meter_unit`.
    """

    units: int
    rollover: bool
    prorate: Annotated[bool, Version(starting_from=V2027_01)] = False
    meter_id: UUID4


class BenefitMeterCreditCreateProperties(Schema):
    """
    Properties for creating a benefit of type `meter_unit`.
    """

    units: Annotated[Int32, Gt(0)]
    rollover: bool
    prorate: Annotated[bool, Version(starting_from=V2027_01)] = False
    meter_id: UUID4


class BenefitMeterCreditSubscriberProperties(Schema):
    """
    Properties available to subscribers for a benefit of type `meter_unit`.
    """

    units: int
    rollover: bool
    prorate: Annotated[bool, Version(starting_from=V2027_01)] = False
    meter_id: UUID4


class BenefitMeterCreditCreate(BenefitCreateBase):
    """
    Schema to create a benefit of type `meter_unit`.
    """

    type: Literal[BenefitType.meter_credit]
    properties: BenefitMeterCreditCreateProperties


class BenefitMeterCreditUpdate(BenefitUpdateVisibilityMixin, BenefitUpdateBase):
    type: Literal[BenefitType.meter_credit]
    properties: Omissible[BenefitMeterCreditCreateProperties] = MISSING


class BenefitMeterCredit(BenefitBase):
    """
    A benefit of type `meter_unit`.

    Use it to grant a number of units on a specific meter.
    """

    type: Literal[BenefitType.meter_credit]
    properties: BenefitMeterCreditProperties


class BenefitMeterCreditSubscriber(BenefitSubscriberBase):
    type: Literal[BenefitType.meter_credit]
    properties: BenefitMeterCreditSubscriberProperties


class BenefitMeterCreditPublicProperties(Schema):
    """
    Properties for a benefit of type `meter_credit`.
    """

    units: int
    meter_id: UUID4


class BenefitMeterCreditPublic(BenefitPublicBase):
    """
    A benefit of type `meter_credit`.

    Grants a number of units on a specific meter.
    """

    type: Literal[BenefitType.meter_credit]
    properties: BenefitMeterCreditPublicProperties
