import hashlib
import secrets
import argon2
from argon2 import Type

# Argon2id password hasher with pinned secure parameters
_ph = argon2.PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    type=Type.ID
)


def hash_password(password: str) -> str:
    """Hashes a plaintext password using Argon2id."""
    return _ph.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    """Verifies a plaintext password against an Argon2id hash."""
    try:
        return _ph.verify(hashed_password, password)
    except (argon2.exceptions.VerifyMismatchError, argon2.exceptions.InvalidHashError):
        return False


def generate_token(length: int = 32) -> str:
    """Generates a cryptographically secure random urlsafe token."""
    return secrets.token_urlsafe(length)


def hash_token(token: str) -> str:
    """Computes standard hex-encoded SHA-256 hash of a token."""
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


INSECURE_DEFAULT_PASSWORDS = {
    "postgres",
    "password",
    "admin",
    "postgres_secure_pass_dev_123",
    "postgres_superuser_secret_dev",
    "migrator_secure_pass_dev_789",
    "migrator_secure_pass_dev_123",
    "app_secure_pass_dev_456",
    "redis_auth_secret_dev_xyz",
    "admin_secure_pass_dev_123",
    "ch_admin_secret_dev_789",
    "app_secure_pass_dev_789",
    "ch_app_secret_dev_def",
    "ingest_secure_pass_dev_456",
    "ch_ingest_secret_dev_abc",
    "worker_secure_pass_dev_101",
    "ch_worker_secret_dev_ghi",
    "default-insecure-secret-key-change-in-production",
    "dev-secret-key-32-chars-minimum-microinsight-jwt",
    "change-this-to-a-secure-random-secret-key-min-32-chars",
    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
    "demo_webhook_signing_secret_12345",
}


def verify_deployed_passwords(settings) -> None:
    """Verifies that no default development passwords or secrets are used in deployed environments."""
    passwords_to_check = {
        "POSTGRES_PASSWORD": getattr(settings, "POSTGRES_PASSWORD", None),
        "REDIS_PASSWORD": getattr(settings, "REDIS_PASSWORD", None),
        "CLICKHOUSE_PASSWORD": getattr(settings, "CLICKHOUSE_PASSWORD", None),
        "CLICKHOUSE_ADMIN_PASSWORD": getattr(settings, "CLICKHOUSE_ADMIN_PASSWORD", None),
        "CLICKHOUSE_INGEST_PASSWORD": getattr(settings, "CLICKHOUSE_INGEST_PASSWORD", None),
        "SECRET_KEY": getattr(settings, "SECRET_KEY", None),
        "ALERT_ENCRYPTION_KEY": getattr(settings, "ALERT_ENCRYPTION_KEY", None),
    }
    for var_name, value in passwords_to_check.items():
        if value and value in INSECURE_DEFAULT_PASSWORDS:
            raise RuntimeError(
                f"Refusing to boot in deployed environment: default/insecure value detected for {var_name}."
            )


async def verify_clickhouse_default_user_disabled(settings) -> None:
    """Verifies that the ClickHouse default user is disabled or requires authentication."""
    import httpx
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(
                f"http://{settings.CLICKHOUSE_HOST}:{settings.CLICKHOUSE_PORT}/?query=SELECT+1"
            )
            if resp.status_code == 200 and resp.text.strip() == "1":
                raise RuntimeError(
                    "Refusing to boot in deployed environment: ClickHouse default user is enabled without authentication."
                )
    except httpx.RequestError:
        # If network error or unreachable, readiness probe handles connectivity
        pass

