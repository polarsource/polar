import typing

from pydantic import UUID4, EmailStr, Field
from reauth.authentication_session import (
    AuthenticationSession as AuthenticationSessionDataclass,
)

from polar.kit.http import ReturnTo
from polar.kit.schemas import Schema

from .sso.factor import SSOFactorMixin

# The login method recorded in the `polar_last_login_method` cookie.
LoginMethod = typing.Literal[
    "email_otp", "totp", "backup_codes", "apple", "github", "google", "sso"
]


class BaseFactor(Schema):
    type: typing.Literal[
        "email_otp", "totp", "backup_codes", "apple", "github", "google"
    ]


class SSOFactor(Schema):
    type: typing.Literal["sso"] = "sso"
    connection_id: UUID4
    organization_slug: str
    name: str | None = Field(
        description="Human-friendly label for the connection, shown on the login page."
    )


Factor = typing.Annotated[BaseFactor | SSOFactor, Field(discriminator="type")]


def _factor_to_schema(
    identifier: str, sso_factors: dict[str, SSOFactorMixin]
) -> BaseFactor | SSOFactor:
    if (factor := sso_factors.get(identifier)) is not None:
        return SSOFactor(
            connection_id=factor.connection_id,
            organization_slug=factor.organization_slug,
            name=factor.name,
        )
    return BaseFactor.model_validate({"type": identifier})


class AuthenticationSessionStart(Schema):
    return_to: ReturnTo | None = None


class GlobalAuthenticationSessionStart(AuthenticationSessionStart):
    sso_discovery: bool = Field(
        default=True,
        description=(
            "Send users of an SSO-enforced email domain to their organization's SSO."
        ),
    )


class AuthenticationSession(Schema):
    identity_id: UUID4 | None
    available_factors: list[Factor]

    @classmethod
    def from_session_and_factors(
        cls,
        authentication_session: AuthenticationSessionDataclass,
        sso_factors: dict[str, SSOFactorMixin],
    ) -> typing.Self:
        return cls(
            identity_id=authentication_session.identity_id,
            available_factors=[
                _factor_to_schema(identifier, sso_factors)
                for identifier in authentication_session.pending_factors or []
            ],
        )


class EmailOTPRequest(Schema):
    email: EmailStr
    turnstile_token: str = Field(alias="cf-turnstile-response")


class EmailOTPVerify(Schema):
    code: str


class TOTPEnrollment(Schema):
    secret: str
    algorithm: str
    digits: int
    period: int
    provisioning_uri: str


class TOTPStatus(Schema):
    enabled: bool


class TOTPEnable(Schema):
    code: str


class TOTPVerify(Schema):
    code: str


class BackupCodesEnrollment(Schema):
    codes: list[str]


class BackupCodesVerify(Schema):
    code: str


class BackupCodesStatus(Schema):
    codes: int
    used_codes: int
