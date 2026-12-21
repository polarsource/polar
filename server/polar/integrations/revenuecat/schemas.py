from datetime import datetime
from typing import Annotated

from pydantic import Field, StringConstraints

from polar.kit.schemas import Schema, TimestampedSchema
from polar.models.revenuecat_integration import RevenueCatIntegrationStatus


class RevenueCatIntegrationConnect(Schema):
    api_key: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=255),
    ] = Field(description="Secret API key of the RevenueCat custom billing provider.")


class RevenueCatIntegration(TimestampedSchema):
    status: RevenueCatIntegrationStatus = Field(
        description=(
            "`invalid_credentials` when RevenueCat rejected the API key. Nothing is "
            "sent until a new one is set."
        )
    )
    last_error: str | None = Field(
        description="The last error returned by RevenueCat, if any."
    )
    last_error_at: datetime | None = Field(description="When the last error happened.")
