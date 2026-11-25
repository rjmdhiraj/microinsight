import os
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
            owner_id, f"owner_{org_id.hex[:6]}@example.com", hash_password("ValidPassword123!")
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
            member_id, f"member_{org_id.hex[:6]}@example.com", hash_password("ValidPassword123!")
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
        "owner_token": owner_session_token,
        "member_token": member_session_token,
    }

    # Teardown
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", str(org_id))
            await conn.execute("DELETE FROM sessions WHERE org_id = $1;", org_id)
            await conn.execute("DELETE FROM organization_members WHERE org_id = $1;", org_id)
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

        # ClickHouse client for inserting state scenarios
        ch_admin_pwd = os.getenv("CLICKHOUSE_ADMIN_PASSWORD", "ch_admin_secret_dev_789")
        ch = clickhouse_connect.get_client(
            host=settings.CLICKHOUSE_HOST,
            port=settings.CLICKHOUSE_PORT,
            username="microinsight_admin",
            password=ch_admin_pwd,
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

            # Clean spans
            ch.command(f"ALTER TABLE otel_spans DELETE WHERE org_id = '{org_id}'")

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

            # Clean spans
            ch.command(f"ALTER TABLE otel_spans DELETE WHERE org_id = '{org_id}'")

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
            ch.command(f"ALTER TABLE otel_spans DELETE WHERE org_id = '{org_id}'")
            ch.close()


@pytest.mark.asyncio
async def test_team_member_management_and_rbac(setup_test_org):
    """
    Validates Team operations and RBAC protection:
    - Owner can list members, invite members, and remove members.
    - Member is strictly blocked with HTTP 403 when attempting Owner mutations.
    - Removing the last Owner returns HTTP 400.
    """
    owner_token = setup_test_org["owner_token"]
    member_token = setup_test_org["member_token"]
    member_id = setup_test_org["member_id"]
    owner_id = setup_test_org["owner_id"]

    csrf = "valid_csrf_token_for_tests"
    transport = ASGITransport(app=app)
    owner_client = AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": owner_token, "csrf_token": csrf},
        headers={"x-csrf-token": csrf}
    )
    member_client = AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": member_token, "csrf_token": csrf},
        headers={"x-csrf-token": csrf}
    )

    # 1. Member listing works for both Owner and Member
    res_list_owner = await owner_client.get("/api/v1/orgs/members")
    assert res_list_owner.status_code == 200
    assert len(res_list_owner.json()["members"]) == 2

    res_list_member = await member_client.get("/api/v1/orgs/members")
    assert res_list_member.status_code == 200
    assert len(res_list_member.json()["members"]) == 2

    # 2. Member attempts to invite -> HTTP 403 Forbidden
    res_member_invite = await member_client.post(
        "/api/v1/orgs/invites",
        json={"email": "unauthorized@example.com", "role": "Member"}
    )
    assert res_member_invite.status_code == 403

    # 3. Member attempts to update org profile -> HTTP 403 Forbidden
    res_member_patch = await member_client.patch(
        "/api/v1/orgs/current",
        json={"name": "Hacked Name"}
    )
    assert res_member_patch.status_code == 403

    # 4. Member attempts to remove owner -> HTTP 403 Forbidden
    res_member_del = await member_client.delete(f"/api/v1/orgs/members/{owner_id}")
    assert res_member_del.status_code == 403

    # 5. Owner attempts to remove self (last owner) -> HTTP 400 Bad Request
    res_owner_del_self = await owner_client.delete(f"/api/v1/orgs/members/{owner_id}")
    assert res_owner_del_self.status_code == 400
    assert "Cannot remove the last owner" in res_owner_del_self.json()["detail"]

    # 6. Owner removes member -> HTTP 200 OK
    res_owner_del = await owner_client.delete(f"/api/v1/orgs/members/{member_id}")
    assert res_owner_del.status_code == 200
    assert res_owner_del.json()["status"] == "ok"

    # Member list now has only 1 member
    res_after = await owner_client.get("/api/v1/orgs/members")
    assert len(res_after.json()["members"]) == 1

    await owner_client.aclose()
    await member_client.aclose()
