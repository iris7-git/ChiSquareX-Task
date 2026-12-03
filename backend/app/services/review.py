import re
import uuid
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains import normalize_domain
from app.enrichment.service import Enricher, degraded_outcome
from app.errors import ApiError
from app.extraction.schema import ExtractedLead
from app.models import Lead, PipelineEvent
from app.schemas_review import LeadEdit
from app.trace import TraceEvent
from app.webhooks.payload import EVENT_BY_STATUS

EDITABLE = ("contact_name", "email", "company_name", "company_domain", "intent", "urgency", "budget", "summary")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _details(exc: ValidationError) -> list[dict[str, str]]:
    return [
        {"field": ".".join(str(p) for p in e["loc"]) or "body", "message": e["msg"]}
        for e in exc.errors(include_input=False, include_url=False)
    ]


def _clean_edits(raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    problems: list[dict[str, str]] = []
    for field, value in raw.items():
        if isinstance(value, str):
            value = value.replace("\x00", "").strip() or None  # blank clears
        if field == "email" and value is not None:
            value = value.lower()
            if len(value) > 254 or not _EMAIL_RE.match(value):
                problems.append({"field": "email", "message": "Not a valid email address"})
        elif field == "company_domain" and value is not None:
            norm = normalize_domain(value)
            if norm is None:
                problems.append({"field": "company_domain", "message": "Not a valid domain (e.g. example.com)"})
            else:
                value = norm
        out[field] = value
    if problems:
        raise ApiError(400, "invalid_request", "Request validation failed", problems)
    return out


def _add_events(session: AsyncSession, lead_id: uuid.UUID, events: list[TraceEvent]) -> None:
    session.add_all(PipelineEvent(lead_id=lead_id, stage=e.stage, ok=e.ok, detail=e.detail) for e in events)


async def edit_lead(session: AsyncSession, enricher: Enricher, lead_id: uuid.UUID, patch: LeadEdit) -> None:
    lead = await session.get(Lead, lead_id, populate_existing=True)
    if lead is None:
        raise ApiError(404, "not_found", "Lead not found")
    if lead.status != "NEEDS_REVIEW" or not lead.extracted:
        raise ApiError(
            409, "not_reviewable",
            f"Only NEEDS_REVIEW leads with an extraction can be edited (this one is {lead.status or lead.pipeline_state}).",
        )

    provided = {f: getattr(patch, f) for f in EDITABLE if f in patch.model_fields_set}
    if not provided:
        raise ApiError(400, "invalid_request", "No editable fields were provided",
                       [{"field": "body", "message": f"Provide at least one of: {', '.join(EDITABLE)}"}])

    current = dict(lead.extracted)
    # Human edits go through the same strict model as LLM output, but NOT through the grounding
    # rules: a reviewer may legitimately know an email that is not in the raw text.
    try:
        new = ExtractedLead.model_validate({**current, **_clean_edits(provided)})
    except ValidationError as exc:
        raise ApiError(400, "invalid_request", "Request validation failed", _details(exc)) from None
    new_data = new.model_dump(mode="json")

    changes = {f: {"from": current.get(f), "to": new_data[f]} for f in EDITABLE if current.get(f) != new_data[f]}
    if not changes:
        raise ApiError(400, "invalid_request", "No fields changed",
                       [{"field": "body", "message": "The submitted values match the current ones"}])

    re_enrich = bool({"email", "company_domain"} & changes.keys())
    events = [TraceEvent("REVIEW_EDIT", True, {"actor": patch.reviewer, "changes": changes, "re_enriched": re_enrich})]
    values: dict[str, Any] = {"extracted": new_data}
    if re_enrich:  # a fixed email must not be approved against stale DNS results
        try:
            outcome = await enricher.enrich(new)
        except Exception: # noqa: BLE001
            outcome = degraded_outcome()
        values["enrichment"] = outcome.result.model_dump(mode="json")
        events += [TraceEvent(e.stage, e.ok, {**e.detail, "trigger": "review_edit"}) for e in outcome.events]

    updated = (
        await session.execute(
            update(Lead).where(Lead.id == lead_id, Lead.status == "NEEDS_REVIEW").values(**values).returning(Lead.id)
        )
    ).first()
    if updated is None:  # someone approved/rejected it while we were validating
        await session.rollback()
        raise ApiError(409, "not_reviewable", "The lead was decided by someone else while you were editing.")
    _add_events(session, lead_id, events)
    await session.commit()


async def decide_lead(
    session: AsyncSession,
    lead_id: uuid.UUID,
    *,
    decision: Literal["APPROVED", "REJECTED"],
    reviewer: str,
    note: str | None,
) -> None:
    """Compare-and-set on status: of two concurrent reviewers exactly one wins, the other gets 409."""
    conditions = [Lead.id == lead_id, Lead.status == "NEEDS_REVIEW"]
    if decision == "APPROVED":
        conditions.append(Lead.pipeline_state == "DONE")  # nothing to approve until extraction finished
    won = (
        await session.execute(
            update(Lead)
            .where(*conditions)
            .values(status=decision, reviewed_by=reviewer, reviewed_at=func.now(), review_note=note or None)
            .returning(Lead.id)
        )
    ).first()
    if won is None:
        await session.rollback()
        current = (await session.execute(select(Lead.status, Lead.pipeline_state).where(Lead.id == lead_id))).first()
        if current is None:
            raise ApiError(404, "not_found", "Lead not found")
        raise ApiError(
            409, "not_reviewable",
            f"Only NEEDS_REVIEW leads with a finished extraction can be decided (this one is "
            f"{current.status or current.pipeline_state}, pipeline {current.pipeline_state}).",
        )
    session.add(
        PipelineEvent(
            lead_id=lead_id, stage="REVIEW_DECISION", ok=True,
            detail={"actor": reviewer, "decision": decision, "note": note or None, "previous_status": "NEEDS_REVIEW"},
        )
    )
    await session.commit()


async def request_rerun(session: AsyncSession, lead_id: uuid.UUID, reviewer: str) -> None:
    """Re-queue extraction, only when it failed or fell back to the safe default, and never after
    a human edited the lead (so a reviewer's work cannot be overwritten)."""
    lead = await session.get(Lead, lead_id, populate_existing=True)
    if lead is None:
        raise ApiError(404, "not_found", "Lead not found")
    if lead.status != "NEEDS_REVIEW":
        raise ApiError(409, "not_rerunnable", f"Only NEEDS_REVIEW leads can be re-run (this one is {lead.status}).")

    last = (
        await session.execute(
            select(PipelineEvent.detail)
            .where(PipelineEvent.lead_id == lead_id, PipelineEvent.stage == "EXTRACTION")
            .order_by(PipelineEvent.created_at.desc(), PipelineEvent.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    failed = lead.pipeline_state == "FAILED"
    safe_default = bool(last) and last.get("outcome") == "safe_default"
    if not (failed or safe_default):
        raise ApiError(409, "not_rerunnable",
                       "Re-run is only available when extraction failed or fell back to the safe default.")
    edited = await session.scalar(
        select(func.count()).select_from(PipelineEvent)
        .where(PipelineEvent.lead_id == lead_id, PipelineEvent.stage == "REVIEW_EDIT")
    )
    if edited:
        raise ApiError(409, "edited_by_reviewer", "This lead was edited by a reviewer; re-running would overwrite their work.")

    queued = (
        await session.execute(
            update(Lead)
            .where(Lead.id == lead_id, Lead.status == "NEEDS_REVIEW", Lead.pipeline_state.in_(("DONE", "FAILED")))
            .values(pipeline_state="QUEUED", status=None, routing_reason=None,
                    extracted=None, enrichment=None, confidence_score=None)
            .returning(Lead.id)
        )
    ).first()
    if queued is None:
        await session.rollback()
        raise ApiError(409, "not_rerunnable", "The lead changed state; reload and try again.")
    session.add(
        PipelineEvent(
            lead_id=lead_id, stage="RERUN", ok=True,
            detail={"actor": reviewer, "reason": "pipeline_failed" if failed else "safe_default"},
        )
    )
    await session.commit()


async def webhook_event_for(session: AsyncSession, lead_id: uuid.UUID) -> str:
    """Event name for a manual retry, from the lead's current status."""
    status = await session.scalar(select(Lead.status).where(Lead.id == lead_id))
    if status is None and await session.scalar(select(Lead.id).where(Lead.id == lead_id)) is None:
        raise ApiError(404, "not_found", "Lead not found")
    event = EVENT_BY_STATUS.get(status or "")
    if event is None:
        raise ApiError(409, "not_deliverable", "Only AUTO_QUALIFIED or APPROVED leads are delivered to the webhook.")
    return event