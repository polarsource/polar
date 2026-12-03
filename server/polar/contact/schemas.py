from enum import StrEnum

from pydantic import Field

from polar.kit.email import EmailStrDNS
from polar.kit.schemas import Schema


class SalesMonthlyVolume(StrEnum):
    from_10k_to_50k = "10k_50k"
    from_50k_to_250k = "50k_250k"
    from_250k_to_1m = "250k_1m"
    above_1m = "1m_plus"


class SalesBillingPlatform(StrEnum):
    none = "none"
    stripe = "stripe"
    paddle = "paddle"
    lemon_squeezy = "lemon_squeezy"
    chargebee = "chargebee"
    in_house = "in_house"
    other = "other"


class SalesContact(Schema):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStrDNS
    company: str = Field(min_length=1, max_length=200)
    website: str = Field(min_length=1, max_length=500)
    monthly_volume: SalesMonthlyVolume
    current_billing_platform: SalesBillingPlatform | None = None
    polar_organization_slug: str | None = Field(default=None, max_length=200)
    message: str = Field(min_length=10, max_length=5000)


class SalesContactCreate(SalesContact):
    turnstile_token: str
