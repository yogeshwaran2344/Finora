from cryptography.fernet import Fernet
import pytest
from pydantic import ValidationError

from app.config import Settings


def test_render_private_database_and_public_origin(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://finora-example.onrender.com")
    for key in ("APP_PUBLIC_URL", "FRONTEND_ORIGINS", "GOOGLE_REDIRECT_URI"):
        monkeypatch.delenv(key, raising=False)
    settings = Settings(_env_file=None, environment="production",
        database_url="postgresql://synthetic:synthetic@dpg-example-a/finora",
        database_tls_mode="render-internal", encryption_key=Fernet.generate_key().decode(),
        smtp_starttls=True, cookie_secure=True)
    assert settings.database_url.startswith("postgresql+asyncpg://")
    assert settings.origins == ["https://finora-example.onrender.com"]
    assert settings.app_public_url == settings.origins[0]
    assert settings.google_redirect_uri == settings.app_public_url + "/api/v1/auth/google/callback"


@pytest.mark.parametrize("host,render", [("example.com", "true"), ("dpg-example-a", "false")])
def test_render_self_signed_mode_rejects_other_connections(monkeypatch, host, render):
    monkeypatch.setenv("RENDER", render)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="development", database_url=f"postgresql://user:pass@{host}/db",
                 database_tls_mode="render-internal", encryption_key=Fernet.generate_key().decode())
