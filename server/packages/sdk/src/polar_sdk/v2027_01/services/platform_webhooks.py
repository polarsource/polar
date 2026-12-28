from __future__ import annotations

import typing

from polar_sdk.base import (
    AsyncServiceBase,
    RequestTimeout,
    SyncServiceBase,
    parse_response_json,
    parse_response_none,
)
from polar_sdk.v2027_01.errors import (
    HTTPValidationError,
    ResourceNotFound,
)
from polar_sdk.v2027_01.inputs import (
    PlatformWebhookEndpointCreate,
    PlatformWebhookEndpointUpdate,
)
from polar_sdk.v2027_01.literals import (
    WebhookEventType,
)
from polar_sdk.v2027_01.outputs import (
    ListResourcePlatformWebhookEndpoint,
    ListResourceWebhookDelivery,
    PlatformWebhookEndpoint,
    PlatformWebhookEndpointWithSecret,
    WebhookDelivery,
)


class PlatformWebhooksSync(SyncServiceBase):
    def list_endpoints(
        self,
        *,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourcePlatformWebhookEndpoint:
        """
        List webhook endpoints owned by the platform.

        **Scopes**: `platform:webhooks:read` `platform:webhooks:write`

        Args:
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/platforms/webhooks/endpoints",
            path_params={},
            query_params={
                "page": page,
                "limit": limit,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            422: HTTPValidationError,
        }
        return parse_response_json(
            response, ListResourcePlatformWebhookEndpoint, method_errors
        )

    def iter_list_endpoints(
        self,
        *,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Generator[PlatformWebhookEndpoint, None, None]:
        """
        List webhook endpoints owned by the platform.

        **Scopes**: `platform:webhooks:read` `platform:webhooks:write`

        Args:
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            A generator that yields items of type PlatformWebhookEndpoint.

        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = self.list_endpoints(
                page=page,
                limit=limit,
                request_timeout=request_timeout,
                request_access_token=request_access_token,
            )
            yield from response.items
            if page >= response.pagination.max_page:
                break
            page += 1

    def create_endpoint(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[PlatformWebhookEndpointCreate],
    ) -> PlatformWebhookEndpointWithSecret:
        """
        Subscribe to events from all organizations managed by this platform.

        Save the signing secret. You can only retrieve it when creating the endpoint or rotating the secret.

        **Scopes**: `platform:webhooks:write`

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/platforms/webhooks/endpoints",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            422: HTTPValidationError,
        }
        return parse_response_json(
            response, PlatformWebhookEndpointWithSecret, method_errors
        )

    def get_endpoint(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> PlatformWebhookEndpoint:
        """
        Get a platform webhook endpoint by ID.

        **Scopes**: `platform:webhooks:read` `platform:webhooks:write`

        Args:
            id: The webhook endpoint ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Webhook endpoint not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/platforms/webhooks/endpoints/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, PlatformWebhookEndpoint, method_errors)

    def delete_endpoint(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> None:
        """
        Delete a platform webhook endpoint.

        **Scopes**: `platform:webhooks:write`

        Args:
            id: The webhook endpoint ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Webhook endpoint not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="DELETE",
            url="/v1/platforms/webhooks/endpoints/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_none(response, method_errors)

    def update_endpoint(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[PlatformWebhookEndpointUpdate],
    ) -> PlatformWebhookEndpoint:
        """
        Update a platform webhook endpoint.

        **Scopes**: `platform:webhooks:write`

        Args:
            id: The webhook endpoint ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            ResourceNotFound: Webhook endpoint not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/platforms/webhooks/endpoints/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, PlatformWebhookEndpoint, method_errors)

    def reset_endpoint_secret(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> PlatformWebhookEndpointWithSecret:
        """
        Rotate the signing secret for a platform webhook endpoint.

        **Scopes**: `platform:webhooks:write`

        Args:
            id: The webhook endpoint ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Webhook endpoint not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/platforms/webhooks/endpoints/{id}/secret",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(
            response, PlatformWebhookEndpointWithSecret, method_errors
        )

    def list_deliveries(
        self,
        *,
        endpoint_id: str | list[str] | None = None,
        start_timestamp: str | None = None,
        end_timestamp: str | None = None,
        succeeded: bool | None = None,
        query: str | None = None,
        http_code_class: typing.Literal["2xx", "3xx", "4xx", "5xx"] | None = None,
        event_type: WebhookEventType | list[WebhookEventType] | None = None,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceWebhookDelivery:
        """
        List delivery attempts to platform-owned endpoints.

        **Scopes**: `platform:webhooks:read` `platform:webhooks:write`

        Args:
            endpoint_id: Filter by webhook endpoint ID.
            start_timestamp: Filter deliveries after this timestamp.
            end_timestamp: Filter deliveries before this timestamp.
            succeeded: Filter by delivery success status.
            query: Query to filter webhook deliveries.
            http_code_class: Filter by HTTP response code class (2xx, 3xx, 4xx, 5xx).
            event_type: Filter by webhook event type.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/platforms/webhooks/deliveries",
            path_params={},
            query_params={
                "endpoint_id": endpoint_id,
                "start_timestamp": start_timestamp,
                "end_timestamp": end_timestamp,
                "succeeded": succeeded,
                "query": query,
                "http_code_class": http_code_class,
                "event_type": event_type,
                "page": page,
                "limit": limit,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            422: HTTPValidationError,
        }
        return parse_response_json(response, ListResourceWebhookDelivery, method_errors)

    def iter_list_deliveries(
        self,
        *,
        endpoint_id: str | list[str] | None = None,
        start_timestamp: str | None = None,
        end_timestamp: str | None = None,
        succeeded: bool | None = None,
        query: str | None = None,
        http_code_class: typing.Literal["2xx", "3xx", "4xx", "5xx"] | None = None,
        event_type: WebhookEventType | list[WebhookEventType] | None = None,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Generator[WebhookDelivery, None, None]:
        """
        List delivery attempts to platform-owned endpoints.

        **Scopes**: `platform:webhooks:read` `platform:webhooks:write`

        Args:
            endpoint_id: Filter by webhook endpoint ID.
            start_timestamp: Filter deliveries after this timestamp.
            end_timestamp: Filter deliveries before this timestamp.
            succeeded: Filter by delivery success status.
            query: Query to filter webhook deliveries.
            http_code_class: Filter by HTTP response code class (2xx, 3xx, 4xx, 5xx).
            event_type: Filter by webhook event type.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            A generator that yields items of type WebhookDelivery.

        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = self.list_deliveries(
                endpoint_id=endpoint_id,
                start_timestamp=start_timestamp,
                end_timestamp=end_timestamp,
                succeeded=succeeded,
                query=query,
                http_code_class=http_code_class,
                event_type=event_type,
                page=page,
                limit=limit,
                request_timeout=request_timeout,
                request_access_token=request_access_token,
            )
            yield from response.items
            if page >= response.pagination.max_page:
                break
            page += 1

    def redeliver_event(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Any:
        """
        Schedule a platform webhook event for redelivery.

        **Scopes**: `platform:webhooks:write`

        Args:
            id: The webhook event ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Not Found
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/platforms/webhooks/events/{id}/redeliver",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, typing.Any, method_errors)


class PlatformWebhooksAsync(AsyncServiceBase):
    async def list_endpoints(
        self,
        *,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourcePlatformWebhookEndpoint:
        """
        List webhook endpoints owned by the platform.

        **Scopes**: `platform:webhooks:read` `platform:webhooks:write`

        Args:
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/platforms/webhooks/endpoints",
            path_params={},
            query_params={
                "page": page,
                "limit": limit,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            422: HTTPValidationError,
        }
        return parse_response_json(
            response, ListResourcePlatformWebhookEndpoint, method_errors
        )

    async def iter_list_endpoints(
        self,
        *,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.AsyncGenerator[PlatformWebhookEndpoint, None]:
        """
        List webhook endpoints owned by the platform.

        **Scopes**: `platform:webhooks:read` `platform:webhooks:write`

        Args:
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            An async generator that yields items of type PlatformWebhookEndpoint.

        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = await self.list_endpoints(
                page=page,
                limit=limit,
                request_timeout=request_timeout,
                request_access_token=request_access_token,
            )
            for item in response.items:
                yield item
            if page >= response.pagination.max_page:
                break
            page += 1

    async def create_endpoint(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[PlatformWebhookEndpointCreate],
    ) -> PlatformWebhookEndpointWithSecret:
        """
        Subscribe to events from all organizations managed by this platform.

        Save the signing secret. You can only retrieve it when creating the endpoint or rotating the secret.

        **Scopes**: `platform:webhooks:write`

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/platforms/webhooks/endpoints",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            422: HTTPValidationError,
        }
        return parse_response_json(
            response, PlatformWebhookEndpointWithSecret, method_errors
        )

    async def get_endpoint(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> PlatformWebhookEndpoint:
        """
        Get a platform webhook endpoint by ID.

        **Scopes**: `platform:webhooks:read` `platform:webhooks:write`

        Args:
            id: The webhook endpoint ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Webhook endpoint not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/platforms/webhooks/endpoints/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, PlatformWebhookEndpoint, method_errors)

    async def delete_endpoint(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> None:
        """
        Delete a platform webhook endpoint.

        **Scopes**: `platform:webhooks:write`

        Args:
            id: The webhook endpoint ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Webhook endpoint not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="DELETE",
            url="/v1/platforms/webhooks/endpoints/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_none(response, method_errors)

    async def update_endpoint(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[PlatformWebhookEndpointUpdate],
    ) -> PlatformWebhookEndpoint:
        """
        Update a platform webhook endpoint.

        **Scopes**: `platform:webhooks:write`

        Args:
            id: The webhook endpoint ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            ResourceNotFound: Webhook endpoint not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/platforms/webhooks/endpoints/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, PlatformWebhookEndpoint, method_errors)

    async def reset_endpoint_secret(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> PlatformWebhookEndpointWithSecret:
        """
        Rotate the signing secret for a platform webhook endpoint.

        **Scopes**: `platform:webhooks:write`

        Args:
            id: The webhook endpoint ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Webhook endpoint not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/platforms/webhooks/endpoints/{id}/secret",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(
            response, PlatformWebhookEndpointWithSecret, method_errors
        )

    async def list_deliveries(
        self,
        *,
        endpoint_id: str | list[str] | None = None,
        start_timestamp: str | None = None,
        end_timestamp: str | None = None,
        succeeded: bool | None = None,
        query: str | None = None,
        http_code_class: typing.Literal["2xx", "3xx", "4xx", "5xx"] | None = None,
        event_type: WebhookEventType | list[WebhookEventType] | None = None,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceWebhookDelivery:
        """
        List delivery attempts to platform-owned endpoints.

        **Scopes**: `platform:webhooks:read` `platform:webhooks:write`

        Args:
            endpoint_id: Filter by webhook endpoint ID.
            start_timestamp: Filter deliveries after this timestamp.
            end_timestamp: Filter deliveries before this timestamp.
            succeeded: Filter by delivery success status.
            query: Query to filter webhook deliveries.
            http_code_class: Filter by HTTP response code class (2xx, 3xx, 4xx, 5xx).
            event_type: Filter by webhook event type.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/platforms/webhooks/deliveries",
            path_params={},
            query_params={
                "endpoint_id": endpoint_id,
                "start_timestamp": start_timestamp,
                "end_timestamp": end_timestamp,
                "succeeded": succeeded,
                "query": query,
                "http_code_class": http_code_class,
                "event_type": event_type,
                "page": page,
                "limit": limit,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            422: HTTPValidationError,
        }
        return parse_response_json(response, ListResourceWebhookDelivery, method_errors)

    async def iter_list_deliveries(
        self,
        *,
        endpoint_id: str | list[str] | None = None,
        start_timestamp: str | None = None,
        end_timestamp: str | None = None,
        succeeded: bool | None = None,
        query: str | None = None,
        http_code_class: typing.Literal["2xx", "3xx", "4xx", "5xx"] | None = None,
        event_type: WebhookEventType | list[WebhookEventType] | None = None,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.AsyncGenerator[WebhookDelivery, None]:
        """
        List delivery attempts to platform-owned endpoints.

        **Scopes**: `platform:webhooks:read` `platform:webhooks:write`

        Args:
            endpoint_id: Filter by webhook endpoint ID.
            start_timestamp: Filter deliveries after this timestamp.
            end_timestamp: Filter deliveries before this timestamp.
            succeeded: Filter by delivery success status.
            query: Query to filter webhook deliveries.
            http_code_class: Filter by HTTP response code class (2xx, 3xx, 4xx, 5xx).
            event_type: Filter by webhook event type.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            An async generator that yields items of type WebhookDelivery.

        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = await self.list_deliveries(
                endpoint_id=endpoint_id,
                start_timestamp=start_timestamp,
                end_timestamp=end_timestamp,
                succeeded=succeeded,
                query=query,
                http_code_class=http_code_class,
                event_type=event_type,
                page=page,
                limit=limit,
                request_timeout=request_timeout,
                request_access_token=request_access_token,
            )
            for item in response.items:
                yield item
            if page >= response.pagination.max_page:
                break
            page += 1

    async def redeliver_event(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Any:
        """
        Schedule a platform webhook event for redelivery.

        **Scopes**: `platform:webhooks:write`

        Args:
            id: The webhook event ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Not Found
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/platforms/webhooks/events/{id}/redeliver",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, typing.Any, method_errors)
