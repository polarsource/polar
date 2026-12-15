import type { ClientBase, RequestOptions } from "../../base";
import type {
  CatalogStatus,
  ListResourceProduct,
  MetadataQuery,
  Product,
  ProductBenefitsUpdate,
  ProductCreate,
  ProductSortProperty,
  ProductUpdate,
  ProductVisibility,
} from "../models";

import {
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  ProductNotDeletable,
  ProductsCreate403Error,
  ProductsDelete403Error,
  ProductsUpdate403Error,
  ProductsUpdateBenefits403Error,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../errors";

export const listProducts = (client: ClientBase) => {
  /**
   * List products.
   *
   * **Scopes**: `products:read` `products:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceProduct}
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
      id?: string | string[] | null;
      external_id?: string | string[] | null;
      organization_id?: string | string[] | null;
      catalog_id?: string | string[] | null;
      catalog_status?: CatalogStatus | CatalogStatus[] | null;
      query?: string | null;
      is_archived?: boolean | null;
      is_recurring?: boolean | null;
      benefit_id?: string | string[] | null;
      visibility?: ProductVisibility[] | null;
      meter_id?: string | string[] | null;
      page?: number;
      limit?: number;
      sorting?: ProductSortProperty[] | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceProduct> => {
    const pathParams = {};
    const queryParams = {
      id: query?.id,
      external_id: query?.external_id,
      organization_id: query?.organization_id,
      catalog_id: query?.catalog_id,
      catalog_status: query?.catalog_status,
      query: query?.query,
      is_archived: query?.is_archived,
      is_recurring: query?.is_recurring,
      benefit_id: query?.benefit_id,
      visibility: query?.visibility,
      meter_id: query?.meter_id,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
      sorting: query?.sorting ?? ["-created_at"],
      metadata: query?.metadata,
    };
    const request = client.buildRequest("GET", "/v1/products/", pathParams, queryParams, undefined);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceProduct>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List products.
 *
 * **Scopes**: `products:read` `products:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<Product>} A generator that yields items of type Product.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListProducts = (client: ClientBase) => {
  return async function* (
    query?: {
      id?: string | string[] | null;
      external_id?: string | string[] | null;
      organization_id?: string | string[] | null;
      catalog_id?: string | string[] | null;
      catalog_status?: CatalogStatus | CatalogStatus[] | null;
      query?: string | null;
      is_archived?: boolean | null;
      is_recurring?: boolean | null;
      benefit_id?: string | string[] | null;
      visibility?: ProductVisibility[] | null;
      meter_id?: string | string[] | null;
      page?: number;
      limit?: number;
      sorting?: ProductSortProperty[] | null;
      metadata?: MetadataQuery;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<Product> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listProducts(client)({ ...query, page, limit }, requestOptions);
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
export const createProducts = (client: ClientBase) => {
  /**
   * Create a product.
   *
   * **Scopes**: `products:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Product}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {ProductsCreate403Error} Organization product limit reached.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (body: ProductCreate, requestOptions?: RequestOptions): Promise<Product> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest("POST", "/v1/products/", pathParams, queryParams, body);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Product>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: ProductsCreate403Error,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const getProducts = (client: ClientBase) => {
  /**
   * Get a product by ID.
   *
   * **Scopes**: `products:read` `products:write`
   *
   * @param id
   * @param requestOptions - Request options
   * @returns {Product}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {Forbidden} The access token doesn't grant access to this operation.
   * @throws {ResourceNotFound} Product not found.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (id: string, requestOptions?: RequestOptions): Promise<Product> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/products/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Product>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const deleteProducts = (client: ClientBase) => {
  /**
   * Delete a product.
   *
   * Only products without orders, subscriptions, trials or discounts can be deleted.
   * Products that are in use can only be archived.
   *
   * **Scopes**: `products:write`
   *
   * @param id
   * @param requestOptions - Request options
   * @returns {void}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {ProductsDelete403Error} You don't have the permission to delete this product.
   * @throws {ResourceNotFound} Product not found.
   * @throws {ProductNotDeletable} Product is in use and cannot be deleted.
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
      "/v1/products/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<void>(response, "none", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: ProductsDelete403Error,
      404: ResourceNotFound,
      409: ProductNotDeletable,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateProducts = (client: ClientBase) => {
  /**
   * Update a product.
   *
   * **Scopes**: `products:write`
   *
   * @param id
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Product}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {ProductsUpdate403Error} You don't have the permission to update this product.
   * @throws {ResourceNotFound} Product not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: ProductUpdate,
    requestOptions?: RequestOptions,
  ): Promise<Product> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "PATCH",
      "/v1/products/{id}",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Product>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: ProductsUpdate403Error,
      404: ResourceNotFound,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateBenefitsProducts = (client: ClientBase) => {
  /**
   * Update benefits granted by a product.
   *
   * **Scopes**: `products:write`
   *
   * @param id
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {Product}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {ProductsUpdateBenefits403Error} You don't have the permission to update this product.
   * @throws {ResourceNotFound} Product not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: ProductBenefitsUpdate,
    requestOptions?: RequestOptions,
  ): Promise<Product> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/products/{id}/benefits",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Product>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: ProductsUpdateBenefits403Error,
      404: ResourceNotFound,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createProductsService(client: ClientBase) {
  return {
    list: listProducts(client),
    create: createProducts(client),
    get: getProducts(client),
    delete: deleteProducts(client),
    update: updateProducts(client),
    updateBenefits: updateBenefitsProducts(client),
    iterList: iterListProducts(client),
  };
}

export type Products = ReturnType<typeof createProductsService>;
