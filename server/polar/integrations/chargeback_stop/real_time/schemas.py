from typing import Any

from pydantic import NonNegativeInt

from polar.kit.schemas import Schema
from polar.models.chargeback_stop_alert_decision import ChargebackStopAlertAction


class RealTimeRequest(Schema):
    id: str
    type: str
    data: dict[str, Any]


class AlertDecisionData(Schema):
    alert_network_id: str
    enrolment_id: str
    transaction_amount_in_cents: NonNegativeInt | None = None
    transaction_currency_code: str | None = None
    integration_transaction_id: str | None = None
    is_test: bool = False


class AlertDecisionReply(Schema):
    action: ChargebackStopAlertAction
    note: str


class OrderLookupReply(Schema):
    order: None
