from datetime import datetime
from typing import Any, Literal, NotRequired, TypedDict

import httpx2

from polar.exceptions import PolarError
from polar.kit.http import TLS13_CONTEXT, retry_after_seconds

SubscriptionStatus = Literal[
    "trialing", "active", "expired", "in_grace_period", "in_billing_retry", "paused"
]
AutoRenewalStatus = Literal["will_renew", "will_not_renew", "will_pause"]
Environment = Literal["sandbox", "production"]


class ExternalSubscription(TypedDict):
    object: Literal["external_subscription"]
    customer_id: str
    source_subscription_identifier: str
    source_product_identifier: str
    updated_at: str
    current_period_starts_at: str
    current_period_ends_at: str
    gives_access: bool
    status: SubscriptionStatus
    auto_renewal_status: AutoRenewalStatus
    environment: Environment


class ExternalPurchase(TypedDict):
    object: Literal["external_purchase"]
    customer_id: str
    source_purchase_identifier: str
    source_product_identifier: str
    updated_at: str
    status: Literal["owned", "refunded"]
    environment: Environment


class Amount(TypedDict):
    currency: str
    gross: str
    tax: str


class ExternalPayment(TypedDict):
    object: Literal["external_subscription_payment", "external_purchase_payment"]
    source_subscription_identifier: NotRequired[str]
    source_purchase_identifier: NotRequired[str]
    payment_identifier: str
    processed_at: str
    country: NotRequired[str]
    amount_in_local_currency: Amount


class RevenueCatError(PolarError): ...


class RevenueCatInvalidCredentials(RevenueCatError):
    def __init__(self) -> None:
        super().__init__("RevenueCat rejected the API key.")


class RevenueCatRejected(RevenueCatError):
    """The request is invalid and would fail again if retried."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(f"RevenueCat rejected the request ({status_code}): {detail}")


class RevenueCatUnavailable(RevenueCatError):
    def __init__(self, detail: str, retry_after: float | None = None) -> None:
        self.retry_after = retry_after
        super().__init__(f"RevenueCat is unavailable: {detail}")


def format_datetime(value: datetime) -> str:
    return value.isoformat(timespec="milliseconds")


def _get_error_detail(response: httpx2.Response) -> str:
    try:
        message = response.json()["message"]
    except ValueError, KeyError, TypeError:
        return "unknown error"
    return str(message)[:500]


class RevenueCatClient:
    def __init__(self) -> None:
        self.client = httpx2.AsyncClient(
            verify=TLS13_CONTEXT, base_url="https://api.revenuecat.com", timeout=10
        )

    async def verify_api_key(self, api_key: str) -> None:
        """RevenueCat has no endpoint to check a key, so update a payment that
        doesn't exist: only a valid key gets past authentication."""
        response = await self._request(
            "PATCH",
            "/v1/receipts/external/payments/polar-connection-check",
            api_key,
            {"amount_in_local_currency": {"tax": 0}},
        )
        self._raise_for_availability(response)

    async def report(
        self,
        api_key: str,
        *,
        purchase: ExternalSubscription | ExternalPurchase | None,
        payment: ExternalPayment | None,
    ) -> None:
        body: dict[str, Any] = {}
        if purchase is not None:
            body["purchase"] = purchase
        if payment is not None:
            body["payment"] = payment
        response = await self._request("POST", "/v1/receipts/external", api_key, body)
        self._raise_for_availability(response)
        if not response.is_success:
            raise RevenueCatRejected(response.status_code, _get_error_detail(response))

    async def _request(
        self, method: str, path: str, api_key: str, body: dict[str, Any]
    ) -> httpx2.Response:
        try:
            return await self.client.request(
                method, path, json=body, headers={"Authorization": f"Bearer {api_key}"}
            )
        except httpx2.HTTPError as e:
            raise RevenueCatUnavailable(type(e).__name__) from e

    def _raise_for_availability(self, response: httpx2.Response) -> None:
        if response.status_code in {401, 403}:
            raise RevenueCatInvalidCredentials()
        if response.status_code in {409, 429} or response.is_server_error:
            raise RevenueCatUnavailable(
                f"status {response.status_code}", retry_after_seconds(response)
            )


client = RevenueCatClient()
