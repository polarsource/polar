from __future__ import annotations

import builtins
import typing

from polar_sdk.base import (
    AsyncServiceBase,
    RequestTimeout,
    SyncServiceBase,
    parse_response_json,
)
from polar_sdk.v2027_01.errors import (
    AmbiguousExternalOrganizationID,
    CannotCreateOrganizationError,
    HTTPValidationError,
    OrganizationsUpdate403Error,
    OrganizationsUpdate409Error,
    OrganizationsUpdateExternal403Error,
    OrganizationsUpdateExternal409Error,
    ResourceNotFound,
)
from polar_sdk.v2027_01.inputs import (
    OrganizationCreate,
    OrganizationEmbedHostsAdd,
    OrganizationUpdate,
)
from polar_sdk.v2027_01.literals import (
    OrganizationSortProperty,
)
from polar_sdk.v2027_01.outputs import (
    ListResourceOrganization,
    Organization,
    OrganizationEmbedHosts,
)


class OrganizationsSync(SyncServiceBase):
    def list(
        self,
        *,
        slug: str | None = None,
        external_id: str | builtins.list[str] | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[OrganizationSortProperty] | None = ["created_at"],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceOrganization:
        """
        List organizations.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            slug: Filter by slug.
            external_id: Filter by organization external ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/organizations/",
            path_params={},
            query_params={
                "slug": slug,
                "external_id": external_id,
                "page": page,
                "limit": limit,
                "sorting": sorting,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            422: HTTPValidationError,
        }
        return parse_response_json(response, ListResourceOrganization, method_errors)

    def iter_list(
        self,
        *,
        slug: str | None = None,
        external_id: str | builtins.list[str] | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[OrganizationSortProperty] | None = ["created_at"],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Generator[Organization, None, None]:
        """
        List organizations.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            slug: Filter by slug.
            external_id: Filter by organization external ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            A generator that yields items of type Organization.

        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = self.list(
                slug=slug,
                external_id=external_id,
                page=page,
                limit=limit,
                sorting=sorting,
                request_timeout=request_timeout,
                request_access_token=request_access_token,
            )
            yield from response.items
            if page >= response.pagination.max_page:
                break
            page += 1

    def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OrganizationCreate],
    ) -> Organization:
        """
        Create an organization.

        **Scopes**: `organizations:write`

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            CannotCreateOrganizationError: Forbidden
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/organizations/",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            403: CannotCreateOrganizationError,
            422: HTTPValidationError,
        }
        return parse_response_json(response, Organization, method_errors)

    def get(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> Organization:
        """
        Get an organization by ID.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Organization not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/organizations/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, Organization, method_errors)

    def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OrganizationUpdate],
    ) -> Organization:
        """
        Update an organization.

        **Scopes**: `organizations:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            OrganizationsUpdate403Error: You don't have the permission to update this organization, or dispute auto-accept isn't enabled for it.
            ResourceNotFound: Organization not found.
            OrganizationsUpdate409Error: Cannot enforce SSO without an enabled connection and a verified domain.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/organizations/{id}",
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
            403: OrganizationsUpdate403Error,
            404: ResourceNotFound,
            409: OrganizationsUpdate409Error,
            422: HTTPValidationError,
        }
        return parse_response_json(response, Organization, method_errors)

    def get_external(
        self,
        external_id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> Organization:
        """
        Get an organization by external ID.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            external_id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Organization not found.
            AmbiguousExternalOrganizationID: Several accessible organizations share this external ID.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/organizations/external/{external_id}",
            path_params={
                "external_id": external_id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            409: AmbiguousExternalOrganizationID,
            422: HTTPValidationError,
        }
        return parse_response_json(response, Organization, method_errors)

    def update_external(
        self,
        external_id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OrganizationUpdate],
    ) -> Organization:
        """
        Update an organization by external ID.

        **Scopes**: `organizations:write`

        Args:
            external_id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            OrganizationsUpdateExternal403Error: You don't have the permission to update this organization, or dispute auto-accept isn't enabled for it.
            ResourceNotFound: Organization not found.
            OrganizationsUpdateExternal409Error: Several accessible organizations share this external ID, or SSO cannot be enforced without an enabled connection and a verified domain.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/organizations/external/{external_id}",
            path_params={
                "external_id": external_id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            403: OrganizationsUpdateExternal403Error,
            404: ResourceNotFound,
            409: OrganizationsUpdateExternal409Error,
            422: HTTPValidationError,
        }
        return parse_response_json(response, Organization, method_errors)

    def list_embed_hosts(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> OrganizationEmbedHosts:
        """
        List the hosts allowed to embed an organization's checkout.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Organization not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/organizations/{id}/embed-hosts",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, OrganizationEmbedHosts, method_errors)

    def add_embed_hosts(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OrganizationEmbedHostsAdd],
    ) -> OrganizationEmbedHosts:
        """
        Allow hosts to embed an organization's checkout.

        Hosts already on the list are left as they are.

        **Scopes**: `organizations:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            ResourceNotFound: Organization not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/organizations/{id}/embed-hosts",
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
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, OrganizationEmbedHosts, method_errors)

    def remove_embed_host(
        self,
        id: str,
        *,
        host: str,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> OrganizationEmbedHosts:
        """
        Stop a host from embedding an organization's checkout.

        Embeds on that host stop working at once.

        **Scopes**: `organizations:write`

        Args:
            id:
            host: The host to remove, as written on the list.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Organization not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="DELETE",
            url="/v1/organizations/{id}/embed-hosts",
            path_params={
                "id": id,
            },
            query_params={
                "host": host,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, OrganizationEmbedHosts, method_errors)


