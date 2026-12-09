import re
from dataclasses import dataclass

from tagflow import tag, text

_TIMESTAMP = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC"
_ENTRY_START = re.compile(rf"(?:\A|\n\n)(?=\[{_TIMESTAMP}\] )")
_ENTRY = re.compile(
    rf"\[(?P<timestamp>{_TIMESTAMP})\] (?:(?P<author>[^\s:]+@[^\s:]+): )?(?P<body>.*)",
    re.DOTALL,
)
_URL = re.compile(r"(https?://[^\s<>\"']+)")


@dataclass(frozen=True)
class InternalNote:
    body: str
    timestamp: str | None = None
    author: str | None = None


def parse_internal_notes(notes: str) -> list[InternalNote]:
    entries: list[InternalNote] = []
    for chunk in _ENTRY_START.split(notes):
        chunk = chunk.strip()
        if not chunk:
            continue
        match = _ENTRY.fullmatch(chunk)
        entries.append(
            InternalNote(**match.groupdict()) if match else InternalNote(body=chunk)
        )
    return entries


def _render_body(body: str) -> None:
    for index, part in enumerate(_URL.split(body)):
        if index % 2 == 0:
            text(part)
            continue
        url = part.rstrip(".,;:)")
        with tag.a(
            href=url, classes="link", target="_blank", rel="noopener noreferrer"
        ):
            text(url)
        text(part[len(url) :])


def render_internal_notes(notes: str) -> None:
    with tag.ol(classes="flex flex-col gap-3 text-sm"):
        for note in reversed(parse_internal_notes(notes)):
            with tag.li(classes="flex flex-col gap-0.5"):
                if note.timestamp:
                    with tag.div(classes="text-xs text-base-content/60"):
                        if note.author:
                            with tag.span(classes="font-medium text-base-content"):
                                text(note.author)
                            text(" · ")
                        text(note.timestamp)
                with tag.div(
                    classes="whitespace-pre-wrap wrap-anywhere leading-relaxed"
                ):
                    _render_body(note.body)


__all__ = ["InternalNote", "parse_internal_notes", "render_internal_notes"]
