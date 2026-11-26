import os
import time
import uuid
import pytest
from httpx import AsyncClient, ASGITransport
import asyncpg
import clickhouse_connect

from app.main import app
from app.config import settings
from app.core.security import hash_password, generate_token, hash_token
from app.ingest.auth import get_redis_client


@pytest.fixture
async def setup_test_org():
    """Sets up a test organization with an Owner and a Member for onboarding & team tests."""
    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://", 1)
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=2)
    org_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    member_id = uuid.uuid4()

    owner_session_token = generate_token(32)
    owner_session_hash = hash_token(owner_session_token)

    member_session_token = generate_token(32)
    member_session_hash = hash_token(member_session_token)

    owner_email = f"owner_{org_id.hex[:6]}@example.com"
    member_email = f"member_{org_id.hex[:6]}@example.com"

    async with pool.acquire() as conn:
        # Create org
        await conn.execute(
            "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
            org_id, f"Onboard Org {org_id.hex[:6]}", f"onboard-{org_id.hex[:6]}"
        )
        # Create owner
        await conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified)
            VALUES ($1, $2, $3, 'Test Owner', true, true);
            """,
            owner_id, owner_email, hash_password("ValidPassword123!")
        )
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", str(org_id))
            await conn.execute(
                "INSERT INTO organization_members (id, org_id, user_id, role) VALUES (gen_random_uuid(), $1, $2, 'Owner');",
                org_id, owner_id
            )

        await conn.execute(
            """
            INSERT INTO sessions (id, user_id, org_id, session_token_hash, ip_address, user_agent, expires_at)
            VALUES (gen_random_uuid(), $1, $2, $3, '127.0.0.1', 'pytest', now() + interval '1 day');
            """,
            owner_id, org_id, owner_session_hash
        )

        # Create member
        await conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified)
            VALUES ($1, $2, $3, 'Test Member', true, true);
            """,
            member_id, member_email, hash_password("ValidPassword123!")
        )
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", str(org_id))
            await conn.execute(
                "INSERT INTO organization_members (id, org_id, user_id, role) VALUES (gen_random_uuid(), $1, $2, 'Member');",
                org_id, member_id
            )
        await conn.execute(
            """
            INSERT INTO sessions (id, user_id, org_id, session_token_hash, ip_address, user_agent, expires_at)
            VALUES (gen_random_uuid(), $1, $2, $3, '127.0.0.1', 'pytest', now() + interval '1 day');
            """,
            member_id, org_id, member_session_hash
        )

    yield {
        "org_id": str(org_id),
        "owner_id": str(owner_id),
        "member_id": str(member_id),
        "owner_email": owner_email,
        "member_email": member_email,
        "owner_token": owner_session_token,
        "member_token": member_session_token,
    }

    # Teardown
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", str(org_id))
            await conn.execute("DELETE FROM sessions WHERE org_id = $1;", org_id)
            await conn.execute("DELETE FROM organization_members WHERE org_id = $1;", org_id)
            await conn.execute("DELETE FROM invitations WHERE org_id = $1;", org_id)
            await conn.execute("DELETE FROM organizations WHERE id = $1;", org_id)
            await conn.execute("DELETE FROM users WHERE id IN ($1, $2);", owner_id, member_id)
    await pool.close()


