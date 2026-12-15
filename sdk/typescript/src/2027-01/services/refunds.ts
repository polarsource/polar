import type { ClientBase, RequestOptions } from "../../base";
import type { ListResourceRefund, Refund, RefundCreate, RefundSortProperty } from "../models";

import {
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  RateLimitExceeded,
  RefundPaymentAlreadyRefundedByStripe,
  RefundsCreate403Error,
  RequestBodyTooLarge,
  Unauthorized,
} from "../errors";

export const listRefunds = (client: ClientBase) => {
  /**
   * List refunds.
   *
   * **Scopes**: `refunds:read` `refunds:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceRefund}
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
      id?: string | string[] | null;
      organization_id?: string | string[] | null;
      order_id?: string | string[] | null;
      subscription_id?: string | string[] | null;
      customer_id?: string | string[] | null;
      external_customer_id?: string | string[] | null;
      succeeded?: boolean | null;
      page?: number;
      limit?: number;
      sorting?: RefundSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceRefund> => {
    const pathParams = {};
    const queryParams = {
      id: query?.id,
      organization_id: query?.organization_id,
      order_id: query?.order_id,
      subscription_id: query?.subscription_id,
      customer_id: query?.customer_id,
      external_customer_id: query?.external_customer_id,
      succeeded: query?.succeeded,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["-created_at"],
    };
    const request = client.buildRequest("GET", "/v1/refunds/", pathParams, queryParams, undefined);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceRefund>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List refunds.
 *
 * **Scopes**: `refunds:read` `refunds:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<Refund>} A generator that yields items of type Refund.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListRefunds = (client: ClientBase) => {
  return async function* (
    query?: {
      id?: string | string[] | null;
      organization_id?: string | string[] | null;
      order_id?: string | string[] | null;
      subscription_id?: string | string[] | null;
      customer_id?: string | string[] | null;
      external_customer_id?: string | string[] | null;
      succeeded?: boolean | null;
      page?: number;
      limit?: number;
      sorting?: RefundSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<Refund> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listRefunds(client)({ ...query, page, limit }, requestOptions);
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
export const createRefunds = (client: ClientBase) => {
  /**
   * Create a refund.
   *
   * **Scopes**: `refunds:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Refund}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {RefundsCreate403Error} Order is already fully refunded.
   * @throws {RefundPaymentAlreadyRefundedByStripe} Stripe already refunded the payment at its own expense.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (body: RefundCreate, requestOptions?: RequestOptions): Promise<Refund> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest("POST", "/v1/refunds/", pathParams, queryParams, body);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Refund>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: RefundsCreate403Error,
      409: RefundPaymentAlreadyRefundedByStripe,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createRefundsService(client: ClientBase) {
  return {
    list: listRefunds(client),
    create: createRefunds(client),
    iterList: iterListRefunds(client),
  };
}

export type Refunds = ReturnType<typeof createRefundsService>;
