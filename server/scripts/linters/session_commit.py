"""Flag `session.commit()` calls in polar/.

The API commits the request session when the response starts, and the worker
commits the task session when the task ends. An explicit commit splits the
unit of work: a later failure can no longer roll back what was committed. Use
`session.flush()` when data must be visible to later queries in the same
session.

Rules:
- A call `<receiver>.commit()`, awaited or not, is flagged when the receiver is
  a name or attribute whose identifier contains `session` (`session`,
  `self.session`, `read_session`, ...). Other `.commit()` methods are ignored.
- Session infrastructure and long-lived streaming endpoints that must release
  the session before streaming are legitimate: escape them with
  `# lint-skip: session-commit` on the call line, with the reason in a comment
  above it.
"""

import ast

from .base import Rule, Violation

MESSAGE = (
    "{receiver}.commit(): the session commits automatically at the end of the "
    "request or task. Use `{receiver}.flush()` if data must be visible earlier. "
    "Escape with `# lint-skip: session-commit` and a comment explaining why."
)


def _receiver_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def check(tree: ast.Module) -> list[Violation]:
    violations: list[Violation] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or func.attr != "commit":
            continue
        name = _receiver_name(func.value)
        if name is None or "session" not in name.lower():
            continue
        violations.append(
            (node.lineno, MESSAGE.format(receiver=ast.unparse(func.value)))
        )
    return violations


RULE = Rule(
    name="session-commit",
    skip_code="session-commit",
    summary="flag session.commit() calls; sessions commit automatically",
    check=check,
)
