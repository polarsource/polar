import type { ClientBase, RequestOptions } from "../../base";
import type {
  Benefit,
  BenefitCreate,
  BenefitCustomUpdate,
  BenefitDiscordUpdate,
  BenefitDownloadableFile,
  BenefitDownloadablesUpdate,
  BenefitFeatureFlagUpdate,
  BenefitGitHubRepositoryUpdate,
  BenefitGrant,
  BenefitLicenseKeysUpdate,
  BenefitMeterCreditUpdate,
  BenefitSlackSharedChannelUpdate,
  BenefitSortProperty,
  BenefitType,
  CatalogStatus,
  ListResourceBenefit,
  ListResourceBenefitDownloadableFile,
  ListResourceBenefitGrant,
  MetadataQuery,
} from "../models";

import {
  BenefitsCreate403Error,
  BenefitsDelete403Error,
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../errors";

export const listBenefits = (client: ClientBase) => {
  /**
   * List benefits.
   *
   * **Scopes**: `benefits:read` `benefits:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceBenefit}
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
      type?: BenefitType | BenefitType[] | null;
      id?: string | string[] | null;
      external_id?: string | string[] | null;
      exclude_id?: string | string[] | null;
      catalog_id?: string | string[] | null;
      catalog_status?: CatalogStatus | CatalogStatus[] | null;
      query?: string | null;
      page?: number;
      limit?: number;
      sorting?: BenefitSortProperty[] | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceBenefit> => {
    const pathParams = {};
    const queryParams = {
      organization_id: query?.organization_id,
      type: query?.type,
      id: query?.id,
      external_id: query?.external_id,
      exclude_id: query?.exclude_id,
      catalog_id: query?.catalog_id,
      catalog_status: query?.catalog_status,
      query: query?.query,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["-created_at"],
      metadata: query?.metadata,
    };
    const request = client.buildRequest("GET", "/v1/benefits/", pathParams, queryParams, undefined);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceBenefit>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List benefits.
 *
 * **Scopes**: `benefits:read` `benefits:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<Benefit>} A generator that yields items of type Benefit.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListBenefits = (client: ClientBase) => {
  return async function* (
    query?: {
      organization_id?: string | string[] | null;
      type?: BenefitType | BenefitType[] | null;
      id?: string | string[] | null;
      external_id?: string | string[] | null;
      exclude_id?: string | string[] | null;
      catalog_id?: string | string[] | null;
      catalog_status?: CatalogStatus | CatalogStatus[] | null;
      query?: string | null;
      page?: number;
      limit?: number;
      sorting?: BenefitSortProperty[] | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<Benefit> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listBenefits(client)({ ...query, page, limit }, requestOptions);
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
export const createBenefits = (client: ClientBase) => {
  /**
   * Create a benefit, for example license keys, file downloads or Discord access.
   *
   * **Scopes**: `benefits:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Benefit}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {BenefitsCreate403Error} Organization benefit limit reached.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (body: BenefitCreate, requestOptions?: RequestOptions): Promise<Benefit> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest("POST", "/v1/benefits/", pathParams, queryParams, body);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Benefit>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: BenefitsCreate403Error,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const getBenefits = (client: ClientBase) => {
  /**
   * Get a benefit by ID.
   *
   * **Scopes**: `benefits:read` `benefits:write`
   *
   * @param id
   * @param requestOptions - Request options
   * @returns {Benefit}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Benefit not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<Benefit> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/benefits/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Benefit>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const deleteBenefits = (client: ClientBase) => {
  /**
   * Delete a benefit.
   *
   * > [!WARNING]
   * > Every grants associated with the benefit will be revoked.
   * > Users will lose access to the benefit.
   *
   * **Scopes**: `benefits:write`
   *
   * @param id
   * @param requestOptions - Request options
   * @returns {void}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {BenefitsDelete403Error} This benefit is not deletable.
   * @throws {ResourceNotFound} Benefit not found.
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
      "/v1/benefits/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<void>(response, "none", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: BenefitsDelete403Error,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateBenefits = (client: ClientBase) => {
  /**
   * Update a benefit.
   *
   * **Scopes**: `benefits:write`
   *
   * @param id
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Benefit}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Benefit not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body:
      | BenefitCustomUpdate
      | BenefitDiscordUpdate
      | BenefitGitHubRepositoryUpdate
      | BenefitDownloadablesUpdate
      | BenefitLicenseKeysUpdate
      | BenefitMeterCreditUpdate
      | BenefitFeatureFlagUpdate
      | BenefitSlackSharedChannelUpdate,
    requestOptions?: RequestOptions,
  ): Promise<Benefit> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/benefits/{id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Benefit>(response, "json", {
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
export const filesBenefits = (client: ClientBase) => {
  /**
   * List the downloadable files for a benefit with their download statistics.
   *
   * **Scopes**: `benefits:read` `benefits:write`
   *
   * @param id
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceBenefitDownloadableFile}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Benefit not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    query?: {
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceBenefitDownloadableFile> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/benefits/{id}/files",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceBenefitDownloadableFile>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List the downloadable files for a benefit with their download statistics.
 *
 * **Scopes**: `benefits:read` `benefits:write`
 *
 * @param id
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<BenefitDownloadableFile>} A generator that yields items of type BenefitDownloadableFile.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {ResourceNotFound} Benefit not found.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterFilesBenefits = (client: ClientBase) => {
  return async function* (
    id: string,
    query?: {
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<BenefitDownloadableFile> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await filesBenefits(client)(id, { ...query, page, limit }, requestOptions);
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
export const grantsBenefits = (client: ClientBase) => {
  /**
   * List the individual grants for a benefit.
   *
   * It's especially useful to check if a user has been granted a benefit.
   *
   * **Scopes**: `benefits:read` `benefits:write`
   *
   * @param id
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceBenefitGrant}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Benefit not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    query?: {
      is_granted?: boolean | null;
      customer_id?: string | string[] | null;
      member_id?: string | string[] | null;
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceBenefitGrant> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {
      is_granted: query?.is_granted,
      customer_id: query?.customer_id,
      member_id: query?.member_id,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/benefits/{id}/grants",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceBenefitGrant>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List the individual grants for a benefit.
 *
 * It's especially useful to check if a user has been granted a benefit.
 *
 * **Scopes**: `benefits:read` `benefits:write`
 *
 * @param id
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<BenefitGrant>} A generator that yields items of type BenefitGrant.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {ResourceNotFound} Benefit not found.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterGrantsBenefits = (client: ClientBase) => {
  return async function* (
    id: string,
    query?: {
      is_granted?: boolean | null;
      customer_id?: string | string[] | null;
      member_id?: string | string[] | null;
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<BenefitGrant> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await grantsBenefits(client)(id, { ...query, page, limit }, requestOptions);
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

export function createBenefitsService(client: ClientBase) {
  return {
    list: listBenefits(client),
    create: createBenefits(client),
    get: getBenefits(client),
    delete: deleteBenefits(client),
    update: updateBenefits(client),
    files: filesBenefits(client),
    grants: grantsBenefits(client),
    iterList: iterListBenefits(client),
    iterFiles: iterFilesBenefits(client),
    iterGrants: iterGrantsBenefits(client),
  };
}

export type Benefits = ReturnType<typeof createBenefitsService>;
