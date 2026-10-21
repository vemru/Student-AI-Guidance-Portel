from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Scholarship & College Directory API"
    api_v1_prefix: str = "/api/v1"

    # In Docker this is injected by docker-compose (host "db").
    # Locally it is loaded from .env. Fail closed: no default fallback.
    database_url: str

    # --- Security / JWT ---
    # Fail closed: must be provided, at least 32 characters, and not a placeholder.
    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("DATABASE_URL must be provided and non-empty")
        return v.strip()

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("SECRET_KEY must be provided and non-empty")
        stripped = v.strip()
        if len(stripped) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters long")
        if stripped.startswith("replace-"):
            raise ValueError("SECRET_KEY must not be a placeholder starting with 'replace-'")
        return stripped

    # --- AI Guidance (Google Gemini) ---
    gemini_api_key: str = ""  # Set in .env; empty = template fallback

    # --- Local LLM (Ollama) ---
    ollama_base_url: str = "http://localhost:11434"  # Ollama server URL
    ollama_model: str = "gemma3:4b"                  # Model to use (gemma3:4b, qwen3:4b, etc.)
    ollama_enabled: bool = True                      # Set False to skip Ollama

    # --- OpenRouter Embeddings ---
    openrouter_api_key: str = ""
    embed_model: str = "nvidia/llama-nemotron-embed-vl-1b-v2:free"
    embed_dim: int = 1024
    embed_enabled: bool = True
    embed_timeout: float = 30.0

    # --- CORS ---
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
