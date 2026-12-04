"""Require `lazy="raise"` on model relationships.

An unloaded relationship then raises instead of emitting a query: no async
`MissingGreenlet`, no silent N+1. Load what the caller needs with
`joinedload`/`selectinload`. An always-eager relationship (`lazy="selectin"`
for a many-to-many association, say) is a deliberate exception: mark the line
with `# lint-skip: relationship-lazy`.
"""

import ast
from pathlib import PurePosixPath

from .base import Rule, Violation

MESSAGE = (
    'relationship() without lazy="raise" — unloaded access would emit a '
    'query. Set lazy="raise" and eager-load where it\'s read.'
)


def _is_relationship(func: ast.expr) -> bool:
    if isinstance(func, ast.Name):
        return func.id == "relationship"
    return isinstance(func, ast.Attribute) and func.attr == "relationship"


def check(tree: ast.Module) -> list[Violation]:
    violations: list[Violation] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not _is_relationship(node.func):
            continue
        lazy = next((k.value for k in node.keywords if k.arg == "lazy"), None)
        if isinstance(lazy, ast.Constant) and lazy.value == "raise":
            continue
        violations.append((node.lineno, MESSAGE))
    return violations


def applies_to(path: PurePosixPath) -> bool:
    return "models" in path.parts


RULE = Rule(
    name="relationship-lazy",
    skip_code="relationship-lazy",
    summary='require lazy="raise" on model relationships',
    check=check,
    applies_to=applies_to,
)
