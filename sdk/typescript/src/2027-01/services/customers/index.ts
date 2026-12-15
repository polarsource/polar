import type { ClientBase, RequestOptions } from "../../../base";
import type {
  Customer,
  CustomerCreate,
  CustomerSortProperty,
  CustomerState,
  CustomerUpdate,
  CustomerUpdateExternalID,
  ListResourceCustomer,
  ListResourcePaymentMethod,
  MetadataQuery,
  PaymentMethod,
} from "../../models";

import {
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../../errors";
import { createMembersService } from "./members";

export const listCustomers = (client: ClientBase) => {
  /**
   * List customers.
   *
   * **Scopes**: `customers:read` `customers:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceCustomer}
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
      email?: string | null;
      query?: string | null;
      active?: boolean | null;
      page?: number;
      limit?: number;
      sorting?: CustomerSortProperty[] | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceCustomer> => {
    const pathParams = {};
    const queryParams = {
      organization_id: query?.organization_id,
      email: query?.email,
      query: query?.query,
      active: query?.active,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["-created_at"],
      metadata: query?.metadata,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/customers/",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceCustomer>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List customers.
 *
 * **Scopes**: `customers:read` `customers:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<Customer>} A generator that yields items of type Customer.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListCustomers = (client: ClientBase) => {
  return async function* (
    query?: {
      organization_id?: string | string[] | null;
      email?: string | null;
      query?: string | null;
      active?: boolean | null;
      page?: number;
      limit?: number;
      sorting?: CustomerSortProperty[] | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<Customer> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listCustomers(client)({ ...query, page, limit }, requestOptions);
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
export const createCustomers = (client: ClientBase) => {
  /**
   * Create a customer.
   *
   * Set `external_id` to the customer's ID in your system to look it up by that ID.
   *
   * **Scopes**: `customers:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Customer}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (body: CustomerCreate, requestOptions?: RequestOptions): Promise<Customer> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest("POST", "/v1/customers/", pathParams, queryParams, body);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Customer>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const getCustomers = (client: ClientBase) => {
  /**
   * Get a customer by ID.
   *
   * **Scopes**: `customers:read` `customers:write`
   *
   * @param id - The customer ID.
   * @param requestOptions - Request options
   * @returns {Customer}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Customer not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<Customer> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/customers/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Customer>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const deleteCustomers = (client: ClientBase) => {
  /**
   * Delete a customer.
   *
   * This action cannot be undone and will immediately:
   * - Cancel any active subscriptions for the customer
   * - Revoke all their benefits
   * - Clear any `external_id`
   *
   * Use it only in the context of deleting a user within your
   * own service. Otherwise, use more granular API endpoints to cancel
   * a specific subscription or revoke certain benefits.
   *
   * Note: The customers information will nonetheless be retained for historic
   * orders and subscriptions.
   *
   * Set `anonymize=true` to also anonymize PII for GDPR compliance.
   *
   * **Scopes**: `customers:write`
   *
   * @param id - The customer ID.
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {void}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Customer not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    query?: {
      anonymize?: boolean;
    },
    requestOptions?: RequestOptions,
  ): Promise<void> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {
      anonymize: query?.anonymize,
    };
    const request = client.buildRequest(
      "DELETE",
      "/v1/customers/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<void>(response, "none", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateCustomers = (client: ClientBase) => {
  /**
   * Update a customer.
   *
   * **Scopes**: `customers:write`
   *
   * @param id - The customer ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Customer}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Customer not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: CustomerUpdate,
    requestOptions?: RequestOptions,
  ): Promise<Customer> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/customers/{id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Customer>(response, "json", {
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
export const getExternalCustomers = (client: ClientBase) => {
  /**
   * Get a customer by external ID.
   *
   * **Scopes**: `customers:read` `customers:write`
   *
   * @param external_id - The customer external ID.
   * @param requestOptions - Request options
   * @returns {Customer}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Customer not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (external_id: string, requestOptions?: RequestOptions): Promise<Customer> => {
    const pathParams = {
      external_id: external_id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/customers/external/{external_id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Customer>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const deleteExternalCustomers = (client: ClientBase) => {
  /**
   * Delete a customer by external ID.
   *
   * Immediately cancels any active subscriptions and revokes any active benefits.
   *
   * Set `anonymize=true` to also anonymize PII for GDPR compliance.
   *
   * **Scopes**: `customers:write`
   *
   * @param external_id - The customer external ID.
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {void}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Customer not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    external_id: string,
    query?: {
      anonymize?: boolean;
    },
    requestOptions?: RequestOptions,
  ): Promise<void> => {
    const pathParams = {
      external_id: external_id,
    };
    const queryParams = {
      anonymize: query?.anonymize,
    };
    const request = client.buildRequest(
      "DELETE",
      "/v1/customers/external/{external_id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<void>(response, "none", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateExternalCustomers = (client: ClientBase) => {
  /**
   * Update a customer by external ID.
   *
   * **Scopes**: `customers:write`
   *
   * @param external_id - The customer external ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Customer}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Customer not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    external_id: string,
    body: CustomerUpdateExternalID,
    requestOptions?: RequestOptions,
  ): Promise<Customer> => {
    const pathParams = {
      external_id: external_id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/customers/external/{external_id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Customer>(response, "json", {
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
export const getStateCustomers = (client: ClientBase) => {
  /**
   * Get a customer state by ID.
   *
   * The customer state includes information about
   * the customer's active subscriptions and benefits.
   *
   * It's the ideal endpoint to use when you need to get a full overview
   * of a customer's status.
   *
   * **Scopes**: `customers:read` `customers:write`
   *
   * @param id - The customer ID.
   * @param requestOptions - Request options
   * @returns {CustomerState}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Customer not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<CustomerState> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/customers/{id}/state",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerState>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const getStateExternalCustomers = (client: ClientBase) => {
  /**
   * Get a customer state by external ID.
   *
   * The customer state includes information about
   * the customer's active subscriptions and benefits.
   *
   * It's the ideal endpoint to use when you need to get a full overview
   * of a customer's status.
   *
   * **Scopes**: `customers:read` `customers:write`
   *
   * @param external_id - The customer external ID.
   * @param requestOptions - Request options
   * @returns {CustomerState}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Customer not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (external_id: string, requestOptions?: RequestOptions): Promise<CustomerState> => {
    const pathParams = {
      external_id: external_id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/customers/external/{external_id}/state",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerState>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const listPaymentMethodsCustomers = (client: ClientBase) => {
  /**
   * Get saved payment methods of a customer.
   *
   * **Scopes**: `customers:read` `customers:write`
   *
   * @param id - The customer ID.
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourcePaymentMethod}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Customer not found.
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
  ): Promise<ListResourcePaymentMethod> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/customers/{id}/payment-methods",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourcePaymentMethod>(response, "json", {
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
 * Get saved payment methods of a customer.
 *
 * **Scopes**: `customers:read` `customers:write`
 *
 * @param id - The customer ID.
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<PaymentMethod>} A generator that yields items of type PaymentMethod.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {ResourceNotFound} Customer not found.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListPaymentMethodsCustomers = (client: ClientBase) => {
  return async function* (
    id: string,
    query?: {
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<PaymentMethod> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listPaymentMethodsCustomers(client)(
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
export const listPaymentMethodsExternalCustomers = (client: ClientBase) => {
  /**
   * Get saved payment methods of a customer by external ID.
   *
   * **Scopes**: `customers:read` `customers:write`
   *
   * @param external_id - The customer external ID.
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourcePaymentMethod}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Customer not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    external_id: string,
    query?: {
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourcePaymentMethod> => {
    const pathParams = {
      external_id: external_id,
    };
    const queryParams = {
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/customers/external/{external_id}/payment-methods",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourcePaymentMethod>(response, "json", {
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
 * Get saved payment methods of a customer by external ID.
 *
 * **Scopes**: `customers:read` `customers:write`
 *
 * @param external_id - The customer external ID.
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<PaymentMethod>} A generator that yields items of type PaymentMethod.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {ResourceNotFound} Customer not found.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListPaymentMethodsExternalCustomers = (client: ClientBase) => {
  return async function* (
    external_id: string,
    query?: {
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<PaymentMethod> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listPaymentMethodsExternalCustomers(client)(
        external_id,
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

export function createCustomersService(client: ClientBase) {
  return {
    list: listCustomers(client),
    create: createCustomers(client),
    get: getCustomers(client),
    delete: deleteCustomers(client),
    update: updateCustomers(client),
    getExternal: getExternalCustomers(client),
    deleteExternal: deleteExternalCustomers(client),
    updateExternal: updateExternalCustomers(client),
    getState: getStateCustomers(client),
    getStateExternal: getStateExternalCustomers(client),
    listPaymentMethods: listPaymentMethodsCustomers(client),
    listPaymentMethodsExternal: listPaymentMethodsExternalCustomers(client),
    iterList: iterListCustomers(client),
    iterListPaymentMethods: iterListPaymentMethodsCustomers(client),
    iterListPaymentMethodsExternal: iterListPaymentMethodsExternalCustomers(client),
    members: createMembersService(client),
  };
}

export type Customers = ReturnType<typeof createCustomersService>;
