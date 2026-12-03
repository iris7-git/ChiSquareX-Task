import asyncio

import httpx
import pytest

from app.background import drain
from app.enrichment.schema import EnrichmentResult
from app.enrichment.service import get_enricher
from app.enrichment.testing import ScriptedEnricher
from app.extraction.provider import get_llm_provider
from app.extraction.testing import ScriptedProvider, valid_json
from app.main import app
from app.webhooks.service import WebhookService, get_webhook_service
from app.webhooks.testing import ScriptedSender, fail_outcome, ok_outcome, static_url


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def stages(detail):
    return [e["stage"] for e in detail["events"]]


# ---------------- edit ----------------
async def test_edit_changes_fields_records_diff_and_actor_and_keeps_status(seed_lead):
    enr = ScriptedEnricher()
    app.dependency_overrides[get_enricher] = lambda: enr
    lid = await seed_lead()
    async with _client() as c:
        r = await c.patch(f"/api/leads/{lid}", json={"reviewer": "Asha", "contact_name": "Neha Sharma", "budget": "$8k"})
    d = r.json()
    assert r.status_code == 200 and d["status"] == "NEEDS_REVIEW"
    assert d["extracted"]["contact_name"] == "Neha Sharma" and d["extracted"]["budget"] == "$8k"
    assert "budget" not in d["extracted"]["missing_fields"]
    [ev] = [e for e in d["events"] if e["stage"] == "REVIEW_EDIT"]
    assert ev["detail"]["actor"] == "Asha" and ev["detail"]["re_enriched"] is False
    assert ev["detail"]["changes"]["budget"] == {"from": None, "to": "$8k"}
    assert enr.calls == []  # name/budget edits do not trigger live lookups


async def test_editing_email_re_enriches_and_records_it(seed_lead):
    enr = ScriptedEnricher(EnrichmentResult(domain_valid=False, enrichment_errors=["DNS_NXDOMAIN"]))
    app.dependency_overrides[get_enricher] = lambda: enr
    lid = await seed_lead()
    async with _client() as c:
        r = await c.patch(f"/api/leads/{lid}", json={"reviewer": "Asha", "email": "  Neha@NewCo.io "})
    d = r.json()
    assert r.status_code == 200 and d["extracted"]["email"] == "neha@newco.io"
    assert len(enr.calls) == 1 and enr.calls[0].email == "neha@newco.io"
    assert d["enrichment"]["enrichment_errors"] == ["DNS_NXDOMAIN"]
    enrich_event = next(e for e in d["events"] if e["stage"] == "ENRICHMENT")
    assert enrich_event["detail"]["trigger"] == "review_edit"
    assert d["status"] == "NEEDS_REVIEW"  # a human decision, not the router, changes status


async def test_null_clears_an_optional_field(seed_lead):
    lid = await seed_lead()
    async with _client() as c:
        d = (await c.patch(f"/api/leads/{lid}", json={"reviewer": "Asha", "company_name": None})).json()
    assert d["extracted"]["company_name"] is None and "company_name" in d["extracted"]["missing_fields"]


@pytest.mark.parametrize(
    "body,field",
    [
        ({"email": "not-an-email"}, "email"),
        ({"company_domain": "not a domain"}, "company_domain"),
        ({"intent": "HOT_LEAD"}, "intent"),
        ({"urgency": "URGENT"}, "urgency"),
        ({"summary": None}, "summary"),
        ({"confidence_score": 1.0}, "confidence_score"),
        ({"status": "APPROVED"}, "status"),
        ({"contact_name": "x" * 201}, "contact_name"),
        ({"contact_name": 5}, "contact_name"),
    ],
)
async def test_invalid_edits_are_rejected_with_field_details(seed_lead, body, field):
    lid = await seed_lead()
    async with _client() as c:
        r = await c.patch(f"/api/leads/{lid}", json={"reviewer": "Asha", **body})
    assert r.status_code == 400 and r.json()["error"] == "invalid_request"
    assert field in {x["field"] for x in r.json()["details"]}


@pytest.mark.parametrize("reviewer", [None, "", "   ", "A\x07"])
async def test_reviewer_name_is_required_and_sane(seed_lead, reviewer):
    lid = await seed_lead()
    body = {"contact_name": "X"} if reviewer is None else {"reviewer": reviewer, "contact_name": "X"}
    async with _client() as c:
        r = await c.patch(f"/api/leads/{lid}", json=body)
    assert r.status_code == 400 and "reviewer" in {x["field"] for x in r.json()["details"]}


async def test_edit_requires_at_least_one_actual_change(seed_lead):
    lid = await seed_lead()
    async with _client() as c:
        none = await c.patch(f"/api/leads/{lid}", json={"reviewer": "Asha"})
        same = await c.patch(f"/api/leads/{lid}", json={"reviewer": "Asha", "contact_name": "Neha"})
    assert none.status_code == 400 and same.status_code == 400


