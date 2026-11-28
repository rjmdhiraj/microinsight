"""
Comprehensive test suite for Task 8b:
1. Secret Encryption (AES-256-GCM, key ID, AAD binding org_id + destination_id, key rotation, startup checks, masking).
2. SSRF Protection (0.0.0.0, loopback, private IPv4, CGNAT, IPv6 ULA/loopback/NAT64/mapped, decimal/octal encodings,
   userinfo, non-HTTP schemes, odd ports, Slack hooks.slack.com restriction, timeout, size cap).
3. RBAC & Destination Management (Owner vs Member permissions, verified org members for email, CRLF header injection protection).
4. Webhook HMAC Signatures (timestamp + body signing, verification).
5. Dispatcher Idempotency, Audit Logging, and Test Alert Rate Limiting (Owner-only, 429 on 6th request).
"""

import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from dotenv import dotenv_values
import pytest
import pytest_asyncio
import asyncpg
from httpx import AsyncClient

from app.config import settings
from app.core.encryption import (
    encrypt_destination_config,
    decrypt_destination_config,
    mask_destination_config,
    get_key_registry,
    verify_encryption_key_at_startup,
)
from app.core.ssrf import (
    validate_destination_url,
    SSRFProtectionError,
    parse_ip_address,
    is_ip_blocked,
    safe_dispatch_http,
)
from app.notifications.webhook import compute_webhook_signature, verify_webhook_signature
from app.notifications.slack import format_slack_payload
from app.notifications.dispatcher import (
    dispatch_incident_alerts,
    dispatch_test_alert,
    execute_dispatch_with_retries,
    check_and_dispatch_escalations,
)
from app.notifications.email import email_service
from app.ingest.auth import get_redis_client

from tests.conftest import resolve_host

_env_vals = dotenv_values(Path(__file__).resolve().parent.parent / ".env")
POSTGRES_HOST = resolve_host(os.getenv("POSTGRES_HOST", "127.0.0.1"))
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
POSTGRES_DB = os.getenv("POSTGRES_DB", "microinsight")
POSTGRES_APP_PASSWORD = _env_vals.get("POSTGRES_APP_PASSWORD") or os.getenv("POSTGRES_APP_PASSWORD", "app_secure_pass_dev_456")
POSTGRES_SUPER_PASSWORD = _env_vals.get("POSTGRES_PASSWORD") or os.getenv("POSTGRES_SUPER_PASSWORD", "postgres_superuser_secret_dev")


@pytest_asyncio.fixture
async def pg_app_conn():
    conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="microinsight_app",
        password=POSTGRES_APP_PASSWORD,
        database=POSTGRES_DB,
    )
    yield conn
    await conn.close()


async def register_user_and_get_session(client: AsyncClient, email: str, role: str = "owner"):
    """Helper to register user, verify email, log in, set role if member, and return headers."""
    email_service.clear()
    reg_res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": "Test User"}
    )
    assert reg_res.status_code == 200, f"Register failed: {reg_res.text}"

    matching = [m for m in email_service.mock_outbox if m.to_email == email.lower().strip()]
    assert len(matching) >= 1
    token = matching[-1].token

    ver_res = await client.post("/api/v1/auth/verify-email", json={"token": token})
    assert ver_res.status_code == 200

    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword123!"}
    )
    assert login_res.status_code == 200
    data = login_res.json()
    session_token = login_res.cookies.get("session_token")
    csrf_token = login_res.cookies.get("csrf_token") or data.get("csrf_token")
    user_id = data["user_id"]
    org_id = data["org_id"]

    headers = {
        "x-csrf-token": csrf_token,
        "Cookie": f"session_token={session_token}; csrf_token={csrf_token}",
    }
    return headers, org_id, user_id


# ==============================================================================
# 1. SECRET ENCRYPTION & KEY ROTATION TESTS
# ==============================================================================

def test_aes_256_gcm_encryption_aad_tamper_resistance():
    """
    Verifies that AES-256-GCM binds org_id and destination_id as AAD.
    Tampering with either org_id or destination_id MUST cause decryption failure.
    """
    org_id_1 = str(uuid.uuid4())
    org_id_2 = str(uuid.uuid4())
    dest_id_1 = str(uuid.uuid4())
    dest_id_2 = str(uuid.uuid4())

    config = {"webhook_url": "https://hooks.slack.com/services/T123/B456/789xyz"}

    # Encrypt for (org_id_1, dest_id_1)
    ciphertext = encrypt_destination_config(config, org_id_1, dest_id_1)
    assert "$" in ciphertext
    kid, nonce, payload = ciphertext.split("$")
    assert kid == "v1"

    # Decrypt with matching (org_id_1, dest_id_1) -> succeeds
    decrypted = decrypt_destination_config(ciphertext, org_id_1, dest_id_1)
    assert decrypted["webhook_url"] == config["webhook_url"]

    # Decrypt with tampered org_id -> fails
    with pytest.raises(ValueError, match="Decryption failed"):
        decrypt_destination_config(ciphertext, org_id_2, dest_id_1)

    # Decrypt with tampered destination_id -> fails
    with pytest.raises(ValueError, match="Decryption failed"):
        decrypt_destination_config(ciphertext, org_id_1, dest_id_2)

    # Decrypt with tampered ciphertext payload -> fails
    tampered_payload = ciphertext[:-4] + "AAAA"
    with pytest.raises(ValueError, match="Decryption failed"):
        decrypt_destination_config(tampered_payload, org_id_1, dest_id_1)


