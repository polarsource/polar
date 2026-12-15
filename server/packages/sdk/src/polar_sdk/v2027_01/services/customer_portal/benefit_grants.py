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
    CustomerPortalBenefitGrantsUpdate403Error,
    HTTPValidationError,
    InsufficientScopeError,
    RateLimitExceeded,
    RequestBodyTooLarge,
    ResourceNotFound,
    Unauthorized,
)
from polar_sdk.v2027_01.inputs import (
    CustomerBenefitGrantCustomUpdate,
    CustomerBenefitGrantDiscordUpdate,
    CustomerBenefitGrantDownloadablesUpdate,
    CustomerBenefitGrantFeatureFlagUpdate,
    CustomerBenefitGrantGitHubRepositoryUpdate,
    CustomerBenefitGrantLicenseKeysUpdate,
    CustomerBenefitGrantMeterCreditUpdate,
    CustomerBenefitGrantSlackSharedChannelUpdate,
)
from polar_sdk.v2027_01.literals import (
    BenefitType,
    CustomerBenefitGrantSortProperty,
)
from polar_sdk.v2027_01.outputs import (
    CustomerBenefitGrant,
    ListResourceCustomerBenefitGrant,
)


class BenefitGrantsSync(SyncServiceBase):
    def list(
        self,
        *,
        query: str | None = None,
        type: BenefitType | builtins.list[BenefitType] | None = None,
        benefit_id: str | builtins.list[str] | None = None,
        checkout_id: str | builtins.list[str] | None = None,
        order_id: str | builtins.list[str] | None = None,
        subscription_id: str | builtins.list[str] | None = None,
        member_id: str | builtins.list[str] | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[CustomerBenefitGrantSortProperty] | None = [
            "product_benefit",
            "-granted_at",
        ],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceCustomerBenefitGrant:
        """
        List benefits grants of the authenticated customer.

        **Scopes**: `customer_portal:read` `customer_portal:write`

        Args:
            query: Filter by benefit description.
            type: Filter by benefit type.
            benefit_id: Filter by benefit ID.
            checkout_id: Filter by checkout ID.
            order_id: Filter by order ID.
            subscription_id: Filter by subscription ID.
            member_id: Filter by member ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/benefit-grants/",
            path_params={},
            query_params={
                "query": query,
                "type": type,
                "benefit_id": benefit_id,
                "checkout_id": checkout_id,
                "order_id": order_id,
                "subscription_id": subscription_id,
                "member_id": member_id,
                "page": page,
                "limit": limit,
                "sorting": sorting,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            401: Unauthorized,
            403: InsufficientScopeError,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(
            response, ListResourceCustomerBenefitGrant, method_errors
        )

    def iter_list(
        self,
        *,
        query: str | None = None,
        type: BenefitType | builtins.list[BenefitType] | None = None,
        benefit_id: str | builtins.list[str] | None = None,
        checkout_id: str | builtins.list[str] | None = None,
        order_id: str | builtins.list[str] | None = None,
        subscription_id: str | builtins.list[str] | None = None,
        member_id: str | builtins.list[str] | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[CustomerBenefitGrantSortProperty] | None = [
            "product_benefit",
            "-granted_at",
        ],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Generator[CustomerBenefitGrant, None, None]:
        """
        List benefits grants of the authenticated customer.

        **Scopes**: `customer_portal:read` `customer_portal:write`

        Args:
            query: Filter by benefit description.
            type: Filter by benefit type.
            benefit_id: Filter by benefit ID.
            checkout_id: Filter by checkout ID.
            order_id: Filter by order ID.
            subscription_id: Filter by subscription ID.
            member_id: Filter by member ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            A generator that yields items of type CustomerBenefitGrant.

        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = self.list(
                query=query,
                type=type,
                benefit_id=benefit_id,
                checkout_id=checkout_id,
                order_id=order_id,
                subscription_id=subscription_id,
                member_id=member_id,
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

    def get(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> CustomerBenefitGrant:
        """
        Get a benefit grant by ID for the authenticated customer.

        **Scopes**: `customer_portal:read` `customer_portal:write`

        Args:
            id: The benefit grant ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: Benefit grant not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/benefit-grants/{id}",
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
        return parse_response_json(response, CustomerBenefitGrant, method_errors)

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantDiscordUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantGitHubRepositoryUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantDownloadablesUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantLicenseKeysUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantCustomUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantMeterCreditUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantFeatureFlagUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantSlackSharedChannelUpdate],
    ) -> CustomerBenefitGrant: ...

    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> CustomerBenefitGrant:
        """
        Update a benefit grant for the authenticated customer.

        **Scopes**: `customer_portal:write`

        Args:
            id: The benefit grant ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            CustomerPortalBenefitGrantsUpdate403Error: The benefit grant is revoked and cannot be updated.
            ResourceNotFound: Benefit grant not found.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/customer-portal/benefit-grants/{id}",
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
            401: Unauthorized,
            403: CustomerPortalBenefitGrantsUpdate403Error,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, CustomerBenefitGrant, method_errors)


class BenefitGrantsAsync(AsyncServiceBase):
    async def list(
        self,
        *,
        query: str | None = None,
        type: BenefitType | builtins.list[BenefitType] | None = None,
        benefit_id: str | builtins.list[str] | None = None,
        checkout_id: str | builtins.list[str] | None = None,
        order_id: str | builtins.list[str] | None = None,
        subscription_id: str | builtins.list[str] | None = None,
        member_id: str | builtins.list[str] | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[CustomerBenefitGrantSortProperty] | None = [
            "product_benefit",
            "-granted_at",
        ],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceCustomerBenefitGrant:
        """
        List benefits grants of the authenticated customer.

        **Scopes**: `customer_portal:read` `customer_portal:write`

        Args:
            query: Filter by benefit description.
            type: Filter by benefit type.
            benefit_id: Filter by benefit ID.
            checkout_id: Filter by checkout ID.
            order_id: Filter by order ID.
            subscription_id: Filter by subscription ID.
            member_id: Filter by member ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/benefit-grants/",
            path_params={},
            query_params={
                "query": query,
                "type": type,
                "benefit_id": benefit_id,
                "checkout_id": checkout_id,
                "order_id": order_id,
                "subscription_id": subscription_id,
                "member_id": member_id,
                "page": page,
                "limit": limit,
                "sorting": sorting,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            401: Unauthorized,
            403: InsufficientScopeError,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(
            response, ListResourceCustomerBenefitGrant, method_errors
        )

    async def iter_list(
        self,
        *,
        query: str | None = None,
        type: BenefitType | builtins.list[BenefitType] | None = None,
        benefit_id: str | builtins.list[str] | None = None,
        checkout_id: str | builtins.list[str] | None = None,
        order_id: str | builtins.list[str] | None = None,
        subscription_id: str | builtins.list[str] | None = None,
        member_id: str | builtins.list[str] | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[CustomerBenefitGrantSortProperty] | None = [
            "product_benefit",
            "-granted_at",
        ],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.AsyncGenerator[CustomerBenefitGrant, None]:
        """
        List benefits grants of the authenticated customer.

        **Scopes**: `customer_portal:read` `customer_portal:write`

        Args:
            query: Filter by benefit description.
            type: Filter by benefit type.
            benefit_id: Filter by benefit ID.
            checkout_id: Filter by checkout ID.
            order_id: Filter by order ID.
            subscription_id: Filter by subscription ID.
            member_id: Filter by member ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            An async generator that yields items of type CustomerBenefitGrant.

        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = await self.list(
                query=query,
                type=type,
                benefit_id=benefit_id,
                checkout_id=checkout_id,
                order_id=order_id,
                subscription_id=subscription_id,
                member_id=member_id,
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

    async def get(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> CustomerBenefitGrant:
        """
        Get a benefit grant by ID for the authenticated customer.

        **Scopes**: `customer_portal:read` `customer_portal:write`

        Args:
            id: The benefit grant ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: Benefit grant not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/benefit-grants/{id}",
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
        return parse_response_json(response, CustomerBenefitGrant, method_errors)

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantDiscordUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantGitHubRepositoryUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantDownloadablesUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantLicenseKeysUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantCustomUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantMeterCreditUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantFeatureFlagUpdate],
    ) -> CustomerBenefitGrant: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerBenefitGrantSlackSharedChannelUpdate],
    ) -> CustomerBenefitGrant: ...

    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> CustomerBenefitGrant:
        """
        Update a benefit grant for the authenticated customer.

        **Scopes**: `customer_portal:write`

        Args:
            id: The benefit grant ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            CustomerPortalBenefitGrantsUpdate403Error: The benefit grant is revoked and cannot be updated.
            ResourceNotFound: Benefit grant not found.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/customer-portal/benefit-grants/{id}",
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
            401: Unauthorized,
            403: CustomerPortalBenefitGrantsUpdate403Error,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, CustomerBenefitGrant, method_errors)