async def test_only_needs_review_leads_can_be_edited(seed_lead):
    lid = await seed_lead(status="AUTO_QUALIFIED")
    async with _client() as c:
        r = await c.patch(f"/api/leads/{lid}", json={"reviewer": "Asha", "contact_name": "X"})
    assert r.status_code == 409 and r.json()["error"] == "not_reviewable"


# ---------------- approve / reject ----------------
async def test_approve_sets_status_actor_and_delivers_the_webhook(seed_lead, hook):
    lid = await seed_lead()
    async with _client() as c:
        r = await c.post(f"/api/leads/{lid}/approve", json={"reviewer": "Asha", "note": "looks real"})
    d = r.json()
    assert r.status_code == 200 and d["status"] == "APPROVED"
    assert (d["reviewed_by"], d["review_note"]) == ("Asha", "looks real") and d["reviewed_at"]
    assert stages(d) == ["REVIEW_DECISION", "WEBHOOK"]
    assert d["events"][0]["detail"]["decision"] == "APPROVED"
    call = hook.calls[0]
    assert call["headers"]["X-Lead-Event"] == "lead.approved"
    assert (call["body"]["reviewed_by"], call["body"]["status"]) == ("Asha", "APPROVED")
    assert [(x["status"], x["trigger"]) for x in d["deliveries"]] == [("SUCCESS", "approve")]


async def test_approve_still_succeeds_when_the_webhook_fails_and_failure_is_visible(seed_lead, hook):
    hook.push(fail_outcome(code="WEBHOOK_HTTP_4XX", status=404, transient=False))
    lid = await seed_lead()
    async with _client() as c:
        d = (await c.post(f"/api/leads/{lid}/approve", json={"reviewer": "Asha"})).json()
    assert d["status"] == "APPROVED"
    assert [(x["status"], x["error_code"]) for x in d["deliveries"]] == [("FAILED", "WEBHOOK_HTTP_4XX")]
    assert d["events"][-1]["stage"] == "WEBHOOK" and d["events"][-1]["ok"] is False


async def test_approve_without_a_configured_url_is_logged_as_skipped(seed_lead):
    app.dependency_overrides[get_webhook_service] = lambda: WebhookService(ScriptedSender(), url_loader=static_url(None))
    lid = await seed_lead()
    async with _client() as c:
        d = (await c.post(f"/api/leads/{lid}/approve", json={"reviewer": "Asha"})).json()
    assert d["status"] == "APPROVED" and d["deliveries"] == []
    assert d["events"][-1]["detail"]["outcome"] == "skipped"


async def test_reject_records_the_actor_and_sends_nothing(seed_lead, hook):
    lid = await seed_lead()
    async with _client() as c:
        d = (await c.post(f"/api/leads/{lid}/reject", json={"reviewer": "Asha", "note": "spammy"})).json()
    assert d["status"] == "REJECTED" and d["reviewed_by"] == "Asha"
    assert stages(d) == ["REVIEW_DECISION"] and hook.calls == []


async def test_a_decided_lead_cannot_be_decided_again(seed_lead, hook):
    lid = await seed_lead()
    async with _client() as c:
        first = await c.post(f"/api/leads/{lid}/approve", json={"reviewer": "Asha"})
        again = await c.post(f"/api/leads/{lid}/approve", json={"reviewer": "Ben"})
        flip = await c.post(f"/api/leads/{lid}/reject", json={"reviewer": "Ben"})
    assert (first.status_code, again.status_code, flip.status_code) == (200, 409, 409)
    assert len(hook.calls) == 1


async def test_concurrent_approve_and_reject_have_exactly_one_winner(seed_lead, hook):
    lid = await seed_lead()
    async with _client() as c:
        a, b = await asyncio.gather(
            c.post(f"/api/leads/{lid}/approve", json={"reviewer": "Asha"}),
            c.post(f"/api/leads/{lid}/reject", json={"reviewer": "Ben"}),
        )
    assert sorted([a.status_code, b.status_code]) == [200, 409]
    final = (await _get(lid))["status"]
    assert final == ("APPROVED" if a.status_code == 200 else "REJECTED")
    assert len(hook.calls) == (1 if final == "APPROVED" else 0)


async def test_cannot_approve_a_lead_whose_pipeline_never_finished(seed_lead):
    lid = await seed_lead(pipeline_state="FAILED", with_data=False)
    async with _client() as c:
        approve = await c.post(f"/api/leads/{lid}/approve", json={"reviewer": "Asha"})
        reject = await c.post(f"/api/leads/{lid}/reject", json={"reviewer": "Asha"})
    assert approve.status_code == 409 and reject.status_code == 200


async def test_decision_on_unknown_lead_is_404():
    async with _client() as c:
        r = await c.post("/api/leads/00000000-0000-0000-0000-000000000000/approve", json={"reviewer": "A"})
    assert r.status_code == 404


async def _get(lid):
    async with _client() as c:
        return (await c.get(f"/api/leads/{lid}")).json()


