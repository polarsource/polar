import type { ClientBase, RequestOptions } from "../../base";
import type { CatalogReference, NoConfig, References } from "../../references";
import type {
  Checkout,
  CheckoutConfirm,
  CheckoutCreate,
  CheckoutPublic,
  CheckoutPublicConfirmed,
  CheckoutSortProperty,
  CheckoutStatus,
  CheckoutUpdate,
  CheckoutUpdatePublic,
  ListResourceCheckout,
} from "../models";

import {
  CheckoutLocked,
  CheckoutsClientConfirm400Error,
  CheckoutsClientConfirm403Error,
  CheckoutsClientUpdate403Error,
  CheckoutsUpdate403Error,
  ExpiredCheckoutError,
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  InvalidTokenError,
  NotPermitted,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../errors";

export const listCheckouts = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * List checkout sessions.
   *
   * **Scopes**: `checkouts:read` `checkouts:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceCheckout}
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
      status?: CheckoutStatus | CheckoutStatus[] | null;
      query?: string | null;
      created_after?: string | null;
      created_before?: string | null;
      page?: number;
      limit?: number;
      sorting?: CheckoutSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceCheckout> => {
    const pathParams = {};
    const queryParams = {
      organization_id: query?.organization_id,
      product_id: query?.product_id,
      external_product_id: query?.external_product_id,
      customer_id: query?.customer_id,
      external_customer_id: query?.external_customer_id,
      status: query?.status,
      query: query?.query,
      created_after: query?.created_after,
      created_before: query?.created_before,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["-created_at"],
    };
    const request = client.buildRequest(
      "GET",
      "/v1/checkouts/",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceCheckout>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List checkout sessions.
 *
 * **Scopes**: `checkouts:read` `checkouts:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<Checkout>} A generator that yields items of type Checkout.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListCheckouts = <R extends References = NoConfig>(client: ClientBase) => {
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
      status?: CheckoutStatus | CheckoutStatus[] | null;
      query?: string | null;
      created_after?: string | null;
      created_before?: string | null;
      page?: number;
      limit?: number;
      sorting?: CheckoutSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<Checkout> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listCheckouts<R>(client)({ ...query, page, limit }, requestOptions);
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
export const createCheckouts = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * Create a checkout session.
   *
   * **Scopes**: `checkouts:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Checkout}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (body: CheckoutCreate<R>, requestOptions?: RequestOptions): Promise<Checkout> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest("POST", "/v1/checkouts/", pathParams, queryParams, body);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Checkout>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const getCheckouts = (client: ClientBase) => {
  /**
   * Get a checkout session by ID.
   *
   * **Scopes**: `checkouts:read` `checkouts:write`
   *
   * @param id - The checkout session ID.
   * @param requestOptions - Request options
   * @returns {Checkout}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Checkout session not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<Checkout> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/checkouts/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Checkout>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateCheckouts = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * Update a checkout session.
   *
   * **Scopes**: `checkouts:write`
   *
   * @param id - The checkout session ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Checkout}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {CheckoutsUpdate403Error} The checkout is expired, the customer already has an active subscription, or the organization is not ready to accept payments.
   * @throws {ResourceNotFound} Checkout session not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: CheckoutUpdate<R>,
    requestOptions?: RequestOptions,
  ): Promise<Checkout> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/checkouts/{id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Checkout>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: CheckoutsUpdate403Error,
      404: ResourceNotFound,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const clientGetCheckouts = (client: ClientBase) => {
  /**
   * Get a checkout session by client secret.
   *
   * @param client_secret - The checkout session client secret.
   * @param requestOptions - Request options
   * @returns {CheckoutPublic}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {NotPermitted} The organization is not allowed to accept payments.
   * @throws {ResourceNotFound} Checkout session not found.
   * @throws {ExpiredCheckoutError} The checkout session is expired.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    client_secret: string,
    requestOptions?: RequestOptions,
  ): Promise<CheckoutPublic> => {
    const pathParams = {
      client_secret: client_secret,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/checkouts/client/{client_secret}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CheckoutPublic>(response, "json", {
      403: NotPermitted,
      404: ResourceNotFound,
      410: ExpiredCheckoutError,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const clientUpdateCheckouts = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * Update a checkout session by client secret.
   *
   * @param client_secret - The checkout session client secret.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {CheckoutPublic}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {CheckoutsClientUpdate403Error} The checkout is expired, the customer already has an active subscription, or the organization is not ready to accept payments.
   * @throws {ResourceNotFound} Checkout session not found.
   * @throws {CheckoutLocked} The checkout session is being processed.
   * @throws {ExpiredCheckoutError} The checkout session is expired.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    client_secret: string,
    body: CheckoutUpdatePublic<R>,
    requestOptions?: RequestOptions,
  ): Promise<CheckoutPublic> => {
    const pathParams = {
      client_secret: client_secret,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/checkouts/client/{client_secret}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CheckoutPublic>(response, "json", {
      403: CheckoutsClientUpdate403Error,
      404: ResourceNotFound,
      409: CheckoutLocked,
      410: ExpiredCheckoutError,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const clientConfirmCheckouts = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * Confirm a checkout session by client secret.
   *
   * Orders and subscriptions will be processed.
   *
   * @param client_secret - The checkout session client secret.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {CheckoutPublicConfirmed}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {CheckoutsClientConfirm400Error} The payment failed or the shared payment token was rejected.
   * @throws {InvalidTokenError} The access token is expired, revoked or invalid.
   * @throws {CheckoutsClientConfirm403Error} The checkout is expired, the customer already has an active subscription, or the organization is not ready to accept payments.
   * @throws {ResourceNotFound} Checkout session not found.
   * @throws {CheckoutLocked} The checkout session is being processed.
   * @throws {ExpiredCheckoutError} The checkout session is expired.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    client_secret: string,
    body: CheckoutConfirm<R>,
    requestOptions?: RequestOptions,
  ): Promise<CheckoutPublicConfirmed> => {
    const pathParams = {
      client_secret: client_secret,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/checkouts/client/{client_secret}/confirm",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CheckoutPublicConfirmed>(response, "json", {
      400: CheckoutsClientConfirm400Error,
      401: InvalidTokenError,
      403: CheckoutsClientConfirm403Error,
      404: ResourceNotFound,
      409: CheckoutLocked,
      410: ExpiredCheckoutError,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createCheckoutsService<R extends References = NoConfig>(client: ClientBase) {
  return {
    list: listCheckouts<R>(client),
    create: createCheckouts<R>(client),
    get: getCheckouts(client),
    update: updateCheckouts<R>(client),
    clientGet: clientGetCheckouts(client),
    clientUpdate: clientUpdateCheckouts<R>(client),
    clientConfirm: clientConfirmCheckouts<R>(client),
    iterList: iterListCheckouts<R>(client),
  };
}

export type Checkouts<R extends References = NoConfig> = ReturnType<
  typeof createCheckoutsService<R>
>;
