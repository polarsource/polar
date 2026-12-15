from __future__ import annotations

import typing

from polar_sdk.base import (
    AsyncServiceBase,
    RequestTimeout,
    SyncServiceBase,
    _Discriminator,
    parse_response_json,
)
from polar_sdk.v2027_01.errors import (
    InvalidRequestedOrganization,
    InvalidTokenError,
    Oauth2Authorize403Error,
    RateLimitExceeded,
    RequestBodyTooLarge,
    RequestedOrganizationNotAccessible,
    Unauthorized,
)
from polar_sdk.v2027_01.outputs import (
    AuthorizeResponseOrganization,
    AuthorizeResponseUser,
    IntrospectTokenResponse,
    RevokeTokenResponse,
    TokenResponse,
    UserInfoOrganization,
    UserInfoUser,
)

from .clients import ClientsAsync, ClientsSync


class Oauth2Sync(SyncServiceBase):
    clients: ClientsSync

    def __init__(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        super().__init__(*args, **kwargs)
        self.clients = ClientsSync.from_service(self)

    def authorize(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Annotated[
        AuthorizeResponseUser | AuthorizeResponseOrganization,
        _Discriminator(
            "sub_type",
            (
                ("user", AuthorizeResponseUser),
                ("organization", AuthorizeResponseOrganization),
            ),
        ),
    ]:
        """
        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            InvalidTokenError: The access token is expired, revoked or invalid.
            Oauth2Authorize403Error: The access token doesn't grant access to this operation.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/oauth2/authorize",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: InvalidTokenError,
            403: Oauth2Authorize403Error,
            429: RateLimitExceeded,
        }
        return parse_response_json(
            response,
            typing.Annotated[
                AuthorizeResponseUser | AuthorizeResponseOrganization,
                _Discriminator(
                    "sub_type",
                    (
                        ("user", AuthorizeResponseUser),
                        ("organization", AuthorizeResponseOrganization),
                    ),
                ),
            ],
            method_errors,
        )

    def request_token(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> TokenResponse:
        """
        Request an access token using a valid grant.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/oauth2/token",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            413: RequestBodyTooLarge,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, TokenResponse, method_errors)

    def revoke_token(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> RevokeTokenResponse:
        """
        Revoke an access token or a refresh token.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/oauth2/revoke",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            413: RequestBodyTooLarge,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, RevokeTokenResponse, method_errors)

    def introspect_token(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> IntrospectTokenResponse:
        """
        Get information about an access token.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/oauth2/introspect",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            413: RequestBodyTooLarge,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, IntrospectTokenResponse, method_errors)

    def userinfo(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> UserInfoUser | UserInfoOrganization:
        """
        Get information about the authenticated user.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            RequestedOrganizationNotAccessible: The access token doesn't grant access to this operation.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/oauth2/userinfo",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: RequestedOrganizationNotAccessible,
            429: RateLimitExceeded,
        }
        return parse_response_json(
            response, UserInfoUser | UserInfoOrganization, method_errors
        )


class Oauth2Async(AsyncServiceBase):
    clients: ClientsAsync

    def __init__(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        super().__init__(*args, **kwargs)
        self.clients = ClientsAsync.from_service(self)

    async def authorize(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Annotated[
        AuthorizeResponseUser | AuthorizeResponseOrganization,
        _Discriminator(
            "sub_type",
            (
                ("user", AuthorizeResponseUser),
                ("organization", AuthorizeResponseOrganization),
            ),
        ),
    ]:
        """
        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            InvalidTokenError: The access token is expired, revoked or invalid.
            Oauth2Authorize403Error: The access token doesn't grant access to this operation.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/oauth2/authorize",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: InvalidTokenError,
            403: Oauth2Authorize403Error,
            429: RateLimitExceeded,
        }
        return parse_response_json(
            response,
            typing.Annotated[
                AuthorizeResponseUser | AuthorizeResponseOrganization,
                _Discriminator(
                    "sub_type",
                    (
                        ("user", AuthorizeResponseUser),
                        ("organization", AuthorizeResponseOrganization),
                    ),
                ),
            ],
            method_errors,
        )

    async def request_token(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> TokenResponse:
        """
        Request an access token using a valid grant.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/oauth2/token",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            413: RequestBodyTooLarge,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, TokenResponse, method_errors)

    async def revoke_token(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> RevokeTokenResponse:
        """
        Revoke an access token or a refresh token.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/oauth2/revoke",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            413: RequestBodyTooLarge,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, RevokeTokenResponse, method_errors)

    async def introspect_token(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> IntrospectTokenResponse:
        """
        Get information about an access token.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/oauth2/introspect",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            413: RequestBodyTooLarge,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, IntrospectTokenResponse, method_errors)

    async def userinfo(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> UserInfoUser | UserInfoOrganization:
        """
        Get information about the authenticated user.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            Unauthorized: No access token was provided, or it is expired, revoked or invalid.
            RequestedOrganizationNotAccessible: The access token doesn't grant access to this operation.
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/oauth2/userinfo",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: Unauthorized,
            403: RequestedOrganizationNotAccessible,
            429: RateLimitExceeded,
        }
        return parse_response_json(
            response, UserInfoUser | UserInfoOrganization, method_errors
        )
