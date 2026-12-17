from enum import StrEnum
from typing import Annotated

from pydantic import MISSING, UUID4, AfterValidator, Field, StringConstraints

from polar.auth.scope import PLATFORM_WORKLOAD_SCOPES, WORKLOAD_SCOPES, Scope
from polar.config import settings
from polar.kit.schemas import IDSchema, Schema, TimestampedSchema
from polar.kit.versioning import Omissible


def _validate_issuer(value: str) -> str:
    if value.startswith("http://") and not (
        settings.is_development() and value == settings.BASE_URL
    ):
        raise ValueError("An HTTPS issuer URL is required.")
    return value


# Compared as is with the `iss` claim: no URL normalization.
Issuer = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, pattern=r"^https?://\S+$", max_length=2083
    ),
    AfterValidator(_validate_issuer),
]
Claim = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1024)
]
FederationPolicyScope = StrEnum(  # type: ignore
    "FederationPolicyScope",
    {scope.name: scope.value for scope in sorted(WORKLOAD_SCOPES)},
)
Scopes = Annotated[list[FederationPolicyScope], Field(min_length=1)]  # pyright: ignore

PlatformFederationPolicyScope = StrEnum(  # type: ignore
    "PlatformFederationPolicyScope",
    {scope.name: scope.value for scope in sorted(PLATFORM_WORKLOAD_SCOPES)},
)
PlatformScopes = Annotated[list[PlatformFederationPolicyScope], Field(min_length=1)]  # pyright: ignore

ISSUER_DESCRIPTION = "Issuer of the trusted ID tokens: their `iss` claim."
AUDIENCE_DESCRIPTION = "Audience the ID tokens must be issued for: their `aud` claim."
SUBJECT_DESCRIPTION = (
    "Exact value of the `sub` claim the issuer assigns to the workload."
)
SCOPES_DESCRIPTION = "Maximal set of scopes of the access tokens issued by the policy."


class FederationPolicy(IDSchema, TimestampedSchema):
    organization_id: UUID4 = Field(
        description="ID of the organization the policy belongs to."
    )
    issuer: str = Field(description=ISSUER_DESCRIPTION)
    audience: str = Field(description=AUDIENCE_DESCRIPTION)
    subject: str = Field(description=SUBJECT_DESCRIPTION)
    scopes: list[Scope] = Field(description=SCOPES_DESCRIPTION)


class _FederationPolicyCreate(Schema):
    issuer: Issuer = Field(description=ISSUER_DESCRIPTION)
    audience: Claim = Field(
        default_factory=lambda: settings.BASE_URL,
        description=f"{AUDIENCE_DESCRIPTION} Defaults to the Polar API base URL.",
    )
    subject: Claim = Field(description=SUBJECT_DESCRIPTION)


class FederationPolicyCreate(_FederationPolicyCreate):
    scopes: Scopes = Field(description=SCOPES_DESCRIPTION)


class PlatformFederationPolicyCreate(_FederationPolicyCreate):
    scopes: PlatformScopes = Field(description=SCOPES_DESCRIPTION)


class _FederationPolicyUpdate(Schema):
    issuer: Omissible[Issuer] = Field(default=MISSING, description=ISSUER_DESCRIPTION)
    audience: Omissible[Claim] = Field(
        default=MISSING, description=AUDIENCE_DESCRIPTION
    )
    subject: Omissible[Claim] = Field(default=MISSING, description=SUBJECT_DESCRIPTION)


class FederationPolicyUpdate(_FederationPolicyUpdate):
    scopes: Omissible[Scopes] = Field(default=MISSING, description=SCOPES_DESCRIPTION)


class PlatformFederationPolicyUpdate(_FederationPolicyUpdate):
    scopes: Omissible[PlatformScopes] = Field(
        default=MISSING, description=SCOPES_DESCRIPTION
    )