@pytest.mark.asyncio
async def test_onboarding_ingestion_check_states(setup_test_org):
    """
    Validates all distinct states of GET /api/v1/onboarding/ingestion-check:
    1. no_data_yet
    2. wrong_key (invalid key_id or redis wrong_key flag)
    3. data_without_service_name
    4. data_without_trace_links
    5. success
    Uses microinsight_ingest role for spans insertion.
    """
    org_id = setup_test_org["org_id"]
    owner_token = setup_test_org["owner_token"]

    transport = ASGITransport(app=app)
    cookies = {"session_token": owner_token}

    async with AsyncClient(transport=transport, base_url="http://test", cookies=cookies) as client:
        # 1. State: no_data_yet
        res_empty = await client.get("/api/v1/onboarding/ingestion-check")
        assert res_empty.status_code == 200
        data_empty = res_empty.json()
        assert data_empty["status"] == "no_data_yet"
        assert "Waiting for first data" in data_empty["message"]

        # 2. State: wrong_key with invalid key_id
        res_wrong_id = await client.get(f"/api/v1/onboarding/ingestion-check?key_id={uuid.uuid4()}")
        assert res_wrong_id.status_code == 200
        data_wrong_id = res_wrong_id.json()
        assert data_wrong_id["status"] == "wrong_key"

        # 2b. State: wrong_key with Redis flag
        redis = await get_redis_client()
        await redis.set(f"ingest:wrong_key:{org_id}", "test_flag", ex=10)
        res_wrong_flag = await client.get("/api/v1/onboarding/ingestion-check")
        assert res_wrong_flag.status_code == 200
        assert res_wrong_flag.json()["status"] == "wrong_key"
        await redis.delete(f"ingest:wrong_key:{org_id}")

        # ClickHouse ingestion client
        ch = clickhouse_connect.get_client(
            host=settings.CLICKHOUSE_HOST,
            port=settings.CLICKHOUSE_PORT,
            username=settings.CLICKHOUSE_INGEST_USER,
            password=settings.CLICKHOUSE_INGEST_PASSWORD,
            database=settings.CLICKHOUSE_DB if settings.CLICKHOUSE_DB != "default" else "microinsight_telemetry",
        )

        try:
            # 3. State: data_without_service_name
            ch.command(
                "INSERT INTO otel_spans (org_id, start_time, service_name, span_name, span_id, trace_id, end_time, duration_ns) "
                f"VALUES ('{org_id}', now64(), 'unknown_service', 'http_request', '0000000000000001', '11111111111111111111111111111111', now64(), 1000)"
            )
            res_no_svc = await client.get("/api/v1/onboarding/ingestion-check")
            assert res_no_svc.status_code == 200
            data_no_svc = res_no_svc.json()
            assert data_no_svc["status"] == "data_without_service_name"
            assert "service.name is missing" in data_no_svc["message"]

            # 4. State: data_without_trace_links (multiple spans without parent_span_id)
            ch.command(
                "INSERT INTO otel_spans (org_id, start_time, service_name, span_name, span_id, parent_span_id, trace_id, end_time, duration_ns) "
                f"VALUES ('{org_id}', now64(), 'billing-service', 'op_1', '0000000000000002', '', '22222222222222222222222222222222', now64(), 1000), "
                f"       ('{org_id}', now64(), 'billing-service', 'op_2', '0000000000000003', '', '22222222222222222222222222222222', now64(), 1000)"
            )
            res_no_link = await client.get("/api/v1/onboarding/ingestion-check")
            assert res_no_link.status_code == 200
            data_no_link = res_no_link.json()
            assert data_no_link["status"] == "data_without_trace_links"
            assert "without trace correlation" in data_no_link["message"]

            # 5. State: success (proper spans with parent links)
            ch.command(
                "INSERT INTO otel_spans (org_id, start_time, service_name, span_name, span_id, parent_span_id, trace_id, end_time, duration_ns) "
                f"VALUES ('{org_id}', now64(), 'order-service', 'root', '0000000000000010', '', '33333333333333333333333333333333', now64(), 1000), "
                f"       ('{org_id}', now64(), 'payment-service', 'child', '0000000000000011', '0000000000000010', '33333333333333333333333333333333', now64(), 900)"
            )
            res_success = await client.get("/api/v1/onboarding/ingestion-check")
            assert res_success.status_code == 200
            data_success = res_success.json()
            assert data_success["status"] == "success"
            assert "order-service" in data_success["services"]
            assert "payment-service" in data_success["services"]
        finally:
            ch.close()


