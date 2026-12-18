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
  AmbiguousExternalProductID,
  HTTPValidationError,
  NotPermitted,
  ProductNotDeletable,
  ResourceNotFound,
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
   * @throws {HTTPValidationError} Validation Error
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
      422: HTTPValidationError,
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
 * @throws {HTTPValidationError} Validation Error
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
   * @throws {NotPermitted} Organization product limit reached.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (body: ProductCreate, requestOptions?: RequestOptions): Promise<Product> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest("POST", "/v1/products/", pathParams, queryParams, body);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Product>(response, "json", {
      403: NotPermitted,
      422: HTTPValidationError,
    });
  };
};
export const getExternalProducts = (client: ClientBase) => {
  /**
   * Get a product by external ID.
   *
   * **Scopes**: `products:read` `products:write`
   *
   * @param external_id
   * @param requestOptions - Request options
   * @returns {Product}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {ResourceNotFound} Product not found.
   * @throws {AmbiguousExternalProductID} The external ID matches products in several accessible organizations.
   * @throws {HTTPValidationError} Validation Error
   */
  return async (external_id: string, requestOptions?: RequestOptions): Promise<Product> => {
    const pathParams = {
      external_id: external_id,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "GET",
      "/v1/products/external/{external_id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<Product>(response, "json", {
      404: ResourceNotFound,
      409: AmbiguousExternalProductID,
      422: HTTPValidationError,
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
   * @throws {ResourceNotFound} Product not found.
   * @throws {HTTPValidationError} Validation Error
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
      404: ResourceNotFound,
      422: HTTPValidationError,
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
   * @throws {NotPermitted} You don't have the permission to delete this product.
   * @throws {ResourceNotFound} Product not found.
   * @throws {ProductNotDeletable} Product is in use and cannot be deleted.
   * @throws {HTTPValidationError} Validation Error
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
      403: NotPermitted,
      404: ResourceNotFound,
      409: ProductNotDeletable,
      422: HTTPValidationError,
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
   * @throws {NotPermitted} You don't have the permission to update this product.
   * @throws {ResourceNotFound} Product not found.
   * @throws {HTTPValidationError} Validation Error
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
      403: NotPermitted,
      404: ResourceNotFound,
      422: HTTPValidationError,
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
   * @throws {NotPermitted} You don't have the permission to update this product.
   * @throws {ResourceNotFound} Product not found.
   * @throws {HTTPValidationError} Validation Error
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
      403: NotPermitted,
      404: ResourceNotFound,
      422: HTTPValidationError,
    });
  };
};

export function createProductsService(client: ClientBase) {
  return {
    list: listProducts(client),
    create: createProducts(client),
    getExternal: getExternalProducts(client),
    get: getProducts(client),
    delete: deleteProducts(client),
    update: updateProducts(client),
    updateBenefits: updateBenefitsProducts(client),
    iterList: iterListProducts(client),
  };
}

export type Products = ReturnType<typeof createProductsService>;
