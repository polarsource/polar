"""Flag `session.commit()` outside the unit-of-work boundary (ADR-0003).

The API commits at the end of each request and the worker at the end of each
task. Committing in between splits the unit of work: a later failure leaves
the first half persisted. Use `session.flush()` to make rows visible earlier.
"""

import ast

from .base import Rule, Violation

MESSAGE = (
    "commits the session mid unit of work — the request or task commits it "
    "(ADR-0003). Use session.flush() to make the rows visible earlier."
)


def check(tree: ast.Module) -> list[Violation]:
    return [
        (node.lineno, MESSAGE)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "commit"
        and "session" in ast.unparse(node.func.value)
    ]


RULE = Rule(
    name="session-commit",
    skip_code="session-commit",
    summary="flag session.commit() outside the request/task boundary",
    check=check,
)
