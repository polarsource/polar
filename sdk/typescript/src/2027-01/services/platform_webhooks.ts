import type { ClientBase, RequestOptions } from "../../base";
import type {
  ListResourcePlatformWebhookEndpoint,
  ListResourceWebhookDelivery,
  PlatformWebhookEndpoint,
  PlatformWebhookEndpointCreate,
  PlatformWebhookEndpointUpdate,
  PlatformWebhookEndpointWithSecret,
  WebhookDelivery,
  WebhookEventType,
} from "../models";

import { HTTPValidationError, ResourceNotFound } from "../errors";

export const listEndpointsPlatformWebhooks = (client: ClientBase) => {
  /**
   * List webhook endpoints owned by the platform.
   *
   * **Scopes**: `platform:webhooks:read` `platform:webhooks:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourcePlatformWebhookEndpoint}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {HTTPValidationError} Validation Error
   */
  return async (
    query?: {
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourcePlatformWebhookEndpoint> => {
    const pathParams = {};
    const queryParams = {
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/platforms/webhooks/endpoints",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourcePlatformWebhookEndpoint>(response, "json", {
      422: HTTPValidationError,
    });
  };
};
/**
 * List webhook endpoints owned by the platform.
 *
 * **Scopes**: `platform:webhooks:read` `platform:webhooks:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<PlatformWebhookEndpoint>} A generator that yields items of type PlatformWebhookEndpoint.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {HTTPValidationError} Validation Error
 */
export const iterListEndpointsPlatformWebhooks = (client: ClientBase) => {
  return async function* (
    query?: {
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<PlatformWebhookEndpoint> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listEndpointsPlatformWebhooks(client)(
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
export const createEndpointPlatformWebhooks = (client: ClientBase) => {
  /**
   * Subscribe to events from all organizations managed by this platform.
   *
   * Save the signing secret. You can only retrieve it when creating the endpoint or rotating the secret.
   *
   * **Scopes**: `platform:webhooks:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {PlatformWebhookEndpointWithSecret}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {HTTPValidationError} Validation Error
   */
  return async (
    body: PlatformWebhookEndpointCreate,
    requestOptions?: RequestOptions,
  ): Promise<PlatformWebhookEndpointWithSecret> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/platforms/webhooks/endpoints",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<PlatformWebhookEndpointWithSecret>(response, "json", {
      422: HTTPValidationError,
    });
  };
};
export const getEndpointPlatformWebhooks = (client: ClientBase) => {
  /**
   * Get a platform webhook endpoint by ID.
   *
   * **Scopes**: `platform:webhooks:read` `platform:webhooks:write`
   *
   * @param id - The webhook endpoint ID.
   * @param requestOptions - Request options
   * @returns {PlatformWebhookEndpoint}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {ResourceNotFound} Webhook endpoint not found.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<PlatformWebhookEndpoint> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/platforms/webhooks/endpoints/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<PlatformWebhookEndpoint>(response, "json", {
      404: ResourceNotFound,
      422: HTTPValidationError,
    });
  };
};
export const deleteEndpointPlatformWebhooks = (client: ClientBase) => {
  /**
   * Delete a platform webhook endpoint.
   *
   * **Scopes**: `platform:webhooks:write`
   *
   * @param id - The webhook endpoint ID.
   * @param requestOptions - Request options
   * @returns {void}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {ResourceNotFound} Webhook endpoint not found.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<void> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "DELETE",
      "/v1/platforms/webhooks/endpoints/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<void>(response, "none", {
      404: ResourceNotFound,
      422: HTTPValidationError,
    });
  };
};
export const updateEndpointPlatformWebhooks = (client: ClientBase) => {
  /**
   * Update a platform webhook endpoint.
   *
   * **Scopes**: `platform:webhooks:write`
   *
   * @param id - The webhook endpoint ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {PlatformWebhookEndpoint}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {ResourceNotFound} Webhook endpoint not found.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (
    id: string,
    body: PlatformWebhookEndpointUpdate,
    requestOptions?: RequestOptions,
  ): Promise<PlatformWebhookEndpoint> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/platforms/webhooks/endpoints/{id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<PlatformWebhookEndpoint>(response, "json", {
      404: ResourceNotFound,
      422: HTTPValidationError,
    });
  };
};
export const resetEndpointSecretPlatformWebhooks = (client: ClientBase) => {
  /**
   * Rotate the signing secret for a platform webhook endpoint.
   *
   * **Scopes**: `platform:webhooks:write`
   *
   * @param id - The webhook endpoint ID.
   * @param requestOptions - Request options
   * @returns {PlatformWebhookEndpointWithSecret}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {ResourceNotFound} Webhook endpoint not found.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (
    id: string,
    requestOptions?: RequestOptions,
  ): Promise<PlatformWebhookEndpointWithSecret> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/platforms/webhooks/endpoints/{id}/secret",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<PlatformWebhookEndpointWithSecret>(response, "json", {
      404: ResourceNotFound,
      422: HTTPValidationError,
    });
  };
};
export const listDeliveriesPlatformWebhooks = (client: ClientBase) => {
  /**
   * List delivery attempts to platform-owned endpoints.
   *
   * **Scopes**: `platform:webhooks:read` `platform:webhooks:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceWebhookDelivery}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {HTTPValidationError} Validation Error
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
      "/v1/platforms/webhooks/deliveries",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceWebhookDelivery>(response, "json", {
      422: HTTPValidationError,
    });
  };
};
/**
 * List delivery attempts to platform-owned endpoints.
 *
 * **Scopes**: `platform:webhooks:read` `platform:webhooks:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<WebhookDelivery>} A generator that yields items of type WebhookDelivery.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {HTTPValidationError} Validation Error
 */
export const iterListDeliveriesPlatformWebhooks = (client: ClientBase) => {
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
      const response = await listDeliveriesPlatformWebhooks(client)(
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
export const redeliverEventPlatformWebhooks = (client: ClientBase) => {
  /**
   * Schedule a platform webhook event for redelivery.
   *
   * **Scopes**: `platform:webhooks:write`
   *
   * @param id - The webhook event ID.
   * @param requestOptions - Request options
   * @returns {unknown}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {ResourceNotFound} Not Found
   * @throws {HTTPValidationError} Validation Error
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<unknown> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/platforms/webhooks/events/{id}/redeliver",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<unknown>(response, "json", {
      404: ResourceNotFound,
      422: HTTPValidationError,
    });
  };
};

export function createPlatformWebhooksService(client: ClientBase) {
  return {
    listEndpoints: listEndpointsPlatformWebhooks(client),
    createEndpoint: createEndpointPlatformWebhooks(client),
    getEndpoint: getEndpointPlatformWebhooks(client),
    deleteEndpoint: deleteEndpointPlatformWebhooks(client),
    updateEndpoint: updateEndpointPlatformWebhooks(client),
    resetEndpointSecret: resetEndpointSecretPlatformWebhooks(client),
    listDeliveries: listDeliveriesPlatformWebhooks(client),
    redeliverEvent: redeliverEventPlatformWebhooks(client),
    iterListEndpoints: iterListEndpointsPlatformWebhooks(client),
    iterListDeliveries: iterListDeliveriesPlatformWebhooks(client),
  };
}

export type PlatformWebhooks = ReturnType<typeof createPlatformWebhooksService>;
