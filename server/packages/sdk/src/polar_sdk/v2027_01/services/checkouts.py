from __future__ import annotations

import builtins
import typing

from polar_sdk.base import (
    AsyncServiceBase,
    RequestTimeout,
    SyncServiceBase,
    parse_response_json,
)
from polar_sdk.v2027_01.errors import (
    CheckoutLocked,
    CheckoutsClientConfirm400Error,
    CheckoutsClientConfirm403Error,
    CheckoutsClientUpdate403Error,
    CheckoutsUpdate403Error,
    ExpiredCheckoutError,
    Forbidden,
    HTTPValidationError,
    InvalidRequestedOrganization,
    InvalidTokenError,
    NotPermitted,
    RateLimitExceeded,
    RequestBodyTooLarge,
    ResourceNotFound,
    Unauthorized,
)
from polar_sdk.v2027_01.inputs import (
    CheckoutConfirmSharedPaymentToken,
    CheckoutConfirmStripe,
    CheckoutProductsCreate,
    CheckoutProductsExternalCreate,
    CheckoutUpdate,
    CheckoutUpdatePublic,
)
from polar_sdk.v2027_01.literals import (
    CheckoutSortProperty,
    CheckoutStatus,
)
from polar_sdk.v2027_01.outputs import (
    Checkout,
    CheckoutPublic,
    CheckoutPublicConfirmed,
    ListResourceCheckout,
)


