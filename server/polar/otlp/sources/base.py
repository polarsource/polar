from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import Field, NonNegativeInt

from polar.kit.schemas import Schema

from ..decoder import AttributeValue


class Gateway(StrEnum):
    openrouter = "openrouter"
    cloudflare = "cloudflare"
    vercel = "vercel"


class GatewayRequest(Schema):
    gateway: Gateway
    id: str | None
    timestamp: datetime
    cost: Annotated[Decimal, Field(ge=0)] | None
    cost_currency: str = "usd"
    vendor: str | None
    model: str | None
    # Includes the tokens read from and written to the cache.
    input_tokens: NonNegativeInt = 0
    cache_read_input_tokens: NonNegativeInt | None = None
    cache_write_input_tokens: NonNegativeInt | None = None
    cache_write_1h_input_tokens: NonNegativeInt | None = None
    # Includes the reasoning tokens.
    output_tokens: NonNegativeInt = 0
    reasoning_output_tokens: NonNegativeInt | None = None
    metadata: Mapping[str, AttributeValue] = {}
