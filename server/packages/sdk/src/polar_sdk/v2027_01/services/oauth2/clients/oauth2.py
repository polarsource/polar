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
    InvalidTokenError,
    Oauth2ClientsOauth2CreateClient403Error,
    Oauth2ClientsOauth2DeleteClient403Error,
    Oauth2ClientsOauth2GetClient403Error,
    Oauth2ClientsOauth2UpdateClient403Error,
    RateLimitExceeded,
    RequestBodyTooLarge,
)
from polar_sdk.v2027_01.inputs import (
    OAuth2ClientConfiguration,
    OAuth2ClientConfigurationUpdate,
)


class Oauth2Sync(SyncServiceBase):
    def create_client(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OAuth2ClientConfiguration],
    ) -> typing.Any:
        """
        Create an OAuth2 client.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            InvalidTokenError: The access token is expired, revoked or invalid.
            Oauth2ClientsOauth2CreateClient403Error: The access token doesn't grant access to this operation.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/oauth2/register",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: InvalidTokenError,
            403: Oauth2ClientsOauth2CreateClient403Error,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, typing.Any, method_errors)

    def get_client(
        self,
        client_id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Any:
        """
        Get an OAuth2 client by Client ID.

        Args:
            client_id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            InvalidTokenError: The access token is expired, revoked or invalid.
            Oauth2ClientsOauth2GetClient403Error: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/oauth2/register/{client_id}",
            path_params={
                "client_id": client_id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: InvalidTokenError,
            403: Oauth2ClientsOauth2GetClient403Error,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, typing.Any, method_errors)

    def update_client(
        self,
        client_id_path: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OAuth2ClientConfigurationUpdate],
    ) -> typing.Any:
        """
        Update an OAuth2 client.

        Args:
            client_id_path:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            InvalidTokenError: The access token is expired, revoked or invalid.
            Oauth2ClientsOauth2UpdateClient403Error: The access token doesn't grant access to this operation.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PUT",
            url="/v1/oauth2/register/{client_id}",
            path_params={
                "client_id": client_id_path,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: InvalidTokenError,
            403: Oauth2ClientsOauth2UpdateClient403Error,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, typing.Any, method_errors)

    def delete_client(
        self,
        client_id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> None:
        """
        Delete an OAuth2 client.

        Args:
            client_id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            InvalidTokenError: The access token is expired, revoked or invalid.
            Oauth2ClientsOauth2DeleteClient403Error: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="DELETE",
            url="/v1/oauth2/register/{client_id}",
            path_params={
                "client_id": client_id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: InvalidTokenError,
            403: Oauth2ClientsOauth2DeleteClient403Error,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_none(response, method_errors)


class Oauth2Async(AsyncServiceBase):
    async def create_client(
        self,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OAuth2ClientConfiguration],
    ) -> typing.Any:
        """
        Create an OAuth2 client.

        Args:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            InvalidTokenError: The access token is expired, revoked or invalid.
            Oauth2ClientsOauth2CreateClient403Error: The access token doesn't grant access to this operation.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="POST",
            url="/v1/oauth2/register",
            path_params={},
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: InvalidTokenError,
            403: Oauth2ClientsOauth2CreateClient403Error,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, typing.Any, method_errors)

    async def get_client(
        self,
        client_id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> typing.Any:
        """
        Get an OAuth2 client by Client ID.

        Args:
            client_id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            InvalidTokenError: The access token is expired, revoked or invalid.
            Oauth2ClientsOauth2GetClient403Error: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="GET",
            url="/v1/oauth2/register/{client_id}",
            path_params={
                "client_id": client_id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: InvalidTokenError,
            403: Oauth2ClientsOauth2GetClient403Error,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, typing.Any, method_errors)

    async def update_client(
        self,
        client_id_path: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
        **kwargs: typing.Unpack[OAuth2ClientConfigurationUpdate],
    ) -> typing.Any:
        """
        Update an OAuth2 client.

        Args:
            client_id_path:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.

            **kwargs: Request body parameters

        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            InvalidTokenError: The access token is expired, revoked or invalid.
            Oauth2ClientsOauth2UpdateClient403Error: The access token doesn't grant access to this operation.
            RequestBodyTooLarge: The request body exceeds the maximum allowed size.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="PUT",
            url="/v1/oauth2/register/{client_id}",
            path_params={
                "client_id": client_id_path,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
            body=kwargs,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: InvalidTokenError,
            403: Oauth2ClientsOauth2UpdateClient403Error,
            413: RequestBodyTooLarge,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_json(response, typing.Any, method_errors)

    async def delete_client(
        self,
        client_id: str,
        *,
        request_timeout: RequestTimeout | None = None,
        request_access_token: str | None = None,
    ) -> None:
        """
        Delete an OAuth2 client.

        Args:
            client_id:
            request_timeout: Timeout override for this request, in seconds or as an HTTPX or HTTPX2 Timeout instance.
            request_access_token: Access token override for this request.


        Raises:
            InvalidRequestedOrganization: The `Polar-Organization` header is malformed.
            InvalidTokenError: The access token is expired, revoked or invalid.
            Oauth2ClientsOauth2DeleteClient403Error: The access token doesn't grant access to this operation.
            HTTPValidationError: Validation Error
            RateLimitExceeded: Too many requests. Wait for the number of seconds in `Retry-After`.
            PolarNetworkError: Raised when a network error occurs while making the request.
            PolarRateLimitError: Raised when the rate limit is exceeded.
            PolarServerError: Raised when the server returns a 5xx error response.
        """
        request = self.client.build_request(
            method="DELETE",
            url="/v1/oauth2/register/{client_id}",
            path_params={
                "client_id": client_id,
            },
            query_params={},
            request_timeout=request_timeout,
            request_access_token=request_access_token,
        )
        response = await self.client.send_request(request)
        method_errors = {
            400: InvalidRequestedOrganization,
            401: InvalidTokenError,
            403: Oauth2ClientsOauth2DeleteClient403Error,
            422: HTTPValidationError,
            429: RateLimitExceeded,
        }
        return parse_response_none(response, method_errors)
