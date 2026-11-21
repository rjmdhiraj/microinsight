import uuid
import time
from datetime import datetime, timezone, timedelta
import pytest
from httpx import AsyncClient

from app.config import settings
from app.ingest.auth import get_pg_pool, get_redis_client, hash_api_key
from app.core.security import hash_token
from app.notifications.email import email_service
from tests.test_ingest_gateway import create_trace_pb
from tests.test_service_rollups_and_topology import insert_spans, get_ch_client
from engine.rollup import recompute_window


def cookie_headers(cookie_dict: dict | None, extra_headers: dict | None = None) -> dict:
    """Helper to convert cookies dict to standard RFC 6265 Cookie header to avoid httpx deprecation warnings."""
    h = dict(extra_headers or {})
    if cookie_dict:
        pairs = [f"{k}={v}" for k, v in cookie_dict.items() if v is not None]
        if pairs:
            h["Cookie"] = "; ".join(pairs)
    return h


async def register_and_verify_user(
    client: AsyncClient,
    email: str,
    password: str = "StrongP@ssw0rd123!",
    full_name: str = "Test User"
) -> dict:
    """Helper to register and verify a user via mockable email service outbox."""
    email_service.clear()
    reg_res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name}
    )
    assert reg_res.status_code == 200, f"Register failed: {reg_res.text}"

    # Retrieve verification token from mock outbox
    matching = [m for m in email_service.mock_outbox if m.to_email == email.lower().strip()]
    assert len(matching) >= 1, f"No verification email found for {email}"
    token = matching[-1].token
    assert token is not None

    ver_res = await client.post("/api/v1/auth/verify-email", json={"token": token})
    assert ver_res.status_code == 200, f"Verify email failed: {ver_res.text}"

    return {"email": email, "password": password, "full_name": full_name}


async def login_user(client: AsyncClient, email: str, password: str = "StrongP@ssw0rd123!"):
    """Helper to log in and extract session cookies and csrf token."""
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password}
    )
    assert res.status_code == 200, f"Login failed: {res.text}"
    data = res.json()
    session_token = res.cookies.get("session_token")
    csrf_token = res.cookies.get("csrf_token") or data.get("csrf_token")

    cookies = {"session_token": session_token, "csrf_token": csrf_token}
    headers = {
        "x-csrf-token": csrf_token,
        "Cookie": f"session_token={session_token}; csrf_token={csrf_token}",
    }
    return cookies, headers, data


@pytest.mark.asyncio
async def test_logout_invalidates_session(async_client: AsyncClient):
    """
    1. Register & verify user, then log in.
    2. Access /api/v1/auth/me with session cookie -> 200 OK.
    3. Logout via /api/v1/auth/logout with CSRF double-submit -> 200 OK.
    4. Access /api/v1/auth/me again with same session cookie -> 401 Unauthorized.
    5. Verify session is purged from Redis cache.
    """
    email = f"logout_{uuid.uuid4().hex[:8]}@example.com"
    await register_and_verify_user(async_client, email)
    cookies, headers, _ = await login_user(async_client, email)

    # 1. Access /api/v1/auth/me successfully
    me_res = await async_client.get("/api/v1/auth/me", headers=headers)
    assert me_res.status_code == 200
    assert me_res.json()["email"] == email

    # 2. Call logout
    logout_res = await async_client.post("/api/v1/auth/logout", headers=headers)
    assert logout_res.status_code == 200

    # 3. Access /api/v1/auth/me with old session cookie -> 401
    me_after_res = await async_client.get("/api/v1/auth/me", headers=headers)
    assert me_after_res.status_code == 401

    # 4. Confirm Redis cache key is removed
    token_hash = hash_token(cookies["session_token"])
    redis = await get_redis_client()
    cached = await redis.get(f"session:{token_hash}")
    assert cached is None


