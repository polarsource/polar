import ast

import pytest

from scripts.linters.base import line_has_skip
from scripts.linters.session_commit import check


@pytest.mark.parametrize(
    ("source", "receiver"),
    [
        ("session.commit()", "session"),
        ("await session.commit()", "session"),
        ("await self.session.commit()", "self.session"),
        ("await read_session.commit()", "read_session"),
    ],
)
def test_flags_session_commit(source: str, receiver: str) -> None:
    tree = ast.parse(f"async def f():\n    {source}\n")
    [(lineno, message)] = check(tree)
    assert lineno == 2
    assert f"{receiver}.flush()" in message


def test_ignores_commit_on_other_receivers() -> None:
    tree = ast.parse(
        "async def f():\n"
        "    await nested.commit()\n"
        "    conn.commit()\n"
        "    await session.flush()\n"
    )
    assert check(tree) == []


def test_lint_skip_suppresses_violation() -> None:
    source = "async def f():\n    await session.commit()  # lint-skip: session-commit\n"
    [(lineno, _)] = check(ast.parse(source))
    assert line_has_skip(source.splitlines(), lineno, "session-commit")
