from __future__ import annotations

import builtins
import typing

from polar_sdk.base import (
    AsyncServiceBase,
    RequestTimeout,
    SyncServiceBase,
    parse_response_json,
    parse_response_none,
)
from polar_sdk.v2027_01.errors import (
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
)
from polar_sdk.v2027_01.inputs import (
    DownloadableFileCreate,
    FilePatch,
    FileUploadCompleted,
    OrganizationAvatarFileCreate,
    ProductMediaFileCreate,
    SupportCaseAttachmentFileCreate,
)
from polar_sdk.v2027_01.outputs import (
    FileRead,
    FileUpload,
    ListResourceFileRead,
)


class FilesSync(SyncServiceBase):
    def list(
        self,
        *,
        organization_id: str | builtins.list[str] | None = None,
        ids: str | builtins.list[str] | None = None,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceFileRead:
        """
        List files.

        **Scopes**: `files:read` `files:write`

        Args:
            organization_id: Filter by organization ID.
            ids: Filter by file ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/files/",
            path_params={},
            query_params={
                "organization_id": organization_id,
                "ids": ids,
                "page": page,
                "limit": limit,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: Forbidden,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, ListResourceFileRead, method_errors)

    def iter_list(
        self,
        *,
        organization_id: str | builtins.list[str] | None = None,
        ids: str | builtins.list[str] | None = None,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Generator[FileRead, None, None]:
        """
        List files.

        **Scopes**: `files:read` `files:write`

        Args:
            organization_id: Filter by organization ID.
            ids: Filter by file ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            A generator that yields items of type FileRead.

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = self.list(
                organization_id=organization_id,
                ids=ids,
                page=page,
                limit=limit,
                request_timeout=request_timeout,
                request_access_token=request_access_token,
            )
            yield from response.items
            if page >= response.pagination.max_page:
                break
            page += 1

    @typing.overload
    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[DownloadableFileCreate],
    ) -> FileUpload: ...

    @typing.overload
    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[ProductMediaFileCreate],
    ) -> FileUpload: ...

    @typing.overload
    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OrganizationAvatarFileCreate],
    ) -> FileUpload: ...

    @typing.overload
    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SupportCaseAttachmentFileCreate],
    ) -> FileUpload: ...

    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> FileUpload:
        """
        Create a file.

        **Scopes**: `files:write`

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/files/",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: Forbidden,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, FileUpload, method_errors)

    def uploaded(
        self,
        id_path: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[FileUploadCompleted],
    ) -> FileRead:
        """
        Complete a file upload.

        **Scopes**: `files:write`

        Args:
            id_path: The file ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            FilesUploaded403Error: You don't have the permission to update this file.
            ResourceNotFound: File not found.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/files/{id}/uploaded",
            path_params={
                "id": id_path,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: FilesUploaded403Error,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, FileRead, method_errors)

    def delete(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> None:
        """
        Delete a file.

        **Scopes**: `files:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            FilesDelete403Error: You don't have the permission to delete this file.
            ResourceNotFound: File not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="DELETE",
            url="/v1/files/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: FilesDelete403Error,
            404: ResourceNotFound,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_none(response, method_errors)

    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[FilePatch],
    ) -> FileRead:
        """
        Update a file.

        **Scopes**: `files:write`

        Args:
            id: The file ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            FilesUpdate403Error: You don't have the permission to update this file.
            ResourceNotFound: File not found.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/files/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: FilesUpdate403Error,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, FileRead, method_errors)


class FilesAsync(AsyncServiceBase):
    async def list(
        self,
        *,
        organization_id: str | builtins.list[str] | None = None,
        ids: str | builtins.list[str] | None = None,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceFileRead:
        """
        List files.

        **Scopes**: `files:read` `files:write`

        Args:
            organization_id: Filter by organization ID.
            ids: Filter by file ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/files/",
            path_params={},
            query_params={
                "organization_id": organization_id,
                "ids": ids,
                "page": page,
                "limit": limit,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: Forbidden,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, ListResourceFileRead, method_errors)

    async def iter_list(
        self,
        *,
        organization_id: str | builtins.list[str] | None = None,
        ids: str | builtins.list[str] | None = None,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.AsyncGenerator[FileRead, None]:
        """
        List files.

        **Scopes**: `files:read` `files:write`

        Args:
            organization_id: Filter by organization ID.
            ids: Filter by file ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            An async generator that yields items of type FileRead.

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = await self.list(
                organization_id=organization_id,
                ids=ids,
                page=page,
                limit=limit,
                request_timeout=request_timeout,
                request_access_token=request_access_token,
            )
            for item in response.items:
                yield item
            if page >= response.pagination.max_page:
                break
            page += 1

    @typing.overload
    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[DownloadableFileCreate],
    ) -> FileUpload: ...

    @typing.overload
    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[ProductMediaFileCreate],
    ) -> FileUpload: ...

    @typing.overload
    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OrganizationAvatarFileCreate],
    ) -> FileUpload: ...

    @typing.overload
    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[SupportCaseAttachmentFileCreate],
    ) -> FileUpload: ...

    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Any,
    ) -> FileUpload:
        """
        Create a file.

        **Scopes**: `files:write`

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            Forbidden: The access token doesn't grant access to this operation.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/files/",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: Forbidden,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, FileUpload, method_errors)

    async def uploaded(
        self,
        id_path: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[FileUploadCompleted],
    ) -> FileRead:
        """
        Complete a file upload.

        **Scopes**: `files:write`

        Args:
            id_path: The file ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            FilesUploaded403Error: You don't have the permission to update this file.
            ResourceNotFound: File not found.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/files/{id}/uploaded",
            path_params={
                "id": id_path,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: FilesUploaded403Error,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, FileRead, method_errors)

    async def delete(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> None:
        """
        Delete a file.

        **Scopes**: `files:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            FilesDelete403Error: You don't have the permission to delete this file.
            ResourceNotFound: File not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="DELETE",
            url="/v1/files/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: FilesDelete403Error,
            404: ResourceNotFound,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_none(response, method_errors)

    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[FilePatch],
    ) -> FileRead:
        """
        Update a file.

        **Scopes**: `files:write`

        Args:
            id: The file ID.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            FilesUpdate403Error: You don't have the permission to update this file.
            ResourceNotFound: File not found.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/files/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: FilesUpdate403Error,
            404: ResourceNotFound,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, FileRead, method_errors)
