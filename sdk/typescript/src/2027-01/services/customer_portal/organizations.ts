import type { ClientBase, RequestOptions } from "../../../base";
import type { CustomerOrganizationData } from "../../models";

import { HTTPValidationError, RateLimitExceeded, ResourceNotFound } from "../../errors";

export const getOrganizations = (client: ClientBase) => {
  /**
   * Get a customer portal's organization by slug.
   *
   * @param slug - The organization slug.
   * @param requestOptions - Request options
   * @returns {CustomerOrganizationData}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {ResourceNotFound} Organization not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    slug: string,
    requestOptions?: RequestOptions,
  ): Promise<CustomerOrganizationData> => {
    const pathParams = {
      slug: slug,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/organizations/{slug}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerOrganizationData>(response, "json", {
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createOrganizationsService(client: ClientBase) {
  return {
    get: getOrganizations(client),
  };
}

export type Organizations = ReturnType<typeof createOrganizationsService>;
