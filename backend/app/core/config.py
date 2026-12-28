from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./task_assistant.db"
    cors_origins: str = "http://localhost:5173"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str | None = None

    agent_max_hops: int = 5
    agent_timeout_seconds: float = 15.0
    agent_max_retries: int = 3
    agent_max_input_chars: int = 2000
    agent_max_output_chars: int = 4000

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
