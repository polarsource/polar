from typing import Any

from polar.exceptions import PolarError
from polar.integrations.stripe.utils import get_shared_payment_token_mismatch
from polar.mcp_event.service import InvalidSharedPaymentTokenCallback
from polar.mcp_event.service import mcp_event as mcp_event_service
from polar.models import Organization
from polar.postgres import AsyncSession


class SharedPaymentTokenGrantError(PolarError):
    def __init__(self, message: str) -> None:
        super().__init__(message, 400)


class SharedPaymentTokenService:
    async def validate_recurring_grant(
        self,
        session: AsyncSession,
        organization: Organization,
        granted_token: dict[str, Any],
        *,
        currency: str,
        recurring_interval: str,
        recurring_interval_count: int,
    ) -> None:
        """Check the granted token can pay this subscription, and register its callback."""
        mismatch = get_shared_payment_token_mismatch(
            granted_token,
            currency=currency,
            recurring_interval=recurring_interval,
            recurring_interval_count=recurring_interval_count,
        )
        if mismatch is not None:
            raise SharedPaymentTokenGrantError(mismatch)

        try:
            await mcp_event_service.subscribe_shared_payment_token_callback(
                session, organization, granted_token.get("shared_metadata") or {}
            )
        except InvalidSharedPaymentTokenCallback as e:
            raise SharedPaymentTokenGrantError(e.message) from e


shared_payment_token = SharedPaymentTokenService()
