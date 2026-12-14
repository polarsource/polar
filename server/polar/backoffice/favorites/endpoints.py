import json
import re
from collections import defaultdict
from collections.abc import Sequence
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import Depends, Form, HTTPException, Query, Request
from tagflow import tag, text

from polar.models import BackofficeUserItem, BackofficeUserSession
from polar.models.backoffice_user_item import BackofficeUserItemKind
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)

from ..components._icon import icon
from ..dependencies import get_admin
from ..navigation import NAVIGATION
from ..routing import BackofficeRouter
from ..support_cases.queries import unread_case_ids
from ..user_items.repository import BackofficeUserItemRepository

router = BackofficeRouter(prefix="/favorites", tags=["favorites"])

FAVORITE = BackofficeUserItemKind.favorite
STAR_PATH = (
    "M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16"
    "l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878"
    "l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0"
    "L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879"
    "L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z"
)


def _validate_path(path: str) -> str:
    as_browser_reads_it = re.sub(r"[\t\n\r]", "", path).replace("\\", "/")
    if not as_browser_reads_it.startswith("/") or as_browser_reads_it.startswith("//"):
        raise HTTPException(status_code=400, detail="Invalid path")
    return path


def _current_path(request: Request) -> str | None:
    current_url = request.headers.get("HX-Current-URL")
    if current_url is None:
        return None
    url = urlsplit(current_url)
    return f"{url.path}?{url.query}" if url.query else url.path


def _render_star(
    request: Request, path: str, title: str, favorited: bool, oob: bool = False
) -> None:
    label = "Remove from favorites" if favorited else "Add to favorites"
    with tag.button(
        id="favorite-star",
        type="button",
        title=label,
        aria_label=label,
        aria_pressed="true" if favorited else "false",
        hx_post=str(request.url_for("favorites:toggle")),
        hx_vals=json.dumps({"path": path, "title": title}),
        hx_target="this",
        hx_swap="outerHTML",
        classes="flex rounded p-0.5 hover:bg-muted "
        + ("text-warning" if favorited else "text-muted-foreground"),
        **({"hx_swap_oob": "true"} if oob else {}),
    ):
        with tag.svg(
            viewBox="0 0 24 24",
            fill="currentColor" if favorited else "none",
            stroke="currentColor",
            stroke_width="2" if favorited else "2.5",
            stroke_linejoin="round",
            classes="size-3.5",
            aria_hidden="true",
        ):
            with tag.path(d=STAR_PATH):
                pass


RESTORE_COLLAPSED_SCRIPT = (
    "init if localStorage.backofficeFavoritesCollapsed is 'true' "
    "then add .collapsed to me "
    "then set @aria-expanded of the first <button/> in me to 'false' end"
)
TOGGLE_COLLAPSED_SCRIPT = (
    "on click set favorites to closest <ul/> "
    "then toggle .collapsed on favorites "
    "then set collapsed to favorites.classList.contains('collapsed') "
    "then set localStorage.backofficeFavoritesCollapsed to collapsed "
    "then set @aria-expanded to (not collapsed) as String"
)


def _icon_for(request: Request, path: str) -> str:
    prefixes = [
        (urlsplit(str(request.url_for(item.route_name))).path, item.icon)
        for group in NAVIGATION
        for item in group.children
        if item.route_name is not None and item.icon is not None
    ]
    matches = [(prefix, icon) for prefix, icon in prefixes if path.startswith(prefix)]
    return max(matches, key=lambda match: len(match[0]), default=("", "star"))[1]


async def _unread_paths(
    request: Request,
    session: AsyncReadSession,
    user_id: UUID,
    favorites: Sequence[BackofficeUserItem],
) -> set[str]:
    case_prefix = urlsplit(
        str(request.url_for("support_cases:detail", case_id="x"))
    ).path.removesuffix("x")
    case_keys: defaultdict[UUID, list[str]] = defaultdict(list)
    for favorite in favorites:
        path = urlsplit(favorite.key).path
        if path.startswith(case_prefix):
            try:
                case_keys[UUID(path.removeprefix(case_prefix))].append(favorite.key)
            except ValueError:
                continue
    if not case_keys:
        return set()
    result = await session.execute(unread_case_ids(list(case_keys), user_id))
    return {key for case_id in result.scalars() for key in case_keys[case_id]}


