from tagflow import tag


def icon(name: str, classes: str = "") -> None:
    with tag.span(classes=f"icon-{name} {classes}".strip(), aria_hidden="true"):
        pass


__all__ = ["icon"]
