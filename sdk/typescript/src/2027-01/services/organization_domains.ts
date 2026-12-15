import type { ClientBase, RequestOptions } from "../../base";
import type {
  ListResourceOrganizationDomain,
  OrganizationDomain,
  OrganizationDomainCreate,
} from "../models";

import {
  HTTPValidationError,
  InvalidRequestedOrganization,
  OrganizationDomainAlreadyExists,
  OrganizationDomainRequiredBySSO,
  OrganizationDomainVerifiedElsewhere,
  OrganizationDomainsCreate403Error,
  OrganizationDomainsDelete403Error,
  OrganizationDomainsList403Error,
  OrganizationDomainsVerify400Error,
  OrganizationDomainsVerify403Error,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../errors";

export const listOrganizationDomains = (client: ClientBase) => {
  /**
   * List the domains of an organization, verified or pending.
   *
   * **Scopes**: `organizations:read` `organizations:write`
   *
   * @param id
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceOrganizationDomain}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {OrganizationDomainsList403Error} You don't have the permission to manage the organization.
   * @throws {ResourceNotFound} Organization not found.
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
  ): Promise<ListResourceOrganizationDomain> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/organizations/{id}/domains/",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceOrganizationDomain>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: OrganizationDomainsList403Error,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List the domains of an organization, verified or pending.
 *
 * **Scopes**: `organizations:read` `organizations:write`
 *
 * @param id
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<OrganizationDomain>} A generator that yields items of type OrganizationDomain.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {OrganizationDomainsList403Error} You don't have the permission to manage the organization.
 * @throws {ResourceNotFound} Organization not found.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListOrganizationDomains = (client: ClientBase) => {
  return async function* (
    id: string,
    query?: {
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<OrganizationDomain> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listOrganizationDomains(client)(
        id,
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
export const createOrganizationDomains = (client: ClientBase) => {
  /**
   * Add a domain to an organization, pending verification.
   *
   * Add a DNS TXT record with the returned `verification_record_name` and
   * `verification_record_value`, then verify the domain.
   *
   * **Scopes**: `organizations:write`
   *
   * @param id
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {OrganizationDomain}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {OrganizationDomainsCreate403Error} You don't have the permission to manage the organization.
   * @throws {ResourceNotFound} Organization not found.
   * @throws {OrganizationDomainAlreadyExists} The domain is already added to this organization.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: OrganizationDomainCreate,
    requestOptions?: RequestOptions,
  ): Promise<OrganizationDomain> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/organizations/{id}/domains/",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<OrganizationDomain>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: OrganizationDomainsCreate403Error,
      404: ResourceNotFound,
      409: OrganizationDomainAlreadyExists,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const deleteOrganizationDomains = (client: ClientBase) => {
  /**
   * Remove a domain from an organization.
   *
   * Apple Pay and Google Pay stop on its hosts. The domain stays in the embed
   * hosts.
   *
   * **Scopes**: `organizations:write`
   *
   * @param domain_id
   * @param id
   * @param requestOptions - Request options
   * @returns {void}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {OrganizationDomainsDelete403Error} You don't have the permission to manage the organization.
   * @throws {ResourceNotFound} Organization or domain not found.
   * @throws {OrganizationDomainRequiredBySSO} The organization enforces SSO and this is its last verified domain.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (domain_id: string, id: string, requestOptions?: RequestOptions): Promise<void> => {
    const pathParams = {
      domain_id: domain_id,
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "DELETE",
      "/v1/organizations/{id}/domains/{domain_id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<void>(response, "none", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: OrganizationDomainsDelete403Error,
      404: ResourceNotFound,
      409: OrganizationDomainRequiredBySSO,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const verifyOrganizationDomains = (client: ClientBase) => {
  /**
   * Verify a domain by looking up its DNS TXT record.
   *
   * Adds the domain and its subdomains to the embed hosts. Once the organization
   * can take payments, Apple Pay and Google Pay work on them. DNS changes can
   * take a few minutes to propagate: retry on a 400. Verifying a verified domain
   * returns it unchanged.
   *
   * **Scopes**: `organizations:write`
   *
   * @param domain_id
   * @param id
   * @param requestOptions - Request options
   * @returns {OrganizationDomain}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {OrganizationDomainsVerify400Error} The DNS TXT record was not found.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {OrganizationDomainsVerify403Error} You don't have the permission to manage the organization.
   * @throws {ResourceNotFound} Organization or domain not found.
   * @throws {OrganizationDomainVerifiedElsewhere} Another organization already verified the domain.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    domain_id: string,
    id: string,
    requestOptions?: RequestOptions,
  ): Promise<OrganizationDomain> => {
    const pathParams = {
      domain_id: domain_id,
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/organizations/{id}/domains/{domain_id}/verify",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<OrganizationDomain>(response, "json", {
      400: OrganizationDomainsVerify400Error,
      401: Unauthorized,
      403: OrganizationDomainsVerify403Error,
      404: ResourceNotFound,
      409: OrganizationDomainVerifiedElsewhere,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createOrganizationDomainsService(client: ClientBase) {
  return {
    list: listOrganizationDomains(client),
    create: createOrganizationDomains(client),
    delete: deleteOrganizationDomains(client),
    verify: verifyOrganizationDomains(client),
    iterList: iterListOrganizationDomains(client),
  };
}

export type OrganizationDomains = ReturnType<typeof createOrganizationDomainsService>;
