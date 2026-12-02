from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, StrictStr, field_validator

Source = Literal["email", "form", "dm", "transcript", "api"]

MAX_RAW_TEXT_CHARS = 10_000
MAX_EXTERNAL_ID_CHARS = 128


def _strip_nul(value: str) -> str:
    # Postgres text columns cannot store NUL bytes; without this it is a 500.
    return value.replace("\x00", "")


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source: Source = "api"
    raw_text: StrictStr
    external_id: StrictStr | None = None

    @field_validator("source", mode="before")
    @classmethod
    def _normalize_source(cls, v):
        if v is None:
            return "api"
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("raw_text")
    @classmethod
    def _clean_raw_text(cls, v: str) -> str:
        v = _strip_nul(v).strip()
        if not v:
            raise ValueError("raw_text must not be empty")
        if len(v) > MAX_RAW_TEXT_CHARS:
            raise ValueError(f"raw_text must be at most {MAX_RAW_TEXT_CHARS} characters")
        return v

    @field_validator("external_id")
    @classmethod
    def _clean_external_id(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = _strip_nul(v).strip()
        if not v:
            return None
        if len(v) > MAX_EXTERNAL_ID_CHARS:
            raise ValueError(f"external_id must be at most {MAX_EXTERNAL_ID_CHARS} characters")
        return v


class IngestAccepted(BaseModel):
    """Stage 1 response. Extended with extracted/enrichment/routing in Stage 4."""

    lead_id: str
    duplicate: bool
    pipeline_state: str
    status: str | None
    message: str
    extracted: dict[str, Any] | None = None
    enrichment: dict[str, Any] | None = None
    routing_reason: str | None = None