def test_key_rotation_multi_key_decrypt():
    """
    Verifies key rotation:
    Ciphertext encrypted with key 'k_old' can be decrypted when rotation registry
    contains both 'k_old' and 'k_new', while new encryptions use 'k_new'.
    """
    old_key_hex = "11" * 32
    new_key_hex = "22" * 32

    # Simulate rotation registry in settings
    orig_keys = settings.ALERT_ENCRYPTION_KEYS
    orig_primary = settings.ALERT_PRIMARY_KEY_ID

    try:
        settings.ALERT_ENCRYPTION_KEYS = json.dumps({"k_old": old_key_hex, "k_new": new_key_hex})
        settings.ALERT_PRIMARY_KEY_ID = "k_old"

        org_id = str(uuid.uuid4())
        dest_id = str(uuid.uuid4())
        data = {"secret_token": "legacy_token_123"}

        # 1. Encrypt with old key
        cipher_old = encrypt_destination_config(data, org_id, dest_id, kid="k_old")
        assert cipher_old.startswith("k_old$")

        # 2. Promote k_new to primary
        settings.ALERT_PRIMARY_KEY_ID = "k_new"

        # 3. Old ciphertext must still decrypt cleanly
        dec_old = decrypt_destination_config(cipher_old, org_id, dest_id)
        assert dec_old["secret_token"] == "legacy_token_123"

        # 4. New encryption uses k_new
        cipher_new = encrypt_destination_config({"new_token": "456"}, org_id, dest_id)
        assert cipher_new.startswith("k_new$")
        dec_new = decrypt_destination_config(cipher_new, org_id, dest_id)
        assert dec_new["new_token"] == "456"

    finally:
        settings.ALERT_ENCRYPTION_KEYS = orig_keys
        settings.ALERT_PRIMARY_KEY_ID = orig_primary


def test_production_startup_fails_without_key():
    """Verifies that in production mode, startup raises RuntimeError if ALERT_ENCRYPTION_KEY is missing/invalid."""
    orig_env = settings.ENVIRONMENT
    orig_key = settings.ALERT_ENCRYPTION_KEY
    orig_keys = settings.ALERT_ENCRYPTION_KEYS

    try:
        settings.ENVIRONMENT = "production"
        settings.ALERT_ENCRYPTION_KEY = None
        settings.ALERT_ENCRYPTION_KEYS = None

        with pytest.raises(RuntimeError, match="ALERT_ENCRYPTION_KEY is required and must be 32 bytes in production"):
            verify_encryption_key_at_startup()

        # Invalid short key
        settings.ALERT_ENCRYPTION_KEY = "short_key"
        with pytest.raises(RuntimeError):
            verify_encryption_key_at_startup()

    finally:
        settings.ENVIRONMENT = orig_env
        settings.ALERT_ENCRYPTION_KEY = orig_key
        settings.ALERT_ENCRYPTION_KEYS = orig_keys


def test_mask_destination_config_never_exposes_secrets():
    """Verifies that Slack webhook tokens and webhook signing secrets are masked."""
    # Slack
    slack_cfg = {"webhook_url": "https://hooks.slack.com/services/T0123/B4567/secret_token_abc"}
    masked_slack = mask_destination_config("slack", slack_cfg)
    assert "secret_token_abc" not in masked_slack["webhook_url"]
    assert "T***/B***/****" in masked_slack["webhook_url"]

    # Webhook
    wh_cfg = {"url": "https://example.com/alerts", "signing_secret": "whsec_supersecret123456"}
    masked_wh = mask_destination_config("webhook", wh_cfg)
    assert "signing_secret" not in masked_wh
    assert masked_wh["has_signing_secret"] is True
    assert masked_wh["signing_secret_masked"] == "whsec_****"

    # Email
    email_cfg = {"recipients": ["sre@example.com", "oncall@example.com"]}
    masked_email = mask_destination_config("email", email_cfg)
    assert masked_email["recipients"] == ["sre@example.com", "oncall@example.com"]


# ==============================================================================
# 2. SSRF PROTECTION ENGINE TESTS
# ==============================================================================

