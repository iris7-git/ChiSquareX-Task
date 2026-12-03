from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.errors import ApiError, api_error_handler, validation_error_handler
from app.routers import ingest, leads
from app.routers import (
    settings as settings_routes,  # `settings` is already a variable here
)

settings = get_settings()

app = FastAPI(title="Lead Intake & Triage API", version=settings.app_version)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(ApiError, api_error_handler)
app.include_router(ingest.router)
app.include_router(leads.router)
app.include_router(settings_routes.router) 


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