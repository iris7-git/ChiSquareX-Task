from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TraceEvent:
    stage: str
    ok: bool
    detail: dict[str, Any]