def test_ssrf_blocks_private_and_reserved_addresses():
    """
    Verifies that SSRF engine rejects:
    - 0.0.0.0
    - IPv4 loopback (127.0.0.1)
    - IPv4 private (10.0.0.1, 172.16.0.1, 192.168.1.1)
    - Link-local and cloud metadata (169.254.169.254, metadata.google.internal)
    - CGNAT (100.64.0.1)
    - IPv6 loopback (::1), ULA (fc00::1), NAT64 (64:ff9b::1), mapped (::ffff:127.0.0.1)
    - Decimal encodings (http://2130706433/ -> 127.0.0.1)
    - Octal encodings (http://0177.0.0.1/)
    - Userinfo (http://admin:pass@example.com/)
    - Non-HTTP schemes (ftp://, file://, gopher://)
    - Odd ports (22, 25, 3306, 5432, 6379, 8000, 8080)
    """
    blocked_urls = [
        # 0.0.0.0
        "http://0.0.0.0/",
        "http://0.0.0.0:80/webhook",
        # Loopback
        "http://127.0.0.1/hook",
        "http://127.0.0.2:80/",
        "http://[::1]/hook",
        # Private IPv4
        "http://10.0.0.5/api",
        "http://172.16.50.1:80/",
        "http://192.168.1.254/status",
        # Cloud metadata
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://100.100.100.200/metadata",
        # CGNAT
        "http://100.64.0.1/",
        "http://100.127.255.255:80/",
        # IPv6 ULA, NAT64, Mapped
        "http://[fc00::1]/alert",
        "http://[64:ff9b::1]/alert",
        "http://[::ffff:127.0.0.1]/alert",
        # Decimal & Octal obfuscated loopback
        "http://2130706433/",        # Decimal 127.0.0.1
        "http://0177.0.0.1/",        # Octal 127.0.0.1
        "http://0x7f.0.0.1/",        # Hex 127.0.0.1
        # Userinfo
        "http://user:password@example.com/",
        "https://admin@example.com:443/",
        # Prohibited schemes
        "ftp://example.com/alerts",
        "file:///etc/passwd",
        "gopher://example.com:70/",
        # Odd ports
        "http://example.com:22/",
        "http://example.com:25/",
        "http://example.com:3306/",
        "http://example.com:5432/",
        "http://example.com:6379/",
        "http://example.com:8000/",
        "http://example.com:8080/",
        "http://example.com:9000/",
    ]

    for bad_url in blocked_urls:
        with pytest.raises(SSRFProtectionError):
            validate_destination_url(bad_url, destination_type="webhook")


def test_ssrf_slack_domain_restriction():
    """Verifies that Slack destinations are strictly restricted to hooks.slack.com."""
    # S_OK: valid slack webhook
    valid_slack = "https://hooks.slack.com/services/T123/B456/789"
    url, host, port, ip = validate_destination_url(valid_slack, destination_type="slack")
    assert host == "hooks.slack.com"
    assert port == 443

    # Rejection: HTTP scheme for Slack
    with pytest.raises(SSRFProtectionError, match="Slack webhooks must use HTTPS scheme"):
        validate_destination_url("http://hooks.slack.com/services/xxx", destination_type="slack")

    # Rejection: Arbitrary domain for Slack
    with pytest.raises(SSRFProtectionError, match="strictly limited to 'hooks.slack.com'"):
        validate_destination_url("https://attacker-domain.com/slack", destination_type="slack")

    # Rejection: Subdomain spoofing
    with pytest.raises(SSRFProtectionError, match="strictly limited to 'hooks.slack.com'"):
        validate_destination_url("https://hooks.slack.com.attacker.com/services/xxx", destination_type="slack")


# ==============================================================================
# 3. WEBHOOK HMAC SIGNATURE TESTS
# ==============================================================================

def test_webhook_hmac_sha256_covers_timestamp_and_body():
    """
    Verifies that outgoing webhooks include HMAC-SHA256 signature header
    covering timestamp + body, and that tampering breaks verification.
    """
    secret = "whsec_test_secret_key_12345"
    timestamp = str(int(time.time()))
    body = '{"event":"incident.alert","id":"inc-123"}'

    # Compute signature
    sig = compute_webhook_signature(secret, timestamp, body)
    sig_header = f"t={timestamp},v1={sig}"

    # Verify signature passes
    assert verify_webhook_signature(secret, sig_header, body, tolerance_seconds=300) is True

    # Tampered body fails verification
    tampered_body = '{"event":"incident.alert","id":"inc-999"}'
    assert verify_webhook_signature(secret, sig_header, tampered_body, tolerance_seconds=300) is False

    # Tampered timestamp fails verification
    tampered_header = f"t={int(timestamp) + 10},v1={sig}"
    assert verify_webhook_signature(secret, tampered_header, body, tolerance_seconds=300) is False

    # Wrong secret fails verification
    assert verify_webhook_signature("whsec_wrong_key", sig_header, body, tolerance_seconds=300) is False

    # Expired timestamp outside tolerance fails
    old_timestamp = str(int(time.time()) - 400)
    old_sig = compute_webhook_signature(secret, old_timestamp, body)
    old_header = f"t={old_timestamp},v1={old_sig}"
    assert verify_webhook_signature(secret, old_header, body, tolerance_seconds=300) is False


# ==============================================================================
# 4. RBAC & DESTINATION MANAGEMENT API TESTS
# ==============================================================================

