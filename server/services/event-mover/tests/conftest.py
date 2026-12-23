import pytest

from tests.fixtures.database import (  # noqa: F401
    database_engine,
    initialize_test_database,
    session,
    track_worker_id,
    worker_id,
)


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"
