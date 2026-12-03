import csv
import io

import httpx
import pytest

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.services.export import COLUMNS, escape_cell, export_leads, format_cell


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _parse(content: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline="")))


@pytest.mark.parametrize(
    "value", ["=1+1", "+91 98765", "-2", "@SUM(A1)", "  =x", "\tx", "\rx", "＝1"]
)
def test_formula_like_text_is_escaped(value):
    assert escape_cell(value) == f"'{value}"


def test_ordinary_values_are_unchanged():
    assert escape_cell("a = b") == "a = b"
    assert format_cell(None) == "" and format_cell(False) == "false"
    assert format_cell(-1.5) == "-1.5"
    assert format_cell(["email", "budget"]) == "email; budget"


async def test_export_filters_and_round_trips_messy_text(seed_lead):
    messy = 'line1\nline2, "quoted" नमस्ते'
    wanted = await seed_lead(raw_extra=messy)
    other = await seed_lead(status="REJECTED")
    async with _client() as c:
        r = await c.get("/api/leads/export.csv", params={"status": "NEEDS_REVIEW"})
    rows = _parse(r.content)
    by_id = {row["id"]: row for row in rows}
    assert r.status_code == 200 and r.content.startswith(b"\xef\xbb\xbf")
    assert tuple(rows[0]) == COLUMNS
    assert {row["status"] for row in rows} == {"NEEDS_REVIEW"}
    assert str(other) not in by_id
    assert by_id[str(wanted)]["raw_text"].endswith(messy)
    assert 'filename="leads-needs-review-' in r.headers["content-disposition"]


async def test_in_flight_leads_export_only_under_all(seed_lead):
    queued = str(await seed_lead(status=None, pipeline_state="QUEUED", with_data=False))
    async with _client() as c:
        everything = await c.get("/api/leads/export.csv")
        review = await c.get("/api/leads/export.csv", params={"status": "NEEDS_REVIEW"})
    assert queued in {row["id"] for row in _parse(everything.content)}
    assert queued not in {row["id"] for row in _parse(review.content)}


async def test_row_cap_reports_truncation(seed_lead):
    await seed_lead()
    await seed_lead()
    async with SessionLocal() as s:
        result = await export_leads(s, status="ALL", max_rows=1)
    assert result.row_count == 1 and result.truncated and len(_parse(result.content)) == 1


async def test_bad_status_is_400_and_headers_are_exposed():
    origin = get_settings().cors_origin_list[0]
    async with _client() as c:
        bad = await c.get("/api/leads/export.csv", params={"status": "BOGUS"})
        ok = await c.get(
            "/api/leads/export.csv", params={"status": "APPROVED"}, headers={"Origin": origin}
        )
    assert bad.status_code == 400
    assert "Content-Disposition" in ok.headers["access-control-expose-headers"]