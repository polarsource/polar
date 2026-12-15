from __future__ import annotations

from polar_sdk.base import (
    AsyncServiceBase,
    RequestTimeout,
    SyncServiceBase,
    parse_response_json,
)
from polar_sdk.v2027_01.errors import (
    Forbidden,
    HTTPValidationError,
    InvalidRequestedOrganization,
    RateLimitExceeded,
    Unauthorized,
)
from polar_sdk.v2027_01.literals import (
    ProductBillingType,
    TimeInterval,
    Timezone,
)
from polar_sdk.v2027_01.outputs import (
    MetricsLimits,
    MetricsResponse,
)


class MetricsSync(SyncServiceBase):
    def get(
        self,
        *,
        start_date: str,
        end_date: str,
        timezone: Timezone = "UTC",
        interval: TimeInterval,
        organization_id: str | list[str] | None = None,
        product_id: str | list[str] | None = None,
        external_product_id: str | list[str] | None = None,
        billing_type: ProductBillingType | list[ProductBillingType] | None = None,
        customer_id: str | list[str] | None = None,
        metrics: list[str] | None = None,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> MetricsResponse:
        """
        Get metrics about your orders and subscriptions.

        Currency values are output in cents.

        **Scopes**: `metrics:read`

        Args:
            start_date: Start date.
            end_date: End date.
            timezone: Timezone to use for the timestamps. Default is UTC.
            interval: Interval between two timestamps.
            organization_id: Filter by organization ID.
            product_id: Filter by product ID.
            external_product_id: Filter by product external ID.
            billing_type: Filter by billing type. `recurring` will filter data corresponding to subscriptions creations or renewals. `one_time` will filter data corresponding to one-time purchases.
            customer_id: Filter by customer ID.
            metrics: List of metric slugs to focus on. When provided, only the queries needed for these metrics will be executed, improving performance. If not provided, all metrics are returned.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/metrics/",
            path_params={},
            query_params={
                "start_date": start_date,
                "end_date": end_date,
                "timezone": timezone,
                "interval": interval,
                "organization_id": organization_id,
                "product_id": product_id,
                "external_product_id": external_product_id,
                "billing_type": billing_type,
                "customer_id": customer_id,
                "metrics": metrics,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: Forbidden,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, MetricsResponse, method_errors)

    def limits(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> MetricsLimits:
        """
        Get the interval limits for the metrics endpoint.

        **Scopes**: `metrics:read`

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/metrics/limits",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: Forbidden,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, MetricsLimits, method_errors)


class MetricsAsync(AsyncServiceBase):
    async def get(
        self,
        *,
        start_date: str,
        end_date: str,
        timezone: Timezone = "UTC",
        interval: TimeInterval,
        organization_id: str | list[str] | None = None,
        product_id: str | list[str] | None = None,
        external_product_id: str | list[str] | None = None,
        billing_type: ProductBillingType | list[ProductBillingType] | None = None,
        customer_id: str | list[str] | None = None,
        metrics: list[str] | None = None,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> MetricsResponse:
        """
        Get metrics about your orders and subscriptions.

        Currency values are output in cents.

        **Scopes**: `metrics:read`

        Args:
            start_date: Start date.
            end_date: End date.
            timezone: Timezone to use for the timestamps. Default is UTC.
            interval: Interval between two timestamps.
            organization_id: Filter by organization ID.
            product_id: Filter by product ID.
            external_product_id: Filter by product external ID.
            billing_type: Filter by billing type. `recurring` will filter data corresponding to subscriptions creations or renewals. `one_time` will filter data corresponding to one-time purchases.
            customer_id: Filter by customer ID.
            metrics: List of metric slugs to focus on. When provided, only the queries needed for these metrics will be executed, improving performance. If not provided, all metrics are returned.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/metrics/",
            path_params={},
            query_params={
                "start_date": start_date,
                "end_date": end_date,
                "timezone": timezone,
                "interval": interval,
                "organization_id": organization_id,
                "product_id": product_id,
                "external_product_id": external_product_id,
                "billing_type": billing_type,
                "customer_id": customer_id,
                "metrics": metrics,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: Forbidden,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, MetricsResponse, method_errors)

    async def limits(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> MetricsLimits:
        """
        Get the interval limits for the metrics endpoint.

        **Scopes**: `metrics:read`

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/metrics/limits",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: Forbidden,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, MetricsLimits, method_errors)
