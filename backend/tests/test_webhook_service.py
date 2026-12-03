import json

from sqlalchemy import select

from app.db import SessionLocal
from app.models import PipelineEvent, WebhookDelivery
from app.webhooks.service import WebhookService
from app.webhooks.testing import ScriptedSender, fail_outcome, ok_outcome, static_url

URL = "https://hooks.example.test/api/webhooks/123/SECRET-TOKEN"


class Sleeper:
    def __init__(self):
        self.calls = []

    async def __call__(self, seconds):
        self.calls.append(seconds)


def svc(sender, url=URL, sleep=None):
    return WebhookService(sender, url_loader=static_url(url), retry_delay_s=2.0, sleep=sleep or Sleeper())


async def rows(lead_id):
    async with SessionLocal() as s:
        return (await s.scalars(select(WebhookDelivery).where(WebhookDelivery.lead_id == lead_id)
                                .order_by(WebhookDelivery.id))).all()


async def hook_events(lead_id):
    async with SessionLocal() as s:
        return (await s.scalars(select(PipelineEvent).where(PipelineEvent.lead_id == lead_id,
                                                            PipelineEvent.stage == "WEBHOOK")
                                .order_by(PipelineEvent.id))).all()


async def test_success_logs_one_attempt_and_sends_idempotency_headers(seed_lead):
    lid = await seed_lead(status="AUTO_QUALIFIED")
    sender = ScriptedSender()
    res = await svc(sender).deliver(lid, event="lead.auto_qualified", trigger="auto")
    assert (res.ok, res.attempts, res.skipped) == (True, 1, False)
    [row] = await rows(lid)
    assert (row.status, row.status_code, row.attempt, row.trigger) == ("SUCCESS", 200, 1, "auto")
    call = sender.calls[0]
    assert call["headers"]["X-Lead-Event"] == "lead.auto_qualified"
    assert call["headers"]["X-Delivery-Id"] == str(row.delivery_id) == call["body"]["delivery_id"]
    assert call["body"]["lead_id"] == str(lid) and call["body"]["extracted"]["email"] == "neha@freightpulse.com"
    [ev] = await hook_events(lid)
    assert ev.ok and ev.detail["outcome"] == "delivered" and ev.detail["attempts"] == 1


async def test_transient_failure_is_retried_once_and_then_succeeds(seed_lead):
    lid = await seed_lead(status="AUTO_QUALIFIED")
    sleeper = Sleeper()
    sender = ScriptedSender([fail_outcome(), ok_outcome()])
    res = await svc(sender, sleep=sleeper).deliver(lid, event="lead.auto_qualified", trigger="auto")
    assert (res.ok, res.attempts) == (True, 2) and sleeper.calls == [2.0]
    r1, r2 = await rows(lid)
    assert (r1.status, r1.attempt, r2.status, r2.attempt) == ("FAILED", 1, "SUCCESS", 2)
    assert r1.delivery_id == r2.delivery_id
    assert sender.calls[0]["headers"]["X-Delivery-Id"] == sender.calls[1]["headers"]["X-Delivery-Id"]


async def test_two_transient_failures_give_up_after_two_attempts(seed_lead):
    lid = await seed_lead(status="AUTO_QUALIFIED")
    sender = ScriptedSender([fail_outcome(), fail_outcome(code="WEBHOOK_TIMEOUT", status=None)])
    res = await svc(sender).deliver(lid, event="lead.auto_qualified", trigger="auto")
    assert (res.ok, res.attempts, res.error_code) == (False, 2, "WEBHOOK_TIMEOUT")
    assert [r.status for r in await rows(lid)] == ["FAILED", "FAILED"]
    [ev] = await hook_events(lid)
    assert not ev.ok and ev.detail["outcome"] == "failed" and ev.detail["attempts"] == 2


async def test_non_transient_failure_is_not_retried(seed_lead):
    lid = await seed_lead(status="AUTO_QUALIFIED")
    sender = ScriptedSender([fail_outcome(code="WEBHOOK_HTTP_4XX", status=404, transient=False)])
    res = await svc(sender).deliver(lid, event="lead.auto_qualified", trigger="auto")
    assert (res.ok, res.attempts) == (False, 1) and len(sender.calls) == 1 and len(await rows(lid)) == 1


async def test_missing_url_is_skipped_but_logged_in_the_trace(seed_lead):
    lid = await seed_lead(status="AUTO_QUALIFIED")
    sender = ScriptedSender()
    res = await svc(sender, url=None).deliver(lid, event="lead.auto_qualified", trigger="auto")
    assert res.skipped and not res.ok and sender.calls == [] and await rows(lid) == []
    [ev] = await hook_events(lid)
    assert not ev.ok and ev.detail["outcome"] == "skipped"


async def test_sender_crash_is_contained_and_recorded(seed_lead):
    lid = await seed_lead(status="AUTO_QUALIFIED")
    res = await svc(ScriptedSender([RuntimeError("boom")])).deliver(lid, event="lead.auto_qualified", trigger="auto")
    assert not res.ok and res.error_code == "WEBHOOK_INTERNAL_ERROR"
    [ev] = await hook_events(lid)
    assert ev.detail["outcome"] == "internal_error"


async def test_secret_url_path_is_never_stored_or_traced(seed_lead):
    lid = await seed_lead(status="AUTO_QUALIFIED")
    await svc(ScriptedSender()).deliver(lid, event="lead.auto_qualified", trigger="auto")
    [row] = await rows(lid)
    [ev] = await hook_events(lid)
    assert row.url_display == "https://hooks.example.test"
    assert "SECRET-TOKEN" not in json.dumps(ev.detail) and "SECRET-TOKEN" not in row.url_display


async def test_approved_lead_payload_carries_the_reviewer(seed_lead):
    lid = await seed_lead(status="APPROVED", reviewed_by="Asha")
    sender = ScriptedSender()
    await svc(sender).deliver(lid, event="lead.approved", trigger="approve")
    body = sender.calls[0]["body"]
    assert (body["status"], body["reviewed_by"], body["event"]) == ("APPROVED", "Asha", "lead.approved")


async def test_chat_destinations_receive_the_chat_shape(seed_lead):
    lid = await seed_lead(status="AUTO_QUALIFIED")
    sender = ScriptedSender()
    await svc(sender, url="https://discord.com/api/webhooks/1/tok").deliver(lid, event="lead.auto_qualified", trigger="auto")
    assert set(sender.calls[0]["body"]) == {"content"}


async def test_send_test_posts_a_test_event_and_writes_no_delivery_rows():
    sender = ScriptedSender()
    result = await svc(sender).send_test()
    assert result.ok and result.target == "https://hooks.example.test"
    assert sender.calls[0]["body"]["event"] == "webhook.test"
    assert await svc(sender, url=None).send_test() is None