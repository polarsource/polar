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
    Forbidden,
    HTTPValidationError,
    InvalidRequestedOrganization,
    RateLimitExceeded,
    RequestBodyTooLarge,
    ResourceNotFound,
    SubscriptionLocked,
    SubscriptionsCreate409Error,
    SubscriptionsRevoke403Error,
    SubscriptionsUpdate402Error,
    SubscriptionsUpdate403Error,
    SubscriptionsUpdate409Error,
    Unauthorized,
)
from polar_sdk.v2027_01.inputs import (
    MetadataQuery,
    SubscriptionCancel,
    SubscriptionCreateCustomer,
    SubscriptionCreateExternal,
    SubscriptionCreateExternalCustomer,
    SubscriptionPause,
    SubscriptionResume,
    SubscriptionRevoke,
    SubscriptionUpdateBase,
    SubscriptionUpdateBillingPeriod,
    SubscriptionUpdateClear,
    SubscriptionUpdateSeats,
    SubscriptionUpdateUnits,
)
from polar_sdk.v2027_01.literals import (
    CustomerCancellationReason,
    SubscriptionSortProperty,
    SubscriptionStatus,
)
from polar_sdk.v2027_01.outputs import (
    ListResourceSubscription,
    Subscription,
)


class SubscriptionsSync(SyncServiceBase):
    def list(
        self,
        *,
        organization_id: str | builtins.list[str] | None = None,
        product_id: str | builtins.list[str] | None = None,
        external_product_id: str | builtins.list[str] | None = None,
        customer_id: str | builtins.list[str] | None = None,
        external_customer_id: str | builtins.list[str] | None = None,
        discount_id: str | builtins.list[str] | None = None,
        active: bool | None = None,
        status: SubscriptionStatus | builtins.list[SubscriptionStatus] | None = None,
        cancel_at_period_end: bool | None = None,
        customer_cancellation_reason: CustomerCancellationReason
        | builtins.list[CustomerCancellationReason]
        | None = None,
        canceled_at_after: str | None = None,
        canceled_at_before: str | None = None,
        started_after: str | None = None,
        started_before: str | None = None,
        query: str | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[SubscriptionSortProperty] | None = ["-started_at"],
        metadata: MetadataQuery = None,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceSubscription:
        """
        List subscriptions.

        **Scopes**: `subscriptions:read` `subscriptions:write`

        Args:
            organization_id: Filter by organization ID.
            product_id: Filter by product ID.
            external_product_id: Filter by product external ID.
            customer_id: Filter by customer ID.
            external_customer_id: Filter by customer external ID.
            discount_id: Filter by discount ID.
            active: Filter by active or inactive subscription.
            status: Filter by subscription status.
            cancel_at_period_end: Filter by subscriptions that are set to cancel at period end.
            customer_cancellation_reason: Filter by customer cancellation reason.
            canceled_at_after: Filter by cancellation date (after or equal to).
            canceled_at_before: Filter by cancellation date (before or equal to).
            started_after: Only include subscriptions started after this date.
            started_before: Only include subscriptions started before this date.
            query: Filter by customer name, email or external ID, or a subscription or customer ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            metadata: Filter by metadata key-value pairs. It uses the `deepObject` style, e.g. `?metadata[key]=value`.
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
            url="/v1/subscriptions/",
            path_params={},
            query_params={
                "organization_id": organization_id,
                "product_id": product_id,
                "external_product_id": external_product_id,
                "customer_id": customer_id,
                "external_customer_id": external_customer_id,
                "discount_id": discount_id,
                "active": active,
                "status": status,
                "cancel_at_period_end": cancel_at_period_end,
                "customer_cancellation_reason": customer_cancellation_reason,
                "canceled_at_after": canceled_at_after,
                "canceled_at_before": canceled_at_before,
                "started_after": started_after,
                "started_before": started_before,
                "query": query,
                "page": page,
                "limit": limit,
                "sorting": sorting,
                "metadata": metadata,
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
        return parse_response_json(response, ListResourceSubscription, method_errors)

    def iter_list(
        self,
        *,
        organization_id: str | builtins.list[str] | None = None,
        product_id: str | builtins.list[str] | None = None,
        external_product_id: str | builtins.list[str] | None = None,
        customer_id: str | builtins.list[str] | None = None,
        external_customer_id: str | builtins.list[str] | None = None,
        discount_id: str | builtins.list[str] | None = None,
        active: bool | None = None,
        status: SubscriptionStatus | builtins.list[SubscriptionStatus] | None = None,
        cancel_at_period_end: bool | None = None,
        customer_cancellation_reason: CustomerCancellationReason
        | builtins.list[CustomerCancellationReason]
        | None = None,
        canceled_at_after: str | None = None,
        canceled_at_before: str | None = None,
        started_after: str | None = None,
        started_before: str | None = None,
        query: str | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[SubscriptionSortProperty] | None = ["-started_at"],
        metadata: MetadataQuery = None,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Generator[Subscription, None, None]:
        """
        List subscriptions.

        **Scopes**: `subscriptions:read` `subscriptions:write`

        Args:
            organization_id: Filter by organization ID.
            product_id: Filter by product ID.
            external_product_id: Filter by product external ID.
            customer_id: Filter by customer ID.
            external_customer_id: Filter by customer external ID.
            discount_id: Filter by discount ID.
            active: Filter by active or inactive subscription.
            status: Filter by subscription status.
            cancel_at_period_end: Filter by subscriptions that are set to cancel at period end.
            customer_cancellation_reason: Filter by customer cancellation reason.
            canceled_at_after: Filter by cancellation date (after or equal to).
            canceled_at_before: Filter by cancellation date (before or equal to).
            started_after: Only include subscriptions started after this date.
            started_before: Only include subscriptions started before this date.
            query: Filter by customer name, email or external ID, or a subscription or customer ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            metadata: Filter by metadata key-value pairs. It uses the `deepObject` style, e.g. `?metadata[key]=value`.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            A generator that yields items of type Subscription.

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
                discount_id=discount_id,
                active=active,
                status=status,
                cancel_at_period_end=cancel_at_period_end,
                customer_cancellation_reason=customer_cancellation_reason,
                canceled_at_after=canceled_at_after,
                canceled_at_before=canceled_at_before,
                started_after=started_after,
                started_before=started_before,
                query=query,
                page=page,
                limit=limit,
                sorting=sorting,
                metadata=metadata,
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
        **kwargs: typing.Unpack[SubscriptionCreateCustomer],
    ) -> Subscription: ...

    @typing.overload
    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionCreateExternalCustomer],
    ) -> Subscription: ...

    @typing.overload
    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionCreateExternal],
    ) -> Subscription: ...

    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> Subscription:
        """
        Create a subscription programmatically.

        Supports free products and paid products with a trial that does not require
        upfront payment setup. Paid subscriptions start with the product's configured
        trial period. For other paid products, use the checkout flow.

        Reference the customer by Polar ID or external ID. Reference the product by
        Polar ID, or by external ID together with an external customer ID.

        No initial order will be created and no confirmation email will be sent.

        **Scopes**: `subscriptions:write`

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            SubscriptionsCreate409Error: Conflict
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/subscriptions/",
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
            409: SubscriptionsCreate409Error,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, Subscription, method_errors)

    def get(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> Subscription:
        """
        Get a subscription by ID.

        **Scopes**: `subscriptions:read` `subscriptions:write`

        Args:
            id: The subscription ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            ResourceNotFound: Subscription not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/subscriptions/{id}",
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
        return parse_response_json(response, Subscription, method_errors)

    def revoke(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> Subscription:
        """
        Revoke a subscription, i.e cancel immediately.

        **Scopes**: `subscriptions:write`

        Args:
            id: The subscription ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            SubscriptionsRevoke403Error: This subscription is already revoked.
            ResourceNotFound: Subscription not found.
            SubscriptionLocked: Subscription is pending an update.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="DELETE",
            url="/v1/subscriptions/{id}",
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
            403: SubscriptionsRevoke403Error,
            404: ResourceNotFound,
            409: SubscriptionLocked,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, Subscription, method_errors)

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionUpdateBase],
    ) -> Subscription: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionUpdateSeats],
    ) -> Subscription: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionUpdateUnits],
    ) -> Subscription: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionUpdateBillingPeriod],
    ) -> Subscription: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionCancel],
    ) -> Subscription: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionRevoke],
    ) -> Subscription: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionPause],
    ) -> Subscription: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionResume],
    ) -> Subscription: ...

    @typing.overload
    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionUpdateClear],
    ) -> Subscription: ...

    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> Subscription:
        """
        Update a subscription.

        **Scopes**: `subscriptions:write`

        Args:
            id: The subscription ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            SubscriptionsUpdate402Error: The charge failed, or requires customer authentication that can't be completed off-session.
            SubscriptionsUpdate403Error: Subscription is already canceled or will be at the end of the period, is not active, or the organization is not ready to renew subscriptions.
            ResourceNotFound: Subscription not found.
            SubscriptionsUpdate409Error: Subscription is pending an update, or is not scheduled to be canceled.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/subscriptions/{id}",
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
            402: SubscriptionsUpdate402Error,
            403: SubscriptionsUpdate403Error,
            404: ResourceNotFound,
            409: SubscriptionsUpdate409Error,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, Subscription, method_errors)


