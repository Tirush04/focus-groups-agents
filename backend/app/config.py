from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_MODELS = {"anthropic": "claude-opus-5-5", "gemini": "gemini-3.5-flash-lite"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    provider: Literal["anthropic", "gemini"] = "anthropic"
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None  # free key: https://aistudio.google.com/api-keys
    model: str | None = None  # defaults per provider (DEFAULT_MODELS)
    budget_usd: float = 3.0  # hard cap per study
    db_url: str = f"sqlite:///{(BACKEND_DIR / 'focus.db').as_posix()}"
    app_token: SecretStr | None = None  # set when exposed beyond localhost
    cors_origins: list[str] = ["http://localhost:5173"]

    @field_validator("app_token")
    @classmethod
    def token_is_strong(cls, v: SecretStr | None) -> SecretStr | None:
        # An empty APP_TOKEN would silently disable auth; a short one is guessable.
        if v is not None and len(v.get_secret_value()) < 16:
            raise ValueError("APP_TOKEN must be at least 16 characters (or unset to disable auth)")
        return v

    @property
    def server_key(self) -> str | None:
        """The server's own model key. None = a shared server, where every visitor brings their own."""
        key = self.gemini_api_key if self.provider == "gemini" else self.anthropic_api_key
        return (key.get_secret_value().strip() or None) if key else None

    @model_validator(mode="after")
    def default_model(self) -> "Settings":
        self.model = self.model or DEFAULT_MODELS[self.provider]
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
