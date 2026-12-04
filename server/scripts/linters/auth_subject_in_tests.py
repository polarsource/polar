"""Flag tests that construct `AuthSubject(...)` by hand.

Use the `@pytest.mark.auth` marker with the `auth_subject` fixture
(`AuthSubjectFixture(subject=...)` for other subjects). A hand-built subject
skips the scopes and session the fixture sets, so the test exercises an
authentication state production never produces.
"""

import ast
from pathlib import PurePosixPath

from .base import Rule, Violation

MESSAGE = (
    "builds AuthSubject(...) by hand — use @pytest.mark.auth with the "
    "auth_subject fixture (AuthSubjectFixture(subject=...) for others)."
)


def check(tree: ast.Module) -> list[Violation]:
    return [
        (node.lineno, MESSAGE)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "AuthSubject"
    ]


def applies_to(path: PurePosixPath) -> bool:
    return "fixtures" not in path.parts


RULE = Rule(
    name="test-auth-subject",
    skip_code="test-auth-subject",
    summary="flag hand-built AuthSubject in tests",
    check=check,
    root="tests",
    applies_to=applies_to,
)
