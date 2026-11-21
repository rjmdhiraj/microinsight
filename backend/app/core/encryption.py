"""Secret encryption module for alert destination configs using AES-256-GCM.

Security guarantees:
1. AES-256-GCM with unique 96-bit (12-byte) random nonce per encryption.
2. Authenticated Additional Data (AAD) binds both `org_id` and `destination_id`.
   Tampering with tenant or destination IDs immediately invalidates ciphertext.
3. Key ID stored with each ciphertext (`kid$nonce_b64$ciphertext_tag_b64`) enabling
   zero-downtime key rotation across historical credentials.
4. Production startup check: fails fast if ALERT_ENCRYPTION_KEY is missing or invalid in production.
5. Strict masking: decrypted secrets are never logged or returned by API endpoints.
"""

import base64
import json
import logging
import os
from typing import Any, Dict, Optional, Tuple
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag

from app.config import settings, is_deployed_environment

logger = logging.getLogger("microinsight.core.encryption")

FALLBACK_DEV_KEY = b"microinsight_dev_alert_key_32b_!"


def _normalize_key(raw_val: str | bytes) -> bytes:
    """Converts hex, base64, or raw 32-byte string to 32 bytes."""
    if isinstance(raw_val, bytes):
        if len(raw_val) == 32:
            return raw_val
        raise ValueError(f"Encryption key must be exactly 32 bytes, got {len(raw_val)}")

    raw_val = raw_val.strip()
    # Try hex (64 chars)
    if len(raw_val) == 64:
        try:
            return bytes.fromhex(raw_val)
        except ValueError:
            pass

    # Try base64
    try:
        decoded = base64.b64decode(raw_val)
        if len(decoded) == 32:
            return decoded
    except Exception:
        pass

    # Try utf-8 encoded 32 bytes
    encoded = raw_val.encode("utf-8")
    if len(encoded) == 32:
        return encoded

    raise ValueError(f"Encryption key must resolve to exactly 32 bytes, got {len(encoded)} bytes")


def get_key_registry() -> Tuple[str, Dict[str, bytes]]:
    """
    Returns (primary_key_id, dict_of_all_keys).
    Supports key rotation via ALERT_ENCRYPTION_KEYS JSON mapping or single ALERT_ENCRYPTION_KEY.
    """
    keys: Dict[str, bytes] = {}
    primary_kid = settings.ALERT_PRIMARY_KEY_ID or "v1"

    # 1. Parse rotation dictionary if provided
    if settings.ALERT_ENCRYPTION_KEYS:
        try:
            parsed = json.loads(settings.ALERT_ENCRYPTION_KEYS)
            for kid, raw_k in parsed.items():
                keys[str(kid)] = _normalize_key(raw_k)
        except Exception as e:
            logger.error(f"Failed to parse ALERT_ENCRYPTION_KEYS: {e}")

    # 2. Add single key if provided
    if settings.ALERT_ENCRYPTION_KEY:
        try:
            single_key = _normalize_key(settings.ALERT_ENCRYPTION_KEY)
            keys.setdefault(primary_kid, single_key)
        except Exception as e:
            logger.error(f"Failed to normalize ALERT_ENCRYPTION_KEY: {e}")

    # 3. Development / Test fallback
    if not keys:
        if is_deployed_environment():
            raise RuntimeError("ALERT_ENCRYPTION_KEY is required and must be 32 bytes in production")
        keys[primary_kid] = FALLBACK_DEV_KEY

    if primary_kid not in keys:
        primary_kid = next(iter(keys.keys()))

    return primary_kid, keys


def verify_encryption_key_at_startup() -> None:
    """Invoked during application startup. Fails fast in deployed environments if key is missing or invalid."""
    if is_deployed_environment():
        primary_kid, keys = get_key_registry()
        if not keys or primary_kid not in keys:
            raise RuntimeError("ALERT_ENCRYPTION_KEY is missing or invalid in deployed environment")
        logger.info(f"Alert encryption initialized with primary key ID '{primary_kid}' in {settings.ENVIRONMENT}.")
    else:
        primary_kid, keys = get_key_registry()
        logger.debug(f"Alert encryption initialized with key ID '{primary_kid}'.")


