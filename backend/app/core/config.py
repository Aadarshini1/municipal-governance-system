"""
app/core/config.py

Central, typed application configuration. All environment-dependent values
come from here — never read os.environ directly elsewhere in the codebase.
This is what makes dev/staging/prod behave identically except for this file's
inputs (the .env file each environment supplies).
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, RedisDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App ---
    app_name: str = "Smart Municipal Governance API"
    environment: Literal["development", "staging", "production"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    # --- Database ---
    database_url: PostgresDsn = Field(..., description="postgresql+asyncpg://user:pass@host:5432/db")
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # --- Redis ---
    redis_url: RedisDsn = Field(..., description="redis://host:6379/0")

    # --- Security / JWT ---
    jwt_secret_key: str = Field(..., min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 14

    # --- Object Storage (S3-compatible / MinIO) ---
    object_storage_endpoint: str
    object_storage_bucket: str = "municipal-complaints"
    object_storage_access_key: str
    object_storage_secret_key: str
    object_storage_use_ssl: bool = True

    # --- Rate limiting ---
    rate_limit_default: str = "100/minute"
    rate_limit_auth: str = "10/minute"

    # --- CORS ---
    cors_allowed_origins: list[str] = ["http://localhost:5173"]

    # --- AI inference service ---
    ai_service_base_url: str = "http://ai-service:8100"
    ai_service_timeout_seconds: float = 8.0

    # --- OSM / GIS ---
    nominatim_base_url: str = "http://nominatim:8080"
    overpass_base_url: str = "http://overpass:8081/api/interpreter"


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance — env is read once per process, not per request."""
    return Settings()