# ---------------- manual webhook retry ----------------
async def test_retry_resends_and_logs_each_attempt(seed_lead, hook):
    lid = await seed_lead(status="APPROVED", reviewed_by="Asha")
    hook.push(fail_outcome(code="WEBHOOK_HTTP_4XX", status=404, transient=False))
    async with _client() as c:
        first = (await c.post(f"/api/leads/{lid}/webhook/retry")).json()
        second = (await c.post(f"/api/leads/{lid}/webhook/retry")).json()
    assert [x["status"] for x in first["deliveries"]] == ["FAILED"]
    assert [x["status"] for x in second["deliveries"]] == ["FAILED", "SUCCESS"]
    assert {x["trigger"] for x in second["deliveries"]} == {"manual_retry"}
    assert hook.calls[0]["headers"]["X-Lead-Event"] == "lead.approved"


async def test_retry_with_a_transient_failure_records_both_attempts(seed_lead, hook):
    lid = await seed_lead(status="AUTO_QUALIFIED")
    hook.push(fail_outcome(), ok_outcome())
    async with _client() as c:
        d = (await c.post(f"/api/leads/{lid}/webhook/retry")).json()
    assert [(x["attempt"], x["status"]) for x in d["deliveries"]] == [(1, "FAILED"), (2, "SUCCESS")]
    assert hook.calls[0]["headers"]["X-Lead-Event"] == "lead.auto_qualified"


@pytest.mark.parametrize("status", ["NEEDS_REVIEW", "REJECTED"])
async def test_retry_is_refused_for_leads_that_are_never_delivered(seed_lead, hook, status):
    lid = await seed_lead(status=status)
    async with _client() as c:
        r = await c.post(f"/api/leads/{lid}/webhook/retry")
    assert r.status_code == 409 and r.json()["error"] == "not_deliverable" and hook.calls == []


# ---------------- re-run extraction ----------------
SAFE_DEFAULT = [("EXTRACTION", False, {"outcome": "safe_default", "reason": "SERVER", "attempts": 3})]


async def test_rerun_after_a_pipeline_failure_reprocesses_and_delivers_if_qualified(seed_lead, hook):
    app.dependency_overrides[get_llm_provider] = lambda: ScriptedProvider([valid_json(email="neha@freightpulse.com")])
    app.dependency_overrides[get_enricher] = lambda: ScriptedEnricher(EnrichmentResult(domain_valid=True))
    lid = await seed_lead(pipeline_state="FAILED", with_data=False, raw_extra="mail neha@freightpulse.com")
    async with _client() as c:
        r = await c.post(f"/api/leads/{lid}/rerun", json={"reviewer": "Asha"})
    await drain()
    d = r.json()
    assert r.status_code == 200 and d["pipeline_state"] == "DONE" and d["status"] == "AUTO_QUALIFIED"
    assert stages(d)[0] == "RERUN" and "ROUTING" in stages(d)
    assert d["events"][0]["detail"] == {"actor": "Asha", "reason": "pipeline_failed"}
    assert [c_["headers"]["X-Lead-Event"] for c_ in hook.calls] == ["lead.auto_qualified"]


async def test_rerun_after_a_safe_default_extraction(seed_lead):
    app.dependency_overrides[get_llm_provider] = lambda: ScriptedProvider([valid_json()])
    lid = await seed_lead(events=SAFE_DEFAULT)
    async with _client() as c:
        d = (await c.post(f"/api/leads/{lid}/rerun", json={"reviewer": "Asha"})).json()
    assert d["pipeline_state"] == "DONE" and d["extracted"]["confidence_score"] == 0.9
    assert d["events"][1]["detail"]["reason"] == "safe_default" or d["events"][0]["stage"] == "EXTRACTION"
    assert "RERUN" in stages(d)


async def test_rerun_is_refused_for_a_normal_extraction(seed_lead):
    lid = await seed_lead(events=[("EXTRACTION", True, {"outcome": "extracted"})])
    async with _client() as c:
        r = await c.post(f"/api/leads/{lid}/rerun", json={"reviewer": "Asha"})
    assert r.status_code == 409 and r.json()["error"] == "not_rerunnable"


async def test_rerun_never_overwrites_a_reviewers_edits(seed_lead):
    lid = await seed_lead(events=SAFE_DEFAULT + [("REVIEW_EDIT", True, {"actor": "Asha", "changes": {}})])
    async with _client() as c:
        r = await c.post(f"/api/leads/{lid}/rerun", json={"reviewer": "Ben"})
    assert r.status_code == 409 and r.json()["error"] == "edited_by_reviewer"


async def test_rerun_is_refused_once_a_lead_is_decided_and_needs_a_reviewer(seed_lead):
    decided = await seed_lead(status="REJECTED", events=SAFE_DEFAULT)
    open_ = await seed_lead(events=SAFE_DEFAULT)
    async with _client() as c:
        assert (await c.post(f"/api/leads/{decided}/rerun", json={"reviewer": "A"})).status_code == 409
        assert (await c.post(f"/api/leads/{open_}/rerun", json={})).status_code == 400