class SubscriptionsAsync(AsyncServiceBase):
    async def list(
        self,
        *,
        organization_id: str | builtins.list[str] | None = None,
        product_id: str | builtins.list[str] | None = None,
        external_product_id: str | builtins.list[str] | None = None,
        customer_id: str | builtins.list[str] | None = None,
        external_customer_id: str | builtins.list[str] | None = None,
        discount_id: str | builtins.list[str] | None = None,
        active: bool | None = None,
        status: SubscriptionStatus | builtins.list[SubscriptionStatus] | None = None,
        cancel_at_period_end: bool | None = None,
        customer_cancellation_reason: CustomerCancellationReason
        | builtins.list[CustomerCancellationReason]
        | None = None,
        canceled_at_after: str | None = None,
        canceled_at_before: str | None = None,
        started_after: str | None = None,
        started_before: str | None = None,
        query: str | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[SubscriptionSortProperty] | None = ["-started_at"],
        metadata: MetadataQuery = None,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceSubscription:
        """
        List subscriptions.

        **Scopes**: `subscriptions:read` `subscriptions:write`

        Args:
            organization_id: Filter by organization ID.
            product_id: Filter by product ID.
            external_product_id: Filter by product external ID.
            customer_id: Filter by customer ID.
            external_customer_id: Filter by customer external ID.
            discount_id: Filter by discount ID.
            active: Filter by active or inactive subscription.
            status: Filter by subscription status.
            cancel_at_period_end: Filter by subscriptions that are set to cancel at period end.
            customer_cancellation_reason: Filter by customer cancellation reason.
            canceled_at_after: Filter by cancellation date (after or equal to).
            canceled_at_before: Filter by cancellation date (before or equal to).
            started_after: Only include subscriptions started after this date.
            started_before: Only include subscriptions started before this date.
            query: Filter by customer name, email or external ID, or a subscription or customer ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            metadata: Filter by metadata key-value pairs. It uses the `deepObject` style, e.g. `?metadata[key]=value`.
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
            url="/v1/subscriptions/",
            path_params={},
            query_params={
                "organization_id": organization_id,
                "product_id": product_id,
                "external_product_id": external_product_id,
                "customer_id": customer_id,
                "external_customer_id": external_customer_id,
                "discount_id": discount_id,
                "active": active,
                "status": status,
                "cancel_at_period_end": cancel_at_period_end,
                "customer_cancellation_reason": customer_cancellation_reason,
                "canceled_at_after": canceled_at_after,
                "canceled_at_before": canceled_at_before,
                "started_after": started_after,
                "started_before": started_before,
                "query": query,
                "page": page,
                "limit": limit,
                "sorting": sorting,
                "metadata": metadata,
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
        return parse_response_json(response, ListResourceSubscription, method_errors)

    async def iter_list(
        self,
        *,
        organization_id: str | builtins.list[str] | None = None,
        product_id: str | builtins.list[str] | None = None,
        external_product_id: str | builtins.list[str] | None = None,
        customer_id: str | builtins.list[str] | None = None,
        external_customer_id: str | builtins.list[str] | None = None,
        discount_id: str | builtins.list[str] | None = None,
        active: bool | None = None,
        status: SubscriptionStatus | builtins.list[SubscriptionStatus] | None = None,
        cancel_at_period_end: bool | None = None,
        customer_cancellation_reason: CustomerCancellationReason
        | builtins.list[CustomerCancellationReason]
        | None = None,
        canceled_at_after: str | None = None,
        canceled_at_before: str | None = None,
        started_after: str | None = None,
        started_before: str | None = None,
        query: str | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[SubscriptionSortProperty] | None = ["-started_at"],
        metadata: MetadataQuery = None,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.AsyncGenerator[Subscription, None]:
        """
        List subscriptions.

        **Scopes**: `subscriptions:read` `subscriptions:write`

        Args:
            organization_id: Filter by organization ID.
            product_id: Filter by product ID.
            external_product_id: Filter by product external ID.
            customer_id: Filter by customer ID.
            external_customer_id: Filter by customer external ID.
            discount_id: Filter by discount ID.
            active: Filter by active or inactive subscription.
            status: Filter by subscription status.
            cancel_at_period_end: Filter by subscriptions that are set to cancel at period end.
            customer_cancellation_reason: Filter by customer cancellation reason.
            canceled_at_after: Filter by cancellation date (after or equal to).
            canceled_at_before: Filter by cancellation date (before or equal to).
            started_after: Only include subscriptions started after this date.
            started_before: Only include subscriptions started before this date.
            query: Filter by customer name, email or external ID, or a subscription or customer ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            metadata: Filter by metadata key-value pairs. It uses the `deepObject` style, e.g. `?metadata[key]=value`.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            An async generator that yields items of type Subscription.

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
                discount_id=discount_id,
                active=active,
                status=status,
                cancel_at_period_end=cancel_at_period_end,
                customer_cancellation_reason=customer_cancellation_reason,
                canceled_at_after=canceled_at_after,
                canceled_at_before=canceled_at_before,
                started_after=started_after,
                started_before=started_before,
                query=query,
                page=page,
                limit=limit,
                sorting=sorting,
                metadata=metadata,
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
        **kwargs: typing.Unpack[SubscriptionCreateCustomer],
    ) -> Subscription: ...

    @typing.overload
    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionCreateExternalCustomer],
    ) -> Subscription: ...

    @typing.overload
    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionCreateExternal],
    ) -> Subscription: ...

    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> Subscription:
        """
        Create a subscription programmatically.

        Supports free products and paid products with a trial that does not require
        upfront payment setup. Paid subscriptions start with the product's configured
        trial period. For other paid products, use the checkout flow.

        Reference the customer by Polar ID or external ID. Reference the product by
        Polar ID, or by external ID together with an external customer ID.

        No initial order will be created and no confirmation email will be sent.

        **Scopes**: `subscriptions:write`

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            SubscriptionsCreate409Error: Conflict
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/subscriptions/",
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
            409: SubscriptionsCreate409Error,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, Subscription, method_errors)

    async def get(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> Subscription:
        """
        Get a subscription by ID.

        **Scopes**: `subscriptions:read` `subscriptions:write`

        Args:
            id: The subscription ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            ResourceNotFound: Subscription not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/subscriptions/{id}",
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
        return parse_response_json(response, Subscription, method_errors)

    async def revoke(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> Subscription:
        """
        Revoke a subscription, i.e cancel immediately.

        **Scopes**: `subscriptions:write`

        Args:
            id: The subscription ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            SubscriptionsRevoke403Error: This subscription is already revoked.
            ResourceNotFound: Subscription not found.
            SubscriptionLocked: Subscription is pending an update.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="DELETE",
            url="/v1/subscriptions/{id}",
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
            403: SubscriptionsRevoke403Error,
            404: ResourceNotFound,
            409: SubscriptionLocked,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, Subscription, method_errors)

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionUpdateBase],
    ) -> Subscription: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionUpdateSeats],
    ) -> Subscription: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionUpdateUnits],
    ) -> Subscription: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionUpdateBillingPeriod],
    ) -> Subscription: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionCancel],
    ) -> Subscription: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionRevoke],
    ) -> Subscription: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionPause],
    ) -> Subscription: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionResume],
    ) -> Subscription: ...

    @typing.overload
    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SubscriptionUpdateClear],
    ) -> Subscription: ...

    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> Subscription:
        """
        Update a subscription.

        **Scopes**: `subscriptions:write`

        Args:
            id: The subscription ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            SubscriptionsUpdate402Error: The charge failed, or requires customer authentication that can't be completed off-session.
            SubscriptionsUpdate403Error: Subscription is already canceled or will be at the end of the period, is not active, or the organization is not ready to renew subscriptions.
            ResourceNotFound: Subscription not found.
            SubscriptionsUpdate409Error: Subscription is pending an update, or is not scheduled to be canceled.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/subscriptions/{id}",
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
            402: SubscriptionsUpdate402Error,
            403: SubscriptionsUpdate403Error,
            404: ResourceNotFound,
            409: SubscriptionsUpdate409Error,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, Subscription, method_errors)
