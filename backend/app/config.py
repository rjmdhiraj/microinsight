from typing import Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ALLOWED_ENVIRONMENTS = ("production", "staging", "development", "test")
DEPLOYED_ENVIRONMENTS = ("production", "staging")


def is_deployed_environment() -> bool:
    """Returns True if running in a deployed environment (production or staging)."""
    return settings.ENVIRONMENT in DEPLOYED_ENVIRONMENTS


class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "info"

    @field_validator("ENVIRONMENT")
    @classmethod
    def validate_environment(cls, v: str) -> str:
        norm = v.strip().lower()
        if norm not in ALLOWED_ENVIRONMENTS:
            raise ValueError(
                f"Invalid ENVIRONMENT '{v}'. Allowed environments are: {', '.join(ALLOWED_ENVIRONMENTS)}"
            )
        return norm

    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000
    SECRET_KEY: str = "default-insecure-secret-key-change-in-production"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    POSTGRES_USER: str = "microinsight_app"
    POSTGRES_PASSWORD: str = "app_secure_pass_dev_456"
    POSTGRES_DB: str = "microinsight"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    DATABASE_URL: str = "postgresql+asyncpg://microinsight_app:app_secure_pass_dev_456@localhost:5432/microinsight"

    CLICKHOUSE_HOST: str = "localhost"
    CLICKHOUSE_PORT: int = 8123
    CLICKHOUSE_USER: str = "microinsight_app"
    CLICKHOUSE_PASSWORD: str = "ch_app_secret_dev_def"
    CLICKHOUSE_INGEST_USER: str = "microinsight_ingest"
    CLICKHOUSE_INGEST_PASSWORD: str = "ch_ingest_secret_dev_abc"
    CLICKHOUSE_WORKER_USER: str = "microinsight_worker"
    CLICKHOUSE_WORKER_PASSWORD: str = "ch_worker_secret_dev_ghi"
    CLICKHOUSE_DB: str = "microinsight_telemetry"

    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = "redis_auth_secret_dev_xyz"
    REDIS_URL: str = "redis://:redis_auth_secret_dev_xyz@localhost:6379/0"

    # Ingest Gateway limits & thresholds
    INGEST_RATE_LIMIT_RPS: int = 1000
    RING_BUFFER_MAX_ITEMS: int = 5000
    RING_BUFFER_MAX_BYTES: int = 64 * 1024 * 1024
    RING_BUFFER_FLUSH_INTERVAL_SECONDS: float = 2.0

    MOCK_INFRA_IN_TEST: bool = False

    # Alert Secret Encryption (AES-256-GCM)
    ALERT_ENCRYPTION_KEY: Optional[str] = None
    ALERT_ENCRYPTION_KEYS: Optional[str] = None
    ALERT_PRIMARY_KEY_ID: str = "v1"

    # Email / SMTP Configuration
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_FROM: str = "alerts@microinsight.io"
    SMTP_USE_TLS: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
