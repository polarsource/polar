import asyncio
from collections.abc import Sequence
from typing import Literal, cast

from authlib.oauth2 import OAuth2Error
from authlib.oauth2.rfc6749.errors import InvalidRequestError
from fastapi import Depends, Form, HTTPException, Request, Response
from fastapi.openapi.constants import REF_TEMPLATE

from polar.auth.dependencies import WebUserOrAnonymous
from polar.auth.models import is_user
from polar.authz.dependencies import AuthorizeWebUserRead, AuthorizeWebUserWrite
from polar.authz.service import get_accessible_org_ids
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.models import OAuth2Token, Organization
from polar.openapi import APITag
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncSession, get_db_session
from polar.redis import Redis, get_redis
from polar.routing import APIRouter

from ..authorization_server import (
    AuthorizationServer,
    ClientConfigurationEndpoint,
    ClientRegistrationEndpoint,
    IntrospectionEndpoint,
    RevocationEndpoint,
)
from ..authorization_session import PolarAuthorizationSession
from ..dependencies import get_authorization_server, get_token
from ..grants import AuthorizationCodeGrant
from ..schemas import (
    AuthorizeResponse,
    IntrospectTokenResponse,
    OAuth2Client,
    OAuth2ClientConfiguration,
    OAuth2ClientConfigurationUpdate,
    RevokeTokenResponse,
    TokenResponse,
    authorize_response_adapter,
)
from ..schemas import (
    UserInfo as UserInfoSchema,
)
from ..service.oauth2_client import oauth2_client as oauth2_client_service
from ..sub_type import SubType
from ..userinfo import UserInfo, generate_user_info

router = APIRouter(prefix="/oauth2", tags=["oauth2"])


@router.get(
    "/",
    summary="List Clients",
    tags=["clients", APITag.private],
    response_model=ListResource[OAuth2Client],
)
async def list(
    auth_subject: AuthorizeWebUserRead,
    pagination: PaginationParamsQuery,
    session: AsyncSession = Depends(get_db_session),
) -> ListResource[OAuth2Client]:
    """List OAuth2 clients."""
    results, count = await oauth2_client_service.list(
        session, auth_subject, pagination=pagination
    )
    return ListResource.from_paginated_results(
        [OAuth2Client.model_validate(result) for result in results], count, pagination
    )


@router.post(
    "/register",
    summary="Create Client",
    tags=["clients", APITag.public],
    name="oauth2:create_client",
)
async def create(
    client_configuration: OAuth2ClientConfiguration,
    request: Request,
    auth_subject: WebUserOrAnonymous,
    authorization_server: AuthorizationServer = Depends(get_authorization_server),
) -> Response:
    """Create an OAuth2 client."""
    request.state.user = auth_subject.subject if is_user(auth_subject) else None
    request.state.parsed_data = client_configuration.model_dump(
        mode="json", exclude_none=True
    )
    return await asyncio.to_thread(
        authorization_server.create_endpoint_response,
        ClientRegistrationEndpoint.ENDPOINT_NAME,
        request,
    )


@router.get(
    "/register/{client_id}",
    tags=["clients", APITag.public],
    summary="Get Client",
    name="oauth2:get_client",
)
async def get(
    client_id: str,
    request: Request,
    auth_subject: WebUserOrAnonymous,
    authorization_server: AuthorizationServer = Depends(get_authorization_server),
) -> Response:
    """Get an OAuth2 client by Client ID."""
    request.state.user = auth_subject.subject if is_user(auth_subject) else None
    return await asyncio.to_thread(
        authorization_server.create_endpoint_response,
        ClientConfigurationEndpoint.ENDPOINT_NAME,
        request,
    )


