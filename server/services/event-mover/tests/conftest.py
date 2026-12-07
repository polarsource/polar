from collections.abc import AsyncIterator

import pytest

from polar.kit.db.postgres import create_async_sessionmaker
from polar.postgres import AsyncSession, create_async_engine


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("worker")
    sessionmaker = create_async_sessionmaker(engine)
    try:
        async with sessionmaker() as session:
            yield session
    finally:
        await engine.dispose()
