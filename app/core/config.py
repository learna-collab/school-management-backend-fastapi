from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-backed application settings.

    Pool values are per worker process. Size them together with the number of
    Uvicorn workers and the PostgreSQL connection limit (see README).
    """

    database_url: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    smtp_user: str
    cloudinary_cloud_name: str
    cloudinary_api_key: str
    cloudinary_api_secret: str
    smtp_password: str
    domain: str
    frontend_url: str
    secret_key: str
    PAYSTACK_SECRET_KEY: str
    openai_api_key: str | None = None
    openai_model: str = "gpt-4.1-mini"

    # SQLAlchemy async connection-pool controls. These defaults suit a small
    # production deployment; tune per worker for the database's connection cap.
    db_pool_size: int = Field(default=5, ge=1, le=100)
    db_max_overflow: int = Field(default=10, ge=0, le=200)
    db_pool_timeout_seconds: int = Field(default=30, ge=1, le=300)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60, le=86400)
    db_sql_echo: bool = False

    # Compress larger JSON/API responses to reduce bandwidth. Small responses
    # are left untouched to avoid spending CPU on negligible payloads.
    api_gzip_minimum_size: int = Field(default=1024, ge=0, le=1_000_000)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )


settings = Settings()
