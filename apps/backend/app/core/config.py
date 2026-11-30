"""Application settings, read from environment variables / ``apps/backend/.env``.

Every runtime knob lives here. Nothing secret is hard-coded: secrets default to empty
strings and ``validate_production`` refuses to start a production app without them.
"""

from __future__ import annotations

import json
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class AppEnv(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


def _split_csv(value: object) -> object:
    """Accept either a JSON array (``["a","b"]``) or a comma-separated string (``a,b``)."""
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("["):
            parsed = json.loads(stripped)
            if not isinstance(parsed, list):
                raise ValueError("expected a JSON array")
            return [str(item).strip() for item in parsed if str(item).strip()]
        return [item.strip() for item in stripped.split(",") if item.strip()]
    return value


CsvList = Annotated[list[str], NoDecode]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- App -------------------------------------------------------------------------
    app_name: str = "Smart School"
    app_env: AppEnv = AppEnv.DEVELOPMENT
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    # Public base URL of this backend, used to build absolute signed download URLs.
    app_base_url: str = "http://localhost:8000"
    # General-purpose signing key (signed file URLs, etc.).
    secret_key: SecretStr = SecretStr("")

    # --- Security / JWT --------------------------------------------------------------
    jwt_secret_key: SecretStr = SecretStr("")
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    jwt_issuer: str = "smartschool-api"
    jwt_audience: str = "smartschool-web"
    access_token_expire_minutes: int = Field(default=15, ge=1, le=120)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=90)
    password_reset_token_expire_minutes: int = Field(default=60, ge=5, le=1440)
    password_min_length: int = Field(default=8, ge=8, le=128)
    signed_url_expire_seconds: int = Field(default=300, ge=10, le=86400)

    # --- Database --------------------------------------------------------------------
    database_url: str = (
        "postgresql+asyncpg://smartschool:smartschool_dev@localhost:55439/smartschool"
    )
    test_database_url: str = (
        "postgresql+asyncpg://smartschool:smartschool_dev@localhost:55439/test_be_foundation"
    )
    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    db_echo: bool = False

    # --- Redis / jobs ----------------------------------------------------------------
    redis_url: str = "redis://localhost:56379/0"
    # "arq" enqueues to Redis for the worker; "inline" runs jobs in-process (tests, tiny dev).
    task_queue_backend: Literal["arq", "inline"] = "arq"

    # --- CORS / frontend -------------------------------------------------------------
    cors_origins: CsvList = ["http://localhost:3000"]
    frontend_url: str = "http://localhost:3000"

    # --- Cookies ---------------------------------------------------------------------
    refresh_cookie_name: str = "refresh_token"
    refresh_cookie_path: str = "/api/v1/auth"
    cookie_secure: bool = True
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str | None = None

    # --- Email (SMTP) ----------------------------------------------------------------
    email_backend: Literal["smtp", "console"] = "smtp"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_use_tls: bool = False  # implicit TLS (port 465)
    smtp_start_tls: bool = False  # STARTTLS (port 587)
    smtp_timeout_seconds: int = 30
    email_from_address: str = "no-reply@smartschool.local"
    email_from_name: str = "Smart School"

    # --- SMS -------------------------------------------------------------------------
    sms_provider: Literal["console", "twilio"] = "console"
    twilio_account_sid: str = ""
    twilio_auth_token: SecretStr = SecretStr("")
    twilio_from_number: str = ""
    twilio_messaging_service_sid: str = ""

    # --- Storage ---------------------------------------------------------------------
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_root: Path = BACKEND_DIR / "storage" / "uploads"
    s3_bucket: str = ""
    s3_region: str = ""
    s3_endpoint_url: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: SecretStr = SecretStr("")
    s3_prefix: str = "uploads/"
    upload_max_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    upload_image_max_bytes: int = Field(default=5 * 1024 * 1024, ge=1024)

    # --- Payments --------------------------------------------------------------------
    payment_mode: Literal["test", "live"] = "test"
    stripe_secret_key: SecretStr = SecretStr("")
    stripe_publishable_key: str = ""
    stripe_webhook_secret: SecretStr = SecretStr("")
    razorpay_key_id: str = ""
    razorpay_key_secret: SecretStr = SecretStr("")
    razorpay_webhook_secret: SecretStr = SecretStr("")
    paypal_client_id: str = ""
    paypal_client_secret: SecretStr = SecretStr("")
    paypal_webhook_id: str = ""

    # --- Rate limits -----------------------------------------------------------------
    rate_limit_enabled: bool = True
    login_max_attempts: int = Field(default=5, ge=1)
    login_lockout_seconds: int = Field(default=900, ge=10)
    login_ip_max_per_minute: int = Field(default=30, ge=1)
    password_reset_max_per_hour: int = Field(default=5, ge=1)

    # --- First superadmin (seeds) ----------------------------------------------------
    first_superadmin_username: str = "superadmin"
    first_superadmin_email: str = "admin@example.com"
    first_superadmin_password: SecretStr = SecretStr("")
    first_superadmin_full_name: str = "Super Admin"

    # --- Logging ---------------------------------------------------------------------
    log_level: str = "INFO"
    log_format: Literal["json", "console"] = "console"

    # --- Locale defaults (seeded into school settings) -------------------------------
    default_school_name: str = "Smart School"
    default_timezone: str = "UTC"
    default_locale: str = "en"
    default_currency_code: str = "USD"
    default_currency_symbol: str = "$"
    default_date_format: str = "YYYY-MM-DD"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors(cls, value: object) -> object:
        return _split_csv(value)

    @field_validator("storage_local_root", mode="after")
    @classmethod
    def _absolute_root(cls, value: Path) -> Path:
        return value if value.is_absolute() else BACKEND_DIR / value

    @field_validator("cookie_domain", mode="before")
    @classmethod
    def _empty_domain(cls, value: object) -> object:
        return value or None

    @model_validator(mode="after")
    def _validate_secrets(self) -> Settings:
        if self.app_env is AppEnv.PRODUCTION:
            self.validate_production()
        return self

    def validate_production(self) -> None:
        problems: list[str] = []
        for name in ("secret_key", "jwt_secret_key"):
            value: SecretStr = getattr(self, name)
            if len(value.get_secret_value()) < 32:
                problems.append(f"{name.upper()} must be at least 32 characters")
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true in production")
        if self.debug:
            problems.append("DEBUG must be false in production")
        if problems:
            raise ValueError("; ".join(problems))

    # --- Convenience -----------------------------------------------------------------
    @property
    def is_production(self) -> bool:
        return self.app_env is AppEnv.PRODUCTION

    @property
    def is_test(self) -> bool:
        return self.app_env is AppEnv.TEST

    @property
    def jwt_secret(self) -> str:
        secret = self.jwt_secret_key.get_secret_value()
        if not secret:
            raise RuntimeError("JWT_SECRET_KEY is not configured")
        return secret

    @property
    def signing_secret(self) -> bytes:
        secret = self.secret_key.get_secret_value()
        if not secret:
            raise RuntimeError("SECRET_KEY is not configured")
        return secret.encode()


@lru_cache
def get_settings() -> Settings:
    return Settings()
