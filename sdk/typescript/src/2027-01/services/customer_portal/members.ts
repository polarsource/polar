import type { ClientBase, RequestOptions } from "../../../base";
import type {
  CustomerPortalMember,
  CustomerPortalMemberCreate,
  CustomerPortalMemberUpdate,
  ListResourceCustomerPortalMember,
} from "../../models";

import {
  CustomerPortalMembersAddMember400Error,
  CustomerPortalMembersAddMember401Error,
  CustomerPortalMembersListMembers401Error,
  CustomerPortalMembersRemoveMember400Error,
  CustomerPortalMembersRemoveMember401Error,
  CustomerPortalMembersRemoveMember404Error,
  CustomerPortalMembersUpdateMember400Error,
  CustomerPortalMembersUpdateMember401Error,
  CustomerPortalMembersUpdateMember404Error,
  HTTPValidationError,
  InsufficientScopeError,
  RateLimitExceeded,
  RequestBodyTooLarge,
} from "../../errors";

export const listMembersMembers = (client: ClientBase) => {
  /**
   * List all members of the customer's team.
   *
   * Only available to owners and billing managers of team customers.
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceCustomerPortalMember}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {CustomerPortalMembersListMembers401Error} Authentication required
   * @throws {InsufficientScopeError} Not permitted - requires owner or billing manager role
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    query?: {
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceCustomerPortalMember> => {
    const pathParams = {};
    const queryParams = {
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/members",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceCustomerPortalMember>(response, "json", {
      401: CustomerPortalMembersListMembers401Error,
      403: InsufficientScopeError,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List all members of the customer's team.
 *
 * Only available to owners and billing managers of team customers.
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<CustomerPortalMember>} A generator that yields items of type CustomerPortalMember.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {CustomerPortalMembersListMembers401Error} Authentication required
 * @throws {InsufficientScopeError} Not permitted - requires owner or billing manager role
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListMembersMembers = (client: ClientBase) => {
  return async function* (
    query?: {
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<CustomerPortalMember> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listMembersMembers(client)({ ...query, page, limit }, requestOptions);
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
export const addMemberMembers = (client: ClientBase) => {
  /**
   * Add a new member to the customer's team.
   *
   * Only available to owners and billing managers of team customers.
   *
   * Rules:
   * - Cannot add a member with the owner role (there must be exactly one owner)
   * - If a member with this email already exists, the existing member is returned
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {CustomerPortalMember}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {CustomerPortalMembersAddMember400Error} Invalid request or member already exists.
   * @throws {CustomerPortalMembersAddMember401Error} Authentication required
   * @throws {InsufficientScopeError} Not permitted - requires owner or billing manager role
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    body: CustomerPortalMemberCreate,
    requestOptions?: RequestOptions,
  ): Promise<CustomerPortalMember> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/customer-portal/members",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerPortalMember>(response, "json", {
      400: CustomerPortalMembersAddMember400Error,
      401: CustomerPortalMembersAddMember401Error,
      403: InsufficientScopeError,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const removeMemberMembers = (client: ClientBase) => {
  /**
   * Remove a member from the team.
   *
   * Only available to owners and billing managers of team customers.
   *
   * Rules:
   * - Cannot remove yourself
   * - Cannot remove the only owner
   *
   * @param id
   * @param requestOptions - Request options
   * @returns {void}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {CustomerPortalMembersRemoveMember400Error} Cannot remove the only owner.
   * @throws {CustomerPortalMembersRemoveMember401Error} Authentication required
   * @throws {InsufficientScopeError} Not permitted - requires owner or billing manager role
   * @throws {CustomerPortalMembersRemoveMember404Error} Member not found.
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
      "/v1/customer-portal/members/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<void>(response, "none", {
      400: CustomerPortalMembersRemoveMember400Error,
      401: CustomerPortalMembersRemoveMember401Error,
      403: InsufficientScopeError,
      404: CustomerPortalMembersRemoveMember404Error,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateMemberMembers = (client: ClientBase) => {
  /**
   * Update a member's name or role.
   *
   * Only available to owners and billing managers of team customers.
   *
   * Rules:
   * - Cannot modify your own role (to prevent self-demotion)
   * - Customer must have exactly one owner at all times
   *
   * @param id
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {CustomerPortalMember}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {CustomerPortalMembersUpdateMember400Error} Invalid role change.
   * @throws {CustomerPortalMembersUpdateMember401Error} Authentication required
   * @throws {InsufficientScopeError} Not permitted - requires owner or billing manager role
   * @throws {CustomerPortalMembersUpdateMember404Error} Member not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: CustomerPortalMemberUpdate,
    requestOptions?: RequestOptions,
  ): Promise<CustomerPortalMember> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/customer-portal/members/{id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerPortalMember>(response, "json", {
      400: CustomerPortalMembersUpdateMember400Error,
      401: CustomerPortalMembersUpdateMember401Error,
      403: InsufficientScopeError,
      404: CustomerPortalMembersUpdateMember404Error,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createMembersService(client: ClientBase) {
  return {
    listMembers: listMembersMembers(client),
    addMember: addMemberMembers(client),
    removeMember: removeMemberMembers(client),
    updateMember: updateMemberMembers(client),
    iterListMembers: iterListMembersMembers(client),
  };
}

export type Members = ReturnType<typeof createMembersService>;
