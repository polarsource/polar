import type { ClientBase, RequestOptions } from "../../../base";
import type {
  BenefitType,
  CustomerBenefitGrant,
  CustomerBenefitGrantSortProperty,
  CustomerBenefitGrantUpdate,
  ListResourceCustomerBenefitGrant,
} from "../../models";

import {
  CustomerPortalBenefitGrantsUpdate403Error,
  HTTPValidationError,
  InsufficientScopeError,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../../errors";

export const listBenefitGrants = (client: ClientBase) => {
  /**
   * List benefits grants of the authenticated customer.
   *
   * **Scopes**: `customer_portal:read` `customer_portal:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceCustomerBenefitGrant}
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
      query?: string | null;
      type?: BenefitType | BenefitType[] | null;
      benefit_id?: string | string[] | null;
      checkout_id?: string | string[] | null;
      order_id?: string | string[] | null;
      subscription_id?: string | string[] | null;
      member_id?: string | string[] | null;
      page?: number;
      limit?: number;
      sorting?: CustomerBenefitGrantSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceCustomerBenefitGrant> => {
    const pathParams = {};
    const queryParams = {
      query: query?.query,
      type: query?.type,
      benefit_id: query?.benefit_id,
      checkout_id: query?.checkout_id,
      order_id: query?.order_id,
      subscription_id: query?.subscription_id,
      member_id: query?.member_id,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["product_benefit", "-granted_at"],
    };
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/benefit-grants/",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceCustomerBenefitGrant>(response, "json", {
      401: Unauthorized,
      403: InsufficientScopeError,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List benefits grants of the authenticated customer.
 *
 * **Scopes**: `customer_portal:read` `customer_portal:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<CustomerBenefitGrant>} A generator that yields items of type CustomerBenefitGrant.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListBenefitGrants = (client: ClientBase) => {
  return async function* (
    query?: {
      query?: string | null;
      type?: BenefitType | BenefitType[] | null;
      benefit_id?: string | string[] | null;
      checkout_id?: string | string[] | null;
      order_id?: string | string[] | null;
      subscription_id?: string | string[] | null;
      member_id?: string | string[] | null;
      page?: number;
      limit?: number;
      sorting?: CustomerBenefitGrantSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<CustomerBenefitGrant> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listBenefitGrants(client)({ ...query, page, limit }, requestOptions);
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
export const getBenefitGrants = (client: ClientBase) => {
  /**
   * Get a benefit grant by ID for the authenticated customer.
   *
   * **Scopes**: `customer_portal:read` `customer_portal:write`
   *
   * @param id - The benefit grant ID.
   * @param requestOptions - Request options
   * @returns {CustomerBenefitGrant}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Benefit grant not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<CustomerBenefitGrant> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/benefit-grants/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerBenefitGrant>(response, "json", {
      401: Unauthorized,
      403: InsufficientScopeError,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateBenefitGrants = (client: ClientBase) => {
  /**
   * Update a benefit grant for the authenticated customer.
   *
   * **Scopes**: `customer_portal:write`
   *
   * @param id - The benefit grant ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {CustomerBenefitGrant}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {CustomerPortalBenefitGrantsUpdate403Error} The benefit grant is revoked and cannot be updated.
   * @throws {ResourceNotFound} Benefit grant not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: CustomerBenefitGrantUpdate,
    requestOptions?: RequestOptions,
  ): Promise<CustomerBenefitGrant> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/customer-portal/benefit-grants/{id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerBenefitGrant>(response, "json", {
      401: Unauthorized,
      403: CustomerPortalBenefitGrantsUpdate403Error,
      404: ResourceNotFound,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createBenefitGrantsService(client: ClientBase) {
  return {
    list: listBenefitGrants(client),
    get: getBenefitGrants(client),
    update: updateBenefitGrants(client),
    iterList: iterListBenefitGrants(client),
  };
}

export type BenefitGrants = ReturnType<typeof createBenefitGrantsService>;
