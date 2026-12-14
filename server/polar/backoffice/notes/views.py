import re
from collections.abc import Sequence
from datetime import UTC, datetime

from tagflow import tag, text

from polar.models import BackofficeNote

_URL = re.compile(r"(https?://[^\s<>\"']+)")


def _render_body(body: str) -> None:
    for index, part in enumerate(_URL.split(body)):
        if index % 2 == 0:
            text(part)
            continue
        url = part.rstrip(".,;:")
        while url.endswith(")") and url.count("(") < url.count(")"):
            url = url[:-1].rstrip(".,;:")
        with tag.a(
            href=url, classes="link", target="_blank", rel="noopener noreferrer"
        ):
            text(url)
        text(part[len(url) :])


def time_ago(value: datetime, now: datetime | None = None) -> str:
    seconds = int(((now or datetime.now(UTC)) - value).total_seconds())
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    if seconds < 30 * 86400:
        return f"{seconds // 86400}d ago"
    return value.strftime("%b %-d, %Y")


def _render_entry(heading: str, created_at: datetime | None, body: str) -> None:
    with tag.li(classes="flex flex-col gap-0.5"):
        with tag.div(classes="text-xs text-base-content/60"):
            with tag.span(classes="font-medium text-base-content"):
                text(heading)
            if created_at:
                text(" · ")
                with tag.time(
                    datetime=created_at.isoformat(),
                    title=created_at.strftime("%Y-%m-%d %H:%M UTC"),
                ):
                    text(time_ago(created_at))
        with tag.div(classes="whitespace-pre-wrap wrap-anywhere leading-relaxed"):
            _render_body(body)


def render_notes(
    notes: Sequence[BackofficeNote],
    earlier_notes: str | None,
    earlier_label: str = "Earlier notes",
) -> None:
    if not notes and not earlier_notes:
        with tag.div(classes="text-sm text-base-content/60"):
            text("No internal notes")
        return
    with tag.ol(classes="flex flex-col gap-3 text-sm"):
        for note in notes:
            _render_entry(
                note.author.email if note.author else "Removed user",
                note.created_at,
                note.body,
            )
        if earlier_notes:
            _render_entry(earlier_label, None, earlier_notes)


__all__ = ["render_notes"]
