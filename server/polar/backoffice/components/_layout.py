import contextlib
import re
from collections.abc import Generator, Sequence

from fastapi import Request
from tagflow import tag, text

from polar.config import settings

from ..static_urls import static_url
from ._base import base, title
from ._command_palette import command_palette, command_palette_trigger
from ._icon import icon
from ._navigation import NavigationItem

_UUID_TAIL = re.compile(r"(?<=[0-9a-f]{8})(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def _environment_badge() -> None:
    if settings.is_production():
        return
    label = "Local" if settings.is_development() else settings.ENV.value.capitalize()
    with tag.span(
        classes="badge badge-xs "
        + ("badge-warning" if settings.is_sandbox() else "badge-info")
    ):
        text(label)


def _current_path(request: Request) -> str:
    query = request.url.query
    return f"{request.url.path}?{query}" if query else request.url.path


@contextlib.contextmanager
def content(
    request: Request,
    breadcrumbs: Sequence[tuple[str, str]],
) -> Generator[None]:
    if breadcrumbs:
        trail = [("Backoffice", str(request.url_for("index"))), *breadcrumbs]
        with tag.nav(
            classes="sticky top-0 z-10 flex h-12 items-center border-b bg-background px-6 text-sm",
            aria_label="Breadcrumb",
        ):
            with tag.ol(
                classes="flex min-w-0 items-center gap-2 text-muted-foreground"
            ):
                for index, (label, href) in enumerate(trail):
                    if index:
                        with tag.li(
                            classes="flex text-xs opacity-60", aria_hidden="true"
                        ):
                            icon("chevron-right")
                    with tag.li(classes="truncate"):
                        if index == len(trail) - 1:
                            with tag.span(
                                classes="font-medium text-foreground",
                                aria_current="page",
                            ):
                                text(_UUID_TAIL.sub("", label))
                        else:
                            with tag.a(href=href, classes="hover:text-foreground"):
                                text(_UUID_TAIL.sub("", label))
                with tag.li(
                    classes="-ml-1 flex",
                    hx_get=str(
                        request.url_for("favorites:star").include_query_params(
                            path=_current_path(request),
                            title=" · ".join(
                                _UUID_TAIL.sub("", label)
                                for label, _ in reversed(breadcrumbs)
                            ),
                        )
                    ),
                    hx_trigger="load",
                    hx_target="this",
                    hx_swap="innerHTML",
                ):
                    pass
    with tag.div(classes="flex flex-col gap-4 p-6"):
        yield


@contextlib.contextmanager
def menu(
    request: Request,
    navigation: list[NavigationItem],
    active_route_name: str,
) -> Generator[None]:
    with tag.ul(classes="menu w-full", id="menu", hx_swap_oob="true"):
        for item in navigation:
            with item.render(request, active_route_name):
                pass
    yield


def _is_content_swap_request(request: Request) -> bool:
    """True when the client is swapping into ``#content``.

    Boosted nav sets both ``HX-Boosted`` and ``HX-Target: content``. Either
    header is enough: proxies and caches sometimes drop one, and a full-page
    body swapped into ``#content`` nests the layout inside itself.
    """
    if request.headers.get("HX-Target") == "content":
        return True
    return bool(request.headers.get("HX-Boosted"))


@contextlib.contextmanager
def layout(
    request: Request,
    breadcrumbs: Sequence[tuple[str, str]],
    navigation: list[NavigationItem],
    active_route_name: str,
) -> Generator[None]:
    title_parts = [label for label, _ in reversed(breadcrumbs)]
    if _is_content_swap_request(request):
        with content(request, breadcrumbs):
            yield
        with title(title_parts):
            pass
        with menu(request, navigation, active_route_name):
            pass
        return

    with base(request, title_parts):
        with tag.div(classes="drawer lg:drawer-open"):
            with tag.input(id="menu-toggle", type="checkbox", classes="drawer-toggle"):
                pass
            with tag.main(classes="drawer-content"):
                with tag.div(classes="flex flex-row items-center lg:hidden"):
                    with tag.label(
                        classes="btn btn-ghost drawer-button",
                        **{"for": "menu-toggle"},
                    ):
                        with tag.div(classes="icon-menu"):
                            pass
                with tag.div(
                    id="content",
                    classes="w-full",
                    hx_boost="true",
                    hx_target="#content",
                ):
                    with content(request, breadcrumbs):
                        yield
            with tag.aside(classes="drawer-side"):
                with tag.label(
                    classes="drawer-overlay",
                    **{"for": "menu-toggle"},
                ):
                    pass

                with tag.div(
                    classes="relative bg-sidebar text-sidebar-foreground border-e border-sidebar-border min-h-full w-60 lg:w-(--sidebar-width,15rem) p-3 flex flex-col gap-2",
                    hx_boost="true",
                    hx_target="#content",
                ):
                    with tag.div(
                        data_sidebar_resize=True,
                        role="separator",
                        aria_orientation="vertical",
                        aria_label="Resize sidebar",
                        aria_valuemin="200",
                        aria_valuemax="480",
                        tabindex="0",
                        title="Drag or use the arrow keys to resize, double-click to reset",
                        classes="absolute inset-y-0 -right-1 z-10 hidden w-2 cursor-col-resize touch-none hover:bg-border focus-visible:bg-border focus-visible:outline-none lg:block",
                    ):
                        pass
                    with tag.a(
                        href=str(request.url_for("index")),
                        classes="flex h-9 items-center gap-2 px-5 text-sm font-semibold",
                    ):
                        with tag.img(
                            src=static_url(request, "logo.light.svg"),
                            classes="h-6 dark:hidden",
                        ):
                            pass
                        with tag.img(
                            src=static_url(request, "logo.dark.svg"),
                            classes="h-6 dark:block hidden",
                        ):
                            pass
                        text("Backoffice")
                        _environment_badge()
                    command_palette_trigger(request)
                    with tag.ul(
                        id="favorites",
                        hx_get=str(request.url_for("favorites:list")),
                        hx_trigger="load",
                        hx_target="this",
                        hx_swap="outerHTML",
                    ):
                        pass
                    with menu(request, navigation, active_route_name):
                        pass
            command_palette(request, navigation)


__all__ = ["layout"]
