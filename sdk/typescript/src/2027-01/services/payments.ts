import type { ClientBase, RequestOptions } from "../../base";
import type { ListResourcePayment, Payment, PaymentSortProperty, PaymentStatus } from "../models";

import {
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  RateLimitExceeded,
  ResourceNotFound,
  Unauthorized,
} from "../errors";

export const listPayments = (client: ClientBase) => {
  /**
   * List payments.
   *
   * **Scopes**: `payments:read`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourcePayment}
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
      checkout_id?: string | string[] | null;
      order_id?: string | string[] | null;
      customer_id?: string | string[] | null;
      status?: PaymentStatus | PaymentStatus[] | null;
      method?: string | string[] | null;
      customer_email?: string | string[] | null;
      page?: number;
      limit?: number;
      sorting?: PaymentSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourcePayment> => {
    const pathParams = {};
    const queryParams = {
      organization_id: query?.organization_id,
      checkout_id: query?.checkout_id,
      order_id: query?.order_id,
      customer_id: query?.customer_id,
      status: query?.status,
      method: query?.method,
      customer_email: query?.customer_email,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["-created_at"],
    };
    const request = client.buildRequest("GET", "/v1/payments/", pathParams, queryParams, undefined);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourcePayment>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List payments.
 *
 * **Scopes**: `payments:read`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<Payment>} A generator that yields items of type Payment.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListPayments = (client: ClientBase) => {
  return async function* (
    query?: {
      organization_id?: string | string[] | null;
      checkout_id?: string | string[] | null;
      order_id?: string | string[] | null;
      customer_id?: string | string[] | null;
      status?: PaymentStatus | PaymentStatus[] | null;
      method?: string | string[] | null;
      customer_email?: string | string[] | null;
      page?: number;
      limit?: number;
      sorting?: PaymentSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<Payment> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listPayments(client)({ ...query, page, limit }, requestOptions);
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
export const getPayments = (client: ClientBase) => {
  /**
   * Get a payment by ID.
   *
   * **Scopes**: `payments:read`
   *
   * @param id - The payment ID.
   * @param requestOptions - Request options
   * @returns {Payment}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Payment not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<Payment> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/payments/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Payment>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createPaymentsService(client: ClientBase) {
  return {
    list: listPayments(client),
    get: getPayments(client),
    iterList: iterListPayments(client),
  };
}

export type Payments = ReturnType<typeof createPaymentsService>;
