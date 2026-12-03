"""Application settings, loaded from environment variables (and `.env` in development)."""

from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEV_SECRET_KEY = "dev-insecure-secret-key-change-me"  # noqa: S105 - rejected outside dev/test


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


def normalize_database_url(url: str) -> str:
    """Force the psycopg 3 driver.

    Hosted providers (Neon, Render, Heroku-style) hand out `postgres://` or
    `postgresql://` URLs; SQLAlchemy needs the explicit driver name.
    """
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "IIA Uganda Management System API"
    environment: Environment = Environment.DEVELOPMENT
    debug: bool = False
    timezone: str = "Africa/Kampala"

    # --- Database -----------------------------------------------------------
    database_url: str = "postgresql+psycopg://localhost:5432/iia_dev"
    # Serverless hosts (e.g. Vercel functions) must not keep a local pool open;
    # Neon's pooler does the pooling instead.
    db_use_null_pool: bool = False
    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    db_echo: bool = False

    # --- HTTP ---------------------------------------------------------------
    api_prefix: str = "/api/v1"
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    # Public URL of the web app, used for links in emails.
    web_base_url: str = "http://localhost:3000"
    # Paths exempt from the CSRF header check (e.g. payment gateway webhooks).
    csrf_exempt_paths: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # --- Security -----------------------------------------------------------
    # Used to encrypt secrets at rest (e.g. MFA seeds). Must be long and random
    # outside development: `python -c "import secrets; print(secrets.token_urlsafe(48))"`
    secret_key: SecretStr = SecretStr(DEV_SECRET_KEY)
    session_cookie_name: str = "iia_session"
    # None = secure cookies everywhere except development/test.
    session_cookie_secure: bool | None = None
    session_absolute_hours: int = Field(default=12, ge=1)
    session_idle_minutes: int = Field(default=60, ge=5)
    require_staff_mfa: bool = True
    mfa_issuer: str = "IIA Uganda"
    login_max_failures: int = Field(default=5, ge=1)
    login_lockout_minutes: int = Field(default=15, ge=1)
    password_min_length: int = Field(default=12, ge=8)
    invite_token_hours: int = Field(default=72, ge=1)
    password_reset_token_minutes: int = Field(default=60, ge=5)

    # --- Email --------------------------------------------------------------
    # console = only written to the server log (nothing is delivered).
    # firestore = handed to the Firebase "Trigger Email" extension.
    email_backend: Literal["console", "smtp", "firestore", "memory"] = "console"
    email_from: str = "IIA Uganda <no-reply@iia-uganda.local>"
    email_reply_to: str | None = None
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_use_tls: bool = False
    # Firebase: the service account key (the whole JSON file as one value) and the
    # collection the Trigger Email extension watches.
    firebase_service_account_json: SecretStr | None = None
    firestore_mail_collection: str = "mail"

    # --- SMS ----------------------------------------------------------------
    # console = only written to the server log. Afro SMS is added once API access is granted.
    sms_backend: Literal["console", "memory"] = "console"
    sms_sender_id: str = "IIA-UGANDA"
    sms_default_country_code: str = "256"

    # --- Message delivery ---------------------------------------------------
    # The API process sends queued messages and runs the daily jobs in a
    # background thread. None = on everywhere except tests.
    background_worker: bool | None = None
    outbox_poll_seconds: float = Field(default=10, gt=0)
    outbox_max_attempts: int = Field(default=8, ge=1)

    @field_validator("database_url")
    @classmethod
    def _normalize_db_url(cls, value: str) -> str:
        return normalize_database_url(value)

    @field_validator("cors_origins", "csrf_exempt_paths", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def _check_production_secrets(self) -> Self:
        if self.environment in {Environment.STAGING, Environment.PRODUCTION}:
            key = self.secret_key.get_secret_value()
            if key == DEV_SECRET_KEY or len(key) < 32:
                raise ValueError("SECRET_KEY must be set to a random value of 32+ characters")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION

    @property
    def background_worker_enabled(self) -> bool:
        if self.background_worker is not None:
            return self.background_worker
        return self.environment is not Environment.TEST

    @property
    def cookie_secure(self) -> bool:
        if self.session_cookie_secure is not None:
            return self.session_cookie_secure
        return self.environment not in {Environment.DEVELOPMENT, Environment.TEST}


@lru_cache
def get_settings() -> Settings:
    return Settings()
