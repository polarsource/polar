import type { ClientBase, RequestOptions } from "../../base";
import type {
  AggregationFunction,
  CatalogStatus,
  ListResourceMeter,
  MetadataQuery,
  Meter,
  MeterCreate,
  MeterQuantities,
  MeterSortProperty,
  MeterUpdate,
  TimeInterval,
  Timezone,
} from "../models";

import {
  AmbiguousExternalMeterID,
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../errors";

export const listMeters = (client: ClientBase) => {
  /**
   * List meters.
   *
   * **Scopes**: `meters:read` `meters:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceMeter}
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
      external_id?: string | string[] | null;
      catalog_id?: string | string[] | null;
      catalog_status?: CatalogStatus | CatalogStatus[] | null;
      query?: string | null;
      is_archived?: boolean | null;
      page?: number;
      limit?: number;
      sorting?: MeterSortProperty[] | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceMeter> => {
    const pathParams = {};
    const queryParams = {
      organization_id: query?.organization_id,
      external_id: query?.external_id,
      catalog_id: query?.catalog_id,
      catalog_status: query?.catalog_status,
      query: query?.query,
      is_archived: query?.is_archived,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["name"],
      metadata: query?.metadata,
    };
    const request = client.buildRequest("GET", "/v1/meters/", pathParams, queryParams, undefined);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceMeter>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List meters.
 *
 * **Scopes**: `meters:read` `meters:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<Meter>} A generator that yields items of type Meter.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListMeters = (client: ClientBase) => {
  return async function* (
    query?: {
      organization_id?: string | string[] | null;
      external_id?: string | string[] | null;
      catalog_id?: string | string[] | null;
      catalog_status?: CatalogStatus | CatalogStatus[] | null;
      query?: string | null;
      is_archived?: boolean | null;
      page?: number;
      limit?: number;
      sorting?: MeterSortProperty[] | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<Meter> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listMeters(client)({ ...query, page, limit }, requestOptions);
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
export const createMeters = (client: ClientBase) => {
  /**
   * Create a meter.
   *
   * **Scopes**: `meters:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Meter}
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
  return async (body: MeterCreate, requestOptions?: RequestOptions): Promise<Meter> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest("POST", "/v1/meters/", pathParams, queryParams, body);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Meter>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const getExternalMeters = (client: ClientBase) => {
  /**
   * Get a meter by external ID.
   *
   * **Scopes**: `meters:read` `meters:write`
   *
   * @param external_id
   * @param requestOptions - Request options
   * @returns {Meter}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Meter not found.
   * @throws {AmbiguousExternalMeterID} The external ID matches meters in several accessible organizations.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (external_id: string, requestOptions?: RequestOptions): Promise<Meter> => {
    const pathParams = {
      external_id: external_id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/meters/external/{external_id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Meter>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      409: AmbiguousExternalMeterID,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const getMeters = (client: ClientBase) => {
  /**
   * Get a meter by ID.
   *
   * **Scopes**: `meters:read` `meters:write`
   *
   * @param id - The meter ID.
   * @param requestOptions - Request options
   * @returns {Meter}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Meter not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<Meter> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/meters/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Meter>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateMeters = (client: ClientBase) => {
  /**
   * Update a meter.
   *
   * **Scopes**: `meters:write`
   *
   * @param id - The meter ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Meter}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Meter not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, body: MeterUpdate, requestOptions?: RequestOptions): Promise<Meter> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest("PATCH", "/v1/meters/{id}", pathParams, queryParams, body);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Meter>(response, "json", {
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
export const quantitiesMeters = (client: ClientBase) => {
  /**
   * Get quantities of a meter over a time period.
   *
   * **Scopes**: `meters:read` `meters:write`
   *
   * @param id - The meter ID.
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {MeterQuantities}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Meter not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    query: {
      start_timestamp: string;
      end_timestamp: string;
      interval: TimeInterval;
      timezone?: Timezone;
      customer_id?: string | string[] | null;
      external_customer_id?: string | string[] | null;
      customer_aggregation_function?: AggregationFunction | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): Promise<MeterQuantities> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {
      start_timestamp: query.start_timestamp,
      end_timestamp: query.end_timestamp,
      interval: query.interval,
      timezone: query?.timezone ?? "UTC",
      customer_id: query?.customer_id,
      external_customer_id: query?.external_customer_id,
      customer_aggregation_function: query?.customer_aggregation_function,
      metadata: query?.metadata,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/meters/{id}/quantities",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<MeterQuantities>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createMetersService(client: ClientBase) {
  return {
    list: listMeters(client),
    create: createMeters(client),
    getExternal: getExternalMeters(client),
    get: getMeters(client),
    update: updateMeters(client),
    quantities: quantitiesMeters(client),
    iterList: iterListMeters(client),
  };
}

export type Meters = ReturnType<typeof createMetersService>;