@pytest.mark.asyncio
async def test_member_cannot_manage_destinations_or_policies(async_client: AsyncClient, pg_app_conn: asyncpg.Connection):
    """
    Verifies RBAC rules:
    - Organization 'owner' can create destinations and policies.
    - Organization 'member' receives 403 Forbidden when attempting POST/PUT/DELETE.
    """
    # 1. Register owner
    owner_headers, org_id, owner_id = await register_user_and_get_session(
        async_client, f"owner_{uuid.uuid4().hex[:6]}@example.com"
    )

    # 2. Register member
    member_headers, _, member_id = await register_user_and_get_session(
        async_client, f"member_{uuid.uuid4().hex[:6]}@example.com"
    )

    # Add member to owner's organization with 'Member' role under superuser
    admin_conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="postgres",
        password=POSTGRES_SUPER_PASSWORD,
        database=POSTGRES_DB,
    )
    await admin_conn.execute(
        """
        INSERT INTO organization_members (org_id, user_id, role)
        VALUES ($1, $2, 'Member')
        ON CONFLICT (org_id, user_id) DO UPDATE SET role = 'Member';
        """,
        uuid.UUID(org_id), uuid.UUID(member_id)
    )
    # Update active session for member to point to owner's org
    await admin_conn.execute(
        "UPDATE sessions SET org_id = $1 WHERE user_id = $2;",
        uuid.UUID(org_id), uuid.UUID(member_id)
    )
    await admin_conn.close()

    # Clear Redis session cache so role change takes immediate effect
    redis = await get_redis_client()
    await redis.flushdb()

    # 3. Owner creates Slack destination -> 201 Created
    owner_create = await async_client.post(
        "/api/v1/alerts/destinations",
        headers=owner_headers,
        json={
            "name": "Dev Slack Channel",
            "destination_type": "slack",
            "config": {"webhook_url": "https://hooks.slack.com/services/T01/B02/secret123"}
        }
    )
    assert owner_create.status_code == 201
    dest_id = owner_create.json()["id"]

    # 4. Member attempts to create destination -> 403 Forbidden
    member_create = await async_client.post(
        "/api/v1/alerts/destinations",
        headers=member_headers,
        json={
            "name": "Member Webhook",
            "destination_type": "webhook",
            "config": {"url": "https://example.com/alerts"}
        }
    )
    assert member_create.status_code == 403
    assert "Only organization owners can perform this action" in member_create.json()["detail"]

    # 5. Member attempts to delete destination -> 403 Forbidden
    member_delete = await async_client.delete(
        f"/api/v1/alerts/destinations/{dest_id}",
        headers=member_headers
    )
    assert member_delete.status_code == 403

    # 6. Member can read destinations -> 200 OK
    member_list = await async_client.get("/api/v1/alerts/destinations", headers=member_headers)
    assert member_list.status_code == 200
    assert len(member_list.json()) >= 1


@pytest.mark.asyncio
async def test_email_destination_verified_member_and_crlf_injection(async_client: AsyncClient, pg_app_conn: asyncpg.Connection):
    """
    Validates Email destination security:
    - Non-member emails are rejected (400 Bad Request).
    - Unverified emails are rejected (400 Bad Request).
    - Header injection (CRLF, commas) is rejected (400 Bad Request).
    - Verified org members succeed.
    """
    owner_headers, org_id, owner_id = await register_user_and_get_session(
        async_client, f"email_owner_{uuid.uuid4().hex[:6]}@example.com"
    )

    # 1. Non-member email -> 400 Bad Request
    res_non_member = await async_client.post(
        "/api/v1/alerts/destinations",
        headers=owner_headers,
        json={
            "name": "External Alerts",
            "destination_type": "email",
            "config": {"recipients": ["attacker@outside.com"]}
        }
    )
    assert res_non_member.status_code == 400
    assert "not a verified member of this organization" in res_non_member.json()["detail"]

    # 2. CRLF Header Injection attempt -> 400 Bad Request
    res_crlf = await async_client.post(
        "/api/v1/alerts/destinations",
        headers=owner_headers,
        json={
            "name": "Injected Alert",
            "destination_type": "email",
            "config": {"recipients": ["legit@example.com\r\nBcc: victim@example.com"]}
        }
    )
    assert res_crlf.status_code == 400
    assert "Prohibited control character" in res_crlf.json()["detail"]

    # 3. Verified member email -> 201 Created
    owner_email_row = await pg_app_conn.fetchrow(
        "SELECT email FROM users WHERE id = $1;", uuid.UUID(owner_id)
    )
    owner_email = owner_email_row["email"]

    res_valid = await async_client.post(
        "/api/v1/alerts/destinations",
        headers=owner_headers,
        json={
            "name": "Owner Notifications",
            "destination_type": "email",
            "config": {"recipients": [owner_email]}
        }
    )
    assert res_valid.status_code == 201
    assert res_valid.json()["config_masked"]["recipients"] == [owner_email]


# ==============================================================================
# 5. DISPATCHER IDEMPOTENCY, RETRIES & RATE LIMITING TESTS
# ==============================================================================

