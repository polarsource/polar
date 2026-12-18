import builtins
import uuid
from collections.abc import Generator
from typing import Annotated, Any, Literal, cast

from fastapi import Depends, HTTPException, Query, Request
from pydantic import UUID4, BeforeValidator
from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload
from tagflow import classes, tag, text

from polar.backoffice.routing import BackofficeRouter
from polar.benefit import sorting
from polar.benefit.repository import BenefitRepository
from polar.benefit.sorting import BenefitSortProperty
from polar.benefit.strategies.github_repository.properties import (
    BenefitGitHubRepositoryProperties,
)
from polar.integrations.github import client as github
from polar.integrations.github_repository_benefit.service import (
    github_repository_benefit_user_service,
)
from polar.kit.pagination import PaginationParamsQuery
from polar.kit.schemas import empty_str_to_none
from polar.models import Benefit
from polar.models.benefit import BenefitType
from polar.postgres import AsyncSession, get_db_read_session, get_db_session

from ..components import button, datatable, description_list, input
from ..layout import layout

router = BackofficeRouter()


class BenefitTypeColumn(datatable.DatatableAttrColumn[Benefit, BenefitSortProperty]):
    def get_value(self, item: Benefit) -> str | None:
        return item.type.get_display_name()


class BenefitTypeDescriptionListItem(description_list.DescriptionListAttrItem[Benefit]):
    def get_value(self, item: Benefit) -> str | None:
        return item.type.get_display_name()


class BenefitStatusColumn(datatable.DatatableColumn[Benefit]):
    def __init__(self) -> None:
        super().__init__("Status")

    def render(self, request: Request, item: Benefit) -> Generator[None] | None:
        with tag.div(classes="badge whitespace-nowrap"):
            if item.deleted_at is not None:
                classes("badge-error")
                text("Deleted")
            elif not item.is_current:
                classes("badge-warning")
                text("Old version")
            else:
                classes("badge-success")
                text("Active")
        return None


class OrganizationColumn(datatable.DatatableAttrColumn[Benefit, BenefitSortProperty]):
    def __init__(self) -> None:
        super().__init__("organization.name", "Organization")
        self.href_getter = lambda r, i: str(
            r.url_for("organizations:detail", organization_id=i.organization_id)
        )


@router.get("/", name="benefits:list")
async def list(
    request: Request,
    pagination: PaginationParamsQuery,
    sorting: sorting.ListSorting,
    query: str | None = Query(None),
    benefit_type: Annotated[
        BenefitType | None, BeforeValidator(empty_str_to_none), Query()
    ] = None,
    status: Literal["active", "old", "deleted", "all"] = Query("active"),
    session: AsyncSession = Depends(get_db_read_session),
) -> None:
    repository = BenefitRepository.from_session(session)
    statement = repository.get_base_statement(include_deleted=True).options(
        joinedload(Benefit.organization)
    )

    if status == "active":
        statement = statement.where(Benefit.deleted_at.is_(None), Benefit.is_current)
    elif status == "old":
        statement = statement.where(
            Benefit.deleted_at.is_(None), Benefit.is_current.is_(False)
        )
    elif status == "deleted":
        statement = statement.where(Benefit.deleted_at.is_not(None))

    if query:
        try:
            query_uuid = uuid.UUID(query)
            statement = statement.where(
                or_(Benefit.id == query_uuid, Benefit.organization_id == query_uuid)
            )
        except ValueError:
            ts_query_english = func.websearch_to_tsquery("english", query)
            statement = statement.where(
                Benefit.search_vector.op("@@")(ts_query_english)
            )

    if benefit_type:
        statement = statement.where(Benefit.type == benefit_type)

    statement = repository.apply_sorting(statement, sorting)

    items, has_more = await repository.paginate_has_more(
        statement, limit=pagination.limit, page=pagination.page
    )

    with layout(
        request,
        [
            ("Benefits", str(request.url_for("benefits:list"))),
        ],
        "benefits:list",
    ):
        with tag.div(classes="flex flex-col gap-4"):
            with tag.h1(classes="text-4xl"):
                text("Benefits")

            # Filters
            with tag.form(method="GET", classes="w-full flex flex-row gap-2"):
                with input.search(
                    "query", query, placeholder="Search by ID, Organization ID, or name"
                ):
                    pass
                with input.select(
                    [
                        ("All Types", ""),
                        *[
                            (
                                benefit_type.value.replace("_", " ").title(),
                                benefit_type.value,
                            )
                            for benefit_type in BenefitType
                        ],
                    ],
                    benefit_type.value if benefit_type else "",
                    name="benefit_type",
                ):
                    pass
                with input.select(
                    [
                        ("Active", "active"),
                        ("Old versions", "old"),
                        ("Deleted", "deleted"),
                        ("All", "all"),
                    ],
                    status,
                    name="status",
                ):
                    pass
                with button(type="submit"):
                    text("Filter")

            # Results table
            with datatable.Datatable[Benefit, BenefitSortProperty](
                datatable.DatatableAttrColumn(
                    "id", "ID", href_route_name="benefits:get", clipboard=True
                ),
                datatable.DatatableDateTimeColumn(
                    "created_at",
                    "Created At",
                    sorting=BenefitSortProperty.created_at,
                ),
                BenefitTypeColumn("type", "Type", sorting=BenefitSortProperty.type),
                datatable.DatatableAttrColumn(
                    "description",
                    "Description",
                    sorting=BenefitSortProperty.description,
                ),
                BenefitStatusColumn(),
                OrganizationColumn(),
            ).render(request, items, sorting=sorting):
                pass

            with datatable.pagination_has_more(
                request, pagination, len(items), has_more
            ):
                pass