class CheckoutsSync(SyncServiceBase):
    def list(
        self,
        *,
        organization_id: str | builtins.list[str] | None = None,
        product_id: str | builtins.list[str] | None = None,
        external_product_id: str | builtins.list[str] | None = None,
        customer_id: str | builtins.list[str] | None = None,
        external_customer_id: str | builtins.list[str] | None = None,
        status: CheckoutStatus | builtins.list[CheckoutStatus] | None = None,
        query: str | None = None,
        created_after: str | None = None,
        created_before: str | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[CheckoutSortProperty] | None = ["-created_at"],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceCheckout:
        """
        List checkout sessions.

        **Scopes**: `checkouts:read` `checkouts:write`

        Args:
            organization_id: Filter by organization ID.
            product_id: Filter by product ID.
            external_product_id: Filter by product external ID.
            customer_id: Filter by customer ID.
            external_customer_id: Filter by customer external ID.
            status: Filter by checkout session status.
            query: Filter by customer email.
            created_after: Only include checkout sessions created after this date.
            created_before: Only include checkout sessions created before this date.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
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
            url="/v1/checkouts/",
            path_params={},
            query_params={
                "organization_id": organization_id,
                "product_id": product_id,
                "external_product_id": external_product_id,
                "customer_id": customer_id,
                "external_customer_id": external_customer_id,
                "status": status,
                "query": query,
                "created_after": created_after,
                "created_before": created_before,
                "page": page,
                "limit": limit,
                "sorting": sorting,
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
        return parse_response_json(response, ListResourceCheckout, method_errors)

    def iter_list(
        self,
        *,
        organization_id: str | builtins.list[str] | None = None,
        product_id: str | builtins.list[str] | None = None,
        external_product_id: str | builtins.list[str] | None = None,
        customer_id: str | builtins.list[str] | None = None,
        external_customer_id: str | builtins.list[str] | None = None,
        status: CheckoutStatus | builtins.list[CheckoutStatus] | None = None,
        query: str | None = None,
        created_after: str | None = None,
        created_before: str | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[CheckoutSortProperty] | None = ["-created_at"],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Generator[Checkout, None, None]:
        """
        List checkout sessions.

        **Scopes**: `checkouts:read` `checkouts:write`

        Args:
            organization_id: Filter by organization ID.
            product_id: Filter by product ID.
            external_product_id: Filter by product external ID.
            customer_id: Filter by customer ID.
            external_customer_id: Filter by customer external ID.
            status: Filter by checkout session status.
            query: Filter by customer email.
            created_after: Only include checkout sessions created after this date.
            created_before: Only include checkout sessions created before this date.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            A generator that yields items of type Checkout.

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
        while True:
            response = self.list(
                organization_id=organization_id,
                product_id=product_id,
                external_product_id=external_product_id,
                customer_id=customer_id,
                external_customer_id=external_customer_id,
                status=status,
                query=query,
                created_after=created_after,
                created_before=created_before,
                page=page,
                limit=limit,
                sorting=sorting,
                request_timeout=request_timeout,
                request_access_token=request_access_token,
            )
            yield from response.items
            if page >= response.pagination.max_page:
                break
            page += 1

    @typing.overload
    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CheckoutProductsCreate],
    ) -> Checkout: ...

    @typing.overload
    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CheckoutProductsExternalCreate],
    ) -> Checkout: ...

    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> Checkout:
        """
        Create a checkout session.

        **Scopes**: `checkouts:write`

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/checkouts/",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: Forbidden,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, Checkout, method_errors)

    def get(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> Checkout:
        """
        Get a checkout session by ID.

        **Scopes**: `checkouts:read` `checkouts:write`

        Args:
            id: The checkout session ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            ResourceNotFound: Checkout session not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/checkouts/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: Forbidden,
            404: ResourceNotFound,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, Checkout, method_errors)

    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CheckoutUpdate],
    ) -> Checkout:
        """
        Update a checkout session.

        **Scopes**: `checkouts:write`

        Args:
            id: The checkout session ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            CheckoutsUpdate403Error: The checkout is expired, the customer already has an active subscription, or the organization is not ready to accept payments.
            ResourceNotFound: Checkout session not found.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/checkouts/{id}",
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
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: CheckoutsUpdate403Error,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, Checkout, method_errors)

    def client_get(
        self,
        client_secret: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> CheckoutPublic:
        """
        Get a checkout session by client secret.

        Args:
            client_secret: The checkout session client secret.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            NotPermitted: The organization is not allowed to accept payments.
            ResourceNotFound: Checkout session not found.
            ExpiredCheckoutError: The checkout session is expired.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/checkouts/client/{client_secret}",
            path_params={
                "client_secret": client_secret,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            403: NotPermitted,
            404: ResourceNotFound,
            410: ExpiredCheckoutError,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, CheckoutPublic, method_errors)

    def client_update(
        self,
        client_secret: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CheckoutUpdatePublic],
    ) -> CheckoutPublic:
        """
        Update a checkout session by client secret.

        Args:
            client_secret: The checkout session client secret.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            CheckoutsClientUpdate403Error: The checkout is expired, the customer already has an active subscription, or the organization is not ready to accept payments.
            ResourceNotFound: Checkout session not found.
            CheckoutLocked: The checkout session is being processed.
            ExpiredCheckoutError: The checkout session is expired.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/checkouts/client/{client_secret}",
            path_params={
                "client_secret": client_secret,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            403: CheckoutsClientUpdate403Error,
            404: ResourceNotFound,
            409: CheckoutLocked,
            410: ExpiredCheckoutError,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, CheckoutPublic, method_errors)

    @typing.overload
    def client_confirm(
        self,
        client_secret: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CheckoutConfirmStripe],
    ) -> CheckoutPublicConfirmed: ...

    @typing.overload
    def client_confirm(
        self,
        client_secret: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CheckoutConfirmSharedPaymentToken],
    ) -> CheckoutPublicConfirmed: ...

    def client_confirm(
        self,
        client_secret: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> CheckoutPublicConfirmed:
        """
        Confirm a checkout session by client secret.

        Orders and subscriptions will be processed.

        Args:
            client_secret: The checkout session client secret.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            CheckoutsClientConfirm400Error: The payment failed or the shared payment token was rejected.
            InvalidTokenError: The access token is expired, revoked or invalid.
            CheckoutsClientConfirm403Error: The checkout is expired, the customer already has an active subscription, or the organization is not ready to accept payments.
            ResourceNotFound: Checkout session not found.
            CheckoutLocked: The checkout session is being processed.
            ExpiredCheckoutError: The checkout session is expired.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/checkouts/client/{client_secret}/confirm",
            path_params={
                "client_secret": client_secret,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: CheckoutsClientConfirm400Error,
            401: InvalidTokenError,
            403: CheckoutsClientConfirm403Error,
            404: ResourceNotFound,
            409: CheckoutLocked,
            410: ExpiredCheckoutError,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, CheckoutPublicConfirmed, method_errors)


