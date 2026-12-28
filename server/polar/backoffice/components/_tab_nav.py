import contextlib
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any

from tagflow import attr, tag, text


@dataclass
class Tab:
    """Configuration for a single tab."""

    label: str
    url: str | None = None
    active: bool = False
    count: int | None = None
    badge_variant: str | None = None
    # A small status dot (e.g. "needs attention"). Takes precedence over count.
    dot: bool = False
    loading: bool = False
    # Extra classes on the tab element, e.g. "ml-auto" to push it to the right.
    extra_classes: str = ""


def _render_tab_indicator(tab: Tab) -> None:
    variant = tab.badge_variant or "neutral"
    if tab.dot:
        with tag.span(
            classes=f"tab-dot ml-2 inline-block w-1.5 h-1.5 rounded-full bg-{variant}"
        ):
            pass
    elif tab.count is not None:
        with tag.span(classes=f"badge badge-{variant} ml-2"):
            text(str(tab.count))
    elif tab.loading:
        with tag.span(classes=f"badge badge-{variant} ml-2", role="status"):
            with tag.span(classes="loading loading-spinner loading-xs"):
                pass


@contextlib.contextmanager
def tab_nav(
    tabs: list[Tab],
    *,
    vertical: bool = False,
    **kwargs: Any,
) -> Generator[None]:
    """Create a tab navigation component.

    Generates a tabbed navigation with support for active states, counts,
    and either horizontal or vertical layouts. Useful for section switching
    in detail views or filtering in list views.

    Args:
        tabs: List of Tab objects defining the navigation items.
        vertical: If True, displays tabs vertically (sidebar style).
        **kwargs: Additional HTML attributes for the container.

    Yields:
        None: Context manager yields control for additional content.

    Example:
        >>> tabs = [
        ...     Tab("Overview", "/org/123", active=True),
        ...     Tab("Team", "/org/123/team", count=5),
        ...     Tab("Settings", "/org/123/settings"),
        ... ]
        >>> with tab_nav(tabs):
        ...     pass
    """
    orientation = "vertical" if vertical else "horizontal"
    groups: list[list[Tab]] = [[]]
    for tab in tabs:
        if "ml-auto" in tab.extra_classes.split() and groups[-1]:
            groups.append([])
        groups[-1].append(tab)

    split = " flex-row flex-wrap justify-between" if len(groups) > 1 else ""
    with tag.div(classes=f"tabs{split}", **kwargs):
        for group in groups:
            with tag.div(role="tablist"):
                attr("aria-orientation", orientation)
                for tab in group:
                    tab_classes = " ".join(
                        [
                            "tab tab-active" if tab.active else "tab",
                            *(c for c in tab.extra_classes.split() if c != "ml-auto"),
                        ]
                    )
                    link = (
                        tag.a(href=tab.url, classes=tab_classes, role="tab")
                        if tab.url
                        else tag.button(classes=tab_classes, role="tab", type="button")
                    )
                    with link:
                        attr("aria-selected", "true" if tab.active else "false")
                        text(tab.label)
                        _render_tab_indicator(tab)

        yield


__all__ = ["Tab", "tab_nav"]
