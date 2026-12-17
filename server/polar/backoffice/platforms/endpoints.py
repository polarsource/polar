from typing import Any
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from pydantic import ValidationError
from tagflow import attr, tag, text

from polar.auth.scope import SCOPES_SUPPORTED, Scope
from polar.config import settings
from polar.federation_policy.schemas import FederationPolicyUpdate
from polar.federation_policy.service import FederationPolicyAlreadyExists
from polar.federation_policy.service import (
    federation_policy as federation_policy_service,
)
from polar.kit.pagination import PaginationParamsQuery
from polar.models import FederationPolicy, Platform
from polar.platform.repository import PlatformRepository
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)

from ..components import alert, button, confirmation_dialog, datatable, modal
from ..layout import layout
from ..responses import HXRedirectResponse
from ..routing import BackofficeRouter
from .forms import CreatePlatformForm, FederationPolicyForm, render_policy_presets

router = BackofficeRouter()
_ADMIN_SCOPES = {Scope(scope) for scope in SCOPES_SUPPORTED}


@router.get("/", name="platforms:list")
async def list_platforms(
    request: Request,
    pagination: PaginationParamsQuery,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> None:
    repository = PlatformRepository.from_session(session)
    platforms, has_more = await repository.paginate_has_more(
        repository.get_list_statement(), limit=pagination.limit, page=pagination.page
    )
    with layout(request, [("Platforms", str(request.url))], "platforms:list"):
        with tag.div(classes="flex items-center justify-between"):
            with tag.h1(classes="text-4xl"):
                text("Platforms")
            with tag.a(
                href=str(request.url_for("platforms:create")), classes="btn btn-primary"
            ):
                text("Create Platform")
        with datatable.Datatable[Platform, Any](
            datatable.DatatableAttrColumn(
                "id", "ID", href_route_name="platforms:policies"
            ),
            datatable.DatatableAttrColumn("name", "Name"),
            datatable.DatatableDateTimeColumn("created_at", "Created At"),
            datatable.DatatableActionsColumn(
                "Actions",
                datatable.DatatableActionLink(
                    "Federation Policies",
                    lambda r, p: str(r.url_for("platforms:policies", id=p.id)),
                ),
                datatable.DatatableActionLink(
                    "Organizations",
                    lambda r, p: str(
                        r.url_for("organizations:list").include_query_params(
                            platform_id=p.id
                        )
                    ),
                ),
            ),
            empty_message="No platforms found",
        ).render(request, platforms):
            pass
        with datatable.pagination_has_more(
            request, pagination, len(platforms), has_more
        ):
            pass


@router.api_route("/create", name="platforms:create", methods=["GET", "POST"])
async def create_platform(
    request: Request, session: AsyncSession = Depends(get_db_session)
) -> Any:
    validation_error = None
    if request.method == "POST":
        try:
            form = CreatePlatformForm.model_validate_form(await request.form())
        except ValidationError as e:
            validation_error = e
        else:
            platform = await PlatformRepository.from_session(session).create(
                Platform(name=form.name), flush=True
            )
            return HXRedirectResponse(
                request,
                request.url_for("platforms:policies", id=platform.id),
                status_code=303,
            )

    with layout(
        request,
        [
            ("Platforms", str(request.url_for("platforms:list"))),
            ("Create Platform", str(request.url)),
        ],
        "platforms:create",
    ):
        with tag.h1(classes="text-4xl"):
            text("Create Platform")
        with CreatePlatformForm.render(
            method="POST",
            action=str(request.url),
            validation_error=validation_error,
            classes="max-w-lg",
        ):
            with button(type="submit", variant="primary"):
                text("Create Platform")


async def _get_platform(
    id: UUID, session: AsyncSession = Depends(get_db_session)
) -> Platform:
    platform = await PlatformRepository.from_session(session).get_by_id(id)
    if platform is None:
        raise HTTPException(404)
    return platform


class PolicyActions(datatable.DatatableColumn[FederationPolicy]):
    def render(self, request: Request, item: FederationPolicy) -> None:
        with tag.div(classes="flex gap-2"):
            with button(
                size="sm",
                hx_get=str(
                    request.url_for(
                        "platforms:policy", id=item.platform_id
                    ).include_query_params(policy_id=item.id)
                ),
                hx_target="#modal",
            ):
                text("Edit")
            with button(
                size="sm",
                variant="error",
                hx_get=str(
                    request.url_for(
                        "platforms:delete_policy",
                        id=item.platform_id,
                        policy_id=item.id,
                    )
                ),
                hx_target="#modal",
            ):
                text("Delete")


@router.get("/{id}/federation-policies", name="platforms:policies")
async def policies(
    request: Request,
    pagination: PaginationParamsQuery,
    platform: Platform = Depends(_get_platform),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    policies, count = await federation_policy_service.list(
        session, platform, pagination=pagination
    )
    with layout(
        request,
        [
            ("Platforms", str(request.url_for("platforms:list"))),
            (platform.name, str(request.url)),
        ],
        "platforms:policies",
    ):
        with tag.h1(classes="text-4xl"):
            text(platform.name)
        with tag.div(classes="flex items-center gap-4"):
            with tag.code():
                text(str(platform.id))
            with tag.a(
                classes="link",
                href=str(
                    request.url_for("organizations:list").include_query_params(
                        platform_id=platform.id
                    )
                ),
            ):
                text("View Organizations")
        with tag.div(classes="flex items-center justify-between"):
            with tag.h2(classes="text-2xl"):
                text("Federation Policies")
            with button(
                variant="primary",
                hx_get=str(request.url_for("platforms:policy", id=platform.id)),
                hx_target="#modal",
            ):
                text("Create Policy")
        with datatable.Datatable[FederationPolicy, Any](
            datatable.DatatableAttrColumn("issuer", "Issuer"),
            datatable.DatatableAttrColumn("audience", "Audience"),
            datatable.DatatableAttrColumn("subject", "Subject"),
            datatable.DatatableAttrColumn("scope", "Scopes"),
            PolicyActions("Actions"),
            empty_message="No federation policies found",
        ).render(request, policies):
            pass
        with datatable.pagination(request, pagination, count):
            pass


@router.api_route(
    "/{id}/federation-policies/edit", name="platforms:policy", methods=["GET", "POST"]
)
async def edit_policy(
    request: Request,
    platform: Platform = Depends(_get_platform),
    policy_id: UUID | None = None,
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    policy = None
    if policy_id is not None:
        policy = await federation_policy_service.get(session, platform, policy_id)
        if policy is None:
            raise HTTPException(404)

    data: object = policy or {"audience": settings.BASE_URL}
    validation_error = None
    conflict = None
    if request.method == "POST":
        submitted = await request.form()
        data = {**submitted, "scopes": submitted.getlist("scopes")}
        try:
            form = FederationPolicyForm.model_validate(data)
            async with session.begin_nested():
                if policy is None:
                    await federation_policy_service.create(
                        session, _ADMIN_SCOPES, platform, form
                    )
                else:
                    await federation_policy_service.update(
                        session,
                        _ADMIN_SCOPES,
                        policy,
                        FederationPolicyUpdate.model_validate(form),
                    )
        except ValidationError as e:
            validation_error = e
        except FederationPolicyAlreadyExists as e:
            conflict = e.message
        else:
            return HXRedirectResponse(
                request,
                request.url_for("platforms:policies", id=platform.id),
                status_code=303,
            )

    title = "Edit Federation Policy" if policy else "Create Federation Policy"
    with modal(title, open=True, wide=True):
        if conflict:
            with alert("error"):
                text(conflict)
        if policy:
            with alert("warning"):
                text("Saving changes revokes all tokens issued under this policy.")
        render_policy_presets()
        with FederationPolicyForm.render(
            data,
            validation_error=validation_error,
            hx_post=str(request.url),
            hx_target="#modal",
        ):
            with tag.div(classes="modal-action"):
                with button(type="submit", variant="primary"):
                    text("Save Changes" if policy else "Create Policy")


@router.api_route(
    "/{id}/federation-policies/{policy_id}/delete",
    name="platforms:delete_policy",
    methods=["GET", "POST"],
)
async def delete_policy(
    request: Request,
    policy_id: UUID,
    platform: Platform = Depends(_get_platform),
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    policy = await federation_policy_service.get(session, platform, policy_id)
    if policy is None:
        raise HTTPException(404)
    if request.method == "POST":
        await federation_policy_service.delete(session, policy)
        return HXRedirectResponse(
            request,
            request.url_for("platforms:policies", id=platform.id),
            status_code=303,
        )

    with confirmation_dialog(
        "Delete Federation Policy",
        f"Delete the policy for {policy.subject} on {platform.name}? "
        "Tokens issued under this policy will stop working.",
        variant="error",
        confirm_text="Delete",
        open=True,
    ):
        attr("hx-post", str(request.url))
