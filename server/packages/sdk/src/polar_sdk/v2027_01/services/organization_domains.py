from __future__ import annotations

import typing

from polar_sdk.base import (
    AsyncServiceBase,
    RequestTimeout,
    SyncServiceBase,
    parse_response_json,
    parse_response_none,
)
from polar_sdk.v2027_01.errors import (
    HTTPValidationError,
    InvalidRequestedOrganization,
    OrganizationDomainAlreadyExists,
    OrganizationDomainRequiredBySSO,
    OrganizationDomainsCreate403Error,
    OrganizationDomainsDelete403Error,
    OrganizationDomainsList403Error,
    OrganizationDomainsVerify400Error,
    OrganizationDomainsVerify403Error,
    OrganizationDomainVerifiedElsewhere,
    RateLimitExceeded,
    RequestBodyTooLarge,
    ResourceNotFound,
    Unauthorized,
)
from polar_sdk.v2027_01.inputs import (
    OrganizationDomainCreate,
)
from polar_sdk.v2027_01.outputs import (
    ListResourceOrganizationDomain,
    OrganizationDomain,
)


class OrganizationDomainsSync(SyncServiceBase):
    def list(
        self,
        id: str,
        *,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceOrganizationDomain:
        """
        List the domains of an organization, verified or pending.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            id:
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            OrganizationDomainsList403Error: You don't have the permission to manage the organization.
            ResourceNotFound: Organization not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/organizations/{id}/domains/",
            path_params={
                "id": id,
            },
            query_params={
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
            403: OrganizationDomainsList403Error,
            404: ResourceNotFound,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(
            response, ListResourceOrganizationDomain, method_errors
        )

    def iter_list(
        self,
        id: str,
        *,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Generator[OrganizationDomain, None, None]:
        """
        List the domains of an organization, verified or pending.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            id:
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            A generator that yields items of type OrganizationDomain.

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            OrganizationDomainsList403Error: You don't have the permission to manage the organization.
            ResourceNotFound: Organization not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = self.list(
                id=id,
                page=page,
                limit=limit,
                request_timeout=request_timeout,
                request_access_token=request_access_token,
            )
            yield from response.items
            if page >= response.pagination.max_page:
                break
            page += 1

    def create(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OrganizationDomainCreate],
    ) -> OrganizationDomain:
        """
        Add a domain to an organization, pending verification.

        Add a DNS TXT record with the returned `verification_record_name` and
        `verification_record_value`, then verify the domain.

        **Scopes**: `organizations:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            OrganizationDomainsCreate403Error: You don't have the permission to manage the organization.
            ResourceNotFound: Organization not found.
            OrganizationDomainAlreadyExists: The domain is already added to this organization.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/organizations/{id}/domains/",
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
            403: OrganizationDomainsCreate403Error,
            404: ResourceNotFound,
            409: OrganizationDomainAlreadyExists,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, OrganizationDomain, method_errors)

    def delete(
        self,
        domain_id: str,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> None:
        """
        Remove a domain from an organization.

        Apple Pay and Google Pay stop on its hosts. The domain stays in the embed
        hosts.

        **Scopes**: `organizations:write`

        Args:
            domain_id:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            OrganizationDomainsDelete403Error: You don't have the permission to manage the organization.
            ResourceNotFound: Organization or domain not found.
            OrganizationDomainRequiredBySSO: The organization enforces SSO and this is its last verified domain.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="DELETE",
            url="/v1/organizations/{id}/domains/{domain_id}",
            path_params={
                "domain_id": domain_id,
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
            403: OrganizationDomainsDelete403Error,
            404: ResourceNotFound,
            409: OrganizationDomainRequiredBySSO,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_none(response, method_errors)

    def verify(
        self,
        domain_id: str,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> OrganizationDomain:
        """
        Verify a domain by looking up its DNS TXT record.

        Adds the domain and its subdomains to the embed hosts. Once the organization
        can take payments, Apple Pay and Google Pay work on them. DNS changes can
        take a few minutes to propagate: retry on a 400. Verifying a verified domain
        returns it unchanged.

        **Scopes**: `organizations:write`

        Args:
            domain_id:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            OrganizationDomainsVerify400Error: The DNS TXT record was not found.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            OrganizationDomainsVerify403Error: You don't have the permission to manage the organization.
            ResourceNotFound: Organization or domain not found.
            OrganizationDomainVerifiedElsewhere: Another organization already verified the domain.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/organizations/{id}/domains/{domain_id}/verify",
            path_params={
                "domain_id": domain_id,
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: OrganizationDomainsVerify400Error,
            401: Unauthorized,
            403: OrganizationDomainsVerify403Error,
            404: ResourceNotFound,
            409: OrganizationDomainVerifiedElsewhere,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, OrganizationDomain, method_errors)


class OrganizationDomainsAsync(AsyncServiceBase):
    async def list(
        self,
        id: str,
        *,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> ListResourceOrganizationDomain:
        """
        List the domains of an organization, verified or pending.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            id:
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            OrganizationDomainsList403Error: You don't have the permission to manage the organization.
            ResourceNotFound: Organization not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/organizations/{id}/domains/",
            path_params={
                "id": id,
            },
            query_params={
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
            403: OrganizationDomainsList403Error,
            404: ResourceNotFound,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(
            response, ListResourceOrganizationDomain, method_errors
        )

    async def iter_list(
        self,
        id: str,
        *,
        page: int = 1,
        limit: int = 10,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.AsyncGenerator[OrganizationDomain, None]:
        """
        List the domains of an organization, verified or pending.

        **Scopes**: `organizations:read` `organizations:write`

        Args:
            id:
            page: Page number, defaults to 1.
            limit: Size of a page, defaults to 10. Maximum is 100.
            request_timeout: Timeout override for each request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for each request.


        Returns:
            An async generator that yields items of type OrganizationDomain.

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            OrganizationDomainsList403Error: You don't have the permission to manage the organization.
            ResourceNotFound: Organization not found.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        while True:
            response = await self.list(
                id=id,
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

    async def create(
        self,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OrganizationDomainCreate],
    ) -> OrganizationDomain:
        """
        Add a domain to an organization, pending verification.

        Add a DNS TXT record with the returned `verification_record_name` and
        `verification_record_value`, then verify the domain.

        **Scopes**: `organizations:write`

        Args:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            OrganizationDomainsCreate403Error: You don't have the permission to manage the organization.
            ResourceNotFound: Organization not found.
            OrganizationDomainAlreadyExists: The domain is already added to this organization.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/organizations/{id}/domains/",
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
            403: OrganizationDomainsCreate403Error,
            404: ResourceNotFound,
            409: OrganizationDomainAlreadyExists,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, OrganizationDomain, method_errors)

    async def delete(
        self,
        domain_id: str,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> None:
        """
        Remove a domain from an organization.

        Apple Pay and Google Pay stop on its hosts. The domain stays in the embed
        hosts.

        **Scopes**: `organizations:write`

        Args:
            domain_id:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            OrganizationDomainsDelete403Error: You don't have the permission to manage the organization.
            ResourceNotFound: Organization or domain not found.
            OrganizationDomainRequiredBySSO: The organization enforces SSO and this is its last verified domain.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="DELETE",
            url="/v1/organizations/{id}/domains/{domain_id}",
            path_params={
                "domain_id": domain_id,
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
            403: OrganizationDomainsDelete403Error,
            404: ResourceNotFound,
            409: OrganizationDomainRequiredBySSO,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_none(response, method_errors)

    async def verify(
        self,
        domain_id: str,
        id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> OrganizationDomain:
        """
        Verify a domain by looking up its DNS TXT record.

        Adds the domain and its subdomains to the embed hosts. Once the organization
        can take payments, Apple Pay and Google Pay work on them. DNS changes can
        take a few minutes to propagate: retry on a 400. Verifying a verified domain
        returns it unchanged.

        **Scopes**: `organizations:write`

        Args:
            domain_id:
            id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            OrganizationDomainsVerify400Error: The DNS TXT record was not found.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            OrganizationDomainsVerify403Error: You don't have the permission to manage the organization.
            ResourceNotFound: Organization or domain not found.
            OrganizationDomainVerifiedElsewhere: Another organization already verified the domain.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/organizations/{id}/domains/{domain_id}/verify",
            path_params={
                "domain_id": domain_id,
                "id": id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: OrganizationDomainsVerify400Error,
            401: Unauthorized,
            403: OrganizationDomainsVerify403Error,
            404: ResourceNotFound,
            409: OrganizationDomainVerifiedElsewhere,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, OrganizationDomain, method_errors)
