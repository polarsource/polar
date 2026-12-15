import type { ClientBase, RequestOptions } from "../../base";
import type {
  FileCreate,
  FilePatch,
  FileRead,
  FileUpload,
  FileUploadCompleted,
  ListResourceFileRead,
} from "../models";

import {
  FilesDelete403Error,
  FilesUpdate403Error,
  FilesUploaded403Error,
  Forbidden,
  HTTPValidationError,
  InvalidRequestedOrganization,
  RateLimitExceeded,
  RequestBodyTooLarge,
  ResourceNotFound,
  Unauthorized,
} from "../errors";

export const listFiles = (client: ClientBase) => {
  /**
   * List files.
   *
   * **Scopes**: `files:read` `files:write`
   *
   * @param query - Query parameters
   * @param requestOptions - Request options
   * @returns {ListResourceFileRead}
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
      ids?: string | string[] | null;
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): Promise<ListResourceFileRead> => {
    const pathParams = {};
    const queryParams = {
      organization_id: query?.organization_id,
      ids: query?.ids,
      page: query?.page ?? 1,
      limit: query?.limit ?? 10,
    };
    const request = client.buildRequest("GET", "/v1/files/", pathParams, queryParams, undefined);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<ListResourceFileRead>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
/**
 * List files.
 *
 * **Scopes**: `files:read` `files:write`
 *
 * @param query - Query parameters
 * @param requestOptions - Request options
 * @returns {AsyncGenerator<FileRead>} A generator that yields items of type FileRead.
 * @throws {PolarNetworkError} When a network error occurs
 * @throws {PolarRateLimitError} When the rate limit is exceeded
 * @throws {PolarServerError} When the server returns a 5xx error
 * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
 * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
 * @throws {Forbidden} The access token doesn't grant access to this operation.
 * @throws {HTTPValidationError} Validation Error
 * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
 */
export const iterListFiles = (client: ClientBase) => {
  return async function* (
    query?: {
      organization_id?: string | string[] | null;
      ids?: string | string[] | null;
      page?: number;
      limit?: number;
    },
    requestOptions?: RequestOptions,
  ): AsyncGenerator<FileRead> {
    let page: number;
    page = query?.page ?? 1;
    let limit: number | undefined;
    limit = query?.limit;

    while (true) {
      const response = await listFiles(client)({ ...query, page, limit }, requestOptions);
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
export const createFiles = (client: ClientBase) => {
  /**
   * Create a file.
   *
   * **Scopes**: `files:write`
   *
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {FileUpload}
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
  return async (body: FileCreate, requestOptions?: RequestOptions): Promise<FileUpload> => {
    const pathParams = {};
    const queryParams = {};
    const request = client.buildRequest("POST", "/v1/files/", pathParams, queryParams, body);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<FileUpload>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: Forbidden,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const uploadedFiles = (client: ClientBase) => {
  /**
   * Complete a file upload.
   *
   * **Scopes**: `files:write`
   *
   * @param id_path - The file ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {FileRead}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {FilesUploaded403Error} You don't have the permission to update this file.
   * @throws {ResourceNotFound} File not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id_path: string,
    body: FileUploadCompleted,
    requestOptions?: RequestOptions,
  ): Promise<FileRead> => {
    const pathParams = {
      id: id_path,
    };
    const queryParams = {};
    const request = client.buildRequest(
      "POST",
      "/v1/files/{id}/uploaded",
      pathParams,
      queryParams,
      body,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<FileRead>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: FilesUploaded403Error,
      404: ResourceNotFound,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const deleteFiles = (client: ClientBase) => {
  /**
   * Delete a file.
   *
   * **Scopes**: `files:write`
   *
   * @param id
   * @param requestOptions - Request options
   * @returns {void}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {FilesDelete403Error} You don't have the permission to delete this file.
   * @throws {ResourceNotFound} File not found.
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
      "/v1/files/{id}",
      pathParams,
      queryParams,
      undefined,
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<void>(response, "none", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: FilesDelete403Error,
      404: ResourceNotFound,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};
export const updateFiles = (client: ClientBase) => {
  /**
   * Update a file.
   *
   * **Scopes**: `files:write`
   *
   * @param id - The file ID.
   * @param body - Request body
   * @param requestOptions - Request options
   * @returns {FileRead}
   * @throws {PolarNetworkError} When a network error occurs
   * @throws {PolarRateLimitError} When the rate limit is exceeded
   * @throws {PolarServerError} When the server returns a 5xx error
   * @throws {InvalidRequestedOrganization} The `Polar-Organization` header is malformed.
   * @throws {Unauthorized} No access token was provided, or it is expired, revoked or invalid.
   * @throws {FilesUpdate403Error} You don't have the permission to update this file.
   * @throws {ResourceNotFound} File not found.
   * @throws {RequestBodyTooLarge} The request body exceeds the maximum allowed size.
   * @throws {HTTPValidationError} Validation Error
   * @throws {RateLimitExceeded} Too many requests. Wait for the number of seconds in `Retry-After`.
   */
  return async (
    id: string,
    body: FilePatch,
    requestOptions?: RequestOptions,
  ): Promise<FileRead> => {
    const pathParams = {
      id: id,
    };
    const queryParams = {};
    const request = client.buildRequest("PATCH", "/v1/files/{id}", pathParams, queryParams, body);
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<FileRead>(response, "json", {
      400: InvalidRequestedOrganization,
      401: Unauthorized,
      403: FilesUpdate403Error,
      404: ResourceNotFound,
      413: RequestBodyTooLarge,
      422: HTTPValidationError,
      429: RateLimitExceeded,
    });
  };
};

export function createFilesService(client: ClientBase) {
  return {
    list: listFiles(client),
    create: createFiles(client),
    uploaded: uploadedFiles(client),
    delete: deleteFiles(client),
    update: updateFiles(client),
    iterList: iterListFiles(client),
  };
}

export type Files = ReturnType<typeof createFilesService>;
