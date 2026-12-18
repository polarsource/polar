import type { ClientBase, RequestOptions } from "../../base";
import type {
  ListResourceOrganization,
  Organization,
  OrganizationCreate,
  OrganizationEmbedHosts,
  OrganizationEmbedHostsAdd,
  OrganizationSortProperty,
  OrganizationUpdate,
} from "../models";

import {
  AmbiguousExternalOrganizationID,
  CannotCreateOrganizationError,
  HTTPValidationError,
  OrganizationsUpdate403Error,
  OrganizationsUpdate409Error,
  OrganizationsUpdateExternal403Error,
  OrganizationsUpdateExternal409Error,
  ResourceNotFound,
} from "../errors";

export const listOrganizations = (client: ClientBase) => {
  /**
   * List organizations.
   *
   * **Scopes**: `organizations:read` `organizations:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceOrganization}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {HTTPValidationError} Validation Error
   */
  return async (
    query?: {
      slug?: string | null;
      external_id?: string | string[] | null;
      page?: number;
      limit?: number;
      sorting?: OrganizationSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceOrganization> => {
    const pathParams = {};
    const queryParams = {
      slug: query?.slug,
      external_id: query?.external_id,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["created_at"],
    };
    const request = client.buildRequest(
      "GET",
      "/v1/organizations/",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceOrganization>(response, "json", {
      422: HTTPValidationError,
    });
  };
};
/**
 * List organizations.
 *
 * **Scopes**: `organizations:read` `organizations:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<Organization>} A generator that yields items of type Organization.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {HTTPValidationError} Validation Error
 */
export const iterListOrganizations = (client: ClientBase) => {
  return async function* (
    query?: {
      slug?: string | null;
      external_id?: string | string[] | null;
      page?: number;
      limit?: number;
      sorting?: OrganizationSortProperty[] | null;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<Organization> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listOrganizations(client)({ ...query, page, limit }, requestOptions);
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
export const createOrganizations = (client: ClientBase) => {
  /**
   * Create an organization.
   *
   * **Scopes**: `organizations:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Organization}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {CannotCreateOrganizationError} Forbidden
   * @throws {HTTPValidationError} Validation Error
   */
  return async (
    body: OrganizationCreate,
    requestOptions?: RequestOptions,
  ): Promise<Organization> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/organizations/",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Organization>(response, "json", {
      403: CannotCreateOrganizationError,
      422: HTTPValidationError,
    });
  };
};
export const getOrganizations = (client: ClientBase) => {
  /**
   * Get an organization by ID.
   *
   * **Scopes**: `organizations:read` `organizations:write`
   *
   * @param id
   * @param requestOptions - Request options
   * @returns {Organization}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {ResourceNotFound} Organization not found.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<Organization> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/organizations/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Organization>(response, "json", {
      404: ResourceNotFound,
      422: HTTPValidationError,
    });
  };
};
export const updateOrganizations = (client: ClientBase) => {
  /**
   * Update an organization.
   *
   * **Scopes**: `organizations:write`
   *
   * @param id
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Organization}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {OrganizationsUpdate403Error} You don't have the permission to update this organization, or dispute auto-accept isn't enabled for it.
   * @throws {ResourceNotFound} Organization not found.
   * @throws {OrganizationsUpdate409Error} Cannot enforce SSO without an enabled connection and a verified domain.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (
    id: string,
    body: OrganizationUpdate,
    requestOptions?: RequestOptions,
  ): Promise<Organization> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/organizations/{id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Organization>(response, "json", {
      403: OrganizationsUpdate403Error,
      404: ResourceNotFound,
      409: OrganizationsUpdate409Error,
      422: HTTPValidationError,
    });
  };
};
export const getExternalOrganizations = (client: ClientBase) => {
  /**
   * Get an organization by external ID.
   *
   * **Scopes**: `organizations:read` `organizations:write`
   *
   * @param external_id
   * @param requestOptions - Request options
   * @returns {Organization}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {ResourceNotFound} Organization not found.
   * @throws {AmbiguousExternalOrganizationID} Several accessible organizations share this external ID.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (external_id: string, requestOptions?: RequestOptions): Promise<Organization> => {
    const pathParams = {
      external_id: external_id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/organizations/external/{external_id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Organization>(response, "json", {
      404: ResourceNotFound,
      409: AmbiguousExternalOrganizationID,
      422: HTTPValidationError,
    });
  };
};
export const updateExternalOrganizations = (client: ClientBase) => {
  /**
   * Update an organization by external ID.
   *
   * **Scopes**: `organizations:write`
   *
   * @param external_id
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Organization}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {OrganizationsUpdateExternal403Error} You don't have the permission to update this organization, or dispute auto-accept isn't enabled for it.
   * @throws {ResourceNotFound} Organization not found.
   * @throws {OrganizationsUpdateExternal409Error} Several accessible organizations share this external ID, or SSO cannot be enforced without an enabled connection and a verified domain.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (
    external_id: string,
    body: OrganizationUpdate,
    requestOptions?: RequestOptions,
  ): Promise<Organization> => {
    const pathParams = {
      external_id: external_id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/organizations/external/{external_id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Organization>(response, "json", {
      403: OrganizationsUpdateExternal403Error,
      404: ResourceNotFound,
      409: OrganizationsUpdateExternal409Error,
      422: HTTPValidationError,
    });
  };
};
export const listEmbedHostsOrganizations = (client: ClientBase) => {
  /**
   * List the hosts allowed to embed an organization's checkout.
   *
   * **Scopes**: `organizations:read` `organizations:write`
   *
   * @param id
   * @param requestOptions - Request options
   * @returns {OrganizationEmbedHosts}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {ResourceNotFound} Organization not found.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<OrganizationEmbedHosts> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/organizations/{id}/embed-hosts",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<OrganizationEmbedHosts>(response, "json", {
      404: ResourceNotFound,
      422: HTTPValidationError,
    });
  };
};
export const addEmbedHostsOrganizations = (client: ClientBase) => {
  /**
   * Allow hosts to embed an organization's checkout.
   *
   * Hosts already on the list are left as they are.
   *
   * **Scopes**: `organizations:write`
   *
   * @param id
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {OrganizationEmbedHosts}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {ResourceNotFound} Organization not found.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (
    id: string,
    body: OrganizationEmbedHostsAdd,
    requestOptions?: RequestOptions,
  ): Promise<OrganizationEmbedHosts> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/organizations/{id}/embed-hosts",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<OrganizationEmbedHosts>(response, "json", {
      404: ResourceNotFound,
      422: HTTPValidationError,
    });
  };
};
export const removeEmbedHostOrganizations = (client: ClientBase) => {
  /**
   * Stop a host from embedding an organization's checkout.
   *
   * Embeds on that host stop working at once.
   *
   * **Scopes**: `organizations:write`
   *
   * @param id
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {OrganizationEmbedHosts}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {ResourceNotFound} Organization not found.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (
    id: string,
    query: {
      host: string;
    },
    requestOptions?: RequestOptions,
  ): Promise<OrganizationEmbedHosts> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {
      host: query.host,
    };
    const request = client.buildRequest(
      "DELETE",
      "/v1/organizations/{id}/embed-hosts",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<OrganizationEmbedHosts>(response, "json", {
      404: ResourceNotFound,
      422: HTTPValidationError,
    });
  };
};

export function createOrganizationsService(client: ClientBase) {
  return {
    list: listOrganizations(client),
    create: createOrganizations(client),
    get: getOrganizations(client),
    update: updateOrganizations(client),
    getExternal: getExternalOrganizations(client),
    updateExternal: updateExternalOrganizations(client),
    listEmbedHosts: listEmbedHostsOrganizations(client),
    addEmbedHosts: addEmbedHostsOrganizations(client),
    removeEmbedHost: removeEmbedHostOrganizations(client),
    iterList: iterListOrganizations(client),
  };
}

export type Organizations = ReturnType<typeof createOrganizationsService>;
