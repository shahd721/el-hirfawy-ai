
"""Application settings (loaded from environment variables / .env)."""

from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


APP_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = APP_DIR.parent


class Settings(BaseSettings):
    # ---- Secrets (required) -------------------------------------------

    GEMINI_API_KEY: str = Field(min_length=1)
    AI_SERVICE_API_KEY: str = Field(min_length=1)
    BACKEND_CALLBACK_API_KEY: str = Field(min_length=1)

    @field_validator(
        "GEMINI_API_KEY",
        "AI_SERVICE_API_KEY",
        "BACKEND_CALLBACK_API_KEY",
    )
    @classmethod
    def validate_secrets(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("API keys must not be empty")

        return value

    # ---- LLM -----------------------------------------------------------

    GEMINI_MODEL: str = Field(default="gemini-3.5-flash-lite", min_length=1)

    LLM_TIMEOUT_SECONDS: float = Field(default=25.0, gt=0)
    LLM_MAX_RETRIES: int = Field(default=1, ge=0)

    # ---- Main backend (categories) ------------------------------------

    BACKEND_BASE_URL: str = Field(
        default="https://el-hirfawy-backend.vercel.app",
        min_length=1,
    )

    CATEGORIES_PATH: str = Field(
        default="/internal/ai/categories",
        min_length=1,
    )

    BACKEND_TIMEOUT_SECONDS: float = Field(default=10.0, gt=0)

    CATEGORIES_TTL_SECONDS: int = Field(default=300, gt=0)
    CATEGORIES_STALE_MAX_SECONDS: int = Field(default=86400, gt=0)

    # ---- Conversations -------------------------------------------------

    CONVERSATION_TTL_SECONDS: int = Field(
        default=6 * 3600,
        gt=0,
    )

    MAX_CONVERSATIONS: int = Field(default=10000, gt=0)
    MAX_HISTORY_MESSAGES: int = Field(default=20, gt=0)
    MAX_MESSAGE_CHARS: int = Field(default=1000, gt=0)

    RATE_LIMIT_MESSAGES: int = Field(default=20, gt=0)
    RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, gt=0)

    # ---- Pricing -------------------------------------------------------

    PRICING_CATALOG_PATH: str = str(
        APP_DIR
        / "data"
        / "source"
        / "data"
        / "pricing_catalog_500_egp.json"
    )

    PRICING_STALE_AFTER_DAYS: int = Field(default=90, gt=0)

    # If True, a request is NOT ready until an estimate exists.
    REQUIRE_PRICE_FOR_READY: bool = False

    # ---- Logging -------------------------------------------------------

    LOG_LEVEL: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
