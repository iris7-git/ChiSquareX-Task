import httpx
import pytest

from app.main import app


async def _post(**kwargs):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post("/api/ingest", **kwargs)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"raw_text": ""},
        {"raw_text": "    \n\t "},
        {"raw_text": 123},
        {"raw_text": None},
        {"raw_text": ["a"]},
        {"raw_text": {"x": 1}},
        {"raw_text": "x" * 10_001},
    ],
)
async def test_bad_raw_text_returns_400_naming_the_field(body):
    r = await _post(json=body)
    assert r.status_code == 400
    data = r.json()
    assert data["error"] == "invalid_request"
    assert any(d["field"] == "raw_text" for d in data["details"])


@pytest.mark.parametrize(
    "body",
    [
        {"raw_text": "hi", "source": "carrier-pigeon"},
        {"raw_text": "hi", "source": 5},
        {"raw_text": "hi", "external_id": 5},
        {"raw_text": "hi", "external_id": "x" * 200},
    ],
)
async def test_bad_optional_fields_return_400(body):
    r = await _post(json=body)
    assert r.status_code == 400
    assert r.json()["details"]


async def test_malformed_json_returns_400():
    r = await _post(content="{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 400
    assert r.json()["details"][0]["message"] == "Request body is not valid JSON"


async def test_json_array_body_returns_400():
    r = await _post(json=[{"raw_text": "hi"}])
    assert r.status_code == 400