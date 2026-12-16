from typing import Literal

from pydantic import BaseModel, Field


class AlertDecisionData(BaseModel):
    transaction_amount_in_cents: int | None = Field(default=None, strict=True, ge=0)
    transaction_currency_code: str | None = None


class AlertDecisionRequest(BaseModel):
    type: Literal[
        "alert.decision.verifi_rdr",
        "alert.decision.ethoca_alert",
        "alert.decision.verifi_cdrn",
    ]
    api_version: Literal["v1"]
    data: AlertDecisionData
