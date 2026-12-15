import type { ClientBase, RequestOptions } from "../../base";
import type { CatalogReference, NoConfig, References } from "../../references";
import type {
  MetricsLimits,
  MetricsResponse,
  ProductBillingType,
  TimeInterval,
  Timezone,
} from "../models";

import {
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  RateLimitExceeded,
  Unauthorized,
} from "../errors";

export const getMetrics = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * Get metrics about your orders and subscriptions.
   *
   * Currency values are output in cents.
   *
   * **Scopes**: `metrics:read`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {MetricsResponse}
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
    query: {
      start_date: string;
      end_date: string;
      timezone?: Timezone;
      interval: TimeInterval;
      organization_id?: string | string[] | null;
      product_id?: string | string[] | null;
      external_product_id?:
        | CatalogReference<R, "products">
        | CatalogReference<R, "products">[]
        | null;
      billing_type?: ProductBillingType | ProductBillingType[] | null;
      customer_id?: string | string[] | null;
      metrics?: string[] | null;
    },
    requestOptions?: RequestOptions,
  ): Promise<MetricsResponse> => {
    const pathParams = {};
    const queryParams = {
      start_date: query.start_date,
      end_date: query.end_date,
      timezone: query?.timezone ?? "UTC",
      interval: query.interval,
      organization_id: query?.organization_id,
      product_id: query?.product_id,
      external_product_id: query?.external_product_id,
      billing_type: query?.billing_type,
      customer_id: query?.customer_id,
      metrics: query?.metrics,
    };
    const request = client.buildRequest("GET", "/v1/metrics/", pathParams, queryParams, undefined);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<MetricsResponse>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const limitsMetrics = (client: ClientBase) => {
  /**
   * Get the interval limits for the metrics endpoint.
   *
   * **Scopes**: `metrics:read`
   *
   * @param requestOptions - Request options
   * @returns {MetricsLimits}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (requestOptions?: RequestOptions): Promise<MetricsLimits> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/metrics/limits",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<MetricsLimits>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      429: RateLimitExceeded,
    });
  };
};

export function createMetricsService<R extends References = NoConfig>(client: ClientBase) {
  return {
    get: getMetrics<R>(client),
    limits: limitsMetrics(client),
  };
}

export type Metrics<R extends References = NoConfig> = ReturnType<typeof createMetricsService<R>>;
