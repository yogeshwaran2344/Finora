from pathlib import Path
from functools import lru_cache
import os
import re
from urllib.parse import urlsplit
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator, model_validator
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(ROOT / ".env", ROOT / ".env.local"), extra="ignore",
                                      hide_input_in_errors=True)
    environment: str = "production"
    database_url: str
    database_tls_ca: str = ""
    database_tls_mode: str = ""
    encryption_key: str
    frontend_origins: str = "http://localhost:5173"
    cookie_secure: bool = True
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_from: str = "FINORA <no-reply@localhost>"
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    dev_mailbox_dir: str = ""
    app_public_url: str = "http://localhost:5173"
    openai_api_key: str = ""
    openai_model: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/v1/auth/google/callback"
    storage_dir: str = "./private_uploads"
    tesseract_cmd: str = ""
    web_static_dir: str = ""
    run_reminder_worker: bool = False
    brevo_api_key: str = ""
    vault_s3_endpoint: str = ""
    vault_s3_bucket: str = ""
    vault_s3_access_key: str = ""
    vault_s3_secret_key: str = ""
    vault_s3_region: str = "us-east-1"

    @model_validator(mode="before")
    @classmethod
    def render_public_url(cls, values):
        public_url = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
        if public_url:
            values.setdefault("app_public_url", public_url)
            values.setdefault("frontend_origins", public_url)
            values.setdefault("google_redirect_uri", public_url + "/api/v1/auth/google/callback")
        return values

    @field_validator("database_url", mode="before")
    @classmethod
    def async_database_url(cls, value):
        if isinstance(value, str):
            for prefix in ("postgresql://", "postgres://"):
                if value.startswith(prefix):
                    return "postgresql+asyncpg://" + value[len(prefix):]
        return value

    @model_validator(mode="after")
    def validate_security(self):
        Fernet(self.encryption_key.encode())
        if self.dev_mailbox_dir and self.environment != "development":
            raise ValueError("Development mailbox is only available in development")
        if bool(self.google_client_id.strip()) != bool(self.google_client_secret.strip()):
            raise ValueError("Set both GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET")
        if self.google_client_id and self.environment != "development":
            expected = self.app_public_url.rstrip("/") + "/api/v1/auth/google/callback"
            if self.google_redirect_uri != expected or not expected.startswith("https://"):
                raise ValueError("Google callback must match the public HTTPS API URL")
        if self.environment != "development" and not self.cookie_secure:
            raise ValueError("Secure cookies are required outside development")
        if self.database_tls_mode:
            host = urlsplit(self.database_url).hostname or ""
            if (self.database_tls_mode != "render-internal" or
                    os.environ.get("RENDER", "").lower() != "true" or
                    not re.fullmatch(r"dpg-[a-z0-9-]+", host)):
                raise ValueError("Render internal TLS requires a private Render Postgres hostname")
        if self.environment != "development" and not (self.database_tls_ca or self.database_tls_mode):
            raise ValueError("DATABASE_TLS_CA is required outside development")
        if self.environment != "development":
            if not self.app_public_url.startswith("https://") or not self.origins or any(
                    not origin.startswith("https://") for origin in self.origins):
                raise ValueError("HTTPS public URL and origins are required outside development")
            if not (self.smtp_starttls or self.brevo_api_key):
                raise ValueError("SMTP STARTTLS is required outside development")
        vault_values = (self.vault_s3_endpoint, self.vault_s3_bucket,
                        self.vault_s3_access_key, self.vault_s3_secret_key)
        if any(vault_values) and (not all(vault_values) or not self.vault_s3_endpoint.startswith("https://")):
            raise ValueError("Remote vault requires an HTTPS endpoint, bucket and credentials")
        return self

    @property
    def origins(self):
        return [s.strip().rstrip("/") for s in self.frontend_origins.split(",") if s.strip()]

    @property
    def storage_path(self):
        if self.vault_s3_endpoint:
            from app.services.object_storage import ObjectStorage
            return ObjectStorage(self)
        return (ROOT / self.storage_dir).resolve()

@lru_cache
def get_settings():
    return Settings()
