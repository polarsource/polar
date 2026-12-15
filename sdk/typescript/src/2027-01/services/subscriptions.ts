import type { ClientBase, RequestOptions } from "../../base";
import type { CatalogReference, NoConfig, References } from "../../references";
import type {
  CustomerCancellationReason,
  ListResourceSubscription,
  MetadataQuery,
  Subscription,
  SubscriptionCreateCustomer,
  SubscriptionCreateExternal,
  SubscriptionCreateExternalCustomer,
  SubscriptionSortProperty,
  SubscriptionStatus,
  SubscriptionUpdate,
} from "../models";

import {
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
} from "../errors";

export const listSubscriptions = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * List subscriptions.
   *
   * **Scopes**: `subscriptions:read` `subscriptions:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceSubscription}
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
      customer_id?: string | string[] | null;
      external_customer_id?: string | string[] | null;
      discount_id?: string | string[] | null;
      active?: boolean | null;
      status?: SubscriptionStatus | SubscriptionStatus[] | null;
      cancel_at_period_end?: boolean | null;
      customer_cancellation_reason?:
        | CustomerCancellationReason
        | CustomerCancellationReason[]
        | null;
      canceled_at_after?: string | null;
      canceled_at_before?: string | null;
      started_after?: string | null;
      started_before?: string | null;
      query?: string | null;
      page?: number;
      limit?: number;
      sorting?: SubscriptionSortProperty[] | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceSubscription> => {
    const pathParams = {};
    const queryParams = {
      organization_id: query?.organization_id,
      product_id: query?.product_id,
      external_product_id: query?.external_product_id,
      customer_id: query?.customer_id,
      external_customer_id: query?.external_customer_id,
      discount_id: query?.discount_id,
      active: query?.active,
      status: query?.status,
      cancel_at_period_end: query?.cancel_at_period_end,
      customer_cancellation_reason: query?.customer_cancellation_reason,
      canceled_at_after: query?.canceled_at_after,
      canceled_at_before: query?.canceled_at_before,
      started_after: query?.started_after,
      started_before: query?.started_before,
      query: query?.query,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["-started_at"],
      metadata: query?.metadata,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/subscriptions/",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceSubscription>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List subscriptions.
 *
 * **Scopes**: `subscriptions:read` `subscriptions:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<Subscription>} A generator that yields items of type Subscription.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListSubscriptions = <R extends References = NoConfig>(client: ClientBase) => {
  return async function* (
    query?: {
      organization_id?: string | string[] | null;
      product_id?: string | string[] | null;
      external_product_id?:
        | CatalogReference<R, "products">
        | CatalogReference<R, "products">[]
        | null;
      customer_id?: string | string[] | null;
      external_customer_id?: string | string[] | null;
      discount_id?: string | string[] | null;
      active?: boolean | null;
      status?: SubscriptionStatus | SubscriptionStatus[] | null;
      cancel_at_period_end?: boolean | null;
      customer_cancellation_reason?:
        | CustomerCancellationReason
        | CustomerCancellationReason[]
        | null;
      canceled_at_after?: string | null;
      canceled_at_before?: string | null;
      started_after?: string | null;
      started_before?: string | null;
      query?: string | null;
      page?: number;
      limit?: number;
      sorting?: SubscriptionSortProperty[] | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<Subscription> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listSubscriptions<R>(client)(
        { ...query, page, limit },
        requestOptions,
      );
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
export const createSubscriptions = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * Create a subscription programmatically.
   *
   * Supports free products and paid products with a trial that does not require
   * upfront payment setup. Paid subscriptions start with the product's configured
   * trial period. For other paid products, use the checkout flow.
   *
   * Reference the customer by Polar ID or external ID. Reference the product by
   * Polar ID, or by external ID together with an external customer ID.
   *
   * No initial order will be created and no confirmation email will be sent.
   *
   * **Scopes**: `subscriptions:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Subscription}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {SubscriptionsCreate409Error} Conflict
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    body:
      | SubscriptionCreateCustomer
      | SubscriptionCreateExternalCustomer
      | SubscriptionCreateExternal<R>,
    requestOptions?: RequestOptions,
  ): Promise<Subscription> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/subscriptions/",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Subscription>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      409: SubscriptionsCreate409Error,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const getSubscriptions = (client: ClientBase) => {
  /**
   * Get a subscription by ID.
   *
   * **Scopes**: `subscriptions:read` `subscriptions:write`
   *
   * @param id - The subscription ID.
   * @param requestOptions - Request options
   * @returns {Subscription}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Subscription not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<Subscription> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/subscriptions/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Subscription>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const revokeSubscriptions = (client: ClientBase) => {
  /**
   * Revoke a subscription, i.e cancel immediately.
   *
   * **Scopes**: `subscriptions:write`
   *
   * @param id - The subscription ID.
   * @param requestOptions - Request options
   * @returns {Subscription}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {SubscriptionsRevoke403Error} This subscription is already revoked.
   * @throws {ResourceNotFound} Subscription not found.
   * @throws {SubscriptionLocked} Subscription is pending an update.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<Subscription> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "DELETE",
      "/v1/subscriptions/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Subscription>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: SubscriptionsRevoke403Error,
      404: ResourceNotFound,
      409: SubscriptionLocked,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateSubscriptions = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * Update a subscription.
   *
   * **Scopes**: `subscriptions:write`
   *
   * @param id - The subscription ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Subscription}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {SubscriptionsUpdate402Error} The charge failed, or requires customer authentication that can't be completed off-session.
   * @throws {SubscriptionsUpdate403Error} Subscription is already canceled or will be at the end of the period, is not active, or the organization is not ready to renew subscriptions.
   * @throws {ResourceNotFound} Subscription not found.
   * @throws {SubscriptionsUpdate409Error} Subscription is pending an update, or is not scheduled to be canceled.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: SubscriptionUpdate<R>,
    requestOptions?: RequestOptions,
  ): Promise<Subscription> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/subscriptions/{id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Subscription>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      402: SubscriptionsUpdate402Error,
      403: SubscriptionsUpdate403Error,
      404: ResourceNotFound,
      409: SubscriptionsUpdate409Error,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createSubscriptionsService<R extends References = NoConfig>(client: ClientBase) {
  return {
    list: listSubscriptions<R>(client),
    create: createSubscriptions<R>(client),
    get: getSubscriptions(client),
    revoke: revokeSubscriptions(client),
    update: updateSubscriptions<R>(client),
    iterList: iterListSubscriptions<R>(client),
  };
}

export type Subscriptions<R extends References = NoConfig> = ReturnType<
  typeof createSubscriptionsService<R>
>;
