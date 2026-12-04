"""Flag imports inside functions.

Imports belong at module top so dependencies are visible and import cycles
surface at startup rather than on the first call of a rarely used path.
"""

import ast

from .base import Rule, Violation

MESSAGE = "import inside a function — move it to the top of the module."


def check(tree: ast.Module) -> list[Violation]:
    violations: list[Violation] = []
    for function in ast.walk(tree):
        if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for node in ast.walk(function):
            if isinstance(node, ast.Import | ast.ImportFrom):
                violations.append((node.lineno, MESSAGE))
    return sorted(set(violations))


RULE = Rule(
    name="inline-import",
    skip_code="inline-import",
    summary="flag imports inside functions",
    check=check,
)
