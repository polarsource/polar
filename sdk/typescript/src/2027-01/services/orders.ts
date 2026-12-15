import type { ClientBase, RequestOptions } from "../../base";
import type { CatalogReference, NoConfig, References } from "../../references";
import type {
  ListResourceOrder,
  MetadataQuery,
  Order,
  OrderCreate,
  OrderCreateExternal,
  OrderCreateExternalCustomer,
  OrderCreateExternalProduct,
  OrderExportColumn,
  OrderFinalize,
  OrderInvoice,
  OrderReceipt,
  OrderSortProperty,
  OrderStatus,
  OrderUpdate,
  ProductBillingType,
} from "../models";

import {
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  MissingInvoiceBillingDetails,
  OrderNotDraft,
  OrderNotEligibleForInvoice,
  OrdersCreate403Error,
  OrdersFinalize402Error,
  OrdersFinalize403Error,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../errors";

export const listOrders = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * List orders.
   *
   * **Scopes**: `orders:read`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceOrder}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    query?: {
      organization_id?: string | string[] | null;
      product_id?: string | string[] | null;
      external_product_id?:
        | CatalogReference<R, "products">
        | CatalogReference<R, "products">[]
        | null;
      product_billing_type?: ProductBillingType | ProductBillingType[] | null;
      discount_id?: string | string[] | null;
      customer_id?: string | string[] | null;
      external_customer_id?: string | string[] | null;
      checkout_id?: string | string[] | null;
      subscription_id?: string | string[] | null;
      status?: OrderStatus | OrderStatus[] | null;
      query?: string | null;
      created_after?: string | null;
      created_before?: string | null;
      page?: number;
      limit?: number;
      sorting?: OrderSortProperty[] | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceOrder> => {
    const pathParams = {};
    const queryParams = {
      organization_id: query?.organization_id,
      product_id: query?.product_id,
      external_product_id: query?.external_product_id,
      product_billing_type: query?.product_billing_type,
      discount_id: query?.discount_id,
      customer_id: query?.customer_id,
      external_customer_id: query?.external_customer_id,
      checkout_id: query?.checkout_id,
      subscription_id: query?.subscription_id,
      status: query?.status,
      query: query?.query,
      created_after: query?.created_after,
      created_before: query?.created_before,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["-created_at"],
      metadata: query?.metadata,
    };
    const request = client.buildRequest("GET", "/v1/orders/", pathParams, queryParams, undefined);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceOrder>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List orders.
 *
 * **Scopes**: `orders:read`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<Order>} A generator that yields items of type Order.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListOrders = <R extends References = NoConfig>(client: ClientBase) => {
  return async function* (
    query?: {
      organization_id?: string | string[] | null;
      product_id?: string | string[] | null;
      external_product_id?:
        | CatalogReference<R, "products">
        | CatalogReference<R, "products">[]
        | null;
      product_billing_type?: ProductBillingType | ProductBillingType[] | null;
      discount_id?: string | string[] | null;
      customer_id?: string | string[] | null;
      external_customer_id?: string | string[] | null;
      checkout_id?: string | string[] | null;
      subscription_id?: string | string[] | null;
      status?: OrderStatus | OrderStatus[] | null;
      query?: string | null;
      created_after?: string | null;
      created_before?: string | null;
      page?: number;
      limit?: number;
      sorting?: OrderSortProperty[] | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<Order> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listOrders<R>(client)({ ...query, page, limit }, requestOptions);
      for (const item of response.items) {
        yield item;
      }
      if (page >= response.pagination.max_page) {
        break;
      }
      page++;
    }
  };
};
export const createOrders = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * Create a draft order for an off-session charge against a saved payment
   * method. The order is created with `status=draft` and no invoice number;
   * call `POST /v1/orders/{id}/finalize` to attempt the charge.
   *
   * Reference the customer by `customer_id` or `external_customer_id`, and the
   * product by `product_id` or `external_product_id`.
   *
   * The organization must have the `off_session_charges_enabled` feature flag.
   *
   * **Scopes**: `orders:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Order}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {OrdersCreate403Error} Off-session charges are not enabled for this organization.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    body:
      | OrderCreate<R>
      | OrderCreateExternalCustomer<R>
      | OrderCreateExternalProduct<R>
      | OrderCreateExternal<R>,
    requestOptions?: RequestOptions,
  ): Promise<Order> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest("POST", "/v1/orders/", pathParams, queryParams, body);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Order>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: OrdersCreate403Error,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const exportOrders = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * Export orders as a CSV file.
   *
   * **Scopes**: `orders:read`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {string}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    query?: {
      organization_id?: string | string[] | null;
      product_id?: string | string[] | null;
      external_product_id?:
        | CatalogReference<R, "products">
        | CatalogReference<R, "products">[]
        | null;
      status?: OrderStatus | OrderStatus[] | null;
      created_after?: string | null;
      created_before?: string | null;
      timezone?: string;
      columns?: OrderExportColumn | OrderExportColumn[] | null;
    },
    requestOptions?: RequestOptions,
  ): Promise<string> => {
    const pathParams = {};
    const queryParams = {
      organization_id: query?.organization_id,
      product_id: query?.product_id,
      external_product_id: query?.external_product_id,
      status: query?.status,
      created_after: query?.created_after,
      created_before: query?.created_before,
      timezone: query?.timezone ?? "UTC",
      columns: query?.columns,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/orders/export",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<string>(response, "text", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const getOrders = (client: ClientBase) => {
  /**
   * Get an order by ID.
   *
   * **Scopes**: `orders:read`
   *
   * @param id - The order ID.
   * @param requestOptions - Request options
   * @returns {Order}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Order not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<Order> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/orders/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Order>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateOrders = (client: ClientBase) => {
  /**
   * Update an order.
   *
   * **Scopes**: `orders:write`
   *
   * @param id - The order ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Order}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Order not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, body: OrderUpdate, requestOptions?: RequestOptions): Promise<Order> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest("PATCH", "/v1/orders/{id}", pathParams, queryParams, body);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Order>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const finalizeOrders = (client: ClientBase) => {
  /**
   * Finalize a draft order and synchronously attempt an off-session charge.
   *
   * On success, the order transitions to `paid` and benefit grants fire
   * before the response returns. On failure (decline, missing payment method,
   * SCA challenge), the order stays in `draft` and a 4xx error is returned.
   *
   * If the charge requires customer authentication (`PaymentActionRequired`),
   * send the customer to `https://polar.sh/<org-slug>/portal/orders/<order-id>/pay`
   * (`https://sandbox.polar.sh/...` in the sandbox) to authenticate and pay it in
   * the customer portal.
   *
   * The request fails with 412 if the order is not in `draft` status.
   *
   * **Scopes**: `orders:write`
   *
   * @param id - The order ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Order}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {OrdersFinalize402Error} The charge failed, or requires customer authentication (e.g. a 3DS challenge) that can't be completed off-session.
   * @throws {OrdersFinalize403Error} Off-session charges are not enabled for this organization, or its account can't currently accept payments.
   * @throws {ResourceNotFound} Order not found.
   * @throws {OrderNotDraft} The order is not in `draft` status.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: OrderFinalize,
    requestOptions?: RequestOptions,
  ): Promise<Order> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/orders/{id}/finalize",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Order>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      402: OrdersFinalize402Error,
      403: OrdersFinalize403Error,
      404: ResourceNotFound,
      412: OrderNotDraft,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const invoiceOrders = (client: ClientBase) => {
  /**
   * Get an order's invoice data.
   *
   * **Scopes**: `orders:read`
   *
   * @param id - The order ID.
   * @param requestOptions - Request options
   * @returns {OrderInvoice}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Order not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<OrderInvoice> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/orders/{id}/invoice",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<OrderInvoice>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const generateInvoiceOrders = (client: ClientBase) => {
  /**
   * Trigger generation of an order's invoice.
   *
   * **Scopes**: `orders:read`
   *
   * @param id - The order ID.
   * @param requestOptions - Request options
   * @returns {unknown}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Order not found.
   * @throws {OrderNotEligibleForInvoice} Order is not eligible for invoice generation (invalid status).
   * @throws {MissingInvoiceBillingDetails} Order is missing billing name or address.
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<unknown> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/orders/{id}/invoice",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<unknown>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      409: OrderNotEligibleForInvoice,
      422: MissingInvoiceBillingDetails,
      429: RateLimitExceeded,
    });
  };
};
export const receiptOrders = (client: ClientBase) => {
  /**
   * Get a presigned URL to download an order's receipt PDF.
   *
   * **Scopes**: `orders:read`
   *
   * @param id - The order ID.
   * @param requestOptions - Request options
   * @returns {OrderReceipt}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Order not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<OrderReceipt> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/orders/{id}/receipt",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<OrderReceipt>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createOrdersService<R extends References = NoConfig>(client: ClientBase) {
  return {
    list: listOrders<R>(client),
    create: createOrders<R>(client),
    export: exportOrders<R>(client),
    get: getOrders(client),
    update: updateOrders(client),
    finalize: finalizeOrders(client),
    invoice: invoiceOrders(client),
    generateInvoice: generateInvoiceOrders(client),
    receipt: receiptOrders(client),
    iterList: iterListOrders<R>(client),
  };
}

export type Orders<R extends References = NoConfig> = ReturnType<typeof createOrdersService<R>>;
