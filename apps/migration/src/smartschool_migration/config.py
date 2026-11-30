"""Settings of the migration tool, read from the environment / ``apps/migration/.env``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIGRATION_DIR = Path(__file__).resolve().parents[2]


class MigrationSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=MIGRATION_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # mysql+pymysql://user:password@host:port/database (read-only access is enough)
    legacy_mysql_url: SecretStr = SecretStr("")
    # postgresql+asyncpg://user:password@host:port/database (the rewrite's database)
    target_database_url: SecretStr = SecretStr("")
    # IANA name. Legacy stores naive local dates/times; they are interpreted in this zone.
    # Empty = use the legacy sch_settings.timezone.
    school_timezone: str = ""
    batch_size: int = Field(default=500, ge=1, le=20000)
    # Where `migrate report` writes its files (relative paths: against apps/migration).
    report_dir: Path = Path("reports")

    @field_validator("school_timezone")
    @classmethod
    def _valid_tz(cls, value: str) -> str:
        value = value.strip()
        if value:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ValueError(f"Unknown timezone: {value}") from exc
        return value

    def resolved_report_dir(self) -> Path:
        path = self.report_dir
        return path if path.is_absolute() else MIGRATION_DIR / path


@lru_cache
def get_settings() -> MigrationSettings:
    return MigrationSettings()
