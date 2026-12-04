"""Flag repository methods that take a `session` parameter.

A repository is bound to its session by `from_session(session)`; methods use
`self.session`. A `session` argument lets a caller query through a different
session than the one the repository was built with.
"""

import ast
from pathlib import PurePosixPath

from .base import Rule, Violation

MESSAGE = (
    "repository method {name}() takes a session — use self.session; the "
    "repository is bound to one by from_session()."
)
EXEMPT = frozenset({"__init__", "from_session"})


def check(tree: ast.Module) -> list[Violation]:
    violations: list[Violation] = []
    for cls in ast.walk(tree):
        if not isinstance(cls, ast.ClassDef):
            continue
        for item in cls.body:
            if not isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            if item.name in EXEMPT:
                continue
            arguments = item.args.args + item.args.kwonlyargs
            if any(argument.arg == "session" for argument in arguments):
                violations.append((item.lineno, MESSAGE.format(name=item.name)))
    return violations


def applies_to(path: PurePosixPath) -> bool:
    return path.name == "repository.py"


RULE = Rule(
    name="repository-session",
    skip_code="repository-session",
    summary="flag repository methods that take a session argument",
    check=check,
    applies_to=applies_to,
)
