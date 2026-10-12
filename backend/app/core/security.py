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
