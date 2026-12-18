from polar.config import settings

from .sub_type import SubType

CLIENT_ID_PREFIX = "polar_ci_"
FEDERATION_POLICY_CLIENT_ID_PREFIX = "polar_ci_fpi_"
CLIENT_SECRET_PREFIX = "polar_cs_"
CLIENT_REGISTRATION_TOKEN_PREFIX = "polar_crt_"
AUTHORIZATION_CODE_PREFIX = "polar_ac_"
ACCESS_TOKEN_PREFIX: dict[SubType, str] = {
    SubType.user: "polar_at_u_",
    SubType.organization: "polar_at_o_",
    SubType.agent: "polar_at_a_",
    SubType.platform: "polar_at_p_",
}
# Agents and platforms get no refresh tokens: they trade an identity token
# instead.
REFRESH_TOKEN_PREFIX: dict[SubType, str] = {
    SubType.user: "polar_rt_u_",
    SubType.organization: "polar_rt_o_",
}

CLAIM_GRANT_TYPE = "urn:workos:agent-auth:grant-type:claim"
CLAIM_POLL_INTERVAL = 5

TOKEN_EXCHANGE_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:token-exchange"
ID_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:id_token"
ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"
JWT_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:jwt"
TOKEN_EXCHANGE_EXPIRES_IN = 3600

ISSUER = settings.BASE_URL
CLI_CLIENT_IDS = {
    "https://api.polar.sh": "polar_ci_gBnJ_Yv_uSGm5mtoPa2cCA",
    "https://sandbox-api.polar.sh": "polar_ci_AHVAKf9SDOaffma2auRGMXR3H8jg9QBgOfW7s1hYgW9",
    "http://127.0.0.1:8000": "polar_ci_local_cli",
}
SERVICE_DOCUMENTATION = "https://polar.sh/docs"
SUBJECT_TYPES_SUPPORTED = ["public"]
ID_TOKEN_EXPIRES_IN = 3600
CLAIMS_SUPPORTED = ["sub", "name", "email", "email_verified"]


def is_registration_token_prefix(value: str) -> bool:
    return value.startswith(CLIENT_REGISTRATION_TOKEN_PREFIX)


def is_access_token_prefix(value: str) -> bool:
    return any(value.startswith(p) for p in ACCESS_TOKEN_PREFIX.values())
