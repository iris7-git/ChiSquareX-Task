import pytest
import pytest_asyncio

from app.db import engine
from app.extraction.provider import get_llm_provider
from app.extraction.testing import AlwaysValidProvider
from app.main import app


@pytest_asyncio.fixture(autouse=True)
async def _dispose_engine_after_test():
    """Each test gets its own event loop; pooled asyncpg connections are bound to the
    loop that created them, so we drop the pool between tests."""
    yield
    await engine.dispose()


@pytest.fixture(autouse=True)
def _default_fake_llm():
    """Stage 1/API/DB tests never spend real Gemini quota. Tests that care override this."""
    app.dependency_overrides[get_llm_provider] = lambda: AlwaysValidProvider()
    yield
    app.dependency_overrides.pop(get_llm_provider, None)