import os
import secrets

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_database_url() -> str:
    if os.getenv("VERCEL"):
        return "sqlite:////tmp/task_assistant.db"
    return "sqlite:///./task_assistant.db"


class Settings(BaseSettings):
    database_url: str = _default_database_url()
    cors_origins: str = "http://localhost:5173"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str | None = None

    auth_secret_key: str = ""
    auth_token_ttl_minutes: int = 480
    seed_demo_users: bool = True

    agent_max_hops: int = 5
    agent_timeout_seconds: float = 15.0
    agent_max_retries: int = 3
    agent_max_input_chars: int = 2000
    agent_max_output_chars: int = 4000

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("auth_secret_key", mode="after")
    @classmethod
    def ensure_non_empty_auth_secret(cls, value: str) -> str:
        # Never allow an empty env var (e.g. AUTH_SECRET_KEY="" in Compose) to produce an empty HMAC key.
        cleaned = value.strip()
        return cleaned if cleaned else secrets.token_urlsafe(32)


settings = Settings()