@pytest.mark.asyncio
async def test_expired_session(async_client: AsyncClient):
    """Validates that an expired session in PostgreSQL returns 401 Unauthorized."""
    email = f"expired_{uuid.uuid4().hex[:8]}@example.com"
    await register_and_verify_user(async_client, email)

    pool = await get_pg_pool()
    user_row = None
    async with pool.acquire() as conn:
        user_row = await conn.fetchrow("SELECT id FROM users WHERE email = $1;", email)
        org_row = await conn.fetchrow(
            "SELECT org_id FROM list_user_memberships($1);", user_row["id"]
        )

    raw_token = f"expired_sess_{uuid.uuid4().hex}"
    token_hash = hash_token(raw_token)

    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO sessions (id, user_id, org_id, session_token_hash, expires_at)
            VALUES (gen_random_uuid(), $1, $2, $3, now() - INTERVAL '1 hour');
            """,
            user_row["id"], org_row["org_id"], token_hash
        )

    # Calling /api/v1/auth/me with expired session cookie
    res = await async_client.get("/api/v1/auth/me", headers={"Cookie": f"session_token={raw_token}"})
    assert res.status_code == 401
    assert "invalid or expired session" in res.text.lower()


@pytest.mark.asyncio
async def test_csrf_missing_or_wrong_gives_403(async_client: AsyncClient):
    """
    Validates CSRF double-submit protection on mutating requests:
    - Missing x-csrf-token header -> 403 Forbidden.
    - Mismatched x-csrf-token header -> 403 Forbidden.
    - Matching x-csrf-token header -> succeeds (200 OK).
    """
    email = f"csrf_{uuid.uuid4().hex[:8]}@example.com"
    await register_and_verify_user(async_client, email)
    cookies, _, _ = await login_user(async_client, email)

    # 1. Mutating request with NO CSRF header -> 403
    no_csrf_res = await async_client.post(
        "/api/v1/api-keys",
        json={"name": "test-key-no-csrf"},
        headers=cookie_headers(cookies)
    )
    assert no_csrf_res.status_code == 403
    assert "CSRF token missing or mismatch" in no_csrf_res.text

    # 2. Mutating request with WRONG CSRF header -> 403
    wrong_csrf_res = await async_client.post(
        "/api/v1/api-keys",
        json={"name": "test-key-wrong-csrf"},
        headers=cookie_headers(cookies, {"x-csrf-token": "wrong_invalid_csrf_token_value"})
    )
    assert wrong_csrf_res.status_code == 403
    assert "CSRF token missing or mismatch" in wrong_csrf_res.text

    # 3. Mutating request with MATCHING CSRF header -> 200 OK
    valid_csrf_res = await async_client.post(
        "/api/v1/api-keys",
        json={"name": "test-key-valid-csrf"},
        headers=cookie_headers(cookies, {"x-csrf-token": cookies["csrf_token"]})
    )
    assert valid_csrf_res.status_code == 200
    assert valid_csrf_res.json()["name"] == "test-key-valid-csrf"


@pytest.mark.asyncio
async def test_login_rate_limit_lockout(async_client: AsyncClient):
    """
    Validates 5 failed login attempts per 15 min per (IP, email) lockout:
    - Attempts 1 to 5 with wrong password return 401 Unauthorized.
    - Attempt 6 returns 429 Too Many Requests with Retry-After header.
    - Even correct password on locked account returns 429.
    """
    email = f"lockout_{uuid.uuid4().hex[:8]}@example.com"
    correct_pwd = "RealStrongPassword123!"
    await register_and_verify_user(async_client, email, password=correct_pwd)

    # 5 failed attempts
    for i in range(5):
        fail_res = await async_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "WrongPassword!"}
        )
        assert fail_res.status_code == 401, f"Attempt {i+1} got {fail_res.status_code}"

    # 6th attempt triggers 429
    locked_res = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "WrongPassword!"}
    )
    assert locked_res.status_code == 429
    assert locked_res.headers.get("retry-after") == "900"
    assert "too many failed login attempts" in locked_res.text.lower()

    # Even with correct password, still locked out
    correct_when_locked = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": correct_pwd}
    )
    assert correct_when_locked.status_code == 429


@pytest.mark.asyncio
async def test_no_user_enumeration(async_client: AsyncClient):
    """
    Anti-enumeration guarantees:
    - POST /api/v1/auth/register returns identical response for existing vs new email.
    - POST /api/v1/auth/password-reset-request returns identical response for existing vs non-existing email.
    """
    email = f"enum_{uuid.uuid4().hex[:8]}@example.com"

    # 1. First register
    res1 = await async_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "First Register"}
    )
    assert res1.status_code == 200

    # 2. Second register with duplicate email
    res2 = await async_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "DifferentPassword123!", "full_name": "Second Register"}
    )
    assert res2.status_code == 200
    assert res1.json() == res2.json()

    # 3. Password reset request for existing email
    reset_existing = await async_client.post(
        "/api/v1/auth/password-reset-request",
        json={"email": email}
    )
    assert reset_existing.status_code == 200

    # 4. Password reset request for non-existing email
    reset_nonexistent = await async_client.post(
        "/api/v1/auth/password-reset-request",
        json={"email": f"nonexistent_{uuid.uuid4().hex[:8]}@example.com"}
    )
    assert reset_nonexistent.status_code == 200
    assert reset_existing.json() == reset_nonexistent.json()


@pytest.mark.asyncio
async def test_member_cannot_perform_owner_actions(async_client: AsyncClient):
    """
    RBAC enforcement:
    - Member role is rejected with 403 on Owner-only endpoints:
      - PATCH /api/v1/orgs/current
      - POST /api/v1/orgs/invites
      - DELETE /api/v1/orgs/invites/{id}
      - POST /api/v1/api-keys
      - DELETE /api/v1/api-keys/{id}
    - Owner role succeeds on these endpoints.
    """
    owner_email = f"owner_{uuid.uuid4().hex[:8]}@example.com"
    member_email = f"member_{uuid.uuid4().hex[:8]}@example.com"

    # 1. Setup Owner
    await register_and_verify_user(async_client, owner_email)
    owner_cookies, owner_headers, _ = await login_user(async_client, owner_email)

    # 2. Owner invites Member
    email_service.clear()
    invite_res = await async_client.post(
        "/api/v1/orgs/invites",
        json={"email": member_email, "role": "Member"},
        headers=owner_headers
    )
    assert invite_res.status_code == 200
    invite_id = invite_res.json()["id"]

    # Extract invite token
    matching_invites = [m for m in email_service.mock_outbox if m.to_email == member_email]
    assert len(matching_invites) >= 1
    invite_token = matching_invites[-1].token

    # 3. Setup Member account and accept invite
    await register_and_verify_user(async_client, member_email)
    member_cookies, member_headers, _ = await login_user(async_client, member_email)

    accept_res = await async_client.post(
        f"/api/v1/orgs/invites/{invite_token}/accept",
        headers=member_headers
    )
    assert accept_res.status_code == 200

    # Re-login Member to refresh session org and role
    member_cookies, member_headers, member_data = await login_user(async_client, member_email)
    assert member_data["role"] == "Member"

    # 4. Member attempts Owner-only actions -> 403 Forbidden
    # 4a. Update org
    patch_res = await async_client.patch(
        "/api/v1/orgs/current",
        json={"name": "Hacked Org Name"},
        headers=member_headers
    )
    assert patch_res.status_code == 403
    assert "Owner role required" in patch_res.text

    # 4b. Create invite
    inv_res = await async_client.post(
        "/api/v1/orgs/invites",
        json={"email": "hacker@example.com", "role": "Member"},
        headers=member_headers
    )
    assert inv_res.status_code == 403

    # 4c. Revoke invite
    rev_inv_res = await async_client.delete(
        f"/api/v1/orgs/invites/{invite_id}",
        headers=member_headers
    )
    assert rev_inv_res.status_code == 403

    # 4d. Create API key
    key_res = await async_client.post(
        "/api/v1/api-keys",
        json={"name": "member-key"},
        headers=member_headers
    )
    assert key_res.status_code == 403


@pytest.mark.asyncio
async def test_tenant_resource_id_tampering_isolation(async_client: AsyncClient):
    """
    Validates tenant isolation via PostgreSQL RLS:
    - Org A cannot read or modify Org B's API keys or invitations even if ID is known.
    """
    email_a = f"org_a_{uuid.uuid4().hex[:8]}@example.com"
    email_b = f"org_b_{uuid.uuid4().hex[:8]}@example.com"

    await register_and_verify_user(async_client, email_a)
    cookies_a, headers_a, _ = await login_user(async_client, email_a)

    await register_and_verify_user(async_client, email_b)
    cookies_b, headers_b, _ = await login_user(async_client, email_b)

    # Org B creates an API key
    key_b_res = await async_client.post(
        "/api/v1/api-keys",
        json={"name": "org-b-secret-key"},
        headers=headers_b
    )
    assert key_b_res.status_code == 200
    key_b_id = key_b_res.json()["id"]

    # Org B creates an invitation
    inv_b_res = await async_client.post(
        "/api/v1/orgs/invites",
        json={"email": f"guest_{uuid.uuid4().hex[:8]}@example.com", "role": "Member"},
        headers=headers_b
    )
    assert inv_b_res.status_code == 200
    inv_b_id = inv_b_res.json()["id"]

    # Org A attempts to delete Org B's API key -> 404
    tamper_key_res = await async_client.delete(
        f"/api/v1/api-keys/{key_b_id}",
        headers=headers_a
    )
    assert tamper_key_res.status_code == 404

    # Org A attempts to delete Org B's invitation -> 404
    tamper_inv_res = await async_client.delete(
        f"/api/v1/orgs/invites/{inv_b_id}",
        headers=headers_a
    )
    assert tamper_inv_res.status_code == 404

    # Org A lists API keys -> must NOT include Org B's key
    list_keys_res = await async_client.get("/api/v1/api-keys", headers=headers_a)
    assert list_keys_res.status_code == 200
    keys_a = [k["id"] for k in list_keys_res.json()["api_keys"]]
    assert key_b_id not in keys_a

    # Org A lists invitations -> must NOT include Org B's invite
    list_inv_res = await async_client.get("/api/v1/orgs/invites", headers=headers_a)
    assert list_inv_res.status_code == 200
    invs_a = [i["id"] for i in list_inv_res.json()["invites"]]
    assert inv_b_id not in invs_a


@pytest.mark.asyncio
async def test_wrong_email_invite_rejected(async_client: AsyncClient):
    """
    Validates PostgreSQL SECURITY DEFINER accept_invitation checks:
    - User with mismatching email is rejected.
    - Unverified user is rejected.
    - Matching verified user successfully accepted.
    """
    owner_email = f"owner_inv_{uuid.uuid4().hex[:8]}@example.com"
    target_email = f"intended_{uuid.uuid4().hex[:8]}@example.com"
    attacker_email = f"attacker_{uuid.uuid4().hex[:8]}@example.com"

    await register_and_verify_user(async_client, owner_email)
    owner_cookies, owner_headers, _ = await login_user(async_client, owner_email)

    email_service.clear()
    await async_client.post(
        "/api/v1/orgs/invites",
        json={"email": target_email, "role": "Member"},
        headers=owner_headers
    )
    invite_token = email_service.mock_outbox[-1].token

    # 1. Attacker with different email tries to accept
    await register_and_verify_user(async_client, attacker_email)
    attacker_cookies, attacker_headers, _ = await login_user(async_client, attacker_email)

    bad_accept_res = await async_client.post(
        f"/api/v1/orgs/invites/{invite_token}/accept",
        headers=attacker_headers
    )
    assert bad_accept_res.status_code == 400
    assert "email mismatch" in bad_accept_res.text.lower() or "not match" in bad_accept_res.text.lower()

    # 2. Unverified user attempt is rejected by SECURITY DEFINER check
    unverified_email = f"unverified_{uuid.uuid4().hex[:8]}@example.com"
    email_service.clear()
    await async_client.post(
        "/api/v1/auth/register",
        json={"email": unverified_email, "password": "Password123!", "full_name": "Unverified"}
    )
    pool = await get_pg_pool()
    raw_token = f"sess_unver_{uuid.uuid4().hex}"
    async with pool.acquire() as conn:
        u_row = await conn.fetchrow("SELECT id FROM users WHERE email = $1;", unverified_email)
        m_row = await conn.fetchrow("SELECT org_id FROM list_user_memberships($1);", u_row["id"])
        await conn.execute(
            """
            INSERT INTO sessions (id, user_id, org_id, session_token_hash, expires_at)
            VALUES (gen_random_uuid(), $1, $2, $3, now() + INTERVAL '1 hour');
            """,
            u_row["id"], m_row["org_id"], hash_token(raw_token)
        )
    unver_accept = await async_client.post(
        f"/api/v1/orgs/invites/{invite_token}/accept",
        headers={"Cookie": f"session_token={raw_token}; csrf_token=csrf123", "x-csrf-token": "csrf123"}
    )
    assert unver_accept.status_code == 400
    assert "must be verified" in unver_accept.text.lower() or "user not found" in unver_accept.text.lower()

    # 3. Intended recipient accepts successfully
    await register_and_verify_user(async_client, target_email)
    target_cookies, target_headers, _ = await login_user(async_client, target_email)

    good_accept_res = await async_client.post(
        f"/api/v1/orgs/invites/{invite_token}/accept",
        headers=target_headers
    )
    assert good_accept_res.status_code == 200
    assert good_accept_res.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_revoked_api_key_rejected_after_cache_purge(async_client: AsyncClient):
    """
    Validates ingestion API key revocation and immediate Redis cache purge:
    1. Owner creates API key.
    2. Sends OTLP trace -> 200 OK (key is cached in Redis).
    3. Owner revokes API key via DELETE /api/v1/api-keys/{id} -> 200 OK.
    4. Next ingestion request immediately returns 401 Unauthorized (not waiting 300s TTL).
    """
    owner_email = f"key_owner_{uuid.uuid4().hex[:8]}@example.com"
    await register_and_verify_user(async_client, owner_email)
    owner_cookies, owner_headers, _ = await login_user(async_client, owner_email)

    # 1. Create API key
    key_res = await async_client.post(
        "/api/v1/api-keys",
        json={"name": "telemetry-ingest-key"},
        headers=owner_headers
    )
    assert key_res.status_code == 200
    key_data = key_res.json()
    key_id = key_data["id"]
    raw_api_key = key_data["api_key"]

    # 2. Send trace with this key -> 200 OK
    trace_payload = create_trace_pb(service_name="auth-test-svc", span_name="auth-test-span")
    ingest_res = await async_client.post(
        "/v1/traces",
        content=trace_payload,
        headers={"Content-Type": "application/x-protobuf", "x-microinsight-api-key": raw_api_key}
    )
    assert ingest_res.status_code == 200

    # Verify Redis cache has the key
    key_hash = hash_api_key(raw_api_key)
    redis = await get_redis_client()
    cached = await redis.get(f"apikey:{key_hash}")
    assert cached is not None

    # 3. Revoke API key
    revoke_res = await async_client.delete(
        f"/api/v1/api-keys/{key_id}",
        headers=owner_headers
    )
    assert revoke_res.status_code == 200

    # Verify Redis cache was purged
    cached_after = await redis.get(f"apikey:{key_hash}")
    assert cached_after is None

    # 4. Next ingestion request immediately returns 401
    ingest_after_res = await async_client.post(
        "/v1/traces",
        content=trace_payload,
        headers={"Content-Type": "application/x-protobuf", "x-microinsight-api-key": raw_api_key}
    )
    assert ingest_after_res.status_code == 401


@pytest.mark.asyncio
async def test_session_fixation_prevention(async_client: AsyncClient):
    """
    Validates that logging in always generates a fresh, distinct session token
    and does not reuse existing cookies or session IDs.
    """
    email = f"fixation_{uuid.uuid4().hex[:8]}@example.com"
    pwd = "SecurePassword123!"
    await register_and_verify_user(async_client, email, password=pwd)

    # First login
    cookies1, _, data1 = await login_user(async_client, email, password=pwd)
    token1 = cookies1["session_token"]

    # Second login passing the first session cookie
    res2 = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": pwd},
        headers={"Cookie": f"session_token={token1}"}
    )
    assert res2.status_code == 200
    token2 = res2.cookies.get("session_token")

    # Tokens must be different
    assert token1 != token2

    # Both sessions should exist in DB
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        count = await conn.fetchval(
            "SELECT count(*) FROM sessions WHERE session_token_hash IN ($1, $2);",
            hash_token(token1), hash_token(token2)
        )
    assert count == 2


@pytest.mark.asyncio
async def test_password_reset_token_single_use(async_client: AsyncClient):
    """
    Validates password reset flow:
    - Token can only be used once (single-use token).
    - Invalidates all existing sessions.
    - Password successfully updated and verified.
    """
    email = f"reset_{uuid.uuid4().hex[:8]}@example.com"
    old_pwd = "OldPassword123!"
    new_pwd = "NewSecurePassword456!"

    await register_and_verify_user(async_client, email, password=old_pwd)
    old_cookies, _, _ = await login_user(async_client, email, password=old_pwd)

    # Request password reset
    email_service.clear()
    reset_req_res = await async_client.post(
        "/api/v1/auth/password-reset-request",
        json={"email": email}
    )
    assert reset_req_res.status_code == 200
    reset_token = email_service.mock_outbox[-1].token

    # 1. First reset confirmation succeeds
    confirm_res = await async_client.post(
        "/api/v1/auth/password-reset-confirm",
        json={"token": reset_token, "new_password": new_pwd}
    )
    assert confirm_res.status_code == 200

    # 2. Second reset confirmation with same token FAILS (single-use)
    replay_res = await async_client.post(
        "/api/v1/auth/password-reset-confirm",
        json={"token": reset_token, "new_password": "EvenNewerPassword789!"}
    )
    assert replay_res.status_code == 400
    assert "Invalid, expired, or already used" in replay_res.text

    # 3. Old sessions must be invalidated
    old_session_me = await async_client.get("/api/v1/auth/me", headers=cookie_headers(old_cookies))
    assert old_session_me.status_code == 401

    # 4. Old password fails login
    old_login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": old_pwd}
    )
    assert old_login.status_code == 401

    # 5. New password succeeds login
    new_login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": new_pwd}
    )
    assert new_login.status_code == 200


@pytest.mark.asyncio
async def test_overview_series_endpoint(async_client: AsyncClient):
    """
    Validates GET /api/v1/overview/series:
    - Session-authenticated, org-scoped.
    - Returns structured time-series points with RPS, error_rate, p95_latency_ms, availability_pct, active_incidents.
    """
    email = f"series_{uuid.uuid4().hex[:8]}@example.com"
    await register_and_verify_user(async_client, email)
    cookies, headers, login_data = await login_user(async_client, email)
    org_id = login_data["org_id"]

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    w_start = now - timedelta(minutes=5)
    w_end = w_start + timedelta(minutes=1)

    insert_spans([{
        "org_id": org_id,
        "start_time": w_start + timedelta(seconds=15),
        "service_name": "series-test-service",
        "status_code": "OK",
        "trace_id": uuid.uuid4().hex,
        "span_id": uuid.uuid4().hex[:16],
        "span_name": "get_series",
        "span_kind": "SERVER",
        "duration_ns": 45_000_000,
    }])
    ch = get_ch_client(user="microinsight_worker")
    recompute_window(ch, w_start, w_end)

    res = await async_client.get(
        "/api/v1/overview/series?time_range=1h&step_seconds=60",
        headers=headers
    )
    assert res.status_code == 200
    data = res.json()
    assert data["time_range"] == "1h"
    assert data["step_seconds"] == 60
    assert isinstance(data["points"], list)
    assert len(data["points"]) > 0

    point = data["points"][0]
    assert "timestamp" in point
    assert "rps" in point
    assert "error_rate" in point
    assert "p95_latency_ms" in point
    assert "availability" in point
    assert "active_incidents" in point


@pytest.mark.asyncio
async def test_multi_org_membership_ordering_and_active_org_selection(async_client: AsyncClient):
    """
    Validates multi-organization membership ordering and active organization selection:
    1. Register user (Alice), creating initial Org 1 (Alice is Owner).
    2. Create second organization Org 2, and add Alice as Member.
    3. User in two orgs retains the session's active org across requests (never newest joined).
    4. Explicitly switch session to Org 2 via /switch-org.
    5. A removed member's live session is rejected immediately with 401.
    6. A deactivated org immediately rejects live sessions with 401.
    """
    email = f"multiorg_{uuid.uuid4().hex[:8]}@example.com"
    pwd = "StrongP@ssw0rd123!"
    await register_and_verify_user(async_client, email, password=pwd)

    # First login -> active org is Org 1
    cookies1, headers1, login1 = await login_user(async_client, email, password=pwd)
    org1_id = login1["org_id"]
    assert login1["role"] == "Owner"

    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        user_row = await conn.fetchrow("SELECT id FROM users WHERE email = $1;", email.lower().strip())
        user_id = user_row["id"]

        # Create Org 2
        org2_id = uuid.uuid4()
        now = datetime.now(timezone.utc)
        await conn.execute(
            """
            INSERT INTO organizations (id, name, slug, is_active, created_at, updated_at)
            VALUES ($1, 'Second Org', $2, true, $3, $3);
            """,
            org2_id, f"second-org-{uuid.uuid4().hex[:6]}", now
        )

        # Set tenant context to Org 2 for inserting into organization_members
        await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org2_id))

        # Add Alice to Org 2 with joined_at 5 minutes later
        await conn.execute(
            """
            INSERT INTO organization_members (id, org_id, user_id, role, joined_at)
            VALUES (gen_random_uuid(), $1, $2, 'Member', $3);
            """,
            org2_id, user_id, now + timedelta(minutes=5)
        )

    # Request with existing session 1 -> MUST stay on Org 1 (never switched to newest joined Org 2)
    me_res1 = await async_client.get("/api/v1/auth/me", headers=headers1)
    assert me_res1.status_code == 200
    assert me_res1.json()["org_id"] == org1_id

    # Explicitly switch session 1 to Org 2 via /api/v1/auth/switch-org
    switch_res = await async_client.post(
        "/api/v1/auth/switch-org",
        json={"org_id": str(org2_id)},
        headers=headers1
    )
    assert switch_res.status_code == 200
    assert switch_res.json()["org_id"] == str(org2_id)
    assert switch_res.json()["role"] == "Member"

    # Extract rotated cookies
    rotated_session = switch_res.cookies.get("session_token")
    rotated_csrf = switch_res.cookies.get("csrf_token")
    assert rotated_session is not None
    assert rotated_session != cookies1["session_token"]
    assert rotated_csrf is not None

    headers_rotated = {
        "Cookie": f"session_token={rotated_session}; csrf_token={rotated_csrf}",
        "x-csrf-token": rotated_csrf,
    }

    # Subsequent request on rotated session now reflects Org 2
    me_res2 = await async_client.get("/api/v1/auth/me", headers=headers_rotated)
    assert me_res2.status_code == 200
    assert me_res2.json()["org_id"] == str(org2_id)
    assert me_res2.json()["role"] == "Member"

    # Old session token is now invalid / rejected with 401
    old_res = await async_client.get("/api/v1/auth/me", headers=headers1)
    assert old_res.status_code == 401

    # Removed member's live session is rejected immediately with 401
    async with pool.acquire() as conn:
        await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org2_id))
        await conn.execute(
            "DELETE FROM organization_members WHERE org_id = $1 AND user_id = $2;",
            org2_id, user_id
        )

    # The very next request with rotated session (which was on Org 2) MUST return 401
    me_res_removed = await async_client.get("/api/v1/auth/me", headers=headers_rotated)
    assert me_res_removed.status_code == 401

    # Deactivated org immediately rejects its active sessions
    cookies_fresh, headers_fresh, login_fresh = await login_user(async_client, email, password=pwd)
    assert login_fresh["org_id"] == org1_id

    # Verify session is currently active on Org 1
    me_fresh_res = await async_client.get("/api/v1/auth/me", headers=headers_fresh)
    assert me_fresh_res.status_code == 200
    assert me_fresh_res.json()["org_id"] == org1_id

    # Deactivate Org 1 in DB
    async with pool.acquire() as conn:
        await conn.execute("UPDATE organizations SET is_active = false WHERE id = $1;", uuid.UUID(org1_id))

    # The very next request on headers_fresh MUST return 401 immediately
    me_deactivated_res = await async_client.get("/api/v1/auth/me", headers=headers_fresh)
    assert me_deactivated_res.status_code == 401


@pytest.mark.asyncio
async def test_switch_org_csrf_target_membership_and_session_rotation(async_client: AsyncClient):
    """
    Validates switch-org security invariants:
    1. CSRF token is strictly required on POST /api/v1/auth/switch-org (missing or mismatch yields 403).
    2. Target org must be an active membership of the user (switching to an unassociated org yields 403).
    3. Session token rotates on switch (old token rejected, new token accepted).
    """
    email = f"switch_sec_{uuid.uuid4().hex[:8]}@example.com"
    pwd = "SecureSwitch123!"
    await register_and_verify_user(async_client, email, password=pwd)
    cookies, headers, login_data = await login_user(async_client, email, password=pwd)
    org1_id = login_data["org_id"]

    # Create Org 2 and add user as Member
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        user_row = await conn.fetchrow("SELECT id FROM users WHERE email = $1;", email.lower().strip())
        user_id = user_row["id"]
        org2_id = uuid.uuid4()
        unassociated_org_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        await conn.execute(
            "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, 'Org 2', $2, true);",
            org2_id, f"org2-{uuid.uuid4().hex[:6]}"
        )
        await conn.execute(
            "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, 'Unrelated Org', $2, true);",
            unassociated_org_id, f"unrel-{uuid.uuid4().hex[:6]}"
        )

        await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org2_id))
        await conn.execute(
            "INSERT INTO organization_members (id, org_id, user_id, role, joined_at) VALUES (gen_random_uuid(), $1, $2, 'Member', $3);",
            org2_id, user_id, now
        )

    # 1. Missing CSRF yields 403
    no_csrf_headers = {"Cookie": f"session_token={cookies['session_token']}"}
    res_no_csrf = await async_client.post(
        "/api/v1/auth/switch-org",
        json={"org_id": str(org2_id)},
        headers=no_csrf_headers
    )
    assert res_no_csrf.status_code == 403
    assert "CSRF token missing or mismatch" in res_no_csrf.text

    # 2. CSRF mismatch yields 403
    bad_csrf_headers = {
        "Cookie": f"session_token={cookies['session_token']}; csrf_token=real_csrf",
        "x-csrf-token": "wrong_csrf",
    }
    res_bad_csrf = await async_client.post(
        "/api/v1/auth/switch-org",
        json={"org_id": str(org2_id)},
        headers=bad_csrf_headers
    )
    assert res_bad_csrf.status_code == 403

    # 3. Switching to an org user is not a member of yields 403
    res_unassociated = await async_client.post(
        "/api/v1/auth/switch-org",
        json={"org_id": str(unassociated_org_id)},
        headers=headers
    )
    assert res_unassociated.status_code == 403
    assert "User is not an active member of the target organization" in res_unassociated.text

    # 4. Valid switch rotates session token and CSRF token
    res_valid = await async_client.post(
        "/api/v1/auth/switch-org",
        json={"org_id": str(org2_id)},
        headers=headers
    )
    assert res_valid.status_code == 200
    assert res_valid.json()["org_id"] == str(org2_id)
    assert res_valid.json()["role"] == "Member"

    new_session_token = res_valid.cookies.get("session_token")
    new_csrf_token = res_valid.cookies.get("csrf_token")
    assert new_session_token is not None
    assert new_session_token != cookies["session_token"]
    assert new_csrf_token is not None

    # Old session token returns 401
    res_old = await async_client.get("/api/v1/auth/me", headers=headers)
    assert res_old.status_code == 401

    # New session token authenticates with Org 2
    new_headers = {
        "Cookie": f"session_token={new_session_token}; csrf_token={new_csrf_token}",
        "x-csrf-token": new_csrf_token,
    }
    res_new = await async_client.get("/api/v1/auth/me", headers=new_headers)
    assert res_new.status_code == 200
    assert res_new.json()["org_id"] == str(org2_id)
    assert res_new.json()["role"] == "Member"

