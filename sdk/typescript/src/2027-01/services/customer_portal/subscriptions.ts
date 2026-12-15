import type { ClientBase, RequestOptions } from "../../../base";
import type {
  CustomerSubscription,
  CustomerSubscriptionSortProperty,
  CustomerSubscriptionUpdate,
  ListResourceCustomerSubscription,
} from "../../models";

import {
  CustomerPortalSubscriptionsCancel403Error,
  CustomerPortalSubscriptionsUpdate403Error,
  CustomerPortalSubscriptionsUpdate409Error,
  HTTPValidationError,
  InsufficientScopeError,
  PaymentFailed,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../../errors";

export const listSubscriptions = (client: ClientBase) => {
  /**
   * List subscriptions of the authenticated customer.
   *
   * **Scopes**: `customer_portal:read` `customer_portal:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceCustomerSubscription}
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
      product_id?: string | string[] | null;
      active?: boolean | null;
      query?: string | null;
      page?: number;
      limit?: number;
      sorting?: CustomerSubscriptionSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceCustomerSubscription> => {
    const pathParams = {};
    const queryParams = {
      product_id: query?.product_id,
      active: query?.active,
      query: query?.query,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["-started_at"],
    };
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/subscriptions/",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceCustomerSubscription>(response, "json", {
      401: Unauthorized,
      403: InsufficientScopeError,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List subscriptions of the authenticated customer.
 *
 * **Scopes**: `customer_portal:read` `customer_portal:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<CustomerSubscription>} A generator that yields items of type CustomerSubscription.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListSubscriptions = (client: ClientBase) => {
  return async function* (
    query?: {
      product_id?: string | string[] | null;
      active?: boolean | null;
      query?: string | null;
      page?: number;
      limit?: number;
      sorting?: CustomerSubscriptionSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<CustomerSubscription> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listSubscriptions(client)({ ...query, page, limit }, requestOptions);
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
export const getSubscriptions = (client: ClientBase) => {
  /**
   * Get a subscription for the authenticated customer.
   *
   * **Scopes**: `customer_portal:read` `customer_portal:write`
   *
   * @param id - The subscription ID.
   * @param requestOptions - Request options
   * @returns {CustomerSubscription}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Customer subscription was not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<CustomerSubscription> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/subscriptions/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerSubscription>(response, "json", {
      401: Unauthorized,
      403: InsufficientScopeError,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const cancelSubscriptions = (client: ClientBase) => {
  /**
   * Cancel a subscription of the authenticated customer.
   *
   * @param id - The subscription ID.
   * @param requestOptions - Request options
   * @returns {CustomerSubscription}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {CustomerPortalSubscriptionsCancel403Error} Customer subscription is already canceled or will be at the end of the period, or the user lacks billing permissions.
   * @throws {ResourceNotFound} Customer subscription was not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<CustomerSubscription> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "DELETE",
      "/v1/customer-portal/subscriptions/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerSubscription>(response, "json", {
      401: Unauthorized,
      403: CustomerPortalSubscriptionsCancel403Error,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateSubscriptions = (client: ClientBase) => {
  /**
   * Update a subscription of the authenticated customer.
   *
   * @param id - The subscription ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {CustomerSubscription}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {PaymentFailed} Payment required to apply the subscription update.
   * @throws {CustomerPortalSubscriptionsUpdate403Error} Customer subscription is already canceled or will be at the end of the period, the user lacks billing permissions, or pausing/resuming is not enabled for the organization.
   * @throws {ResourceNotFound} Customer subscription was not found.
   * @throws {CustomerPortalSubscriptionsUpdate409Error} The subscription has no payment method to charge, or is not scheduled to be canceled.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: CustomerSubscriptionUpdate,
    requestOptions?: RequestOptions,
  ): Promise<CustomerSubscription> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/customer-portal/subscriptions/{id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerSubscription>(response, "json", {
      401: Unauthorized,
      402: PaymentFailed,
      403: CustomerPortalSubscriptionsUpdate403Error,
      404: ResourceNotFound,
      409: CustomerPortalSubscriptionsUpdate409Error,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createSubscriptionsService(client: ClientBase) {
  return {
    list: listSubscriptions(client),
    get: getSubscriptions(client),
    cancel: cancelSubscriptions(client),
    update: updateSubscriptions(client),
    iterList: iterListSubscriptions(client),
  };
}

export type Subscriptions = ReturnType<typeof createSubscriptionsService>;
