import traceback
from typing import Any

import pytest
from pytest_mock import MockerFixture
from sqlalchemy import create_engine as sqlalchemy_create_engine
from sqlalchemy.exc import IntegrityError

from polar.kit.db.postgres import create_sync_engine
from polar.models import BackofficeUser
from polar.postgres import AsyncSession


class TestCreateSyncEngine:
    def test_connect_args(self, mocker: MockerFixture) -> None:
        engine = sqlalchemy_create_engine("sqlite://")
        create_engine = mocker.patch(
            "polar.kit.db.postgres._create_engine", return_value=engine
        )

        assert (
            create_sync_engine(
                dsn="postgresql+psycopg://localhost/test",
                application_name="test.scheduler",
                connect_timeout=5.0,
                sslmode="require",
            )
            is engine
        )
        assert create_engine.call_args.kwargs["connect_args"] == {
            "prepare_threshold": None,
            "application_name": "test.scheduler",
            "connect_timeout": 5,
            "sslmode": "require",
        }
        engine.dispose()


class TestRedactIntegrityErrorValues:
    @pytest.mark.anyio
    async def test_asyncpg(self, session: AsyncSession) -> None:
        session.add(BackofficeUser(email="staff@example.com"))
        await session.flush()

        with pytest.raises(IntegrityError) as exc_info:
            async with session.begin_nested():
                session.add(BackofficeUser(email="staff@example.com"))
                await session.flush()

        error: Any = exc_info.value
        assert "staff@example.com" not in error.orig.detail
        assert "staff@example.com" not in "".join(traceback.format_exception(error))