class CheckoutsAsync(AsyncServiceBase):
    async def list(
        self,
        *,
        organization_id: str | builtins.list[str] | None = None,
        product_id: str | builtins.list[str] | None = None,
        external_product_id: str | builtins.list[str] | None = None,
        customer_id: str | builtins.list[str] | None = None,
        external_customer_id: str | builtins.list[str] | None = None,
        status: CheckoutStatus | builtins.list[CheckoutStatus] | None = None,
        query: str | None = None,
        created_after: str | None = None,
        created_before: str | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[CheckoutSortProperty] | None = ["-created_at"],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceCheckout:
        """
        List checkout sessions.

        **Scopes**: `checkouts:read` `checkouts:write`

        Args:
            organization_id: Filter by organization ID.
            product_id: Filter by product ID.
            external_product_id: Filter by product external ID.
            customer_id: Filter by customer ID.
            external_customer_id: Filter by customer external ID.
            status: Filter by checkout session status.
            query: Filter by customer email.
            created_after: Only include checkout sessions created after this date.
            created_before: Only include checkout sessions created before this date.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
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
            url="/v1/checkouts/",
            path_params={},
            query_params={
                "organization_id": organization_id,
                "product_id": product_id,
                "external_product_id": external_product_id,
                "customer_id": customer_id,
                "external_customer_id": external_customer_id,
                "status": status,
                "query": query,
                "created_after": created_after,
                "created_before": created_before,
                "page": page,
                "limit": limit,
                "sorting": sorting,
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
        return parse_response_json(response, ListResourceCheckout, method_errors)

    async def iter_list(
        self,
        *,
        organization_id: str | builtins.list[str] | None = None,
        product_id: str | builtins.list[str] | None = None,
        external_product_id: str | builtins.list[str] | None = None,
        customer_id: str | builtins.list[str] | None = None,
        external_customer_id: str | builtins.list[str] | None = None,
        status: CheckoutStatus | builtins.list[CheckoutStatus] | None = None,
        query: str | None = None,
        created_after: str | None = None,
        created_before: str | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[CheckoutSortProperty] | None = ["-created_at"],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.AsyncGenerator[Checkout, None]:
        """
        List checkout sessions.

        **Scopes**: `checkouts:read` `checkouts:write`

        Args:
            organization_id: Filter by organization ID.
            product_id: Filter by product ID.
            external_product_id: Filter by product external ID.
            customer_id: Filter by customer ID.
            external_customer_id: Filter by customer external ID.
            status: Filter by checkout session status.
            query: Filter by customer email.
            created_after: Only include checkout sessions created after this date.
            created_before: Only include checkout sessions created before this date.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            An async generator that yields items of type Checkout.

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
        while True:
            response = await self.list(
                organization_id=organization_id,
                product_id=product_id,
                external_product_id=external_product_id,
                customer_id=customer_id,
                external_customer_id=external_customer_id,
                status=status,
                query=query,
                created_after=created_after,
                created_before=created_before,
                page=page,
                limit=limit,
                sorting=sorting,
                request_timeout=request_timeout,
                request_access_token=request_access_token,
            )
            for item in response.items:
                yield item
            if page >= response.pagination.max_page:
                break
            page += 1

    @typing.overload
    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CheckoutProductsCreate],
    ) -> Checkout: ...

    @typing.overload
    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CheckoutProductsExternalCreate],
    ) -> Checkout: ...

    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> Checkout:
        """
        Create a checkout session.

        **Scopes**: `checkouts:write`

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/checkouts/",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: Forbidden,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, Checkout, method_errors)

    async def get(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> Checkout:
        """
        Get a checkout session by ID.

        **Scopes**: `checkouts:read` `checkouts:write`

        Args:
            id: The checkout session ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            ResourceNotFound: Checkout session not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/checkouts/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: Forbidden,
            404: ResourceNotFound,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, Checkout, method_errors)

    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CheckoutUpdate],
    ) -> Checkout:
        """
        Update a checkout session.

        **Scopes**: `checkouts:write`

        Args:
            id: The checkout session ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            CheckoutsUpdate403Error: The checkout is expired, the customer already has an active subscription, or the organization is not ready to accept payments.
            ResourceNotFound: Checkout session not found.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/checkouts/{id}",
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
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: CheckoutsUpdate403Error,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, Checkout, method_errors)

    async def client_get(
        self,
        client_secret: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> CheckoutPublic:
        """
        Get a checkout session by client secret.

        Args:
            client_secret: The checkout session client secret.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            NotPermitted: The organization is not allowed to accept payments.
            ResourceNotFound: Checkout session not found.
            ExpiredCheckoutError: The checkout session is expired.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/checkouts/client/{client_secret}",
            path_params={
                "client_secret": client_secret,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            403: NotPermitted,
            404: ResourceNotFound,
            410: ExpiredCheckoutError,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, CheckoutPublic, method_errors)

    async def client_update(
        self,
        client_secret: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CheckoutUpdatePublic],
    ) -> CheckoutPublic:
        """
        Update a checkout session by client secret.

        Args:
            client_secret: The checkout session client secret.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            CheckoutsClientUpdate403Error: The checkout is expired, the customer already has an active subscription, or the organization is not ready to accept payments.
            ResourceNotFound: Checkout session not found.
            CheckoutLocked: The checkout session is being processed.
            ExpiredCheckoutError: The checkout session is expired.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/checkouts/client/{client_secret}",
            path_params={
                "client_secret": client_secret,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            403: CheckoutsClientUpdate403Error,
            404: ResourceNotFound,
            409: CheckoutLocked,
            410: ExpiredCheckoutError,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, CheckoutPublic, method_errors)

    @typing.overload
    async def client_confirm(
        self,
        client_secret: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CheckoutConfirmStripe],
    ) -> CheckoutPublicConfirmed: ...

    @typing.overload
    async def client_confirm(
        self,
        client_secret: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CheckoutConfirmSharedPaymentToken],
    ) -> CheckoutPublicConfirmed: ...

    async def client_confirm(
        self,
        client_secret: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> CheckoutPublicConfirmed:
        """
        Confirm a checkout session by client secret.

        Orders and subscriptions will be processed.

        Args:
            client_secret: The checkout session client secret.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            CheckoutsClientConfirm400Error: The payment failed or the shared payment token was rejected.
            InvalidTokenError: The access token is expired, revoked or invalid.
            CheckoutsClientConfirm403Error: The checkout is expired, the customer already has an active subscription, or the organization is not ready to accept payments.
            ResourceNotFound: Checkout session not found.
            CheckoutLocked: The checkout session is being processed.
            ExpiredCheckoutError: The checkout session is expired.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/checkouts/client/{client_secret}/confirm",
            path_params={
                "client_secret": client_secret,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: CheckoutsClientConfirm400Error,
            401: InvalidTokenError,
            403: CheckoutsClientConfirm403Error,
            404: ResourceNotFound,
            409: CheckoutLocked,
            410: ExpiredCheckoutError,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, CheckoutPublicConfirmed, method_errors)
