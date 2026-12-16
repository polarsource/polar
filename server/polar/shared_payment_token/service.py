from pydantic import ValidationError

from polar.exceptions import PolarError
from polar.kit.utils import utc_now
from polar.mcp_event.service import CallbackEndpointError, verify_callback
from polar.webhook.constants import WEBHOOK_SECRET_PREFIX

from .schemas import CALLBACK_SECRET_KEY, CALLBACK_URL_KEY, SharedPaymentTokenCallback


class InvalidSharedPaymentTokenCallback(PolarError):
    def __init__(self, message: str) -> None:
        super().__init__(message, 400)


class SharedPaymentTokenService:
    async def challenge_callback(self, shared_metadata: dict[str, str]) -> None:
        if not {CALLBACK_URL_KEY, CALLBACK_SECRET_KEY} & shared_metadata.keys():
            return
        try:
            callback = SharedPaymentTokenCallback.model_validate(shared_metadata)
        except ValidationError:
            # Not chained: the validation error quotes the secret.
            raise InvalidSharedPaymentTokenCallback(
                "Shared payment token callback must set an HTTPS "
                f"`{CALLBACK_URL_KEY}` and a `{CALLBACK_SECRET_KEY}` made of "
                f"{WEBHOOK_SECRET_PREFIX} followed by 24 to 64 base64-encoded bytes."
            ) from None

        try:
            await verify_callback(str(callback.url), callback.secret, None, utc_now())
        except CallbackEndpointError as e:
            raise InvalidSharedPaymentTokenCallback(
                f"Shared payment token callback could not be verified: {e.message}."
            ) from e


shared_payment_token = SharedPaymentTokenService()