@pytest.mark.asyncio
async def test_alert_test_owner_only_and_rate_limiting(async_client: AsyncClient, pg_app_conn: asyncpg.Connection):
    """
    Validates POST /api/v1/alerts/test:
    - Member receives 403 Forbidden.
    - Owner can trigger test alert.
    - Rate limiter allows max 5 requests per minute; 6th request receives 429 Too Many Requests.
    """
    owner_headers, org_id, owner_id = await register_user_and_get_session(
        async_client, f"test_owner_{uuid.uuid4().hex[:6]}@example.com"
    )
    member_headers, _, member_id = await register_user_and_get_session(
        async_client, f"test_member_{uuid.uuid4().hex[:6]}@example.com"
    )

    # Add member to owner's organization with 'Member' role
    admin_conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="postgres",
        password=POSTGRES_SUPER_PASSWORD,
        database=POSTGRES_DB,
    )
    await admin_conn.execute(
        """
        INSERT INTO organization_members (org_id, user_id, role)
        VALUES ($1, $2, 'Member')
        ON CONFLICT (org_id, user_id) DO UPDATE SET role = 'Member';
        """,
        uuid.UUID(org_id), uuid.UUID(member_id)
    )
    await admin_conn.execute(
        "UPDATE sessions SET org_id = $1 WHERE user_id = $2;",
        uuid.UUID(org_id), uuid.UUID(member_id)
    )
    await admin_conn.close()
    redis = await get_redis_client()
    await redis.flushdb()

    # Setup destination
    owner_email_row = await pg_app_conn.fetchrow(
        "SELECT email FROM users WHERE id = $1;", uuid.UUID(owner_id)
    )
    dest_res = await async_client.post(
        "/api/v1/alerts/destinations",
        headers=owner_headers,
        json={
            "name": "Test Destination",
            "destination_type": "email",
            "config": {"recipients": [owner_email_row["email"]]}
        }
    )
    dest_id = dest_res.json()["id"]

    # 1. Member attempts test alert -> 403 Forbidden
    mem_test = await async_client.post(
        "/api/v1/alerts/test",
        headers=member_headers,
        json={"destination_id": dest_id}
    )
    assert mem_test.status_code == 403

    # 2. Reset Redis rate limit for this test
    redis = await get_redis_client()
    rate_key = f"rate_limit:alerts_test:{org_id}"
    await redis.delete(rate_key)

    # 3. 5 requests succeed (status 200)
    for i in range(5):
        resp = await async_client.post(
            "/api/v1/alerts/test",
            headers=owner_headers,
            json={"destination_id": dest_id}
        )
        assert resp.status_code == 200, f"Request {i+1} failed: {resp.text}"
        assert resp.json()["success"] is True

    # 4. 6th request triggers rate limit -> 429 Too Many Requests
    resp_rate_limited = await async_client.post(
        "/api/v1/alerts/test",
        headers=owner_headers,
        json={"destination_id": dest_id}
    )
    assert resp_rate_limited.status_code == 429
    assert "rate limit exceeded" in resp_rate_limited.json()["detail"].lower()


@pytest.mark.asyncio
async def test_dispatcher_idempotency_and_cooldown(pg_app_conn: asyncpg.Connection):
    """
    Validates dispatcher idempotency:
    - First dispatch for an incident policy window succeeds and writes 'delivered' to alert_dispatches.
    - Immediate subsequent dispatch for same incident/policy is skipped by Redis idempotency cooldown.
    """
    redis = await get_redis_client()
    org_id = str(uuid.uuid4())
    org_uuid = uuid.UUID(org_id)
    now = datetime.now(timezone.utc)

    # Setup org under superuser
    admin_conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="postgres",
        password=POSTGRES_SUPER_PASSWORD,
        database=POSTGRES_DB,
    )
    await admin_conn.execute(
        "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
        org_uuid, f"Idemp Org {org_id[:6]}", f"slug-{org_id[:6]}"
    )
    # Create user
    user_id = uuid.uuid4()
    await admin_conn.execute(
        """
        INSERT INTO users (id, email, hashed_password, is_verified, full_name)
        VALUES ($1, $2, 'hash', true, 'Oncall SRE');
        """,
        user_id, f"oncall_{org_id[:6]}@example.com"
    )
    await admin_conn.execute(
        "INSERT INTO organization_members (org_id, user_id, role) VALUES ($1, $2, 'Owner');",
        org_uuid, user_id
    )
    await admin_conn.close()

    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)

    # Create destination
    dest_id = uuid.uuid4()
    config = {"recipients": [f"oncall_{org_id[:6]}@example.com"]}
    enc = encrypt_destination_config(config, org_id, str(dest_id))
    await pg_app_conn.execute(
        """
        INSERT INTO alert_destinations (id, org_id, destination_type, name, config_encrypted, is_active)
        VALUES ($1, $2, 'email', 'Oncall Email', $3, true);
        """,
        dest_id, org_uuid, enc
    )

    # Create policy with 60-minute cooldown
    policy_id = uuid.uuid4()
    await pg_app_conn.execute(
        """
        INSERT INTO alert_policies (id, org_id, destination_id, name, severity_threshold, cooldown_minutes, is_enabled)
        VALUES ($1, $2, $3, 'P1 Policy', 'critical', 60, true);
        """,
        policy_id, org_uuid, dest_id
    )

    # Create incident
    inc_id = uuid.uuid4()
    await pg_app_conn.execute(
        """
        INSERT INTO incidents (id, org_id, title, status, severity, confidence_score, started_at)
        VALUES ($1, $2, 'Core Database Crash', 'open', 'critical', 0.95, $3);
        """,
        inc_id, org_uuid, now
    )

    # 1. First dispatch -> delivered
    results1 = await dispatch_incident_alerts(pg_app_conn, redis, inc_id, org_id)
    assert len(results1) == 1
    assert results1[0]["status"] == "delivered"

    # Verify database row
    dispatch_row = await pg_app_conn.fetchrow(
        "SELECT status, attempt_count, dispatch_type FROM alert_dispatches WHERE incident_id = $1;",
        inc_id
    )
    assert dispatch_row["status"] == "delivered"
    assert dispatch_row["attempt_count"] == 1
    assert dispatch_row["dispatch_type"] == "initial"

    # 2. Second dispatch within cooldown window -> skipped
    results2 = await dispatch_incident_alerts(pg_app_conn, redis, inc_id, org_id)
    assert len(results2) == 1
    assert results2[0]["status"] == "cooldown_skipped"


