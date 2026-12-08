from datetime import timedelta
from typing import Any
from uuid import UUID

from fastapi import (
    Depends,
    Form,
    HTTPException,
    Request,
    Response,
    status,
)
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from polar.auth.scope import READ_ONLY_SCOPES
from polar.auth.service import auth as auth_service
from polar.backoffice.routing import BackofficeRouter
from polar.config import settings
from polar.exceptions import BadRequest
from polar.kit.http import get_safe_return_url, is_localhost
from polar.models import (
    User,
)
from polar.postgres import AsyncSession, get_db_session
from polar.user_organization.service import (
    user_organization as user_organization_service,
)

from ..responses import HXRedirectResponse

router = BackofficeRouter()


@router.post(
    "/start",
    name="backoffice:start_impersonation",
)
async def start_impersonation(
    request: Request,
    user_id: str = Form(),
    organization_id: UUID = Form(),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Start a read-only dashboard session scoped to the target organization."""

    # Get the target user
    result = await session.execute(select(User).where(User.id == user_id))
    target_user = result.unique().scalar_one_or_none()
    if not target_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    membership = await user_organization_service.get_by_user_and_org(
        session, target_user.id, organization_id
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User is not a member of this organization",
        )
    target_org = membership.organization
    if not target_org.can_authenticate:
        raise BadRequest(
            f"{target_org.display_name} is {target_org.status.get_display_name().lower()} "
            "and has no API access, so its dashboard can't be impersonated."
        )

    # Scope the session to the organization so it can reach the org even when SSO
    # is enforced (and can eventually break the glass if something is misconfigured).
    token, impersonation_session = await auth_service._create_user_session(
        session=session,
        user=target_user,
        user_agent=request.headers.get("User-Agent", ""),
        scopes=list(READ_ONLY_SCOPES),
        expire_in=timedelta(minutes=60),
        organization_ids=frozenset({target_org.id}),
    )

    dashboard_session = await auth_service.authenticate(session, request)
    original_cookie = settings.USER_SESSION_COOKIE_KEY
    if dashboard_session is None:
        original_cookie = settings.IMPERSONATION_COOKIE_KEY
        dashboard_session = await auth_service.authenticate(
            session, request, cookie=original_cookie
        )

    response = HXRedirectResponse(
        request, get_safe_return_url(target_org.dashboard_path()), 303
    )
    if dashboard_session is not None:
        response.set_cookie(
            settings.IMPERSONATION_COOKIE_KEY,
            value=request.cookies[original_cookie],
            expires=dashboard_session.expires_at,
            httponly=True,
            secure=not is_localhost(request),
            samesite="lax",
        )
    else:
        response.delete_cookie(settings.IMPERSONATION_COOKIE_KEY)

    auth_service._set_user_session_cookie(
        request, response, token, impersonation_session.expires_at
    )

    # Set JS-readable impersonation indicator cookie
    response.set_cookie(
        settings.IMPERSONATION_INDICATOR_COOKIE_KEY,
        value="true",
        expires=impersonation_session.expires_at,
        path="/",
        domain=settings.USER_SESSION_COOKIE_DOMAIN,
        secure=not is_localhost(request),
        httponly=False,  # JS-readable
        samesite="lax",
    )

    return response


@router.get("/end", name="backoffice:end_impersonation")
async def end_impersonation(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    """End impersonation and restore the saved dashboard session."""
    # The current dashboard cookie holds the temporary impersonation session,
    # except when impersonation was already ended (e.g. a double click).
    impersonation_session = await auth_service.authenticate(session, request)
    impersonated_organization_id = None
    if (
        impersonation_session is not None
        and impersonation_session.organization_scopes
        and set(impersonation_session.scopes) == READ_ONLY_SCOPES
    ):
        # Impersonation sessions are scoped to a single organization: send the
        # staff member back to it.
        impersonated_organization_id = impersonation_session.organization_scopes[
            0
        ].organization_id
        await session.delete(impersonation_session)

    original_session = await auth_service.authenticate(
        session, request, cookie=settings.IMPERSONATION_COOKIE_KEY
    )
    redirect_path = (
        f"/organizations/{impersonated_organization_id}"
        if impersonated_organization_id is not None
        else "/"
    )
    response = RedirectResponse(settings.generate_backoffice_url(redirect_path))
    if original_session is not None:
        auth_service._set_user_session_cookie(
            request,
            response,
            request.cookies[settings.IMPERSONATION_COOKIE_KEY],
            original_session.expires_at,
        )
    elif settings.IMPERSONATION_INDICATOR_COOKIE_KEY in request.cookies:
        response.delete_cookie(
            settings.USER_SESSION_COOKIE_KEY,
            domain=settings.USER_SESSION_COOKIE_DOMAIN,
        )

    response.delete_cookie(settings.IMPERSONATION_COOKIE_KEY)
    response.delete_cookie(
        settings.IMPERSONATION_INDICATOR_COOKIE_KEY,
        domain=settings.USER_SESSION_COOKIE_DOMAIN,
    )
    return response
