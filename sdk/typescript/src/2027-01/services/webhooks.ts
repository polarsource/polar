import type { ClientBase, RequestOptions } from "../../base";
import type {
  ListResourceWebhookDelivery,
  ListResourceWebhookEndpoint,
  WebhookDelivery,
  WebhookEndpoint,
  WebhookEndpointCreate,
  WebhookEndpointUpdate,
  WebhookEventType,
  WebhookFormat,
} from "../models";

import {
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../errors";

export const listWebhookEndpointsWebhooks = (client: ClientBase) => {
  /**
   * List webhook endpoints.
   *
   * **Scopes**: `webhooks:read` `webhooks:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceWebhookEndpoint}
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
      format?: WebhookFormat | WebhookFormat[] | null;
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceWebhookEndpoint> => {
    const pathParams = {};
    const queryParams = {
      organization_id: query?.organization_id,
      format: query?.format,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/webhooks/endpoints",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceWebhookEndpoint>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List webhook endpoints.
 *
 * **Scopes**: `webhooks:read` `webhooks:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<WebhookEndpoint>} A generator that yields items of type WebhookEndpoint.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListWebhookEndpointsWebhooks = (client: ClientBase) => {
  return async function* (
    query?: {
      organization_id?: string | string[] | null;
      format?: WebhookFormat | WebhookFormat[] | null;
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<WebhookEndpoint> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listWebhookEndpointsWebhooks(client)(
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
export const createWebhookEndpointWebhooks = (client: ClientBase) => {
  /**
   * Create a webhook endpoint.
   *
   * **Scopes**: `webhooks:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {WebhookEndpoint}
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
  return async (
    body: WebhookEndpointCreate,
    requestOptions?: RequestOptions,
  ): Promise<WebhookEndpoint> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/webhooks/endpoints",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<WebhookEndpoint>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const getWebhookEndpointWebhooks = (client: ClientBase) => {
  /**
   * Get a webhook endpoint by ID.
   *
   * **Scopes**: `webhooks:read` `webhooks:write`
   *
   * @param id - The webhook endpoint ID.
   * @param requestOptions - Request options
   * @returns {WebhookEndpoint}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Webhook endpoint not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<WebhookEndpoint> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/webhooks/endpoints/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<WebhookEndpoint>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const deleteWebhookEndpointWebhooks = (client: ClientBase) => {
  /**
   * Delete a webhook endpoint.
   *
   * **Scopes**: `webhooks:write`
   *
   * @param id - The webhook endpoint ID.
   * @param requestOptions - Request options
   * @returns {void}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Webhook endpoint not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<void> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "DELETE",
      "/v1/webhooks/endpoints/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<void>(response, "none", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateWebhookEndpointWebhooks = (client: ClientBase) => {
  /**
   * Update a webhook endpoint.
   *
   * **Scopes**: `webhooks:write`
   *
   * @param id - The webhook endpoint ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {WebhookEndpoint}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Webhook endpoint not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: WebhookEndpointUpdate,
    requestOptions?: RequestOptions,
  ): Promise<WebhookEndpoint> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/webhooks/endpoints/{id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<WebhookEndpoint>(response, "json", {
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
export const resetWebhookEndpointSecretWebhooks = (client: ClientBase) => {
  /**
   * Regenerate a webhook endpoint secret.
   *
   * **Scopes**: `webhooks:write`
   *
   * @param id - The webhook endpoint ID.
   * @param requestOptions - Request options
   * @returns {WebhookEndpoint}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Webhook endpoint not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<WebhookEndpoint> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/webhooks/endpoints/{id}/secret",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<WebhookEndpoint>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const listWebhookDeliveriesWebhooks = (client: ClientBase) => {
  /**
   * List webhook deliveries.
   *
   * Deliveries are all the attempts to deliver a webhook event to an endpoint.
   *
   * **Scopes**: `webhooks:read` `webhooks:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceWebhookDelivery}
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
      endpoint_id?: string | string[] | null;
      start_timestamp?: string | null;
      end_timestamp?: string | null;
      succeeded?: boolean | null;
      query?: string | null;
      http_code_class?: ("2xx" | "3xx" | "4xx" | "5xx") | null;
      event_type?: WebhookEventType | WebhookEventType[] | null;
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceWebhookDelivery> => {
    const pathParams = {};
    const queryParams = {
      endpoint_id: query?.endpoint_id,
      start_timestamp: query?.start_timestamp,
      end_timestamp: query?.end_timestamp,
      succeeded: query?.succeeded,
      query: query?.query,
      http_code_class: query?.http_code_class,
      event_type: query?.event_type,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/webhooks/deliveries",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceWebhookDelivery>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List webhook deliveries.
 *
 * Deliveries are all the attempts to deliver a webhook event to an endpoint.
 *
 * **Scopes**: `webhooks:read` `webhooks:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<WebhookDelivery>} A generator that yields items of type WebhookDelivery.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListWebhookDeliveriesWebhooks = (client: ClientBase) => {
  return async function* (
    query?: {
      endpoint_id?: string | string[] | null;
      start_timestamp?: string | null;
      end_timestamp?: string | null;
      succeeded?: boolean | null;
      query?: string | null;
      http_code_class?: ("2xx" | "3xx" | "4xx" | "5xx") | null;
      event_type?: WebhookEventType | WebhookEventType[] | null;
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<WebhookDelivery> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listWebhookDeliveriesWebhooks(client)(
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
export const redeliverWebhookEventWebhooks = (client: ClientBase) => {
  /**
   * Schedule the re-delivery of a webhook event.
   *
   * **Scopes**: `webhooks:write`
   *
   * @param id - The webhook event ID.
   * @param requestOptions - Request options
   * @returns {unknown}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Webhook event not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<unknown> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/webhooks/events/{id}/redeliver",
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
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createWebhooksService(client: ClientBase) {
  return {
    listWebhookEndpoints: listWebhookEndpointsWebhooks(client),
    createWebhookEndpoint: createWebhookEndpointWebhooks(client),
    getWebhookEndpoint: getWebhookEndpointWebhooks(client),
    deleteWebhookEndpoint: deleteWebhookEndpointWebhooks(client),
    updateWebhookEndpoint: updateWebhookEndpointWebhooks(client),
    resetWebhookEndpointSecret: resetWebhookEndpointSecretWebhooks(client),
    listWebhookDeliveries: listWebhookDeliveriesWebhooks(client),
    redeliverWebhookEvent: redeliverWebhookEventWebhooks(client),
    iterListWebhookEndpoints: iterListWebhookEndpointsWebhooks(client),
    iterListWebhookDeliveries: iterListWebhookDeliveriesWebhooks(client),
  };
}

export type Webhooks = ReturnType<typeof createWebhooksService>;