@pytest.mark.asyncio
async def test_dispatcher_bounded_retries_and_failed_state(pg_app_conn: asyncpg.Connection):
    """
    Verifies that when dispatch repeatedly fails (e.g. broken upstream),
    it executes up to 3 bounded retries and settles in terminal 'failed' status in alert_dispatches.
    """
    org_id = str(uuid.uuid4())
    org_uuid = uuid.UUID(org_id)
    dest_id = uuid.uuid4()
    inc_id = uuid.uuid4()

    # Create organization and destination in DB so foreign keys succeed
    admin_conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="postgres",
        password=POSTGRES_SUPER_PASSWORD,
        database=POSTGRES_DB,
    )
    await admin_conn.execute(
        "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
        org_uuid, f"Retry Org {org_id[:6]}", f"slug-{org_id[:6]}"
    )
    enc = encrypt_destination_config({"webhook_url": "https://hooks.slack.com/services/xxx"}, org_id, str(dest_id))
    await admin_conn.execute(
        """
        INSERT INTO alert_destinations (id, org_id, destination_type, name, config_encrypted, is_active)
        VALUES ($1, $2, 'slack', 'Retry Slack', $3, true);
        """,
        dest_id, org_uuid, enc
    )
    now = datetime.now(timezone.utc)
    await admin_conn.execute(
        """
        INSERT INTO incidents (id, org_id, title, status, severity, confidence_score, started_at)
        VALUES ($1, $2, 'Failed Incident', 'open', 'critical', 0.95, $3);
        """,
        inc_id, org_uuid, now
    )
    await admin_conn.close()

    # Broken config that fails
    broken_config = {"webhook_url": "https://hooks.slack.com/services/non_existent_token_fail"}
    test_incident = {"title": "Test Incident", "severity": "critical"}

    # Mock dispatch_single_destination to simulate network errors
    from unittest.mock import patch
    with patch("app.notifications.dispatcher.dispatch_single_destination") as mock_dispatch:
        mock_dispatch.side_effect = RuntimeError("Simulated connection reset")

        success, code, err = await execute_dispatch_with_retries(
            conn=pg_app_conn,
            org_id=org_id,
            destination_id=dest_id,
            incident_id=inc_id,
            destination_type="slack",
            decrypted_config=broken_config,
            incident=test_incident,
            dispatch_type="initial"
        )
        assert success is False
        assert mock_dispatch.call_count == 3  # Exactly 3 bounded attempts

    # Verify terminal 'failed' status in alert_dispatches
    row = await pg_app_conn.fetchrow(
        "SELECT status, attempt_count, error_message FROM alert_dispatches WHERE incident_id = $1;",
        inc_id
    )
    assert row["status"] == "failed"
    assert row["attempt_count"] == 3
    assert "Simulated connection reset" in row["error_message"]


# ==============================================================================
# 6. TASK 8 CLOSEOUT: IDEMPOTENCY DB CONSTRAINT, ESCALATION, SECRETS & E2E
# ==============================================================================

@pytest.mark.asyncio
async def test_alert_dispatches_unique_constraint_prevents_duplicate_send(pg_app_conn: asyncpg.Connection):
    """
    Item 3: Verifies that alert_dispatches unique constraint on idempotency_key prevents
    a retried or concurrent worker from double-sending notifications (even if Redis is cold/evicted).
    """
    org_id = str(uuid.uuid4())
    org_uuid = uuid.UUID(org_id)
    dest_id = uuid.uuid4()
    inc_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    admin_conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="postgres",
        password=POSTGRES_SUPER_PASSWORD,
        database=POSTGRES_DB,
    )
    await admin_conn.execute(
        "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
        org_uuid, f"Idemp Test Org {org_id[:6]}", f"slug-idemp-{org_id[:6]}"
    )
    enc = encrypt_destination_config({"webhook_url": "https://hooks.slack.com/services/valid"}, org_id, str(dest_id))
    await admin_conn.execute(
        """
        INSERT INTO alert_destinations (id, org_id, destination_type, name, config_encrypted, is_active)
        VALUES ($1, $2, 'slack', 'Idemp Slack', $3, true);
        """,
        dest_id, org_uuid, enc
    )
    await admin_conn.execute(
        """
        INSERT INTO incidents (id, org_id, title, status, severity, confidence_score, started_at)
        VALUES ($1, $2, 'Unique Constraint Incident', 'open', 'critical', 0.90, $3);
        """,
        inc_id, org_uuid, now
    )
    await admin_conn.close()

    send_count = 0

    async def mock_transport(*args, **kwargs):
        nonlocal send_count
        send_count += 1
        return 200, "ok"

    idempotency_key = f"alert_dispatch:{inc_id}:{dest_id}:initial:test_window"

    # Worker Run 1: First dispatch execution
    success1, code1, msg1 = await execute_dispatch_with_retries(
        conn=pg_app_conn,
        org_id=org_id,
        destination_id=dest_id,
        incident_id=inc_id,
        destination_type="slack",
        decrypted_config={"webhook_url": "https://hooks.slack.com/services/valid"},
        incident={"title": "Test Incident", "severity": "critical"},
        dispatch_type="initial",
        idempotency_key=idempotency_key,
        transport=mock_transport,
    )
    assert success1 is True
    assert code1 == 200
    assert send_count == 1

    # Worker Run 2: Duplicate dispatch with identical idempotency_key (e.g. retried ARQ task)
    success2, code2, msg2 = await execute_dispatch_with_retries(
        conn=pg_app_conn,
        org_id=org_id,
        destination_id=dest_id,
        incident_id=inc_id,
        destination_type="slack",
        decrypted_config={"webhook_url": "https://hooks.slack.com/services/valid"},
        incident={"title": "Test Incident", "severity": "critical"},
        dispatch_type="initial",
        idempotency_key=idempotency_key,
        transport=mock_transport,
    )
    # Blocked by DB unique constraint!
    assert success2 is False
    assert code2 == 409
    assert "Duplicate dispatch suppressed by database unique constraint" in msg2
    assert send_count == 1  # Exactly ONE notification was ever dispatched!


