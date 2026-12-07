"""Application settings via pydantic-settings. Fails fast if required vars are missing."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # ILMU API
    ilmu_api_key: str
    ilmu_base_url: str = "https://api.ilmu.ai/v1"
    ilmu_model: str = "ILMU-GLM-5.3"
    ilmu_model_fast: str = "ILMU-GLM-5.3 Flash"
    ilmu_max_concurrency: int = 3

    # Upload / extraction limits
    max_upload_mb: int = 10
    max_input_chars: int = 20000
    daily_llm_call_cap: int = 500

    # Database
    database_url: str = "sqlite+aiosqlite:///./sekretariat.db"

    # CORS
    frontend_origin: str = "http://localhost:5173"
    allowed_origins: str = ""  # comma-separated extra origins

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
