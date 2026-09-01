from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Scholarship & College Directory API"
    api_v1_prefix: str = "/api/v1"

    # Database — override via DATABASE_URL env var in all deployments
    database_url: str = "postgresql://postgres:postgres@localhost:5432/scholarship_db"

    # JWT authentication
    secret_key: str = "change-this-secret-key-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    # Google Gemini — set GEMINI_API_KEY in .env; empty triggers template fallback
    gemini_api_key: str = ""

    # Ollama local LLM
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma3:4b"
    ollama_enabled: bool = True

    # CORS allowed origins
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:8000",
    ]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