def encrypt_destination_config(
    config: Dict[str, Any],
    org_id: str,
    destination_id: str,
    kid: Optional[str] = None
) -> str:
    """
    Encrypts destination configuration dictionary with AES-256-GCM.
    Binds org_id and destination_id as Authenticated Additional Data (AAD).
    Returns formatted ciphertext: 'kid$nonce_b64$ciphertext_b64'.
    """
    primary_kid, keys = get_key_registry()
    target_kid = kid or primary_kid
    if target_kid not in keys:
        raise ValueError(f"Key ID '{target_kid}' not found in encryption registry")

    key_bytes = keys[target_kid]
    aesgcm = AESGCM(key_bytes)

    # 96-bit cryptographically secure random nonce
    nonce = os.urandom(12)
    # AAD binds tenant and destination ID
    aad = f"{org_id}:{destination_id}".encode("utf-8")
    plaintext = json.dumps(config).encode("utf-8")

    ciphertext_and_tag = aesgcm.encrypt(nonce, plaintext, aad)

    nonce_b64 = base64.b64encode(nonce).decode("ascii")
    payload_b64 = base64.b64encode(ciphertext_and_tag).decode("ascii")

    return f"{target_kid}${nonce_b64}${payload_b64}"


def decrypt_destination_config(
    encrypted_str: str,
    org_id: str,
    destination_id: str
) -> Dict[str, Any]:
    """
    Decrypts ciphertext string with AES-256-GCM and verifies AAD (org_id + destination_id).
    Raises ValueError on tampering, mismatched tenant/destination, or corrupt key.
    """
    if not encrypted_str or "$" not in encrypted_str:
        raise ValueError("Invalid ciphertext format: missing key ID or nonce separator")

    parts = encrypted_str.split("$")
    if len(parts) != 3:
        raise ValueError("Invalid ciphertext structure: expected 'kid$nonce$payload'")

    kid, nonce_b64, payload_b64 = parts
    _, keys = get_key_registry()

    if kid not in keys:
        raise ValueError(f"Unknown key ID '{kid}' cannot be decrypted by current key registry")

    key_bytes = keys[kid]
    try:
        nonce = base64.b64decode(nonce_b64)
        ciphertext_and_tag = base64.b64decode(payload_b64)
    except Exception as e:
        raise ValueError(f"Corrupt base64 in ciphertext: {e}")

    aad = f"{org_id}:{destination_id}".encode("utf-8")
    aesgcm = AESGCM(key_bytes)

    try:
        plaintext = aesgcm.decrypt(nonce, ciphertext_and_tag, aad)
        return json.loads(plaintext.decode("utf-8"))
    except InvalidTag:
        raise ValueError("Decryption failed: authenticated data mismatch or tampered ciphertext")
    except Exception as e:
        raise ValueError(f"Decryption failed: {e}")


def mask_destination_config(destination_type: str, decrypted_config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Redacts sensitive secrets from destination configuration before returning in API responses.
    Never exposes plaintext webhook URLs with auth tokens or signing secrets.
    """
    masked = dict(decrypted_config or {})
    if destination_type == "slack":
        url = masked.get("webhook_url", "")
        if url and "hooks.slack.com/services/" in url:
            prefix = url.split("services/")[0] + "services/"
            masked["webhook_url"] = prefix + "T***/B***/****"
        elif url:
            masked["webhook_url"] = "https://hooks.slack.com/services/****"

    elif destination_type == "webhook":
        if "signing_secret" in masked:
            secret = str(masked.pop("signing_secret", ""))
            masked["has_signing_secret"] = bool(secret)
            if secret:
                prefix = secret[:6] if len(secret) >= 6 else "whsec_"
                masked["signing_secret_masked"] = f"{prefix}****"

    elif destination_type == "email":
        # Email recipients are verified org member emails; pass through as list
        if "recipients" in masked and isinstance(masked["recipients"], list):
            masked["recipients"] = [str(r) for r in masked["recipients"]]

    return masked