@router.put(
    "/register/{client_id}",
    tags=["clients", APITag.public],
    summary="Update Client",
    name="oauth2:update_client",
)
async def update(
    client_id: str,
    client_configuration: OAuth2ClientConfigurationUpdate,
    request: Request,
    auth_subject: WebUserOrAnonymous,
    authorization_server: AuthorizationServer = Depends(get_authorization_server),
) -> Response:
    """Update an OAuth2 client."""
    request.state.user = auth_subject.subject if is_user(auth_subject) else None
    request.state.parsed_data = client_configuration.model_dump(
        mode="json", exclude_none=True
    )
    return await asyncio.to_thread(
        authorization_server.create_endpoint_response,
        ClientConfigurationEndpoint.ENDPOINT_NAME,
        request,
    )


@router.delete(
    "/register/{client_id}",
    tags=["clients", APITag.public],
    summary="Delete Client",
    name="oauth2:delete_client",
    status_code=204,
    responses={204: {"description": "Client deleted successfully."}},
)
async def delete(
    client_id: str,
    request: Request,
    auth_subject: WebUserOrAnonymous,
    authorization_server: AuthorizationServer = Depends(get_authorization_server),
) -> Response:
    """Delete an OAuth2 client."""
    request.state.user = auth_subject.subject if is_user(auth_subject) else None
    return await asyncio.to_thread(
        authorization_server.create_endpoint_response,
        ClientConfigurationEndpoint.ENDPOINT_NAME,
        request,
    )


@router.get("/authorize", tags=[APITag.public], response_model=AuthorizeResponse)
async def authorize(
    request: Request,
    response: Response,
    auth_subject: WebUserOrAnonymous,
    authorization_server: AuthorizationServer = Depends(get_authorization_server),
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> AuthorizeResponse | Response:
    request.state.auth_subject = auth_subject if is_user(auth_subject) else None
    await request.form()
    authorization_session = PolarAuthorizationSession(
        authorization_server.session,
        request.state.auth_subject,
    )
    await authorization_session.resume(redis, request)
    try:
        grant = await asyncio.to_thread(
            authorization_server.get_consent_grant,
            request=request,
            session=authorization_session,
        )
    except OAuth2Error as error:
        return authorization_server.handle_error_response(request, error)
    if "login" in grant.interactions or "select_account" in grant.interactions:
        if browser := request.headers.get("Polar-Login-Start"):
            await authorization_session.save(redis, request, f"login:{browser}")
        elif "Polar-Login-Resume" in request.headers:
            raise InvalidRequestError(
                "A new login is required.", state=request.query_params.get("state")
            )
        raise HTTPException(status_code=401)
    assert isinstance(grant, AuthorizationCodeGrant)
    if not grant.interactions:
        grant.consent_grant = authorization_session.consent
        return await asyncio.to_thread(
            authorization_server.create_authorization_response,
            request=grant.request,
            grant=grant,
            grant_user=authorization_session.get_user(),
        )

    response.headers["Cache-Control"] = "no-store"
    response.headers["Polar-Consent"] = await authorization_session.start_consent(
        redis, request
    )
    organizations: Sequence[Organization] = []
    if is_user(auth_subject):
        # Any organization the user belongs to can be a down-scope target (the
        # token is the user's own access narrowed, not full-org access).
        accessible_org_ids = await get_accessible_org_ids(session, auth_subject)
        organization_repository = OrganizationRepository.from_session(session)
        all_organizations = await organization_repository.get_all_by_user(
            auth_subject.subject.id
        )
        organizations = [
            organization
            for organization in all_organizations
            if organization.id in accessible_org_ids
        ]

    return authorize_response_adapter.validate_python(
        {
            "client": grant.client,
            "scopes": grant.request.scope,
            "sub_type": SubType.user,
            "sub": authorization_session.user,
            "organizations": organizations,
            "requires_single_organization": grant.request.requires_single_organization,
        }
    )


@router.post("/consent", tags=[APITag.private])
async def consent(
    request: Request,
    auth_subject: AuthorizeWebUserWrite,
    action: Literal["allow", "deny"] = Form(...),
    redis: Redis = Depends(get_redis),
    authorization_server: AuthorizationServer = Depends(get_authorization_server),
) -> Response:
    form = await request.form()
    request.state.auth_subject = auth_subject
    authorization_session = PolarAuthorizationSession(
        authorization_server.session, auth_subject
    )
    await authorization_session.resume(redis, request)
    try:
        grant = await asyncio.to_thread(
            authorization_server.get_consent_grant,
            request=request,
            session=authorization_session,
        )
    except OAuth2Error as error:
        return authorization_server.handle_error_response(request, error)
    if not form.get("authorization_request"):
        raise InvalidRequestError(
            "Missing authorization request.", state=request.query_params.get("state")
        )
    if action == "allow" and any(step != "consent" for step in grant.interactions):
        raise HTTPException(status_code=401)
    return await asyncio.to_thread(
        authorization_server.create_authorization_response,
        request=grant.request,
        grant=grant,
        grant_user=authorization_session.get_user() if action == "allow" else None,
    )


@router.post(
    "/token",
    summary="Request Token",
    name="oauth2:request_token",
    operation_id="oauth2:request_token",
    tags=[APITag.public],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/x-www-form-urlencoded": {
                    "schema": {
                        "oneOf": [
                            {
                                "$ref": REF_TEMPLATE.format(
                                    model="AuthorizationCodeTokenRequest"
                                )
                            },
                            {"$ref": REF_TEMPLATE.format(model="RefreshTokenRequest")},
                            {"$ref": REF_TEMPLATE.format(model="WebTokenRequest")},
                        ]
                    }
                }
            },
        },
    },
    response_model=TokenResponse,
)
async def token(
    request: Request,
    authorization_server: AuthorizationServer = Depends(get_authorization_server),
) -> Response:
    """Request an access token using a valid grant."""
    await request.form()
    return await asyncio.to_thread(authorization_server.create_token_response, request)


