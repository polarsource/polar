import type { ClientBase, RequestOptions } from "../../../base";
import type {
  CustomerEmailUpdateRequest,
  CustomerEmailUpdateVerifyRequest,
  CustomerEmailUpdateVerifyResponse,
  CustomerPaymentMethod,
  CustomerPaymentMethodConfirm,
  CustomerPaymentMethodCreate,
  CustomerPaymentMethodCreateResponse,
  CustomerPortalCustomer,
  CustomerPortalCustomerUpdate,
  ListResourceCustomerPaymentMethod,
} from "../../models";

import {
  CustomerPortalCustomersCheckEmailUpdate401Error,
  CustomerPortalCustomersConfirmPaymentMethod403Error,
  CustomerPortalCustomersVerifyEmailUpdate401Error,
  CustomerPortalCustomersVerifyEmailUpdate422Error,
  HTTPValidationError,
  InsufficientScopeError,
  PaymentMethodInUseByActiveSubscription,
  PaymentMethodSetupFailed,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../../errors";

export const getCustomers = (client: ClientBase) => {
  /**
   * Get authenticated customer.
   *
   * **Scopes**: `customer_portal:read` `customer_portal:write`
   *
   * @param requestOptions - Request options
   * @returns {CustomerPortalCustomer}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (requestOptions?: RequestOptions): Promise<CustomerPortalCustomer> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/customers/me",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerPortalCustomer>(response, "json", {
      401: Unauthorized,
      403: InsufficientScopeError,
      429: RateLimitExceeded,
    });
  };
};
export const updateCustomers = (client: ClientBase) => {
  /**
   * Update authenticated customer.
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {CustomerPortalCustomer}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    body: CustomerPortalCustomerUpdate,
    requestOptions?: RequestOptions,
  ): Promise<CustomerPortalCustomer> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/customer-portal/customers/me",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerPortalCustomer>(response, "json", {
      401: Unauthorized,
      403: InsufficientScopeError,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const listPaymentMethodsCustomers = (client: ClientBase) => {
  /**
   * Get saved payment methods of the authenticated customer.
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceCustomerPaymentMethod}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    query?: {
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceCustomerPaymentMethod> => {
    const pathParams = {};
    const queryParams = {
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/customers/me/payment-methods",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceCustomerPaymentMethod>(response, "json", {
      401: Unauthorized,
      403: InsufficientScopeError,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * Get saved payment methods of the authenticated customer.
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<CustomerPaymentMethod>} A generator that yields items of type CustomerPaymentMethod.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListPaymentMethodsCustomers = (client: ClientBase) => {
  return async function* (
    query?: {
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<CustomerPaymentMethod> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listPaymentMethodsCustomers(client)(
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
export const addPaymentMethodCustomers = (client: ClientBase) => {
  /**
   * Add a payment method to the authenticated customer.
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {CustomerPaymentMethodCreateResponse}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {PaymentMethodSetupFailed} The card was declined while setting up the payment method.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    body: CustomerPaymentMethodCreate,
    requestOptions?: RequestOptions,
  ): Promise<CustomerPaymentMethodCreateResponse> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/customer-portal/customers/me/payment-methods",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerPaymentMethodCreateResponse>(response, "json", {
      400: PaymentMethodSetupFailed,
      401: Unauthorized,
      403: InsufficientScopeError,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const confirmPaymentMethodCustomers = (client: ClientBase) => {
  /**
   * Confirm a payment method for the authenticated customer.
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {CustomerPaymentMethodCreateResponse}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {CustomerPortalCustomersConfirmPaymentMethod403Error} Customer is not ready to confirm a payment method.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    body: CustomerPaymentMethodConfirm,
    requestOptions?: RequestOptions,
  ): Promise<CustomerPaymentMethodCreateResponse> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/customer-portal/customers/me/payment-methods/confirm",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerPaymentMethodCreateResponse>(response, "json", {
      401: Unauthorized,
      403: CustomerPortalCustomersConfirmPaymentMethod403Error,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const deletePaymentMethodCustomers = (client: ClientBase) => {
  /**
   * Delete a payment method from the authenticated customer.
   *
   * @param id
   * @param requestOptions - Request options
   * @returns {void}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {PaymentMethodInUseByActiveSubscription} Payment method is still needed to bill a subscription.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Payment method not found.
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
      "/v1/customer-portal/customers/me/payment-methods/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<void>(response, "none", {
      400: PaymentMethodInUseByActiveSubscription,
      401: Unauthorized,
      403: InsufficientScopeError,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const requestEmailUpdateCustomers = (client: ClientBase) => {
  /**
   * Request an email change for the authenticated customer.
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {unknown}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {InsufficientScopeError} The access token doesn't grant access to this operation.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    body: CustomerEmailUpdateRequest,
    requestOptions?: RequestOptions,
  ): Promise<unknown> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/customer-portal/customers/me/email-update/request",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<unknown>(response, "json", {
      401: Unauthorized,
      403: InsufficientScopeError,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const checkEmailUpdateCustomers = (client: ClientBase) => {
  /**
   * Check if an email change verification token is still valid.
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {void}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {CustomerPortalCustomersCheckEmailUpdate401Error} Invalid or expired verification token.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    query: {
      token: string;
    },
    requestOptions?: RequestOptions,
  ): Promise<void> => {
    const pathParams = {};
    const queryParams = {
      token: query.token,
    };
    const request = client.buildRequest(
      "GET",
      "/v1/customer-portal/customers/me/email-update/check",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<void>(response, "none", {
      401: CustomerPortalCustomersCheckEmailUpdate401Error,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const verifyEmailUpdateCustomers = (client: ClientBase) => {
  /**
   * Verify an email change using the token from the verification email.
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {CustomerEmailUpdateVerifyResponse}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {CustomerPortalCustomersVerifyEmailUpdate401Error} Invalid or expired verification token.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {CustomerPortalCustomersVerifyEmailUpdate422Error} Email address is already in use.
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    body: CustomerEmailUpdateVerifyRequest,
    requestOptions?: RequestOptions,
  ): Promise<CustomerEmailUpdateVerifyResponse> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/customer-portal/customers/me/email-update/verify",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<CustomerEmailUpdateVerifyResponse>(response, "json", {
      401: CustomerPortalCustomersVerifyEmailUpdate401Error,
      413: RequestBodyTooLarge,
      422: CustomerPortalCustomersVerifyEmailUpdate422Error,
      429: RateLimitExceeded,
    });
  };
};

export function createCustomersService(client: ClientBase) {
  return {
    get: getCustomers(client),
    update: updateCustomers(client),
    listPaymentMethods: listPaymentMethodsCustomers(client),
    addPaymentMethod: addPaymentMethodCustomers(client),
    confirmPaymentMethod: confirmPaymentMethodCustomers(client),
    deletePaymentMethod: deletePaymentMethodCustomers(client),
    requestEmailUpdate: requestEmailUpdateCustomers(client),
    checkEmailUpdate: checkEmailUpdateCustomers(client),
    verifyEmailUpdate: verifyEmailUpdateCustomers(client),
    iterListPaymentMethods: iterListPaymentMethodsCustomers(client),
  };
}

export type Customers = ReturnType<typeof createCustomersService>;
