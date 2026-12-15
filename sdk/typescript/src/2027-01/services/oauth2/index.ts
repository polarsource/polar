import type { ClientBase, RequestOptions } from "../../../base";
import type {
  AuthorizeResponseOrganization,
  AuthorizeResponseUser,
  IntrospectTokenResponse,
  RevokeTokenResponse,
  TokenResponse,
  UserInfoOrganization,
  UserInfoUser,
} from "../../models";

import {
  InvalidRequestedOrganization,
  InvalidTokenError,
  Oauth2Authorize403Error,
  RateLimitExceeded,
  RequestBodyTooLarge,
  RequestedOrganizationNotAccessible,
  Unauthorized,
} from "../../errors";
import { createClientsService } from "./clients";

export const authorizeOauth2 = (client: ClientBase) => {
  /**
   *
   * @param requestOptions - Request options
   * @returns {AuthorizeResponseUser | AuthorizeResponseOrganization}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {InvalidTokenError} The access token is expired, revoked or invalid.
   * @throws {Oauth2Authorize403Error} The access token doesn't grant access to this operation.
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    requestOptions?: RequestOptions,
  ): Promise<AuthorizeResponseUser | AuthorizeResponseOrganization> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/oauth2/authorize",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<AuthorizeResponseUser | AuthorizeResponseOrganization>(
      response,
      "json",
      {
        400: InvalidRequestedOrganization,
        401: InvalidTokenError,
        403: Oauth2Authorize403Error,
        429: RateLimitExceeded,
      },
    );
  };
};
export const requestTokenOauth2 = (client: ClientBase) => {
  /**
   * Request an access token using a valid grant.
   *
   * @param requestOptions - Request options
   * @returns {TokenResponse}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (requestOptions?: RequestOptions): Promise<TokenResponse> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/oauth2/token",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<TokenResponse>(response, "json", {
      413: RequestBodyTooLarge,
      429: RateLimitExceeded,
    });
  };
};
export const revokeTokenOauth2 = (client: ClientBase) => {
  /**
   * Revoke an access token or a refresh token.
   *
   * @param requestOptions - Request options
   * @returns {RevokeTokenResponse}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (requestOptions?: RequestOptions): Promise<RevokeTokenResponse> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/oauth2/revoke",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<RevokeTokenResponse>(response, "json", {
      413: RequestBodyTooLarge,
      429: RateLimitExceeded,
    });
  };
};
export const introspectTokenOauth2 = (client: ClientBase) => {
  /**
   * Get information about an access token.
   *
   * @param requestOptions - Request options
   * @returns {IntrospectTokenResponse}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (requestOptions?: RequestOptions): Promise<IntrospectTokenResponse> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/oauth2/introspect",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<IntrospectTokenResponse>(response, "json", {
      413: RequestBodyTooLarge,
      429: RateLimitExceeded,
    });
  };
};
export const userinfoOauth2 = (client: ClientBase) => {
  /**
   * Get information about the authenticated user.
   *
   * @param requestOptions - Request options
   * @returns {UserInfoUser | UserInfoOrganization}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {RequestedOrganizationNotAccessible} The access token doesn't grant access to this operation.
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (requestOptions?: RequestOptions): Promise<UserInfoUser | UserInfoOrganization> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/oauth2/userinfo",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<UserInfoUser | UserInfoOrganization>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: RequestedOrganizationNotAccessible,
      429: RateLimitExceeded,
    });
  };
};

export function createOauth2Service(client: ClientBase) {
  return {
    authorize: authorizeOauth2(client),
    requestToken: requestTokenOauth2(client),
    revokeToken: revokeTokenOauth2(client),
    introspectToken: introspectTokenOauth2(client),
    userinfo: userinfoOauth2(client),
    clients: createClientsService(client),
  };
}

export type Oauth2 = ReturnType<typeof createOauth2Service>;