@pytest.mark.asyncio
async def test_onboarding_ingestion_check_rate_limit(setup_test_org):
    """
    Validates per-user rate limiting on /api/v1/onboarding/ingestion-check (30 requests/minute).
    """
    owner_token = setup_test_org["owner_token"]
    transport = ASGITransport(app=app)
    cookies = {"session_token": owner_token}

    async with AsyncClient(transport=transport, base_url="http://test", cookies=cookies) as client:
        # Pre-seed rate limit counter to 30 in Redis
        redis = await get_redis_client()
        owner_id = setup_test_org["owner_id"]
        current_minute = int(time.time() // 60)
        cache_key = f"ratelimit:onboarding:ingestion_check:{owner_id}:{current_minute}"
        await redis.set(cache_key, 30, ex=60)

        # 31st request should be rejected with 429
        res = await client.get("/api/v1/onboarding/ingestion-check")
        assert res.status_code == 429
        assert "Too many ingestion check requests" in res.json()["detail"]
        assert res.headers.get("Retry-After") == "60"

        # Cleanup key
        await redis.delete(cache_key)


@pytest.mark.asyncio
async def test_last_owner_protection(setup_test_org):
    """
    Validates that removing the sole Owner returns HTTP 400 Bad Request.
    """
    owner_token = setup_test_org["owner_token"]
    owner_id = setup_test_org["owner_id"]
    csrf = "valid_csrf_token"
    transport = ASGITransport(app=app)

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": owner_token, "csrf_token": csrf},
        headers={"x-csrf-token": csrf}
    ) as client:
        res = await client.delete(f"/api/v1/orgs/members/{owner_id}")
        assert res.status_code == 400
        assert "Cannot remove the last owner" in res.json()["detail"]


@pytest.mark.asyncio
async def test_member_rejected_on_owner_mutations(setup_test_org):
    """
    Validates that a user with Member role is rejected with HTTP 403 on Owner-only actions.
    """
    member_token = setup_test_org["member_token"]
    owner_id = setup_test_org["owner_id"]
    csrf = "valid_csrf_token"
    transport = ASGITransport(app=app)

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": member_token, "csrf_token": csrf},
        headers={"x-csrf-token": csrf}
    ) as client:
        # 1. Member cannot invite
        res_invite = await client.post(
            "/api/v1/orgs/invites",
            json={"email": "newbie@example.com", "role": "Member"}
        )
        assert res_invite.status_code == 403

        # 2. Member cannot patch org profile
        res_patch = await client.patch(
            "/api/v1/orgs/current",
            json={"name": "Attacker Org"}
        )
        assert res_patch.status_code == 403

        # 3. Member cannot remove members
        res_del = await client.delete(f"/api/v1/orgs/members/{owner_id}")
        assert res_del.status_code == 403


@pytest.mark.asyncio
async def test_removed_user_session_invalid_immediately(setup_test_org):
    """
    Validates that once an Owner removes a member, that member's session is invalidated
    immediately on the very next request (HTTP 401).
    """
    owner_token = setup_test_org["owner_token"]
    member_token = setup_test_org["member_token"]
    member_id = setup_test_org["member_id"]
    csrf = "valid_csrf_token"
    transport = ASGITransport(app=app)

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": member_token}
    ) as member_client:
        # Member session is initially valid
        res_before = await member_client.get("/api/v1/auth/me")
        assert res_before.status_code == 200

    # Owner removes member
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": owner_token, "csrf_token": csrf},
        headers={"x-csrf-token": csrf}
    ) as owner_client:
        res_remove = await owner_client.delete(f"/api/v1/orgs/members/{member_id}")
        assert res_remove.status_code == 200

    # Member's live session is now rejected immediately
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": member_token}
    ) as member_client:
        res_after = await member_client.get("/api/v1/auth/me")
        assert res_after.status_code == 401
        assert "invalid or expired session" in res_after.json()["detail"]


@pytest.mark.asyncio
async def test_cross_tenant_user_id_returns_404(setup_test_org):
    """
    Validates that removing a user ID that does not belong to the active org returns HTTP 404.
    """
    owner_token = setup_test_org["owner_token"]
    csrf = "valid_csrf_token"
    transport = ASGITransport(app=app)
    alien_user_id = uuid.uuid4()

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": owner_token, "csrf_token": csrf},
        headers={"x-csrf-token": csrf}
    ) as client:
        res = await client.delete(f"/api/v1/orgs/members/{alien_user_id}")
        assert res.status_code == 404
        assert "Member not found" in res.json()["detail"]


@pytest.mark.asyncio
async def test_csrf_token_required_on_mutating_endpoints(setup_test_org):
    """
    Validates that mutating endpoints require matching CSRF double-submit token.
    Missing or mismatched token results in HTTP 403 Forbidden.
    """
    owner_token = setup_test_org["owner_token"]
    transport = ASGITransport(app=app)

    # 1. Missing CSRF header
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": owner_token, "csrf_token": "token123"}
    ) as client:
        res = await client.post(
            "/api/v1/orgs/invites",
            json={"email": "new_guest@example.com", "role": "Member"}
        )
        assert res.status_code == 403
        assert "CSRF token missing or mismatch" in res.json()["detail"]

    # 2. Mismatched CSRF token
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": owner_token, "csrf_token": "token123"},
        headers={"x-csrf-token": "wrong_token_456"}
    ) as client:
        res = await client.patch(
            "/api/v1/orgs/current",
            json={"name": "New Name"}
        )
        assert res.status_code == 403
        assert "CSRF token missing or mismatch" in res.json()["detail"]


