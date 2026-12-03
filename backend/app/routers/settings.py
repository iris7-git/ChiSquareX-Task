from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, StrictStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.enrichment.ssrf import FetchError, Target, UnsafeTargetError, preflight
from app.errors import ApiError
from app.services.settings import load_webhook_url, save_webhook_url
from app.webhooks.service import Webhooks, get_webhook_service

router = APIRouter(prefix="/api")

Preflight = Callable[[str], Awaitable[Target]]
MAX_URL_CHARS = 2048
_REASONS = {
    "scheme_not_allowed": "Only http and https URLs are allowed.",
    "port_not_allowed": "Only ports 80 and 443 are allowed.",
    "userinfo_not_allowed": "Credentials inside the URL are not allowed.",
    "blocked_hostname": "That hostname is not allowed.",
    "non_public_ip": "That address is not publicly routable.",
    "resolves_to_non_public_address": "That host resolves to a non-public address.",
    "missing_host": "The URL has no host.",
}


def get_preflight() -> Preflight:
    return preflight


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    webhook_url: StrictStr | None = None


class SettingsOut(BaseModel):
    webhook_url: str | None
    warning: str | None = None


class WebhookTestOut(BaseModel):
    ok: bool
    status_code: int | None
    error_code: str | None
    response_snippet: str | None
    duration_ms: int
    target: str


@router.get("/settings", response_model=SettingsOut)
async def read_settings():
    # Returns the full URL so it can be edited. The dashboard is open by design (see DECISIONS.md).
    return SettingsOut(webhook_url=await load_webhook_url())


@router.put("/settings", response_model=SettingsOut)
async def update_settings(
    payload: SettingsIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    preflight_fn: Annotated[Preflight, Depends(get_preflight)],
):
    url = (payload.webhook_url or "").strip()
    if not url:
        await save_webhook_url(session, None)
        await session.commit()
        return SettingsOut(webhook_url=None)

    def reject(message: str) -> ApiError:
        return ApiError(400, "invalid_request", "Webhook URL rejected", [{"field": "webhook_url", "message": message}])

    if len(url) > MAX_URL_CHARS:
        raise reject(f"URL is too long (max {MAX_URL_CHARS} characters).")
    warning: str | None = None
    try:
        await preflight_fn(url)
    except UnsafeTargetError as exc:
        raise reject(_REASONS.get(exc.reason, "Unsafe or invalid URL.")) from None
    except FetchError:
        warning = "Saved, but the host could not be resolved right now. It will be checked again at delivery time."
    await save_webhook_url(session, url)
    await session.commit()
    return SettingsOut(webhook_url=url, warning=warning)


@router.post("/settings/webhook/test", response_model=WebhookTestOut)
async def test_webhook(webhooks: Annotated[Webhooks, Depends(get_webhook_service)]):
    result = await webhooks.send_test()
    if result is None:
        raise ApiError(409, "no_webhook", "No webhook URL is configured yet.")
    return WebhookTestOut(**result.__dict__)