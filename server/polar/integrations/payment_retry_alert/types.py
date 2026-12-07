from enum import StrEnum
from typing import NotRequired, TypedDict

RETRY_NOW_NOTIFICATION_TYPE = "RETRY_NOW"


class RetryOutcome(StrEnum):
    succeeded = "SUCCEEDED"
    failed = "FAILED"
    not_attempted = "NOT_ATTEMPTED"


class PaymentRetryAlert(TypedDict):
    id: str
    notification_type: str
    network_transaction_id: str
    transaction_time: NotRequired[str]
    transaction_amount_in_cents: NotRequired[int]
    transaction_currency: NotRequired[str]
    card_last_four: NotRequired[str]
    card_scheme: NotRequired[str]