async def render_favorites(
    request: Request,
    session: AsyncReadSession,
    user_id: UUID,
    favorites: Sequence[BackofficeUserItem],
    oob: bool = False,
) -> None:
    unread = await _unread_paths(request, session, user_id, favorites)
    with tag.ul(
        id="favorites",
        classes="group/favorites menu w-full -mb-4 pb-0" if favorites else "hidden",
        _=RESTORE_COLLAPSED_SCRIPT,
        **({"hx_swap_oob": "true"} if oob else {}),
    ):
        if not favorites:
            return
        with tag.li(classes="menu-title"):
            with tag.button(
                type="button",
                aria_expanded="true",
                _=TOGGLE_COLLAPSED_SCRIPT,
                classes="flex w-fit items-center gap-1 hover:text-base-content",
            ):
                text("Favorites")
                icon("chevron-down", "text-xs group-[.collapsed]/favorites:hidden")
                icon(
                    "chevron-right",
                    "hidden text-xs group-[.collapsed]/favorites:inline-block",
                )
        for favorite in favorites:
            _render_favorite(request, favorite, favorite.key in unread)


def _render_favorite(
    request: Request, favorite: BackofficeUserItem, unread: bool
) -> None:
    title = favorite.data.get("title") or favorite.key
    with tag.li(classes="group relative group-[.collapsed]/favorites:hidden"):
        with tag.a(
            href=favorite.key,
            classes="pr-7 group-hover:bg-base-content/10",
            title=title,
        ):
            with tag.span(classes="relative flex shrink-0"):
                icon(_icon_for(request, favorite.key), "opacity-70")
                if unread:
                    with tag.span(
                        title="Unread",
                        classes="absolute -top-0.5 -right-0.5 size-2 rounded-full bg-info ring-2 ring-sidebar",
                    ):
                        pass
            name, separator, category = title.partition(" · ")
            with tag.span(classes="truncate"):
                text(name)
                if separator:
                    with tag.span(classes="text-base-content/50"):
                        text(f"{separator}{category}")
        with tag.button(
            type="button",
            title="Remove",
            aria_label=f"Remove {title} from favorites",
            hx_delete=str(
                request.url_for("favorites:remove").include_query_params(
                    path=favorite.key
                )
            ),
            hx_target="#favorites",
            hx_swap="outerHTML",
            classes="absolute right-1.5 top-1/2 flex -translate-y-1/2 rounded p-0.5 text-base-content/40 opacity-0 hover:bg-transparent hover:text-base-content group-hover:opacity-100 focus:opacity-100",
        ):
            icon("x")


@router.get("/", name="favorites:list")
async def list_favorites(
    request: Request,
    session: AsyncSession = Depends(get_db_read_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> None:
    await render_favorites(
        request,
        session,
        user_session.user_id,
        await BackofficeUserItemRepository.from_session(session).list_by_kind(
            user_session.user_id, FAVORITE
        ),
    )


@router.get("/star", name="favorites:star")
async def star(
    request: Request,
    path: str = Query(),
    title: str = Query(),
    session: AsyncSession = Depends(get_db_read_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> None:
    favorite = await BackofficeUserItemRepository.from_session(session).get_by_key(
        user_session.user_id, FAVORITE, _validate_path(path)
    )
    _render_star(request, path, title, favorite is not None)


@router.post("/toggle", name="favorites:toggle")
async def toggle(
    request: Request,
    path: str = Form(),
    title: str = Form(),
    session: AsyncSession = Depends(get_db_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> None:
    repository = BackofficeUserItemRepository.from_session(session)
    user_id = user_session.user_id
    key = _validate_path(path)
    favorited = await repository.get_by_key(user_id, FAVORITE, key) is None
    if favorited:
        await repository.upsert(user_id, FAVORITE, key, {"title": title})
    else:
        await repository.remove(user_id, FAVORITE, key)
    _render_star(request, path, title, favorited)
    await render_favorites(
        request,
        session,
        user_id,
        await repository.list_by_kind(user_id, FAVORITE),
        oob=True,
    )


@router.delete("/", name="favorites:remove")
async def remove(
    request: Request,
    path: str = Query(),
    session: AsyncSession = Depends(get_db_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> None:
    repository = BackofficeUserItemRepository.from_session(session)
    favorite = await repository.get_by_key(user_session.user_id, FAVORITE, path)
    await repository.remove(user_session.user_id, FAVORITE, path)
    await render_favorites(
        request,
        session,
        user_session.user_id,
        await repository.list_by_kind(user_session.user_id, FAVORITE),
    )
    if favorite is not None and _current_path(request) == path:
        _render_star(request, path, favorite.data.get("title", ""), False, oob=True)
