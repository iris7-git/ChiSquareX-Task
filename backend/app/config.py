from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    cors_origins: str = "http://localhost:5173"
    environment: str = "development"
    app_version: str = "0.1.0"

    # --- Stage 2: Gemini ---
    gemini_api_key: SecretStr = SecretStr("")
    gemini_primary_model: str = "gemini-2.5-flash"
    gemini_fallback_model: str = "gemini-2.5-flash-lite"
    gemini_call_timeout_s: float = 15.0
    gemini_total_budget_s: float = 40.0
    gemini_max_concurrency: int = 3
    gemini_min_interval_s: float = 3.0
    gemini_thinking_budget: int | None = None  # e.g. 0 to disable thinking on 2.5 models

    # --- Stage 3: enrichment ---
    enrichment_website_timeout_s: float = 5.0
    enrichment_dns_timeout_s: float = 3.0
    enrichment_max_concurrency: int = 5
    enrichment_cache_ttl_s: float = 600.0
    enrichment_user_agent: str = "LeadTriageBot/1.0 (inbound lead website verification)"

    # --- Stage 6: outbound webhook ---
    webhook_timeout_s: float = 8.0
    webhook_retry_delay_s: float = 2.0

    # --- Stage 7: CSV batches & recovery ---
    pipeline_max_concurrency: int = 3
    csv_max_bytes: int = 1_000_000
    csv_max_rows: int = 100
    recovery_on_startup: bool = True
    recovery_interval_s: float = 300.0  # <= 0: startup pass only
    recovery_stale_processing_s: float = 180.0
    recovery_queued_min_age_s: float = 120.0  # sweeps only; the startup pass takes all QUEUED

    rate_limit_enabled: bool = True
    client_ip_header: str = ""  # set to "true-client-ip" on Render; empty = socket address
    max_json_body_bytes: int = 128 * 1024  # fits 10,000 characters even when \u-escaped
    max_upload_body_bytes: int = 2 * 1024 * 1024

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    


@lru_cache
def get_settings() -> Settings:
    return Settings()