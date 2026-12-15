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
    BadRequest,
    HTTPValidationError,
    InsufficientScopeError,
    NotPermitted,
    RateLimitExceeded,
    RequestBodyTooLarge,
    ResourceNotFound,
    RotateNotPermitted,
    Unauthorized,
)
from polar_sdk.v2027_01.inputs import (
    LicenseKeyActivate,
    LicenseKeyDeactivate,
    LicenseKeyValidate,
)
from polar_sdk.v2027_01.outputs import (
    LicenseKeyActivationCreated,
    LicenseKeyRead,
    LicenseKeyWithActivations,
    ListResourceLicenseKeyRead,
    RotatedLicenseKey,
    ValidatedLicenseKey,
)


class LicenseKeysSync(SyncServiceBase):
    def list(
        self,
        *,
        benefit_id: str | None = None,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceLicenseKeyRead:
        """
        **Scopes**: `customer_portal:read` `customer_portal:write`

        Args:
            benefit_id: Filter by a specific benefit
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: License key not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/license-keys/",
            path_params={},
            query_params={
                "benefit_id": benefit_id,
                "page": page,
                "limit": limit,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            401: Unauthorized,
            403: InsufficientScopeError,
            404: ResourceNotFound,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, ListResourceLicenseKeyRead, method_errors)

    def iter_list(
        self,
        *,
        benefit_id: str | None = None,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Generator[LicenseKeyRead, None, None]:
        """
        **Scopes**: `customer_portal:read` `customer_portal:write`

        Args:
            benefit_id: Filter by a specific benefit
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            A generator that yields items of type LicenseKeyRead.

        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: License key not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = self.list(
                benefit_id=benefit_id,
                page=page,
                limit=limit,
                request_timeout=request_timeout,
                request_access_token=request_access_token,
            )
            yield from response.items
            if page >= response.pagination.max_page:
                break
            page += 1

    def get(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> LicenseKeyWithActivations:
        """
        Get a license key.

        **Scopes**: `customer_portal:read` `customer_portal:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: License key not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/license-keys/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            401: Unauthorized,
            403: InsufficientScopeError,
            404: ResourceNotFound,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, LicenseKeyWithActivations, method_errors)

    def rotate(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> RotatedLicenseKey:
        """
        Rotate a license key.

        Generates a new key string for the same license key record. The previous
        key string immediately stops validating. Status, usage, limits, expiry,
        and activations are preserved.

        **Scopes**: `customer_portal:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            RotateNotPermitted: License key cannot be rotated in its current status. Allowed statuses: disabled, granted.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: License key not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/customer-portal/license-keys/{id}/rotate",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: RotateNotPermitted,
            401: Unauthorized,
            403: InsufficientScopeError,
            404: ResourceNotFound,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, RotatedLicenseKey, method_errors)

    def validate(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[LicenseKeyValidate],
    ) -> ValidatedLicenseKey:
        """
        Validate a license key.

        > This endpoint doesn't require authentication and can be safely used on a public
        > client, like a desktop application or a mobile app.
        > If you plan to validate a license key on a server, use the `/v1/license-keys/validate`
        > endpoint instead.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            BadRequest: The requested usage increment exceeds the license key's remaining usage allowance.
            ResourceNotFound: License key not found, revoked, disabled, or expired, or the supplied activation is missing or does not match, or the conditions, benefit, or customer do not match.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/customer-portal/license-keys/validate",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: BadRequest,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, ValidatedLicenseKey, method_errors)

    def activate(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[LicenseKeyActivate],
    ) -> LicenseKeyActivationCreated:
        """
        Activate a license key instance.

        > This endpoint doesn't require authentication and can be safely used on a public
        > client, like a desktop application or a mobile app.
        > If you plan to validate a license key on a server, use the `/v1/license-keys/activate`
        > endpoint instead.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            NotPermitted: License key is revoked, disabled, or expired, does not support activations, or has reached its activation limit. Use /validate for licenses without activations.
            ResourceNotFound: License key not found.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/customer-portal/license-keys/activate",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            403: NotPermitted,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, LicenseKeyActivationCreated, method_errors)

    def deactivate(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[LicenseKeyDeactivate],
    ) -> None:
        """
        Deactivate a license key instance.

        > This endpoint doesn't require authentication and can be safely used on a public
        > client, like a desktop application or a mobile app.
        > If you plan to validate a license key on a server, use the `/v1/license-keys/deactivate`
        > endpoint instead.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            ResourceNotFound: License key or activation not found, or activation does not belong to the license key.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/customer-portal/license-keys/deactivate",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_none(response, method_errors)


class LicenseKeysAsync(AsyncServiceBase):
    async def list(
        self,
        *,
        benefit_id: str | None = None,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceLicenseKeyRead:
        """
        **Scopes**: `customer_portal:read` `customer_portal:write`

        Args:
            benefit_id: Filter by a specific benefit
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: License key not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/license-keys/",
            path_params={},
            query_params={
                "benefit_id": benefit_id,
                "page": page,
                "limit": limit,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            401: Unauthorized,
            403: InsufficientScopeError,
            404: ResourceNotFound,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, ListResourceLicenseKeyRead, method_errors)

    async def iter_list(
        self,
        *,
        benefit_id: str | None = None,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.AsyncGenerator[LicenseKeyRead, None]:
        """
        **Scopes**: `customer_portal:read` `customer_portal:write`

        Args:
            benefit_id: Filter by a specific benefit
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            An async generator that yields items of type LicenseKeyRead.

        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: License key not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = await self.list(
                benefit_id=benefit_id,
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

    async def get(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> LicenseKeyWithActivations:
        """
        Get a license key.

        **Scopes**: `customer_portal:read` `customer_portal:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: License key not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/license-keys/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            401: Unauthorized,
            403: InsufficientScopeError,
            404: ResourceNotFound,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, LicenseKeyWithActivations, method_errors)

    async def rotate(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> RotatedLicenseKey:
        """
        Rotate a license key.

        Generates a new key string for the same license key record. The previous
        key string immediately stops validating. Status, usage, limits, expiry,
        and activations are preserved.

        **Scopes**: `customer_portal:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            RotateNotPermitted: License key cannot be rotated in its current status. Allowed statuses: disabled, granted.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: License key not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/customer-portal/license-keys/{id}/rotate",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: RotateNotPermitted,
            401: Unauthorized,
            403: InsufficientScopeError,
            404: ResourceNotFound,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, RotatedLicenseKey, method_errors)

    async def validate(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[LicenseKeyValidate],
    ) -> ValidatedLicenseKey:
        """
        Validate a license key.

        > This endpoint doesn't require authentication and can be safely used on a public
        > client, like a desktop application or a mobile app.
        > If you plan to validate a license key on a server, use the `/v1/license-keys/validate`
        > endpoint instead.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            BadRequest: The requested usage increment exceeds the license key's remaining usage allowance.
            ResourceNotFound: License key not found, revoked, disabled, or expired, or the supplied activation is missing or does not match, or the conditions, benefit, or customer do not match.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/customer-portal/license-keys/validate",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: BadRequest,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, ValidatedLicenseKey, method_errors)

    async def activate(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[LicenseKeyActivate],
    ) -> LicenseKeyActivationCreated:
        """
        Activate a license key instance.

        > This endpoint doesn't require authentication and can be safely used on a public
        > client, like a desktop application or a mobile app.
        > If you plan to validate a license key on a server, use the `/v1/license-keys/activate`
        > endpoint instead.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            NotPermitted: License key is revoked, disabled, or expired, does not support activations, or has reached its activation limit. Use /validate for licenses without activations.
            ResourceNotFound: License key not found.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/customer-portal/license-keys/activate",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            403: NotPermitted,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, LicenseKeyActivationCreated, method_errors)

    async def deactivate(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[LicenseKeyDeactivate],
    ) -> None:
        """
        Deactivate a license key instance.

        > This endpoint doesn't require authentication and can be safely used on a public
        > client, like a desktop application or a mobile app.
        > If you plan to validate a license key on a server, use the `/v1/license-keys/deactivate`
        > endpoint instead.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            ResourceNotFound: License key or activation not found, or activation does not belong to the license key.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/customer-portal/license-keys/deactivate",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_none(response, method_errors)
