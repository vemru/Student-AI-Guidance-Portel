from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Scholarship & College Directory API"
    api_v1_prefix: str = "/api/v1"

    # In Docker this is injected by docker-compose (host "db").
    # Locally it falls back to your local PostgreSQL instance.
    database_url: str = "postgresql://postgres:i-love-modiji@localhost:5432/scholarship_db"

    # --- Security / JWT ---
    secret_key: str = "change-this-secret-key-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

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
