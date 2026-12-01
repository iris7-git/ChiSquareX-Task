from app.db import normalize_database_url


def test_neon_url_is_converted_for_asyncpg():
    url, use_ssl = normalize_database_url(
        "postgresql://u:p@ep-abc.us-east-2.aws.neon.tech/db?sslmode=require&channel_binding=require"
    )
    assert url.drivername == "postgresql+asyncpg"
    assert "sslmode" not in url.query
    assert "channel_binding" not in url.query
    assert use_ssl is True


def test_local_url_has_no_ssl():
    url, use_ssl = normalize_database_url("postgresql://u:p@localhost/db")
    assert url.drivername == "postgresql+asyncpg"
    assert use_ssl is False