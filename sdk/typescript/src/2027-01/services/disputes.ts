import type { ClientBase, RequestOptions } from "../../base";
import type { Dispute, DisputeSortProperty, DisputeStatus, ListResourceDispute } from "../models";

import {
  DisputeNotOpenError,
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  RateLimitExceeded,
  ResourceNotFound,
  Unauthorized,
} from "../errors";

export const listDisputes = (client: ClientBase) => {
  /**
   * List disputes.
   *
   * **Scopes**: `disputes:read` `disputes:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceDispute}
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
      order_id?: string | string[] | null;
      status?: DisputeStatus | DisputeStatus[] | null;
      page?: number;
      limit?: number;
      sorting?: DisputeSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceDispute> => {
    const pathParams = {};
    const queryParams = {
      organization_id: query?.organization_id,
      order_id: query?.order_id,
      status: query?.status,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["-created_at"],
    };
    const request = client.buildRequest("GET", "/v1/disputes/", pathParams, queryParams, undefined);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceDispute>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List disputes.
 *
 * **Scopes**: `disputes:read` `disputes:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<Dispute>} A generator that yields items of type Dispute.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListDisputes = (client: ClientBase) => {
  return async function* (
    query?: {
      organization_id?: string | string[] | null;
      order_id?: string | string[] | null;
      status?: DisputeStatus | DisputeStatus[] | null;
      page?: number;
      limit?: number;
      sorting?: DisputeSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<Dispute> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listDisputes(client)({ ...query, page, limit }, requestOptions);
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
export const getDisputes = (client: ClientBase) => {
  /**
   * Get a dispute by ID.
   *
   * **Scopes**: `disputes:read` `disputes:write`
   *
   * @param id - The dispute ID.
   * @param requestOptions - Request options
   * @returns {Dispute}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Dispute not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<Dispute> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/disputes/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Dispute>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const acceptDisputes = (client: ClientBase) => {
  /**
   * Accept a dispute, conceding the chargeback.
   *
   * Closes the dispute with the processor (settling it as `lost`) and records
   * the merchant's decision on the dispute's support case.
   *
   * **Scopes**: `disputes:write`
   *
   * @param id - The dispute ID.
   * @param requestOptions - Request options
   * @returns {Dispute}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Dispute not found.
   * @throws {DisputeNotOpenError} Conflict
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<Dispute> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/disputes/{id}/accept",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Dispute>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      409: DisputeNotOpenError,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createDisputesService(client: ClientBase) {
  return {
    list: listDisputes(client),
    get: getDisputes(client),
    accept: acceptDisputes(client),
    iterList: iterListDisputes(client),
  };
}

export type Disputes = ReturnType<typeof createDisputesService>;
