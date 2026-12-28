import typing

from .authorization_code import (
    AuthorizationCodeGrant,
    CodeChallenge,
    OpenIDCode,
    ValidateOrganizationScope,
    ValidateSubAndPrompt,
)
from .claim import ClaimGrant
from .jwt_bearer import JWTBearerGrant
from .refresh_token import RefreshTokenGrant
from .shared_payment_token import SharedPaymentTokenProofGrant
from .token_exchange import TokenExchangeGrant
from .web import WebGrant

if typing.TYPE_CHECKING:
    from ..authorization_server import AuthorizationServer


def register_grants(server: "AuthorizationServer") -> None:
    server.register_grant(
        AuthorizationCodeGrant,
        [
            CodeChallenge(),
            OpenIDCode(server.session, require_nonce=False),
            ValidateSubAndPrompt(server.session),
            ValidateOrganizationScope(server.session),
        ],
    )
    server.register_grant(RefreshTokenGrant)
    server.register_grant(WebGrant)
    server.register_grant(JWTBearerGrant)
    server.register_grant(ClaimGrant)
    # Must come before TokenExchangeGrant. Both answer the token exchange grant
    # type and the first match wins: this one takes `subject_token_type` JWT,
    # TokenExchangeGrant takes every other request.
    server.register_grant(SharedPaymentTokenProofGrant)
    server.register_grant(TokenExchangeGrant)


__all__ = ["AuthorizationCodeGrant", "CodeChallenge", "register_grants"]