class OrganizationsAsync(AsyncServiceBase):
    async def list(
        self,
        *,
        slug: str | None = None,
        external_id: str | builtins.list[str] | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[OrganizationSortProperty] | None = ["created_at"],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceOrganization:
        """
        List organizations.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            slug: Filter by slug.
            external_id: Filter by organization external ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/organizations/",
            path_params={},
            query_params={
                "slug": slug,
                "external_id": external_id,
                "page": page,
                "limit": limit,
                "sorting": sorting,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            422: HTTPValidationError,
        }
        return parse_response_json(response, ListResourceOrganization, method_errors)

    async def iter_list(
        self,
        *,
        slug: str | None = None,
        external_id: str | builtins.list[str] | None = None,
        page: int = 1,
        limit: int = 10,
        sorting: builtins.list[OrganizationSortProperty] | None = ["created_at"],
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.AsyncGenerator[Organization, None]:
        """
        List organizations.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            slug: Filter by slug.
            external_id: Filter by organization external ID.
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            sorting: Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            An async generator that yields items of type Organization.

        Raises:
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = await self.list(
                slug=slug,
                external_id=external_id,
                page=page,
                limit=limit,
                sorting=sorting,
                request_timeout=request_timeout,
                request_access_token=request_access_token,
            )
            for item in response.items:
                yield item
            if page >= response.pagination.max_page:
                break
            page += 1

    async def create(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OrganizationCreate],
    ) -> Organization:
        """
        Create an organization.

        **Scopes**: `organizations:write`

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            CannotCreateOrganizationError: Forbidden
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/organizations/",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            403: CannotCreateOrganizationError,
            422: HTTPValidationError,
        }
        return parse_response_json(response, Organization, method_errors)

    async def get(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> Organization:
        """
        Get an organization by ID.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Organization not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/organizations/{id}",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, Organization, method_errors)

    async def update(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OrganizationUpdate],
    ) -> Organization:
        """
        Update an organization.

        **Scopes**: `organizations:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            OrganizationsUpdate403Error: You don't have the permission to update this organization, or dispute auto-accept isn't enabled for it.
            ResourceNotFound: Organization not found.
            OrganizationsUpdate409Error: Cannot enforce SSO without an enabled connection and a verified domain.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/organizations/{id}",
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
            403: OrganizationsUpdate403Error,
            404: ResourceNotFound,
            409: OrganizationsUpdate409Error,
            422: HTTPValidationError,
        }
        return parse_response_json(response, Organization, method_errors)

    async def get_external(
        self,
        external_id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> Organization:
        """
        Get an organization by external ID.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            external_id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Organization not found.
            AmbiguousExternalOrganizationID: Several accessible organizations share this external ID.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/organizations/external/{external_id}",
            path_params={
                "external_id": external_id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            409: AmbiguousExternalOrganizationID,
            422: HTTPValidationError,
        }
        return parse_response_json(response, Organization, method_errors)

    async def update_external(
        self,
        external_id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OrganizationUpdate],
    ) -> Organization:
        """
        Update an organization by external ID.

        **Scopes**: `organizations:write`

        Args:
            external_id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            OrganizationsUpdateExternal403Error: You don't have the permission to update this organization, or dispute auto-accept isn't enabled for it.
            ResourceNotFound: Organization not found.
            OrganizationsUpdateExternal409Error: Several accessible organizations share this external ID, or SSO cannot be enforced without an enabled connection and a verified domain.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PATCH",
            url="/v1/organizations/external/{external_id}",
            path_params={
                "external_id": external_id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            403: OrganizationsUpdateExternal403Error,
            404: ResourceNotFound,
            409: OrganizationsUpdateExternal409Error,
            422: HTTPValidationError,
        }
        return parse_response_json(response, Organization, method_errors)

    async def list_embed_hosts(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> OrganizationEmbedHosts:
        """
        List the hosts allowed to embed an organization's checkout.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Organization not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/organizations/{id}/embed-hosts",
            path_params={
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, OrganizationEmbedHosts, method_errors)

    async def add_embed_hosts(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OrganizationEmbedHostsAdd],
    ) -> OrganizationEmbedHosts:
        """
        Allow hosts to embed an organization's checkout.

        Hosts already on the list are left as they are.

        **Scopes**: `organizations:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            ResourceNotFound: Organization not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/organizations/{id}/embed-hosts",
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
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, OrganizationEmbedHosts, method_errors)

    async def remove_embed_host(
        self,
        id: str,
        *,
        host: str,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> OrganizationEmbedHosts:
        """
        Stop a host from embedding an organization's checkout.

        Embeds on that host stop working at once.

        **Scopes**: `organizations:write`

        Args:
            id:
            host: The host to remove, as written on the list.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            ResourceNotFound: Organization not found.
            HTTPValidationError: Validation Error
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="DELETE",
            url="/v1/organizations/{id}/embed-hosts",
            path_params={
                "id": id,
            },
            query_params={
                "host": host,
            },
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            404: ResourceNotFound,
            422: HTTPValidationError,
        }
        return parse_response_json(response, OrganizationEmbedHosts, method_errors)
