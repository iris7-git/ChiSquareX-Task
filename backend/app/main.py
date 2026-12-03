import asyncio
from contextlib import asynccontextmanager, suppress
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.background import spawn
from app.config import get_settings
from app.db import get_session
from app.errors import ApiError, api_error_handler, validation_error_handler
from app.hardening import BodyLimitMiddleware, SecurityHeadersMiddleware
from app.ratelimit import RateLimiter, RateLimitMiddleware
from app.routers import batches, ingest, leads
from app.routers import (
    settings as settings_routes,  # `settings` is already a variable here
)
from app.services.recovery import recovery_loop

settings = get_settings()

@asynccontextmanager
async def lifespan(_: FastAPI):
    # Background task: startup and Render's health check are never blocked by recovery.
    task = spawn(recovery_loop()) if settings.recovery_on_startup else None
    yield
    if task is not None:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Lead Intake & Triage API", version=settings.app_version, lifespan=lifespan)

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    BodyLimitMiddleware,
    json_limit=settings.max_json_body_bytes,
    upload_limit=settings.max_upload_body_bytes,
)
app.add_middleware(
    RateLimitMiddleware,
    limiter=RateLimiter(),
    enabled=lambda: settings.rate_limit_enabled,
    client_ip_header=settings.client_ip_header,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-Export-Rows", "X-Export-Truncated", "Retry-After"],
)

app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(ApiError, api_error_handler)
app.include_router(ingest.router)
app.include_router(leads.router)
app.include_router(settings_routes.router) 
app.include_router(batches.router)


@app.get("/api/health")
async def health(session: Annotated[AsyncSession, Depends(get_session)]):
    try:
        await session.execute(text("SELECT 1"))
        db_status = "ok"
    except (SQLAlchemyError, OSError):  # never leak connection details to the client
        db_status = "error"

    body = {
        "status": "ok" if db_status == "ok" else "degraded",
        "db": db_status,
        "version": settings.app_version,
    }
    return JSONResponse(body, status_code=200 if db_status == "ok" else 503)