async def _get_github_repository_invitations(
    benefit: Benefit,
) -> builtins.list[dict[str, Any]]:
    """Get pending GitHub repository invitations for a benefit."""
    if benefit.type != BenefitType.github_repository:
        return []

    try:
        properties = cast(BenefitGitHubRepositoryProperties, benefit.properties)
        repository_owner = properties["repository_owner"]
        repository_name = properties["repository_name"]

        # Get installation for the repository
        installation = (
            await github_repository_benefit_user_service.get_repository_installation(
                owner=repository_owner, name=repository_name
            )
        )

        # Get GitHub client for the installation
        async with github.get_app_installation_client(installation.id) as client:
            invitations = []
            async for invitation in client.paginate(
                client.rest.repos.async_list_invitations,
                owner=repository_owner,
                repo=repository_name,
            ):
                invitation_data = {
                    "id": invitation.id,
                    "invitee_login": invitation.invitee.login
                    if invitation.invitee
                    else None,
                    "invitee_id": invitation.invitee.id if invitation.invitee else None,
                    "permissions": invitation.permissions,
                    "created_at": invitation.created_at,
                }
                invitations.append(invitation_data)

            return invitations
    except Exception:
        # If we can't fetch invitations, return empty list
        return []


@router.get("/{id}", name="benefits:get")
async def get(
    request: Request,
    id: UUID4,
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    repository = BenefitRepository.from_session(session)
    benefit = await repository.get_by_id(id)

    if benefit is None:
        raise HTTPException(status_code=404)

    # Get GitHub invitations if it's a GitHub repository benefit
    github_invitations = []
    if benefit.type == BenefitType.github_repository:
        github_invitations = await _get_github_repository_invitations(benefit)

    with layout(
        request,
        [
            ("Benefits", str(request.url_for("benefits:list"))),
            (f"Benefit {benefit.description}", str(request.url)),
        ],
        "benefits:get",
    ):
        with tag.div(classes="flex flex-col gap-4"):
            with tag.div(classes="flex flex-row items-center gap-2"):
                with tag.h1(classes="text-4xl"):
                    text(benefit.description)

            # Benefit details
            with description_list.DescriptionList[Benefit](
                description_list.DescriptionListAttrItem("id", "ID", clipboard=True),
                BenefitTypeDescriptionListItem("type", "Type"),
                description_list.DescriptionListAttrItem("description", "Description"),
                description_list.DescriptionListLinkItem[Benefit](
                    "organization_id",
                    "Organization ID",
                    clipboard=True,
                    href_getter=lambda r, i: str(
                        r.url_for(
                            "organizations:detail",
                            organization_id=i.organization_id,
                        )
                    ),
                ),
                description_list.DescriptionListDateTimeItem(
                    "created_at", "Created At"
                ),
                description_list.DescriptionListDateTimeItem(
                    "modified_at", "Modified At"
                ),
            ).render(request, benefit):
                pass

            # Properties section
            with tag.div(classes="flex flex-col gap-4 pt-8"):
                with tag.h2(classes="text-2xl"):
                    text("Properties")
                with tag.div(classes="bg-gray-50 p-4 rounded-lg"):
                    with tag.pre(classes="whitespace-pre-wrap text-sm"):
                        import json

                        text(json.dumps(benefit.properties, indent=2))

            # GitHub repository invitations section
            if benefit.type == BenefitType.github_repository:
                with tag.div(classes="flex flex-col gap-4 pt-8"):
                    with tag.h2(classes="text-2xl"):
                        text("Pending GitHub Repository Invitations")
                    if not github_invitations:
                        with tag.div(classes="text-gray-500"):
                            text("No pending invitations found for this repository.")
                    else:
                        with tag.div(classes="overflow-x-auto"):
                            with tag.table(classes="table table-zebra w-full"):
                                with tag.thead():
                                    with tag.tr():
                                        with tag.th():
                                            text("ID")
                                        with tag.th():
                                            text("Invitee")
                                        with tag.th():
                                            text("GitHub ID")
                                        with tag.th():
                                            text("Permissions")
                                        with tag.th():
                                            text("Created At")
                                with tag.tbody():
                                    for invitation in github_invitations:
                                        with tag.tr():
                                            with tag.td():
                                                text(str(invitation["id"]))
                                            with tag.td():
                                                text(
                                                    invitation["invitee_login"] or "N/A"
                                                )
                                            with tag.td():
                                                text(
                                                    str(invitation["invitee_id"])
                                                    if invitation["invitee_id"]
                                                    else "N/A"
                                                )
                                            with tag.td():
                                                text(invitation["permissions"])
                                            with tag.td():
                                                if invitation["created_at"]:
                                                    text(
                                                        invitation[
                                                            "created_at"
                                                        ].strftime("%Y-%m-%d %H:%M:%S")
                                                    )
                                                else:
                                                    text("N/A")
