from collections.abc import AsyncIterator

from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings

_DROPPED_QUERY_KEYS = {"sslmode", "channel_binding"}
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def normalize_database_url(raw: str) -> tuple[URL, bool]:
    """Convert a standard Postgres URL (as Neon provides) into an asyncpg URL.

    Returns (url, use_ssl). asyncpg rejects libpq-style query params such as
    `sslmode`, so we strip them and pass SSL via connect_args instead.
    """
    url = make_url(raw)
    use_ssl = url.query.get("sslmode", "") in {"require", "verify-ca", "verify-full"} or (
        url.host not in _LOCAL_HOSTS and url.host is not None
    )
    clean_query = {k: v for k, v in url.query.items() if k not in _DROPPED_QUERY_KEYS}
    url = url.set(drivername="postgresql+asyncpg", query=clean_query)
    return url, use_ssl


_url, _use_ssl = normalize_database_url(get_settings().database_url)

engine = create_async_engine(
    _url,
    pool_size=5,
    max_overflow=5,
    pool_pre_ping=True,   # Neon suspends idle compute; drop dead connections silently
    pool_recycle=300,
    connect_args={
        "ssl": _use_ssl,
        # Required if you ever use Neon's pooled (pgbouncer) endpoint:
        "statement_cache_size": 0,
    },
)

SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request."""
    async with SessionLocal() as session:
        yield session