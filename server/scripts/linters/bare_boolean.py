"""Flag `.is_(True)` / `.is_(False)` and their `is_not` forms (ADR-0009).

Wrapping a predicate in `IS TRUE` / `IS FALSE` hides the comparison inside it
from PostgreSQL's planner, which can then miss a (partial) index. Write the
expression bare for truth and `~expression` for falsehood. When the
three-valued `IS NOT TRUE` (false *or* NULL) is the point, keep it and add
`# lint-skip: bare-boolean` on the line.
"""

import ast

from .base import Rule, Violation

MESSAGE = (
    ".{method}({value}) wraps the predicate in IS {value_upper} and hides it from "
    "index matching (ADR-0009). Use the bare expression or ~expression."
)
METHODS = frozenset({"is_", "is_not", "isnot"})


def check(tree: ast.Module) -> list[Violation]:
    violations: list[Violation] = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in METHODS
            and len(node.args) == 1
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, bool)
        ):
            continue
        value = node.args[0].value
        violations.append(
            (
                node.lineno,
                MESSAGE.format(
                    method=node.func.attr,
                    value=value,
                    value_upper=str(value).upper(),
                ),
            )
        )
    return violations


RULE = Rule(
    name="bare-boolean",
    skip_code="bare-boolean",
    summary="flag .is_(True/False) predicates (ADR-0009)",
    check=check,
)