@router.post(
    "/revoke",
    summary="Revoke Token",
    name="oauth2:revoke_token",
    operation_id="oauth2:revoke_token",
    tags=[APITag.public],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/x-www-form-urlencoded": {
                    "schema": {"$ref": REF_TEMPLATE.format(model="RevokeTokenRequest")}
                }
            },
        },
    },
    response_model=RevokeTokenResponse,
)
async def revoke(
    request: Request,
    authorization_server: AuthorizationServer = Depends(get_authorization_server),
) -> Response:
    """Revoke an access token or a refresh token."""
    await request.form()
    return await asyncio.to_thread(
        authorization_server.create_endpoint_response,
        RevocationEndpoint.ENDPOINT_NAME,
        request,
    )


@router.post(
    "/introspect",
    summary="Introspect Token",
    name="oauth2:introspect_token",
    operation_id="oauth2:introspect_token",
    tags=[APITag.public],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/x-www-form-urlencoded": {
                    "schema": {
                        "$ref": REF_TEMPLATE.format(model="IntrospectTokenRequest")
                    }
                }
            },
        },
    },
    response_model=IntrospectTokenResponse,
)
async def introspect(
    request: Request,
    authorization_server: AuthorizationServer = Depends(get_authorization_server),
) -> Response:
    """Get information about an access token."""
    await request.form()
    return await asyncio.to_thread(
        authorization_server.create_endpoint_response,
        IntrospectionEndpoint.ENDPOINT_NAME,
        request,
    )


@router.get(
    "/userinfo",
    summary="Get User Info",
    name="oauth2:userinfo",
    operation_id="oauth2:userinfo",
    response_model=UserInfoSchema,
    response_model_exclude_unset=True,
    tags=[APITag.public],
)
async def userinfo_get(token: OAuth2Token = Depends(get_token)) -> UserInfo:
    """Get information about the authenticated user."""
    return generate_user_info(token.get_sub_type_value(), cast(str, token.scope))


# Repeat the /userinfo endpoint to support POST requests
# But don't include it in the OpenAPI schema
@router.post(
    "/userinfo",
    summary="Get User Info",
    response_model=UserInfoSchema,
    response_model_exclude_unset=True,
    include_in_schema=False,
)
async def userinfo_post(token: OAuth2Token = Depends(get_token)) -> UserInfo:
    """Get information about the authenticated user."""
    return generate_user_info(token.get_sub_type_value(), cast(str, token.scope))
