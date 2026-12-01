import pytest_asyncio

from app.db import engine


@pytest_asyncio.fixture(autouse=True)
async def _dispose_engine_after_test():
    """Each test gets its own event loop; pooled asyncpg connections are bound to the
    loop that created them, so we drop the pool between tests."""
    yield
    await engine.dispose()