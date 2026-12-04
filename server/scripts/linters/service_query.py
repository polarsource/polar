"""Flag SQL built or executed in `service.py` instead of the module's repository.

Queries live in `repository.py` so access scoping, soft deletion and eager
loading stay in one reviewed place. A service composes repository methods.
`polar/metrics/` is exempt: its services are query builders by design.
"""

import ast
from pathlib import PurePosixPath

from .base import Rule, Violation

MESSAGE = (
    "{call}() in a service — move the query to a method on the module's "
    "repository and call that."
)
SESSION_METHODS = frozenset({"execute", "scalar", "scalars", "query"})


def check(tree: ast.Module) -> list[Violation]:
    violations: list[Violation] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == "select":
            violations.append((node.lineno, MESSAGE.format(call="select")))
        elif (
            isinstance(func, ast.Attribute)
            and func.attr in SESSION_METHODS
            and ast.unparse(func.value).endswith("session")
        ):
            violations.append(
                (node.lineno, MESSAGE.format(call=f"session.{func.attr}"))
            )
    return violations


def applies_to(path: PurePosixPath) -> bool:
    return path.name == "service.py" and "metrics" not in path.parts


RULE = Rule(
    name="service-query",
    skip_code="service-query",
    summary="flag select()/session.execute() in service.py",
    check=check,
    applies_to=applies_to,
)