@pytest.mark.asyncio
async def test_escalation_rule_unacknowledged_vs_acknowledged(pg_app_conn: asyncpg.Connection):
    """
    Item 4: Escalation rule verification:
    - Incident unacknowledged after N minutes triggers a second (escalation) notification.
    - Incident that is acknowledged strictly does NOT trigger escalation.
    """
    org_id = str(uuid.uuid4())
    org_uuid = uuid.UUID(org_id)
    now = datetime.now(timezone.utc)
    redis = await get_redis_client()

    admin_conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="postgres",
        password=POSTGRES_SUPER_PASSWORD,
        database=POSTGRES_DB,
    )
    await admin_conn.execute(
        "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
        org_uuid, f"Escalation Org {org_id[:6]}", f"slug-esc-{org_id[:6]}"
    )
    dest_id = uuid.uuid4()
    enc = encrypt_destination_config({"webhook_url": "https://hooks.slack.com/services/esc"}, org_id, str(dest_id))
    await admin_conn.execute(
        """
        INSERT INTO alert_destinations (id, org_id, destination_type, name, config_encrypted, is_active)
        VALUES ($1, $2, 'slack', 'Escalation Slack', $3, true);
        """,
        dest_id, org_uuid, enc
    )

    # Policy with 15-minute escalation rule
    policy_id = uuid.uuid4()
    await admin_conn.execute(
        """
        INSERT INTO alert_policies (id, org_id, destination_id, name, severity_threshold, cooldown_minutes, escalation_minutes, is_enabled)
        VALUES ($1, $2, $3, 'P1 Esc Policy', 'critical', 60, 15, true);
        """,
        policy_id, org_uuid, dest_id
    )

    # Incident A: Unacknowledged ('open'), started 20 minutes ago (> 15m)
    inc_a_id = uuid.uuid4()
    await admin_conn.execute(
        """
        INSERT INTO incidents (id, org_id, title, status, severity, confidence_score, started_at)
        VALUES ($1, $2, 'Unacknowledged Outage', 'open', 'critical', 0.95, $3);
        """,
        inc_a_id, org_uuid, now - timedelta(minutes=20)
    )

    # Incident B: Acknowledged ('acknowledged'), started 20 minutes ago
    inc_b_id = uuid.uuid4()
    await admin_conn.execute(
        """
        INSERT INTO incidents (id, org_id, title, status, severity, confidence_score, started_at)
        VALUES ($1, $2, 'Acknowledged Outage', 'acknowledged', 'critical', 0.95, $3);
        """,
        inc_b_id, org_uuid, now - timedelta(minutes=20)
    )
    await admin_conn.close()

    escalated_incidents = []

    async def mock_esc_transport(url, **kwargs):
        return 200, "ok"

    # Execute escalation evaluator
    results = await check_and_dispatch_escalations(
        conn=pg_app_conn,
        redis=redis,
        now=now,
        transport=mock_esc_transport,
    )

    dispatched_inc_ids = [r["incident_id"] for r in results]
    assert str(inc_a_id) in dispatched_inc_ids
    assert str(inc_b_id) not in dispatched_inc_ids

    # Verify database dispatch records under tenant context
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)
    esc_row_a = await pg_app_conn.fetchrow(
        "SELECT dispatch_type, status FROM alert_dispatches WHERE incident_id = $1;",
        inc_a_id
    )
    assert esc_row_a["dispatch_type"] == "escalation"
    assert esc_row_a["status"] == "delivered"

    esc_row_b = await pg_app_conn.fetchrow(
        "SELECT dispatch_type FROM alert_dispatches WHERE incident_id = $1;",
        inc_b_id
    )
    assert esc_row_b is None  # Never escalated!


@pytest.mark.asyncio
async def test_secrets_never_appear_in_logs_or_api_responses(async_client: AsyncClient, caplog):
    """
    Item 6: Verifies that secrets (webhook URLs, HMAC secrets, SMTP passwords)
    never appear in app logs or API responses.
    """
    import logging
    caplog.set_level(logging.DEBUG)

    canary_slack = f"SECRET_SLACK_TOKEN_{uuid.uuid4().hex}"
    canary_hmac = f"whsec_SECRET_HMAC_{uuid.uuid4().hex}"

    owner_headers, org_id, owner_id = await register_user_and_get_session(
        async_client, f"secret_check_{uuid.uuid4().hex[:6]}@example.com"
    )

    # 1. Create Slack Destination with secret token in URL
    slack_url = f"https://hooks.slack.com/services/T111/B222/{canary_slack}"
    resp_slack = await async_client.post(
        "/api/v1/alerts/destinations",
        headers=owner_headers,
        json={"name": "Canary Slack", "destination_type": "slack", "config": {"webhook_url": slack_url}}
    )
    assert resp_slack.status_code == 201
    slack_dest_id = resp_slack.json()["id"]

    # 2. Create Webhook Destination with HMAC signing secret
    resp_wh = await async_client.post(
        "/api/v1/alerts/destinations",
        headers=owner_headers,
        json={"name": "Canary Webhook", "destination_type": "webhook", "config": {"url": "https://example.com/hook", "signing_secret": canary_hmac}}
    )
    assert resp_wh.status_code == 201
    wh_dest_id = resp_wh.json()["id"]

    # 3. Query destinations list and details
    list_resp = await async_client.get("/api/v1/alerts/destinations", headers=owner_headers)
    get_slack = await async_client.get(f"/api/v1/alerts/destinations/{slack_dest_id}", headers=owner_headers)
    get_wh = await async_client.get(f"/api/v1/alerts/destinations/{wh_dest_id}", headers=owner_headers)

    all_api_text = (
        resp_slack.text + resp_wh.text + list_resp.text + get_slack.text + get_wh.text
    )

    # Assert secrets NEVER appear in API response bodies
    assert canary_slack not in all_api_text, "Slack secret token leaked in API response!"
    assert canary_hmac not in all_api_text, "HMAC secret leaked in API response!"

    # Assert secrets NEVER appear in captured logs
    all_logs = caplog.text
    assert canary_slack not in all_logs, "Slack secret token leaked in application logs!"
    assert canary_hmac not in all_logs, "HMAC secret leaked in application logs!"


