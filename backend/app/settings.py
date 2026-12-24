"""Settings from environment variables. See .env.example."""

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

from app.engine.models import Limits

ENV_FILE = Path(__file__).parents[2] / ".env"

OWNER_ROLE = "phishguard_owner"
APP_ROLE = "phishguard_app"

_HOST = re.compile(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?")
_MIN_PASSWORD = 20


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PHISHGUARD_", env_file=ENV_FILE, extra="ignore")

    # Production serves other computers, through the HTTPS proxy of compose.production.yaml.
    # Development answers this computer only. Neither has a debug mode.
    environment: Literal["development", "production"] = "development"
    # The name or IP address people type to open PhishGuard. Needed in production.
    public_host: str = ""
    # False where the network keeps the worker away from the internet, so DKIM lookups cannot work.
    allow_lookups: bool = True

    port: int = Field(default=8000, ge=1, le=65535)
    max_upload_bytes: int = Field(default=25 * 1024 * 1024, ge=1)
    max_parts: int = Field(default=100, ge=1)
    max_depth: int = Field(default=10, ge=1)
    max_urls: int = Field(default=500, ge=1)
    analysis_timeout_seconds: float = Field(default=30, gt=0)
    max_concurrent_analyses: int = Field(default=2, ge=1, le=16)
    trusted_authserv_ids: frozenset[str] = frozenset()
    max_open_jobs_per_user: int = Field(default=20, ge=1)
    # Saved analyses are deleted after this many days.
    retention_days: int = Field(default=180, ge=1)

    db_host: str = "127.0.0.1"
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_name: str = "phishguard"
    # No defaults: `python -m app.cli setup` creates random ones.
    db_app_password: SecretStr = SecretStr("")
    db_owner_password: SecretStr = SecretStr("")

    # Encrypts the secrets of the second sign-in step. The setup command creates it. Losing or
    # changing it means that everyone has to set up their second step again.
    secret_key: SecretStr = SecretStr("")

    # Browsers treat 127.0.0.1 as secure, so this works without HTTPS on this computer.
    session_idle_minutes: int = Field(default=60, ge=1)
    session_max_hours: int = Field(default=12, ge=1)
    password_link_hours: int = Field(default=24, ge=1)
    login_window_minutes: int = Field(default=15, ge=1)
    login_max_per_account_and_ip: int = Field(default=5, ge=1)
    login_max_per_ip: int = Field(default=30, ge=1)

    @model_validator(mode="after")
    def _is_safe_for_production(self) -> Self:
        if not self.is_production:
            return self
        if not _HOST.fullmatch(self.public_host):
            raise ValueError(
                "PHISHGUARD_PUBLIC_HOST must be a lower-case host name or an IPv4 address, "
                "without https:// or a port."
            )
        app = self.db_app_password.get_secret_value()
        owner = self.db_owner_password.get_secret_value()
        # The web app never gets the owner password, so that one may be missing.
        if len(app) < _MIN_PASSWORD or (owner and len(owner) < _MIN_PASSWORD) or app == owner:
            raise ValueError(
                "The database passwords must be two different random values of at least "
                f"{_MIN_PASSWORD} characters. See docs/INSTALLATION.md."
            )
        return self

    def require_secret_key(self) -> None:
        """Only the web app needs the key, so only the web app checks it. The worker reads hostile
        emails and never gets it."""
        if self.is_production and len(self.secret_key.get_secret_value()) < _MIN_PASSWORD:
            raise ValueError(
                f"PHISHGUARD_SECRET_KEY must be a random value of at least {_MIN_PASSWORD} "
                "characters. See docs/INSTALLATION.md."
            )

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def public_url(self) -> str:
        if self.is_production:
            return f"https://{self.public_host}"
        return f"http://127.0.0.1:{self.port}"

    def database_url(self, *, owner: bool = False) -> URL:
        password = self.db_owner_password if owner else self.db_app_password
        if not password.get_secret_value():
            raise RuntimeError("No database password. Run: uv run python -m app.cli setup")
        return URL.create(
            "postgresql+psycopg",
            username=OWNER_ROLE if owner else APP_ROLE,
            password=password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )

    def limits(self) -> Limits:
        return Limits(max_parts=self.max_parts, max_depth=self.max_depth, max_urls=self.max_urls)

    def trusted_ids(self) -> frozenset[str]:
        return frozenset(i.strip().lower() for i in self.trusted_authserv_ids if i.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
