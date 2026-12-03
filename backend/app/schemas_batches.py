from datetime import datetime

from pydantic import BaseModel


class BatchRowOut(BaseModel):
    row_number: int
    outcome: str  # ACCEPTED | DUPLICATE | INVALID | ERROR
    state: str | None  # pipeline_state of the linked lead, if any
    lead_id: str | None
    lead_status: str | None
    source: str | None
    external_id: str | None
    error: str | None


class BatchCounts(BaseModel):
    accepted: int
    duplicates: int
    invalid: int
    errors: int
    in_flight: int
    failed: int
    by_status: dict[str, int]  # outcomes of this batch's own (accepted) leads


class BatchDetail(BaseModel):
    id: str
    filename: str
    created_at: datetime
    total: int
    counts: BatchCounts
    done: bool
    rows: list[BatchRowOut]
    warnings: list[str] = []