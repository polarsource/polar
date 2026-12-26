from collections.abc import Sequence
from enum import StrEnum

from fastapi import Request
from tagflow import attr, tag, text

from ._icon import icon
from ._navigation import NavigationItem


class CommandPaletteSearchKind(StrEnum):
    """Result groups, searched independently and shown in this order."""

    record = "record"
    organizations = "organizations"
    users = "users"
    customers = "customers"
    orders = "orders"
    payout_accounts = "payout_accounts"


def command_palette_item(
    href: str,
    icon_name: str,
    label: str,
    hint: str | None = None,
    *,
    details: Sequence[str | None] = (),
    force: bool = False,
) -> None:
    shown_details = " · ".join(detail for detail in details if detail)
    with tag.a(role="menuitem", href=href):
        if force:
            attr("data-force", "")
        icon(icon_name, "opacity-60")
        with tag.span(classes="flex min-w-0 flex-col"):
            with tag.span(classes="truncate"):
                text(label)
            if shown_details:
                with tag.span(classes="truncate text-xs text-muted-foreground"):
                    text(shown_details)
        if hint is not None:
            with tag.span(
                classes="ms-auto shrink-0 ps-4 text-xs text-muted-foreground"
            ):
                text(hint)


def _key_hint(keys: str, label: str) -> None:
    with tag.span(classes="flex items-center gap-1.5"):
        with tag.kbd(classes="kbd"):
            text(keys)
        text(label)


def command_palette_trigger(request: Request) -> None:
    with tag.button(
        type="button",
        data_command_palette_open="",
        classes="mx-2 flex h-8 cursor-pointer items-center gap-2 rounded-lg border bg-background px-2 text-sm text-muted-foreground hover:text-foreground",
    ):
        icon("search")
        text("Search")
        with tag.kbd(classes="kbd ms-auto"):
            is_mac = "Mac" in request.headers.get("user-agent", "")
            text("⌘K" if is_mac else "Ctrl K")


def command_palette(request: Request, navigation: list[NavigationItem]) -> None:
    with tag.dialog(
        id="command-palette", classes="command-dialog", aria_label="Command palette"
    ):
        with tag.div(
            classes="command p-5 sm:max-w-xl", hx_boost="true", hx_target="#content"
        ):
            with tag.header():
                icon("search", "opacity-50")
                with tag.input(
                    type="text",
                    placeholder="Search, jump to a page, or paste an ID",
                    autocomplete="off",
                    spellcheck="false",
                    autofocus=True,
                    role="combobox",
                    aria_label="Command",
                    aria_autocomplete="list",
                    aria_expanded="true",
                    aria_controls="command-palette-menu",
                ):
                    pass
            with tag.div(
                role="menu",
                id="command-palette-menu",
                data_empty="Nothing found",
                classes="-mx-5 mt-2 max-h-88 px-5",
            ):
                with tag.div(role="group"):
                    with tag.div(role="heading"):
                        text("Go to")
                    command_palette_item(str(request.url_for("index")), "house", "Home")
                    for group in navigation:
                        for child in group.children:
                            if child.route_name is not None:
                                command_palette_item(
                                    str(request.url_for(child.route_name)),
                                    child.icon or "arrow-right",
                                    child.label,
                                    group.label,
                                )
                for kind in CommandPaletteSearchKind:
                    with tag.div(
                        role="group",
                        data_results_url=str(
                            request.url_for("command_palette:search", kind=kind)
                        ),
                    ):
                        pass
            with tag.footer(
                classes="-mx-5 -mb-5 mt-2 flex gap-4 border-t px-6 py-3 text-xs text-muted-foreground"
            ):
                _key_hint("↑↓", "Navigate")
                _key_hint("↵", "Open")
                _key_hint("esc", "Close")
                with tag.span(
                    classes="ms-auto hidden self-center in-[.command:has(.htmx-request):has([aria-hidden=false])]:inline"
                ):
                    text("Searching…")


__all__ = [
    "CommandPaletteSearchKind",
    "command_palette",
    "command_palette_item",
    "command_palette_trigger",
]
