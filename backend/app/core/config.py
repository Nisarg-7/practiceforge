from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> parents[3] is the repo root, where .env lives
ENV_FILE = Path(__file__).resolve().parents[3] / ".env"

# Hosts where plain http is acceptable (nothing crosses the internet).
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


class Settings(BaseSettings):
    """All configuration comes from environment variables / .env (never hard-coded)."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    redis_url: str = "redis://localhost:6379/0"
    app_env: str = "development"
    cors_origins: str = "http://localhost:5173"
    sandbox_max_concurrent: int = 2
    submission_total_timeout_seconds: int = 60
    grading_mode: Literal["inline", "queue"] = "queue"
    # A RUNNING submission with no sign of life for this long is treated as crashed.
    submission_stale_seconds: int = 120
    # How often the worker looks for stuck submissions.
    recovery_interval_seconds: int = 30
    # A QUEUED submission older than this gets its job re-created if the job was lost.
    queued_grace_seconds: int = 30
    # Rate limits, per minute.
    rate_limit_submissions_per_minute: int = 10  # per user: Run and Submit share this budget
    rate_limit_ai_per_minute: int = 20  # per user: AI explanation calls
    rate_limit_ws_tickets_per_minute: int = 30  # per user
    rate_limit_login_per_email_per_minute: int = 10  # per email address (real or not)
    rate_limit_login_per_ip_per_minute: int = 30  # per client IP address
    # AI layer. "none" = template explanations only. "fake" = a canned demo provider
    # (development only). "openai_compatible" = any host with a /chat/completions endpoint.
    ai_provider: Literal["none", "fake", "openai_compatible"] = "none"
    ai_timeout_seconds: int = 15
    ai_min_confidence: float = 0.6
    ai_base_url: str = ""
    ai_model: str = ""
    ai_model_version: str = "latest"  # a label you choose; hosted models rarely expose a version
    ai_api_key: SecretStr = SecretStr("")
    ai_json_mode: bool = True
    ai_max_output_tokens: int = 1000

    @field_validator("jwt_secret_key")
    @classmethod
    def secret_must_be_long(cls, value: str) -> str:
        # Security: refuse to start with a weak signing key.
        if len(value) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters")
        return value

    @field_validator("submission_stale_seconds")
    @classmethod
    def stale_must_outlast_one_test(cls, value: int) -> int:
        # The slowest legal single test takes about 12 s. A smaller value could make
        # recovery steal a submission from a worker that is still alive.
        if value < 20:
            raise ValueError("SUBMISSION_STALE_SECONDS must be at least 20")
        return value

    @field_validator("recovery_interval_seconds", "queued_grace_seconds")
    @classmethod
    def at_least_five_seconds(cls, value: int) -> int:
        if value < 5:
            raise ValueError("RECOVERY_INTERVAL_SECONDS and QUEUED_GRACE_SECONDS must be at least 5")
        return value

    @field_validator(
        "rate_limit_submissions_per_minute",
        "rate_limit_ai_per_minute",
        "rate_limit_ws_tickets_per_minute",
        "rate_limit_login_per_email_per_minute",
        "rate_limit_login_per_ip_per_minute",
    )
    @classmethod
    def sensible_rate_limit(cls, value: int) -> int:
        if not 1 <= value <= 1000:
            raise ValueError("Rate limits must be between 1 and 1000 per minute")
        return value

    @field_validator("ai_timeout_seconds")
    @classmethod
    def sensible_ai_timeout(cls, value: int) -> int:
        # Explanations are created before the "done" event, so a long timeout delays results.
        if not 1 <= value <= 60:
            raise ValueError("AI_TIMEOUT_SECONDS must be between 1 and 60")
        return value

    @field_validator("ai_min_confidence")
    @classmethod
    def sensible_confidence(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("AI_MIN_CONFIDENCE must be between 0 and 1")
        return value

    @field_validator("ai_max_output_tokens")
    @classmethod
    def sensible_output_budget(cls, value: int) -> int:
        if not 100 <= value <= 4000:
            raise ValueError("AI_MAX_OUTPUT_TOKENS must be between 100 and 4000")
        return value

    @field_validator("ai_base_url")
    @classmethod
    def safe_ai_base_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value:
            return value
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("AI_BASE_URL must be a full http(s) URL")
        if parsed.username or parsed.password:
            raise ValueError("AI_BASE_URL must not contain credentials")
        # Security: code and the API key must never travel over plain http across the internet.
        if parsed.scheme == "http" and parsed.hostname not in LOCAL_HOSTS:
            raise ValueError("AI_BASE_URL must use https unless it points to localhost")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings() #type: ignore 