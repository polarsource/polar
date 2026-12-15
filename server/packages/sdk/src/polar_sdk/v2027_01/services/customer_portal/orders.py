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
    CustomerPortalOrdersCreate403Error,
    CustomerPortalOrdersPay403Error,
    CustomerPortalOrdersPay409Error,
    HTTPValidationError,
    InsufficientScopeError,
    ManualRetryLimitExceeded,
    MissingInvoiceBillingDetails,
    OrderNotEligibleForInvoice,
    PaymentError,
    RateLimitExceeded,
    RequestBodyTooLarge,
    ResourceNotFound,
    Unauthorized,
)
from polar_sdk.v2027_01.inputs import (
    CustomerOrderCreate,
    CustomerOrderPayConfirmationToken,
    CustomerOrderPayPaymentMethod,
    CustomerOrderPaySharedPaymentToken,
    CustomerOrderPayWithoutCredentials,
    CustomerOrderUpdate,
)
from polar_sdk.v2027_01.literals import (
    CustomerOrderSortProperty,
    OrderStatus,
    ProductBillingType,
)
from polar_sdk.v2027_01.outputs import (
    CustomerOrder,
    CustomerOrderInvoice,
    CustomerOrderReceipt,
    ListResourceCustomerOrder,
)


class OrdersSync(SyncServiceBase):
    def list(
        self,
        *,
        product_id: str | builtins.list[str] | None = None,
        product_billing_type: ProductBillingType
        | builtins.list[ProductBillingType]
        | None = None,
        subscription_id: str | builtins.list[str] | None = None,
        query: str | None = None,
        status: OrderStatus | builtins.list[OrderStatus] | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[CustomerOrderSortProperty] | None = ["-created_at"],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceCustomerOrder:
        """
        List orders of the authenticated customer.

        Args:
            product_id: Filter by product ID.
            product_billing_type: Filter by product billing type. `recurring` will filter data corresponding to subscriptions creations or renewals. `one_time` will filter data corresponding to one-time purchases.
            subscription_id: Filter by subscription ID.
            query: Search by product or organization name.
            status: Filter by order status.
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
            url="/v1/customer-portal/orders/",
            path_params={},
            query_params={
                "product_id": product_id,
                "product_billing_type": product_billing_type,
                "subscription_id": subscription_id,
                "query": query,
                "status": status,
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
        return parse_response_json(response, ListResourceCustomerOrder, method_errors)

    def iter_list(
        self,
        *,
        product_id: str | builtins.list[str] | None = None,
        product_billing_type: ProductBillingType
        | builtins.list[ProductBillingType]
        | None = None,
        subscription_id: str | builtins.list[str] | None = None,
        query: str | None = None,
        status: OrderStatus | builtins.list[OrderStatus] | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[CustomerOrderSortProperty] | None = ["-created_at"],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Generator[CustomerOrder, None, None]:
        """
        List orders of the authenticated customer.

        Args:
            product_id: Filter by product ID.
            product_billing_type: Filter by product billing type. `recurring` will filter data corresponding to subscriptions creations or renewals. `one_time` will filter data corresponding to one-time purchases.
            subscription_id: Filter by subscription ID.
            query: Search by product or organization name.
            status: Filter by order status.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            A generator that yields items of type CustomerOrder.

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
                product_id=product_id,
                product_billing_type=product_billing_type,
                subscription_id=subscription_id,
                query=query,
                status=status,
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

    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerOrderCreate],
    ) -> CustomerOrder:
        """
        Prepare a draft order for the first paid period of an ended trial.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            CustomerPortalOrdersCreate403Error: The organization can't renew subscriptions.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/customer-portal/orders/",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            401: Unauthorized,
            403: CustomerPortalOrdersCreate403Error,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, CustomerOrder, method_errors)

    def get(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> CustomerOrder:
        """
        Get an order by ID for the authenticated customer.

        Args:
            id: The order ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: Order not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/orders/{id}",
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
        return parse_response_json(response, CustomerOrder, method_errors)

    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerOrderUpdate],
    ) -> CustomerOrder:
        """
        Update an order for the authenticated customer.

        Args:
            id: The order ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: Order not found.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/customer-portal/orders/{id}",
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
            403: InsufficientScopeError,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, CustomerOrder, method_errors)

    @typing.overload
    def pay(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerOrderPayPaymentMethod],
    ) -> CustomerOrder: ...

    @typing.overload
    def pay(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerOrderPayConfirmationToken],
    ) -> CustomerOrder: ...

    @typing.overload
    def pay(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerOrderPaySharedPaymentToken],
    ) -> CustomerOrder: ...

    @typing.overload
    def pay(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerOrderPayWithoutCredentials],
    ) -> CustomerOrder: ...

    def pay(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> CustomerOrder:
        """
        Submit payment for an order for asynchronous settlement.

        Args:
            id: The order ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            PaymentError: Payment failed.
            CustomerPortalOrdersPay403Error: The organization can't accept this payment.
            ResourceNotFound: Order not found.
            CustomerPortalOrdersPay409Error: Order is not eligible for retry or payment is already in progress.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            ManualRetryLimitExceeded: Manual retry limit exceeded.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/customer-portal/orders/{id}/pay",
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
            402: PaymentError,
            403: CustomerPortalOrdersPay403Error,
            404: ResourceNotFound,
            409: CustomerPortalOrdersPay409Error,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: ManualRetryLimitExceeded,
        }
        return parse_response_json(response, CustomerOrder, method_errors)

    def invoice(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> CustomerOrderInvoice:
        """
        Get an order's invoice data.

        Args:
            id: The order ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: Order not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/orders/{id}/invoice",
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
        return parse_response_json(response, CustomerOrderInvoice, method_errors)

    def generate_invoice(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Any:
        """
        Trigger generation of an order's invoice.

        Args:
            id: The order ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: Order not found.
            OrderNotEligibleForInvoice: Order is not eligible for invoice generation (invalid status).
            MissingInvoiceBillingDetails: Order is missing billing name or address.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/customer-portal/orders/{id}/invoice",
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
            409: OrderNotEligibleForInvoice,
            422: MissingInvoiceBillingDetails,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, typing.Any, method_errors)

    def receipt(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> CustomerOrderReceipt:
        """
        Get a presigned URL to download an order's receipt PDF.

        Args:
            id: The order ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: Order not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/orders/{id}/receipt",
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
        return parse_response_json(response, CustomerOrderReceipt, method_errors)


class OrdersAsync(AsyncServiceBase):
    async def list(
        self,
        *,
        product_id: str | builtins.list[str] | None = None,
        product_billing_type: ProductBillingType
        | builtins.list[ProductBillingType]
        | None = None,
        subscription_id: str | builtins.list[str] | None = None,
        query: str | None = None,
        status: OrderStatus | builtins.list[OrderStatus] | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[CustomerOrderSortProperty] | None = ["-created_at"],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceCustomerOrder:
        """
        List orders of the authenticated customer.

        Args:
            product_id: Filter by product ID.
            product_billing_type: Filter by product billing type. `recurring` will filter data corresponding to subscriptions creations or renewals. `one_time` will filter data corresponding to one-time purchases.
            subscription_id: Filter by subscription ID.
            query: Search by product or organization name.
            status: Filter by order status.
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
            url="/v1/customer-portal/orders/",
            path_params={},
            query_params={
                "product_id": product_id,
                "product_billing_type": product_billing_type,
                "subscription_id": subscription_id,
                "query": query,
                "status": status,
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
        return parse_response_json(response, ListResourceCustomerOrder, method_errors)

    async def iter_list(
        self,
        *,
        product_id: str | builtins.list[str] | None = None,
        product_billing_type: ProductBillingType
        | builtins.list[ProductBillingType]
        | None = None,
        subscription_id: str | builtins.list[str] | None = None,
        query: str | None = None,
        status: OrderStatus | builtins.list[OrderStatus] | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[CustomerOrderSortProperty] | None = ["-created_at"],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.AsyncGenerator[CustomerOrder, None]:
        """
        List orders of the authenticated customer.

        Args:
            product_id: Filter by product ID.
            product_billing_type: Filter by product billing type. `recurring` will filter data corresponding to subscriptions creations or renewals. `one_time` will filter data corresponding to one-time purchases.
            subscription_id: Filter by subscription ID.
            query: Search by product or organization name.
            status: Filter by order status.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            An async generator that yields items of type CustomerOrder.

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
                product_id=product_id,
                product_billing_type=product_billing_type,
                subscription_id=subscription_id,
                query=query,
                status=status,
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

    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerOrderCreate],
    ) -> CustomerOrder:
        """
        Prepare a draft order for the first paid period of an ended trial.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            CustomerPortalOrdersCreate403Error: The organization can't renew subscriptions.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/customer-portal/orders/",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            401: Unauthorized,
            403: CustomerPortalOrdersCreate403Error,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, CustomerOrder, method_errors)

    async def get(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> CustomerOrder:
        """
        Get an order by ID for the authenticated customer.

        Args:
            id: The order ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: Order not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/orders/{id}",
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
        return parse_response_json(response, CustomerOrder, method_errors)

    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerOrderUpdate],
    ) -> CustomerOrder:
        """
        Update an order for the authenticated customer.

        Args:
            id: The order ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: Order not found.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/customer-portal/orders/{id}",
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
            403: InsufficientScopeError,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, CustomerOrder, method_errors)

    @typing.overload
    async def pay(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerOrderPayPaymentMethod],
    ) -> CustomerOrder: ...

    @typing.overload
    async def pay(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerOrderPayConfirmationToken],
    ) -> CustomerOrder: ...

    @typing.overload
    async def pay(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerOrderPaySharedPaymentToken],
    ) -> CustomerOrder: ...

    @typing.overload
    async def pay(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[CustomerOrderPayWithoutCredentials],
    ) -> CustomerOrder: ...

    async def pay(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> CustomerOrder:
        """
        Submit payment for an order for asynchronous settlement.

        Args:
            id: The order ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            PaymentError: Payment failed.
            CustomerPortalOrdersPay403Error: The organization can't accept this payment.
            ResourceNotFound: Order not found.
            CustomerPortalOrdersPay409Error: Order is not eligible for retry or payment is already in progress.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            ManualRetryLimitExceeded: Manual retry limit exceeded.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/customer-portal/orders/{id}/pay",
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
            402: PaymentError,
            403: CustomerPortalOrdersPay403Error,
            404: ResourceNotFound,
            409: CustomerPortalOrdersPay409Error,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: ManualRetryLimitExceeded,
        }
        return parse_response_json(response, CustomerOrder, method_errors)

    async def invoice(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> CustomerOrderInvoice:
        """
        Get an order's invoice data.

        Args:
            id: The order ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: Order not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/orders/{id}/invoice",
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
        return parse_response_json(response, CustomerOrderInvoice, method_errors)

    async def generate_invoice(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Any:
        """
        Trigger generation of an order's invoice.

        Args:
            id: The order ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: Order not found.
            OrderNotEligibleForInvoice: Order is not eligible for invoice generation (invalid status).
            MissingInvoiceBillingDetails: Order is missing billing name or address.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/customer-portal/orders/{id}/invoice",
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
            409: OrderNotEligibleForInvoice,
            422: MissingInvoiceBillingDetails,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, typing.Any, method_errors)

    async def receipt(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> CustomerOrderReceipt:
        """
        Get a presigned URL to download an order's receipt PDF.

        Args:
            id: The order ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            InsufficientScopeError: The access token doesn't grant access to this operation.
            ResourceNotFound: Order not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/customer-portal/orders/{id}/receipt",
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
        return parse_response_json(response, CustomerOrderReceipt, method_errors)