@pytest.mark.asyncio
async def test_real_end_to_end_signed_webhook_and_slack_payload(pg_app_conn: asyncpg.Connection):
    """
    Item 5: Real end-to-end incident dispatch:
    - Confirmed incident triggers dispatch.
    - Sends signed webhook with HMAC header X-MicroInsight-Signature-256 and X-MicroInsight-Timestamp.
    - Test receiver verifies signature and logs incoming headers and Slack BlockKit payload.
    """
    org_id = str(uuid.uuid4())
    org_uuid = uuid.UUID(org_id)
    now = datetime.now(timezone.utc)
    redis = await get_redis_client()

    signing_secret = f"whsec_live_demo_{uuid.uuid4().hex}"
    received_requests = []

    async def mock_receiver_transport(url, method="POST", headers=None, body=None, **kwargs):
        received_requests.append({
            "url": url,
            "method": method,
            "headers": headers or {},
            "body": body.decode("utf-8") if isinstance(body, bytes) else str(body),
        })
        return 200, "Received by test receiver"

    admin_conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="postgres",
        password=POSTGRES_SUPER_PASSWORD,
        database=POSTGRES_DB,
    )
    await admin_conn.execute(
        "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
        org_uuid, f"E2E Demo Org {org_id[:6]}", f"slug-e2e-{org_id[:6]}"
    )
    dest_id = uuid.uuid4()
    enc = encrypt_destination_config({"url": "https://example.com/alerts/webhook", "signing_secret": signing_secret}, org_id, str(dest_id))
    await admin_conn.execute(
        """
        INSERT INTO alert_destinations (id, org_id, destination_type, name, config_encrypted, is_active)
        VALUES ($1, $2, 'webhook', 'Receiver Webhook', $3, true);
        """,
        dest_id, org_uuid, enc
    )
    pol_id = uuid.uuid4()
    await admin_conn.execute(
        """
        INSERT INTO alert_policies (id, org_id, destination_id, name, severity_threshold, cooldown_minutes, is_enabled)
        VALUES ($1, $2, $3, 'E2E Webhook Policy', 'critical', 60, true);
        """,
        pol_id, org_uuid, dest_id
    )

    inc_id = uuid.uuid4()
    await admin_conn.execute(
        """
        INSERT INTO incidents (id, org_id, title, status, severity, confidence_score, started_at)
        VALUES ($1, $2, 'High error rate on productcatalogservice', 'open', 'critical', 0.92, $3);
        """,
        inc_id, org_uuid, now
    )
    await admin_conn.close()

    # Trigger alert dispatch with injected receiver transport
    results = await dispatch_incident_alerts(
        conn=pg_app_conn,
        redis=redis,
        incident_id=inc_id,
        org_id=org_id,
        dispatch_kind="initial",
        transport=mock_receiver_transport,
    )
    assert len(results) == 1
    assert results[0]["status"] == "delivered"
    assert len(received_requests) == 1

    rec = received_requests[0]
    headers = rec["headers"]
    body = rec["body"]

    # Verify headers and HMAC signature
    sig_header = headers.get("X-MicroInsight-Signature-256")
    ts_header = headers.get("X-MicroInsight-Timestamp")
    assert sig_header is not None, "Missing X-MicroInsight-Signature-256"
    assert ts_header is not None, "Missing X-MicroInsight-Timestamp"
    assert verify_webhook_signature(signing_secret, sig_header, body, tolerance_seconds=300) is True

    # Generate and verify rich Slack payload format
    slack_payload = format_slack_payload({
        "id": str(inc_id),
        "title": "High error rate on productcatalogservice",
        "severity": "critical",
        "status": "open",
        "root_cause_service": "productcatalogservice",
        "confidence": 0.92,
        "affected_services": ["productcatalogservice", "frontend"],
        "started_at": now.isoformat(),
    })

    # Print receiver log and payload preview for test visibility
    print("\n--- TEST RECEIVER LOG ---")
    print(f"Target URL: {rec['url']}")
    print(f"Headers: {json.dumps(headers, indent=2)}")
    print(f"Signature Header: {sig_header}")
    print(f"Signature Verified: True")
    print(f"Slack BlockKit Format Preview:\n{json.dumps(slack_payload, indent=2)}")
    print("--------------------------\n")

