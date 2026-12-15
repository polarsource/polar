import type { ClientBase, RequestOptions } from "../../../base";
import type { CustomerCustomerSession, PortalAuthenticatedUser } from "../../models";

import { InsufficientScopeError, RateLimitExceeded, Unauthorized } from "../../errors";

export const introspectCustomerSession = (client: ClientBase) => {
  /**
   * Introspect the current session and return its information.
   *
   * **Scopes**: `customer_portal:read` `customer_portal:write`
   *
   * @param requestOptions - Request options
   * @returns {CustomerCustomerSession}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (requestOptions?: RequestOptions): Promise<CustomerCustomerSession> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/customer-session/introspect",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerCustomerSession>(response, "json", {
      401: Unauthorized,
      403: InsufficientScopeError,
      429: RateLimitExceeded,
    });
  };
};
export const getAuthenticatedUserCustomerSession = (client: ClientBase) => {
  /**
   * Get information about the currently authenticated portal user.
   *
   * **Scopes**: `customer_portal:read` `customer_portal:write`
   *
   * @param requestOptions - Request options
   * @returns {PortalAuthenticatedUser}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (requestOptions?: RequestOptions): Promise<PortalAuthenticatedUser> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/customer-session/user",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<PortalAuthenticatedUser>(response, "json", {
      401: Unauthorized,
      403: InsufficientScopeError,
      429: RateLimitExceeded,
    });
  };
};

export function createCustomerSessionService(client: ClientBase) {
  return {
    introspect: introspectCustomerSession(client),
    getAuthenticatedUser: getAuthenticatedUserCustomerSession(client),
  };
}

export type CustomerSession = ReturnType<typeof createCustomerSessionService>;
