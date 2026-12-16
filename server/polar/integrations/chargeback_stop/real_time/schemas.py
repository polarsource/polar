from enum import StrEnum
from typing import Any

from pydantic import NonNegativeInt

from polar.kit.schemas import Schema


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


class AlertAction(StrEnum):
    refund = "REFUND"
    accept_dispute = "ACCEPT_DISPUTE"


class AlertDecisionReply(Schema):
    action: AlertAction
    note: str


class OrderLookupReply(Schema):
    order: None
