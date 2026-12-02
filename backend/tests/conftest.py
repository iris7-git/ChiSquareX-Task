import pytest
import pytest_asyncio

from app.db import engine
from app.enrichment.service import get_enricher
from app.enrichment.testing import ScriptedEnricher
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
def _default_fakes():
    """API/DB tests never spend Gemini quota or touch the network. Tests that care override."""
    app.dependency_overrides[get_llm_provider] = lambda: AlwaysValidProvider()
    app.dependency_overrides[get_enricher] = lambda: ScriptedEnricher()
    yield
    app.dependency_overrides.pop(get_llm_provider, None)
    app.dependency_overrides.pop(get_enricher, None)