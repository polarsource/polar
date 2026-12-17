from polar.kit.repository import RepositoryBase
from polar.models import ChargebackStopAlertDecision


class ChargebackStopAlertDecisionRepository(
    RepositoryBase[ChargebackStopAlertDecision]
):
    model = ChargebackStopAlertDecision
