from typing import Any

from app.enrichment.schema import EnrichmentResult
from app.enrichment.service import EnrichmentOutcome
from app.extraction.schema import ExtractedLead
from app.trace import TraceEvent


class ScriptedEnricher:
    def __init__(self, result: EnrichmentResult | None = None, raises: Exception | None = None):
        self._result = result or EnrichmentResult()
        self._raises = raises
        self.calls: list[ExtractedLead] = []

    async def enrich(self, extracted: ExtractedLead) -> EnrichmentOutcome:
        self.calls.append(extracted)
        if self._raises is not None:
            raise self._raises
        detail: dict[str, Any] = {"scripted": True, "errors": self._result.enrichment_errors}
        return EnrichmentOutcome(
            self._result, [TraceEvent("ENRICHMENT", not self._result.enrichment_errors, detail)]
        )