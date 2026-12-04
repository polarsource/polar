import ast
import json
from pathlib import Path, PurePosixPath

import pytest

from scripts.linters import (
    __main__ as linter,
)
from scripts.linters import (
    auth_subject_in_tests,
    bare_boolean,
    inline_import,
    relationship_lazy,
    repository_session,
    service_query,
    session_commit,
)


def lines(check: object, source: str) -> list[int]:
    assert callable(check)
    return [lineno for lineno, _ in check(ast.parse(source))]


def test_session_commit() -> None:
    source = (
        "async def f(session):\n    await session.commit()\n    await session.flush()\n"
    )
    assert lines(session_commit.check, source) == [2]
    assert lines(session_commit.check, "git.commit()\n") == []


def test_service_query() -> None:
    source = (
        "select(A)\n"
        "self.session.execute(s)\n"
        "session.scalars(s)\n"
        "repository.get_all(s)\n"
        "sql.select(A)\n"
    )
    assert lines(service_query.check, source) == [1, 2, 3]
    assert service_query.applies_to(PurePosixPath("polar/order/service.py"))
    assert not service_query.applies_to(PurePosixPath("polar/metrics/service.py"))
    assert not service_query.applies_to(PurePosixPath("polar/order/repository.py"))


def test_repository_session() -> None:
    source = (
        "class R:\n"
        "    @classmethod\n"
        "    def from_session(cls, session): ...\n"
        "    async def get(self, session, id): ...\n"
        "    async def find(self, *, session): ...\n"
        "    async def ok(self, id): ...\n"
    )
    assert lines(repository_session.check, source) == [4, 5]


def test_relationship_lazy() -> None:
    source = (
        'a = relationship("A", lazy="raise")\n'
        'b = relationship("B")\n'
        'c = relationship("C", lazy="selectin")\n'
        'd = orm.relationship("D", lazy="raise")\n'
    )
    assert lines(relationship_lazy.check, source) == [2, 3]


def test_inline_import() -> None:
    source = (
        "import os\ndef f():\n    import json\n    def g():\n        from x import y\n"
    )
    assert lines(inline_import.check, source) == [3, 5]


def test_auth_subject_in_tests() -> None:
    source = "AuthSubject(user, set(), None)\nAuthSubjectFixture(subject='user')\n"
    assert lines(auth_subject_in_tests.check, source) == [1]
    assert not auth_subject_in_tests.applies_to(PurePosixPath("tests/fixtures/auth.py"))


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    server = tmp_path / "server"
    (server / "scripts" / "linters").mkdir(parents=True)
    (server / "polar" / "order").mkdir(parents=True)
    monkeypatch.setattr(linter, "__file__", str(server / "scripts/linters/x.py"))
    monkeypatch.setattr(linter, "BASELINE_PATH", server / "baseline.json")
    monkeypatch.chdir(server)
    return server


def run(*argv: str, monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr("sys.argv", ["lint", "--only", "session-commit", *argv])
    return linter.main()


def test_baseline_ratchet(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module = tree / "polar/order/service.py"
    module.write_text("session.commit()\nsession.commit()\n")

    assert run(monkeypatch=monkeypatch) == 1
    assert run("--update-baseline", monkeypatch=monkeypatch) == 0
    assert json.loads((tree / "baseline.json").read_text()) == {
        "session-commit": {"polar/order/service.py": 2}
    }
    assert run(monkeypatch=monkeypatch) == 0

    module.write_text("session.commit()\nsession.commit()\nsession.commit()\n")
    assert run(monkeypatch=monkeypatch) == 1

    module.write_text("session.commit()\n")
    assert run(monkeypatch=monkeypatch) == 1
    assert run(str(module), monkeypatch=monkeypatch) == 0


def test_bare_boolean() -> None:
    source = (
        "s.where(Order.is_deleted.is_(False))\n"
        "s.where(x.is_not(True))\n"
        "s.where(x.is_(None))\n"
        "s.where(~Order.is_deleted)\n"
    )
    assert lines(bare_boolean.check, source) == [1, 2]
