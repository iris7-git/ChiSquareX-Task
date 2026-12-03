from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends

from app.enrichment.service import Enricher, get_enricher
from app.extraction.provider import LLMProvider, get_llm_provider
from app.webhooks.service import Webhooks, get_webhook_service


@dataclass(frozen=True)
class PipelineDeps:
    provider: LLMProvider
    enricher: Enricher
    webhooks: Webhooks


def get_pipeline_deps(
    provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    enricher: Annotated[Enricher, Depends(get_enricher)],
    webhooks: Annotated[Webhooks, Depends(get_webhook_service)],
) -> PipelineDeps:
    # Built from the individual dependencies, so test overrides of any one of them still apply.
    return PipelineDeps(provider, enricher, webhooks)

def build_pipeline_deps() -> PipelineDeps:
    """For code that runs outside a request (startup recovery)."""
    return PipelineDeps(get_llm_provider(), get_enricher(), get_webhook_service())