import ast

import pytest

from scripts.linters.base import line_has_skip
from scripts.linters.repository_session import check


@pytest.mark.parametrize(
    "annotation",
    [
        "AsyncSession",
        "AsyncReadSession",
        "AsyncSession | AsyncReadSession",
        "AsyncSession | None",
        "Optional[AsyncSession]",
        "sqlalchemy.orm.Session",
        '"AsyncSession"',
    ],
)
def test_flags_session_annotation(annotation: str) -> None:
    tree = ast.parse(
        "class ProductRepository(RepositoryBase[Product]):\n"
        f"    async def get(self, session: {annotation}, id: UUID) -> Product: ...\n"
    )
    [(lineno, message)] = check(tree)
    assert lineno == 2
    assert "ProductRepository.get()" in message
    assert "self.session" in message
    assert "ProductRepository.from_session(session)" in message


def test_flags_any_parameter_name_and_mixin_subclass() -> None:
    tree = ast.parse(
        "class SoftDeletionHelpers(RepositorySoftDeletionMixin[Product]):\n"
        "    async def purge(self, *, db: AsyncSession) -> None: ...\n"
    )
    assert [lineno for lineno, _ in check(tree)] == [2]


def test_allows_constructors_domain_sessions_and_other_classes() -> None:
    tree = ast.parse(
        "class UserOrganizationRepository:\n"
        "    def __init__(self, session: AsyncSession) -> None: ...\n"
        "    @classmethod\n"
        "    def from_session(cls, session: AsyncSession) -> Self: ...\n"
        "    async def get(self, user_id: UUID) -> UserOrganization: ...\n"
        "class AuthRepository(RepositoryBase[AuthenticationSession]):\n"
        "    async def insert_session(self, session: AuthenticationSession) -> None: ...\n"
        "class ProductService:\n"
        "    async def get(self, session: AsyncSession, id: UUID) -> Product: ...\n"
    )
    assert check(tree) == []


def test_lint_skip_suppresses_violation() -> None:
    source = (
        "class ProductRepository(RepositoryBase[Product]):\n"
        "    async def get(self, session: AsyncSession) -> Product: ...  "
        "# lint-skip: repository-session\n"
    )
    [(lineno, _)] = check(ast.parse(source))
    assert line_has_skip(source.splitlines(), lineno, "repository-session")
