import type { ClientBase, RequestOptions } from "../../../../base";
import type { OAuth2ClientConfiguration, OAuth2ClientConfigurationUpdate } from "../../../models";

import {
  HTTPValidationError,
  InvalidRequestedOrganization,
  InvalidTokenError,
  Oauth2ClientsOauth2CreateClient403Error,
  Oauth2ClientsOauth2DeleteClient403Error,
  Oauth2ClientsOauth2GetClient403Error,
  Oauth2ClientsOauth2UpdateClient403Error,
  RateLimitExceeded,
  RequestBodyTooLarge,
} from "../../../errors";

export const createClientOauth2 = (client: ClientBase) => {
  /**
   * Create an OAuth2 client.
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {unknown}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {InvalidTokenError} The access token is expired, revoked or invalid.
   * @throws {Oauth2ClientsOauth2CreateClient403Error} The access token doesn't grant access to this operation.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    body: OAuth2ClientConfiguration,
    requestOptions?: RequestOptions,
  ): Promise<unknown> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/oauth2/register",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<unknown>(response, "json", {
      400: InvalidRequestedOrganization,
      401: InvalidTokenError,
      403: Oauth2ClientsOauth2CreateClient403Error,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const getClientOauth2 = (client: ClientBase) => {
  /**
   * Get an OAuth2 client by Client ID.
   *
   * @param client_id
   * @param requestOptions - Request options
   * @returns {unknown}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {InvalidTokenError} The access token is expired, revoked or invalid.
   * @throws {Oauth2ClientsOauth2GetClient403Error} The access token doesn't grant access to this operation.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (client_id: string, requestOptions?: RequestOptions): Promise<unknown> => {
    const pathParams = {
      client_id: client_id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/oauth2/register/{client_id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<unknown>(response, "json", {
      400: InvalidRequestedOrganization,
      401: InvalidTokenError,
      403: Oauth2ClientsOauth2GetClient403Error,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateClientOauth2 = (client: ClientBase) => {
  /**
   * Update an OAuth2 client.
   *
   * @param client_id_path
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {unknown}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {InvalidTokenError} The access token is expired, revoked or invalid.
   * @throws {Oauth2ClientsOauth2UpdateClient403Error} The access token doesn't grant access to this operation.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    client_id_path: string,
    body: OAuth2ClientConfigurationUpdate,
    requestOptions?: RequestOptions,
  ): Promise<unknown> => {
    const pathParams = {
      client_id: client_id_path,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PUT",
      "/v1/oauth2/register/{client_id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<unknown>(response, "json", {
      400: InvalidRequestedOrganization,
      401: InvalidTokenError,
      403: Oauth2ClientsOauth2UpdateClient403Error,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const deleteClientOauth2 = (client: ClientBase) => {
  /**
   * Delete an OAuth2 client.
   *
   * @param client_id
   * @param requestOptions - Request options
   * @returns {void}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {InvalidTokenError} The access token is expired, revoked or invalid.
   * @throws {Oauth2ClientsOauth2DeleteClient403Error} The access token doesn't grant access to this operation.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (client_id: string, requestOptions?: RequestOptions): Promise<void> => {
    const pathParams = {
      client_id: client_id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "DELETE",
      "/v1/oauth2/register/{client_id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<void>(response, "none", {
      400: InvalidRequestedOrganization,
      401: InvalidTokenError,
      403: Oauth2ClientsOauth2DeleteClient403Error,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createOauth2Service(client: ClientBase) {
  return {
    createClient: createClientOauth2(client),
    getClient: getClientOauth2(client),
    updateClient: updateClientOauth2(client),
    deleteClient: deleteClientOauth2(client),
  };
}

export type Oauth2 = ReturnType<typeof createOauth2Service>;
