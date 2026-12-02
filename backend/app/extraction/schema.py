import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Intent = Literal["SALES", "PARTNERSHIP", "SUPPORT", "SPAM", "UNKNOWN"]
Urgency = Literal["HIGH", "MEDIUM", "LOW"]

# Fields that are "missing" when null. Order is the order reported in missing_fields.
NULLABLE_FIELDS = ("contact_name", "email", "company_name", "company_domain", "budget")
_NULLISH = {"", "null", "none", "n/a"}
_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


class ExtractedLead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    company_name: str | None = Field(default=None, max_length=200)
    company_domain: str | None = Field(default=None, max_length=253)
    intent: Intent
    urgency: Urgency
    budget: str | None = Field(default=None, max_length=100)
    summary: str = Field(min_length=1, max_length=500)
    # strict: rejects "0.9" and True; accepts JSON ints (1) and floats.
    confidence_score: float = Field(strict=True, ge=0.0, le=1.0)
    missing_fields: list[str] = Field(default_factory=list)

    @field_validator(*NULLABLE_FIELDS, mode="before")
    @classmethod
    def _blank_to_none(cls, v: Any) -> Any:
        if isinstance(v, str):
            v = v.strip()
            if v.lower() in _NULLISH:
                return None
        return v

    @field_validator("intent", "urgency", mode="before")
    @classmethod
    def _normalize_enum(cls, v: Any) -> Any:
        # Case-normalise only. An unknown value still fails the Literal check.
        return v.strip().upper() if isinstance(v, str) else v

    @field_validator("summary", mode="before")
    @classmethod
    def _tidy_summary(cls, v: Any) -> Any:
        return " ".join(v.split())[:500] if isinstance(v, str) else v

    @model_validator(mode="after")
    def _compute_missing_fields(self) -> "ExtractedLead":
        # Backend-owned: whatever the LLM said is ignored, so the list can never
        # disagree with the actual nulls.
        self.missing_fields = [f for f in NULLABLE_FIELDS if getattr(self, f) is None]
        return self


def safe_default() -> ExtractedLead:
    """Used when every extraction attempt failed. Routes to NEEDS_REVIEW in Stage 4."""
    return ExtractedLead(
        intent="UNKNOWN",
        urgency="LOW",
        summary="Automatic extraction was unavailable; manual review required.",
        confidence_score=0.0,
    )


def parse_llm_output(text: str) -> ExtractedLead:
    """Raw model text -> validated ExtractedLead. Raises ValueError/ValidationError."""
    cleaned = _FENCE_RE.sub("", text.strip())
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("top-level JSON value must be an object") # noqa: TRY004
    return ExtractedLead.model_validate(data)


# Gemini "response_schema" (OpenAPI subset). This only *guides* generation; the Pydantic
# model above remains the authority. missing_fields is omitted: the backend computes it.
GEMINI_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "contact_name": {"type": "STRING", "nullable": True},
        "email": {"type": "STRING", "nullable": True},
        "company_name": {"type": "STRING", "nullable": True},
        "company_domain": {"type": "STRING", "nullable": True},
        "intent": {"type": "STRING", "enum": ["SALES", "PARTNERSHIP", "SUPPORT", "SPAM", "UNKNOWN"]},
        "urgency": {"type": "STRING", "enum": ["HIGH", "MEDIUM", "LOW"]},
        "budget": {"type": "STRING", "nullable": True},
        "summary": {"type": "STRING"},
        "confidence_score": {"type": "NUMBER"},
    },
    "required": [
        "contact_name", "email", "company_name", "company_domain",
        "intent", "urgency", "budget", "summary", "confidence_score",
    ],
}