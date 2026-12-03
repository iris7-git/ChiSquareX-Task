import csv
import io
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Lead
from app.services.leads import StatusFilter, filter_by_status

MAX_EXPORT_ROWS = 5000
FORMULA_PREFIXES = ("=", "+", "-", "@", "＝", "＋", "－", "＠")

LEAD_COLUMNS = ("id", "created_at", "updated_at", "source", "external_id", "status",
                "pipeline_state")
EXTRACTED_COLUMNS = ("contact_name", "email", "company_name", "company_domain", "intent",
                     "urgency", "budget", "summary", "missing_fields")
ENRICHMENT_COLUMNS = ("domain_valid", "is_free_email", "website_live", "website_status_code",
                      "website_title", "enrichment_errors")
TRAILING_COLUMNS = ("routing_reason", "reviewed_by", "reviewed_at", "review_note", "raw_text")
COLUMNS = (*LEAD_COLUMNS, *EXTRACTED_COLUMNS, "confidence_score", *ENRICHMENT_COLUMNS,
           *TRAILING_COLUMNS)


@dataclass(frozen=True)
class CsvExport:
    content: bytes
    row_count: int
    truncated: bool


def escape_cell(value: str) -> str:
    """Stop spreadsheets from executing untrusted text as a formula."""
    if value.startswith(("\t", "\r")) or value.lstrip().startswith(FORMULA_PREFIXES):
        return f"'{value}"
    return value


def format_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)  # our own numeric types: safe, no escaping
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, list):
        value = "; ".join(str(v) for v in value)
    return escape_cell(str(value))


def lead_to_row(lead: Lead) -> list[str]:
    extracted = lead.extracted or {}
    enrichment = lead.enrichment or {}
    values = [
        *(getattr(lead, c) for c in LEAD_COLUMNS),
        *(extracted.get(c) for c in EXTRACTED_COLUMNS),
        lead.confidence_score,
        *(enrichment.get(c) for c in ENRICHMENT_COLUMNS),
        *(getattr(lead, c) for c in TRAILING_COLUMNS),
    ]
    return [format_cell(v) for v in values]


def build_csv(leads: Iterable[Lead]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(COLUMNS)
    writer.writerows(lead_to_row(lead) for lead in leads)
    return buffer.getvalue().encode("utf-8-sig")


async def export_leads(
    session: AsyncSession, *, status: StatusFilter, max_rows: int = MAX_EXPORT_ROWS
) -> CsvExport:
    stmt = select(Lead).order_by(Lead.created_at.desc(), Lead.id.desc()).limit(max_rows + 1)
    leads = (await session.scalars(filter_by_status(stmt, status))).all()
    page = leads[:max_rows]
    return CsvExport(build_csv(page), len(page), len(leads) > max_rows)