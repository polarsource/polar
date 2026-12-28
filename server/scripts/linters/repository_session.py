"""Flag repository methods that take a database session parameter.

A repository is constructed with `Repository.from_session(session)` and keeps
the session on the instance. Methods use `self.session` and take domain
arguments only; a `session` parameter lets callers mix sessions and hides
which one a query runs on.

Rules:
- Applies to methods of classes whose name ends with `Repository`, or that
  inherit a base whose name starts or ends with `Repository`.
- A parameter is flagged when its type annotation references `AsyncSession`,
  `AsyncReadSession` or `Session`, including unions and `Optional`. The
  parameter name is irrelevant: `session: AuthenticationSession` is a domain
  object and is not flagged.
- Constructors and factories (`__init__`, `from_session`) are exempt.
- `# lint-skip: repository-session` on the parameter's line is the escape.
"""

import ast

from .base import Rule, Violation

SESSION_TYPES = frozenset({"AsyncSession", "AsyncReadSession", "Session"})
EXEMPT_METHODS = frozenset({"__init__", "from_session"})

MESSAGE = (
    "{cls}.{method}() takes a database session in `{param}`. Repository "
    "methods use `self.session`; construct the repository with "
    "`{cls}.from_session(session)` and pass domain arguments only. "
    "Escape with `# lint-skip: repository-session`."
)


def _base_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _is_repository(node: ast.ClassDef) -> bool:
    if node.name.endswith("Repository"):
        return True
    for base in node.bases:
        name = _base_name(base)
        if name is not None and (
            name.startswith("Repository") or name.endswith("Repository")
        ):
            return True
    return False


def _references_session_type(annotation: ast.expr) -> bool:
    for node in ast.walk(annotation):
        if isinstance(node, ast.Name) and node.id in SESSION_TYPES:
            return True
        if isinstance(node, ast.Attribute) and node.attr in SESSION_TYPES:
            return True
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            try:
                parsed = ast.parse(node.value, mode="eval")
            except SyntaxError:
                continue
            if _references_session_type(parsed.body):
                return True
    return False


def _parameters(function: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.arg]:
    arguments = function.args
    parameters = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
    if arguments.vararg is not None:
        parameters.append(arguments.vararg)
    if arguments.kwarg is not None:
        parameters.append(arguments.kwarg)
    return parameters


def check(tree: ast.Module) -> list[Violation]:
    violations: list[Violation] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or not _is_repository(node):
            continue
        for method in node.body:
            if not isinstance(method, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            if method.name in EXEMPT_METHODS:
                continue
            for parameter in _parameters(method):
                if parameter.arg in {"self", "cls"} or parameter.annotation is None:
                    continue
                if not _references_session_type(parameter.annotation):
                    continue
                violations.append(
                    (
                        parameter.lineno,
                        MESSAGE.format(
                            cls=node.name, method=method.name, param=parameter.arg
                        ),
                    )
                )
    return violations


RULE = Rule(
    name="repository-session",
    skip_code="repository-session",
    summary="flag repository methods that take a session parameter",
    check=check,
)
