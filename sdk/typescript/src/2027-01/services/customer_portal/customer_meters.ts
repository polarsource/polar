import type { ClientBase, RequestOptions } from "../../../base";
import type {
  CustomerCustomerMeter,
  CustomerCustomerMeterSortProperty,
  ListResourceCustomerCustomerMeter,
} from "../../models";

import {
  HTTPValidationError,
  InsufficientScopeError,
  RateLimitExceeded,
  ResourceNotFound,
  Unauthorized,
} from "../../errors";

export const listCustomerMeters = (client: ClientBase) => {
  /**
   * List meters of the authenticated customer.
   *
   * **Scopes**: `customer_portal:read` `customer_portal:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceCustomerCustomerMeter}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    query?: {
      meter_id?: string | string[] | null;
      query?: string | null;
      page?: number;
      limit?: number;
      sorting?: CustomerCustomerMeterSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceCustomerCustomerMeter> => {
    const pathParams = {};
    const queryParams = {
      meter_id: query?.meter_id,
      query: query?.query,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["-modified_at"],
    };
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/meters/",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceCustomerCustomerMeter>(response, "json", {
      401: Unauthorized,
      403: InsufficientScopeError,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List meters of the authenticated customer.
 *
 * **Scopes**: `customer_portal:read` `customer_portal:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<CustomerCustomerMeter>} A generator that yields items of type CustomerCustomerMeter.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListCustomerMeters = (client: ClientBase) => {
  return async function* (
    query?: {
      meter_id?: string | string[] | null;
      query?: string | null;
      page?: number;
      limit?: number;
      sorting?: CustomerCustomerMeterSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<CustomerCustomerMeter> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listCustomerMeters(client)({ ...query, page, limit }, requestOptions);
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
export const getCustomerMeters = (client: ClientBase) => {
  /**
   * Get a meter by ID for the authenticated customer.
   *
   * **Scopes**: `customer_portal:read` `customer_portal:write`
   *
   * @param id - The customer meter ID.
   * @param requestOptions - Request options
   * @returns {CustomerCustomerMeter}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Customer meter not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<CustomerCustomerMeter> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/meters/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerCustomerMeter>(response, "json", {
      401: Unauthorized,
      403: InsufficientScopeError,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createCustomerMetersService(client: ClientBase) {
  return {
    list: listCustomerMeters(client),
    get: getCustomerMeters(client),
    iterList: iterListCustomerMeters(client),
  };
}

export type CustomerMeters = ReturnType<typeof createCustomerMetersService>;
