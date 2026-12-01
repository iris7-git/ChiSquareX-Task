from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import SecretStr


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

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()