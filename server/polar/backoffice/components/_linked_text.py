import re

from tagflow import tag, text

_URL = re.compile(r"(https?://[^\s<>\"']+)")


def linked_text(value: str) -> None:
    for index, part in enumerate(_URL.split(value)):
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
