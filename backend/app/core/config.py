"""Environment-based application settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed configuration loaded strictly from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Dellivery NDR Rescue"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_version: str = "0.1.0"
    log_level: str = "INFO"

    # Comma-separated string in env so deployment platforms (e.g. Render) stay simple
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # PostgreSQL connection string (empty permitted on Day 1 local startup)
    database_url: str | None = Field(default=None)
    db_echo: bool = False

    # External secrets (backend-only, never logged or returned to frontend)
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    ai_confidence_threshold: float = Field(default=0.55, ge=0.0, le=1.0)
    # Optional explicit pricing in INR per 1M tokens (leave None if unconfigured; never invent)
    gemini_input_cost_per_1m_inr: float | None = Field(default=None, ge=0.0)
    gemini_output_cost_per_1m_inr: float | None = Field(default=None, ge=0.0)

    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    tms_api_key: SecretStr | None = None
    tms_rate_limit_per_min: int = Field(default=25, ge=1, le=30)
    tms_connect_timeout_seconds: float = Field(default=5.0, gt=0.0, le=30.0)
    tms_timeout_seconds: float = Field(default=15.0, gt=0.0, le=60.0)
    tms_max_retries: int = Field(default=3, ge=0, le=6)
    tms_retry_base_delay_seconds: float = Field(default=0.5, ge=0.0, le=10.0)
    tms_webhook_url: str | None = Field(default=None)

    pii_hash_salt: SecretStr | None = None

    # Operations console authentication (fail-closed when enabled)
    ops_auth_enabled: bool = True
    ops_admin_username: str | None = Field(default=None)
    ops_admin_password: SecretStr | None = None

    # Evaluator endpoints (locked contract; gated behind environment flag)
    enable_eval_endpoints: bool = False
    eval_agent_mode: Literal["auto", "gemini", "offline-baseline"] = "auto"
    eval_session_secret: SecretStr | None = None

    @field_validator("database_url", "tms_webhook_url", mode="before")
    @classmethod
    def _empty_str_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("database_url", mode="after")
    @classmethod
    def _normalize_postgres_driver(cls, value: str | None) -> str | None:
        if not value:
            return None
        if value.startswith("postgres://"):
            return "postgresql+psycopg://" + value[len("postgres://") :]
        if value.startswith("postgresql://"):
            return "postgresql+psycopg://" + value[len("postgresql://") :]
        return value

    @field_validator("log_level")
    @classmethod
    def _normalize_log_level(cls, value: str) -> str:
        return value.strip().upper()

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
