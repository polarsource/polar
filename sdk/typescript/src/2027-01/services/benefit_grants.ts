import type { ClientBase, RequestOptions } from "../../base";
import type { CatalogReference, NoConfig, References } from "../../references";
import type {
  BenefitGrant,
  BenefitGrantCreate,
  BenefitGrantCreateExternal,
  BenefitGrantSortProperty,
  BenefitGrantUpdate,
  ListResourceBenefitGrant,
} from "../models";

import {
  BenefitGrantAlreadyExists,
  BenefitGrantsUpdate403Error,
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../errors";

export const listBenefitGrants = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * List benefit grants across all benefits accessible to the authenticated subject.
   *
   * **Scopes**: `benefits:read` `benefits:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceBenefitGrant}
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
      customer_id?: string | string[] | null;
      external_customer_id?: string | string[] | null;
      benefit_id?: string | string[] | null;
      external_benefit_id?:
        | CatalogReference<R, "benefits">
        | CatalogReference<R, "benefits">[]
        | null;
      member_id?: string | string[] | null;
      external_member_id?: string | string[] | null;
      is_granted?: boolean | null;
      page?: number;
      limit?: number;
      sorting?: BenefitGrantSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceBenefitGrant> => {
    const pathParams = {};
    const queryParams = {
      organization_id: query?.organization_id,
      customer_id: query?.customer_id,
      external_customer_id: query?.external_customer_id,
      benefit_id: query?.benefit_id,
      external_benefit_id: query?.external_benefit_id,
      member_id: query?.member_id,
      external_member_id: query?.external_member_id,
      is_granted: query?.is_granted,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["-created_at"],
    };
    const request = client.buildRequest(
      "GET",
      "/v1/benefit-grants/",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceBenefitGrant>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List benefit grants across all benefits accessible to the authenticated subject.
 *
 * **Scopes**: `benefits:read` `benefits:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<BenefitGrant>} A generator that yields items of type BenefitGrant.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListBenefitGrants = <R extends References = NoConfig>(client: ClientBase) => {
  return async function* (
    query?: {
      organization_id?: string | string[] | null;
      customer_id?: string | string[] | null;
      external_customer_id?: string | string[] | null;
      benefit_id?: string | string[] | null;
      external_benefit_id?:
        | CatalogReference<R, "benefits">
        | CatalogReference<R, "benefits">[]
        | null;
      member_id?: string | string[] | null;
      external_member_id?: string | string[] | null;
      is_granted?: boolean | null;
      page?: number;
      limit?: number;
      sorting?: BenefitGrantSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<BenefitGrant> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listBenefitGrants<R>(client)(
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
export const createBenefitGrants = <R extends References = NoConfig>(client: ClientBase) => {
  /**
   * Manually grant a benefit to a customer or one of their members.
   *
   * Use either Polar IDs for every reference or external IDs for every reference.
   * Fulfillment is asynchronous: the returned grant may not yet be granted.
   * Meter-credit benefits cannot be granted manually.
   *
   * **Scopes**: `benefits:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {BenefitGrant}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {BenefitGrantAlreadyExists} Conflict
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    body: BenefitGrantCreate | BenefitGrantCreateExternal<R>,
    requestOptions?: RequestOptions,
  ): Promise<BenefitGrant> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/benefit-grants/",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<BenefitGrant>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      409: BenefitGrantAlreadyExists,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const revokeBenefitGrants = (client: ClientBase) => {
  /**
   * Manually revoke a benefit grant, including grants from purchases.
   *
   * Revocation is asynchronous. Once manually revoked, this grant cannot be
   * reactivated by renewal or fulfillment retries. Other grants may still
   * provide access to the benefit. To undo a manual revocation, update the grant.
   * Repeating this request is safe.
   *
   * **Scopes**: `benefits:write`
   *
   * @param id
   * @param requestOptions - Request options
   * @returns {BenefitGrant}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Not Found
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<BenefitGrant> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "DELETE",
      "/v1/benefit-grants/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<BenefitGrant>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateBenefitGrants = (client: ClientBase) => {
  /**
   * Undo a manual revocation by setting `manually_revoked_at` to `None`.
   *
   * The grant keeps its original recipient and purchase, if any.
   * Fulfillment is asynchronous. Repeating this request is safe.
   * A purchase-scoped benefit is re-granted if the purchase still provides access.
   *
   * **Scopes**: `benefits:write`
   *
   * @param id
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {BenefitGrant}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {BenefitGrantsUpdate403Error} Forbidden
   * @throws {ResourceNotFound} Not Found
   * @throws {BenefitGrantAlreadyExists} Conflict
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: BenefitGrantUpdate,
    requestOptions?: RequestOptions,
  ): Promise<BenefitGrant> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/benefit-grants/{id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<BenefitGrant>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: BenefitGrantsUpdate403Error,
      404: ResourceNotFound,
      409: BenefitGrantAlreadyExists,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createBenefitGrantsService<R extends References = NoConfig>(client: ClientBase) {
  return {
    list: listBenefitGrants<R>(client),
    create: createBenefitGrants<R>(client),
    revoke: revokeBenefitGrants(client),
    update: updateBenefitGrants(client),
    iterList: iterListBenefitGrants<R>(client),
  };
}

export type BenefitGrants<R extends References = NoConfig> = ReturnType<
  typeof createBenefitGrantsService<R>
>;
