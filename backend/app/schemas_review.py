from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, StrictStr, StringConstraints


def _no_nul(v: str) -> str:
    return v.replace("\x00", "")  # Postgres cannot store NUL bytes


# Self-asserted name (no login by design): recorded, never verified.
Reviewer = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\x00-\x1f\x7f]+$")
]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500), AfterValidator(_no_nul)]


class LeadEdit(BaseModel):
    """Partial update: only the keys present are changed; an explicit null clears an optional
    field. Confidence, status and enrichment are deliberately not editable."""

    model_config = ConfigDict(extra="forbid")
    reviewer: Reviewer
    contact_name: StrictStr | None = None
    email: StrictStr | None = None
    company_name: StrictStr | None = None
    company_domain: StrictStr | None = None
    intent: StrictStr | None = None
    urgency: StrictStr | None = None
    budget: StrictStr | None = None
    summary: StrictStr | None = None


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewer: Reviewer
    note: Note | None = None


class RerunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewer: Reviewer