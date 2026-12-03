import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.background import spawn
from app.config import get_settings
from app.db import get_session
from app.errors import ApiError
from app.schemas_batches import BatchDetail
from app.services.batch_runner import run_leads
from app.services.batches import create_batch, get_batch_detail
from app.services.csv_import import CsvFileError, parse_csv
from app.services.deps import PipelineDeps, get_pipeline_deps

router = APIRouter(prefix="/api")

Session = Annotated[AsyncSession, Depends(get_session)]
Deps = Annotated[PipelineDeps, Depends(get_pipeline_deps)]


def _rejected(message: str) -> ApiError:
    return ApiError(400, "invalid_csv", "CSV rejected", [{"field": "file", "message": message}])


def _too_large(limit: int) -> ApiError:
    return ApiError(413, "file_too_large", f"File is too large (max {limit // 1000} KB).")


async def _read_capped(file: UploadFile, limit: int) -> bytes:
    if file.size is not None and file.size > limit:
        raise _too_large(limit)
    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(64 * 1024):
        total += len(chunk)
        if total > limit:
            raise _too_large(limit)
        chunks.append(chunk)
    return b"".join(chunks)


def _clean_filename(name: str | None) -> str:
    base = (name or "").replace("\\", "/").split("/")[-1]
    return "".join(c for c in base if c.isprintable())[:200] or "upload.csv"


@router.post("/batches", response_model=BatchDetail, status_code=202)
async def upload_batch(file: Annotated[UploadFile, File()], session: Session, deps: Deps):
    """Validate, store every row's immediate outcome, then process in the background."""
    cfg = get_settings()
    data = await _read_capped(file, cfg.csv_max_bytes)
    try:
        parsed = parse_csv(data, max_rows=cfg.csv_max_rows)
    except CsvFileError as exc:
        raise _rejected(str(exc)) from None
    if not parsed.rows:
        raise _rejected("The file has a header but no data rows.")

    batch_id, queued = await create_batch(
        session, filename=_clean_filename(file.filename), parsed=parsed
    )
    if queued:
        spawn(run_leads(queued, deps=deps))
    detail = await get_batch_detail(session, batch_id)
    if detail is None:  # cannot happen right after commit; fail loudly rather than guess
        raise ApiError(500, "internal_error", "Batch was not stored")
    warnings = []
    if parsed.ignored_columns:
        warnings.append(f"Ignored unknown column(s): {', '.join(parsed.ignored_columns[:10])}")
    return detail.model_copy(update={"warnings": warnings})


@router.get("/batches/{batch_id}", response_model=BatchDetail)
async def get_batch(batch_id: uuid.UUID, session: Session):
    detail = await get_batch_detail(session, batch_id)
    if detail is None:
        raise ApiError(404, "not_found", "Batch not found")
    return detail