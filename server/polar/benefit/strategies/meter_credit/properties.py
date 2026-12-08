from typing import Annotated

from polar.kit.versioning import Version
from polar.version import V2027_01

from ..base.properties import BenefitGrantProperties, BenefitProperties


class BenefitMeterCreditProperties(BenefitProperties):
    meter_id: str
    units: int
    rollover: bool


class BenefitGrantMeterCreditProperties(BenefitGrantProperties, total=False):
    last_credited_meter_id: str
    last_credited_units: int
    last_credited_at: str
    last_credited_rollover: Annotated[bool, Version(starting_from=V2027_01)]
