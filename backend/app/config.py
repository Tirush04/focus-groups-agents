from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: SecretStr  # required: app refuses to start without it
    model: str = "claude-opus-5-5"
    budget_usd: float = 3.0  # hard cap per study
    db_url: str = "sqlite:///./focus.db"
    app_token: SecretStr | None = None  # set when exposed beyond localhost
    cors_origins: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
