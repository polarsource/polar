import type { ClientBase, RequestOptions } from "../../base";
import type {
  CustomerSession,
  CustomerSessionCustomerExternalIDCreate,
  CustomerSessionCustomerIDCreate,
} from "../models";

import {
  AmbiguousExternalCustomerID,
  CustomerSessionsCreate403Error,
  HTTPValidationError,
  InvalidRequestedOrganization,
  RateLimitExceeded,
  RequestBodyTooLarge,
  Unauthorized,
} from "../errors";

export const createCustomerSessions = (client: ClientBase) => {
  /**
   * Create a customer session.
   *
   * For organizations with `member_model_enabled`, this will automatically
   * create a member session for the owner member of the customer.
   *
   * **Scopes**: `customer_sessions:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {CustomerSession}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {CustomerSessionsCreate403Error} Hosted portal unavailable.
   * @throws {AmbiguousExternalCustomerID} The external customer ID matches customers in several accessible organizations.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    body: CustomerSessionCustomerIDCreate | CustomerSessionCustomerExternalIDCreate,
    requestOptions?: RequestOptions,
  ): Promise<CustomerSession> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/customer-sessions/",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerSession>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: CustomerSessionsCreate403Error,
      409: AmbiguousExternalCustomerID,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createCustomerSessionsService(client: ClientBase) {
  return {
    create: createCustomerSessions(client),
  };
}

export type CustomerSessions = ReturnType<typeof createCustomerSessionsService>;