@pytest.mark.asyncio
async def test_invite_for_existing_member_rejected(setup_test_org):
    """
    Validates that creating an invitation for someone who is already a member of the organization
    is rejected with HTTP 400 Bad Request.
    """
    owner_token = setup_test_org["owner_token"]
    member_email = setup_test_org["member_email"]
    csrf = "valid_csrf_token"
    transport = ASGITransport(app=app)

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": owner_token, "csrf_token": csrf},
        headers={"x-csrf-token": csrf}
    ) as client:
        res = await client.post(
            "/api/v1/orgs/invites",
            json={"email": member_email, "role": "Member"}
        )
        assert res.status_code == 400
        assert "User is already a member" in res.json()["detail"]


@pytest.mark.asyncio
async def test_revoked_invite_cannot_be_accepted(setup_test_org):
    """
    Validates that a revoked invitation cannot be accepted by the invited user.
    """
    from app.notifications.email import email_service
    owner_token = setup_test_org["owner_token"]
    csrf = "valid_csrf_token"
    transport = ASGITransport(app=app)

    # 1. Owner creates an invite
    invite_email = f"guest_{uuid.uuid4().hex[:6]}@example.com"
    email_service.clear()
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": owner_token, "csrf_token": csrf},
        headers={"x-csrf-token": csrf}
    ) as client:
        res_invite = await client.post(
            "/api/v1/orgs/invites",
            json={"email": invite_email, "role": "Member"}
        )
        assert res_invite.status_code == 200
        invite_id = res_invite.json()["id"]

        # Extract the real generated invitation token from outbox
        assert len(email_service.mock_outbox) >= 1
        real_invite_token = email_service.mock_outbox[-1].token
        assert real_invite_token is not None

        # 2. Owner revokes the invite
        res_revoke = await client.delete(f"/api/v1/orgs/invites/{invite_id}")
        assert res_revoke.status_code == 200

    # 3. Create a verified user and active personal org for guest
    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://", 1)
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=2)
    guest_id = uuid.uuid4()
    guest_org_id = uuid.uuid4()
    guest_token = generate_token(32)
    guest_hash = hash_token(guest_token)

    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified)
            VALUES ($1, $2, $3, 'Guest User', true, true);
            """,
            guest_id, invite_email, hash_password("GuestPass123!")
        )
        await conn.execute(
            "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
            guest_org_id, f"Guest Org {guest_org_id.hex[:6]}", f"guest-{guest_org_id.hex[:6]}"
        )
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", str(guest_org_id))
            await conn.execute(
                "INSERT INTO organization_members (id, org_id, user_id, role) VALUES (gen_random_uuid(), $1, $2, 'Owner');",
                guest_org_id, guest_id
            )
        await conn.execute(
            """
            INSERT INTO sessions (id, user_id, org_id, session_token_hash, ip_address, user_agent, expires_at)
            VALUES (gen_random_uuid(), $1, $2, $3, '127.0.0.1', 'pytest', now() + interval '1 day');
            """,
            guest_id, guest_org_id, guest_hash
        )

    try:
        # 4. Attempt to accept the revoked invite token
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"session_token": guest_token, "csrf_token": csrf},
            headers={"x-csrf-token": csrf}
        ) as guest_client:
            res_accept = await guest_client.post(f"/api/v1/orgs/invites/{real_invite_token}/accept")
            assert res_accept.status_code == 400
            assert "Unable to accept invitation" in res_accept.json()["detail"]
    finally:
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("SELECT set_config('app.current_org_id', $1, true);", str(guest_org_id))
                await conn.execute("DELETE FROM sessions WHERE org_id = $1;", guest_org_id)
                await conn.execute("DELETE FROM organization_members WHERE org_id = $1;", guest_org_id)
                await conn.execute("DELETE FROM organizations WHERE id = $1;", guest_org_id)
                await conn.execute("DELETE FROM users WHERE id = $1;", guest_id)
        await pool.close()
