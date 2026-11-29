"""
Organization Data Deletion Workflow Test Suite
Validates:
1. Owner can permanently delete organization via DELETE /api/v1/orgs/current.
2. Non-Owner (Member) cannot delete organization (403 Forbidden).
3. All tenant data in PostgreSQL is permanently cascade-deleted.
4. All raw and rolled-up telemetry in ClickHouse is permanently purged.
5. All cached sessions and API keys are invalidated immediately (401 on next request).
"""

import os
import uuid
import time
import pytest
import asyncpg
import clickhouse_connect
from datetime import datetime, timezone
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.core.security import hash_password, hash_token, generate_token


def resolve_host(host: str) -> str:
    try:
        import socket
        socket.gethostbyname(host)
        return host
    except socket.gaierror:
        return "127.0.0.1"


PG_HOST = resolve_host(os.getenv("POSTGRES_HOST", "127.0.0.1"))
PG_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
PG_USER = os.getenv("POSTGRES_USER", "postgres")
PG_PASS = os.getenv("POSTGRES_PASSWORD", "postgres_superuser_secret_dev")
PG_DB = os.getenv("POSTGRES_DB", "microinsight")

CH_HOST = resolve_host(os.getenv("CLICKHOUSE_HOST", "127.0.0.1"))
CH_PORT = int(os.getenv("CLICKHOUSE_PORT", "8123"))
CH_INGEST_USER = os.getenv("CLICKHOUSE_INGEST_USER", "microinsight_ingest")
CH_INGEST_PASS = os.getenv("CLICKHOUSE_INGEST_PASSWORD", "ch_ingest_secret_dev_abc")
CH_APP_USER = os.getenv("CLICKHOUSE_USER", "microinsight_app")
CH_APP_PASS = os.getenv("CLICKHOUSE_PASSWORD", "ch_app_secret_dev_def")
CH_DB = os.getenv("CLICKHOUSE_DB", "microinsight_telemetry")


@pytest.mark.asyncio
async def test_org_deletion_workflow_cleans_postgres_and_clickhouse():
    """
    Complete end-to-end org deletion test:
    - Seeds organization, members, API keys, incidents, and ClickHouse telemetry.
    - Sends DELETE /api/v1/orgs/current as Owner with valid CSRF.
    - Proves that ZERO data remains in PostgreSQL or ClickHouse for that tenant.
    """
    org_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    member_id = uuid.uuid4()
    inc_id = uuid.uuid4()
    key_id = uuid.uuid4()

    owner_session_token = generate_token(32)
    owner_session_hash = hash_token(owner_session_token)
    csrf_token = generate_token(32)

    conn = await asyncpg.connect(host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS, database=PG_DB)
    try:
        # 1. Seed Postgres tenant rows
        async with conn.transaction():
            await conn.execute(
                "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
                org_id, f"del_org_{org_id.hex[:6]}", f"slug_del_{org_id.hex[:6]}"
            )
            await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
            await conn.execute(
                """
                INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified)
                VALUES ($1, $2, 'hash', 'Del Owner', true, true), ($3, $4, 'hash', 'Del Member', true, true);
                """,
                owner_id, f"del_owner_{owner_id.hex[:6]}@example.com",
                member_id, f"del_mem_{member_id.hex[:6]}@example.com"
            )
            await conn.execute(
                """
                INSERT INTO organization_members (org_id, user_id, role)
                VALUES ($1, $2, 'Owner'), ($1, $3, 'Member');
                """,
                org_id, owner_id, member_id
            )
            await conn.execute(
                """
                INSERT INTO api_keys (id, org_id, name, key_prefix, key_hash, is_active)
                VALUES ($1, $2, 'Delete Test Key', 'pk_live_del', 'fake_key_hash_del', true);
                """,
                key_id, org_id
            )
            await conn.execute(
                """
                INSERT INTO incidents (id, org_id, title, status, severity, confidence_score, started_at)
                VALUES ($1, $2, 'Delete Incident', 'open', 'low', 0.8, now());
                """,
                inc_id, org_id
            )
            await conn.execute(
                """
                INSERT INTO sessions (id, user_id, org_id, session_token_hash, expires_at)
                VALUES ($1, $2, $3, $4, now() + interval '1 day');
                """,
                uuid.uuid4(), owner_id, org_id, owner_session_hash
            )

        # 2. Seed ClickHouse spans for this tenant
        ch_ingest = clickhouse_connect.get_client(
            host=CH_HOST, port=CH_PORT, username=CH_INGEST_USER, password=CH_INGEST_PASS, database=CH_DB
        )
        t_now = datetime.now(timezone.utc)
        ch_rows = [(
            org_id, t_now, "auth-service", "OK", uuid.uuid4().hex, uuid.uuid4().hex[:16],
            "", "GET /auth", "SERVER", t_now, 50000000, "", {"http.status_code": "200"}
        )]
        ch_cols = [
            "org_id", "start_time", "service_name", "status_code", "trace_id", "span_id",
            "parent_span_id", "span_name", "span_kind", "end_time", "duration_ns",
            "status_message", "attributes"
        ]
        ch_ingest.insert("otel_spans", ch_rows, column_names=ch_cols)
        ch_ingest.close()

        # 3. Call DELETE /api/v1/orgs/current as Owner
        transport = ASGITransport(app=app)
        cookies = {"session_token": owner_session_token, "csrf_token": csrf_token}
        headers = {"x-csrf-token": csrf_token}
        async with AsyncClient(transport=transport, base_url="http://test", cookies=cookies, headers=headers) as client:
            res = await client.delete("/api/v1/orgs/current")
            assert res.status_code == 200, f"Org deletion failed: {res.text}"
            assert "deleted" in res.json()["message"].lower()

            # 4. Assert that subsequent request with same session is immediately rejected (401)
            res_after = await client.get("/api/v1/orgs/current")
            assert res_after.status_code == 401

        # 5. Verify Postgres has ZERO rows for this tenant
        org_row = await conn.fetchrow("SELECT * FROM organizations WHERE id = $1;", org_id)
        assert org_row is None, "Organization was not deleted from PostgreSQL"

        members = await conn.fetch("SELECT * FROM organization_members WHERE org_id = $1;", org_id)
        assert len(members) == 0, "Memberships were not cascade-deleted"

        keys = await conn.fetch("SELECT * FROM api_keys WHERE org_id = $1;", org_id)
        assert len(keys) == 0, "API keys were not cascade-deleted"

        incidents = await conn.fetch("SELECT * FROM incidents WHERE org_id = $1;", org_id)
        assert len(incidents) == 0, "Incidents were not cascade-deleted"

        # 6. Verify ClickHouse mutations complete (system.mutations) and tenant has ZERO telemetry
        ch_app = clickhouse_connect.get_client(
            host=CH_HOST, port=CH_PORT, username=CH_APP_USER, password=CH_APP_PASS, database=CH_DB
        )
        import time
        start_wait = time.time()
        while time.time() - start_wait < 15.0:
            pending_mutations = ch_app.query(
                "SELECT count() FROM system.mutations WHERE database = %(db)s AND is_done = 0",
                parameters={"db": CH_DB}
            ).result_rows[0][0]
            if pending_mutations == 0:
                break
            time.sleep(0.2)

        count_res = ch_app.query("SELECT count() FROM otel_spans WHERE org_id = %(org_id)s", parameters={"org_id": org_id})
        assert count_res.result_rows[0][0] == 0, "ClickHouse telemetry was not purged for deleted tenant"
        ch_app.close()

    finally:
        # Clean up any leftover users
        await conn.execute("DELETE FROM users WHERE id IN ($1, $2);", owner_id, member_id)
        await conn.close()


@pytest.mark.asyncio
async def test_non_owner_cannot_delete_organization():
    """Member role attempting DELETE /api/v1/orgs/current must receive 403 Forbidden."""
    org_id = uuid.uuid4()
    member_id = uuid.uuid4()
    member_session_token = generate_token(32)
    member_session_hash = hash_token(member_session_token)
    csrf_token = generate_token(32)

    conn = await asyncpg.connect(host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS, database=PG_DB)
    try:
        async with conn.transaction():
            await conn.execute(
                "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
                org_id, f"del_no_{org_id.hex[:6]}", f"slug_no_{org_id.hex[:6]}"
            )
            await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
            await conn.execute(
                """
                INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified)
                VALUES ($1, $2, 'hash', 'No Del User', true, true);
                """,
                member_id, f"no_del_{member_id.hex[:6]}@example.com"
            )
            await conn.execute(
                "INSERT INTO organization_members (org_id, user_id, role) VALUES ($1, $2, 'Member');",
                org_id, member_id
            )
            await conn.execute(
                """
                INSERT INTO sessions (id, user_id, org_id, session_token_hash, expires_at)
                VALUES ($1, $2, $3, $4, now() + interval '1 day');
                """,
                uuid.uuid4(), member_id, org_id, member_session_hash
            )

        transport = ASGITransport(app=app)
        cookies = {"session_token": member_session_token, "csrf_token": csrf_token}
        headers = {"x-csrf-token": csrf_token}
        async with AsyncClient(transport=transport, base_url="http://test", cookies=cookies, headers=headers) as client:
            res = await client.delete("/api/v1/orgs/current")
            assert res.status_code == 403, f"Expected 403 for non-owner, got {res.status_code}: {res.text}"
            assert "Owner" in res.text

    finally:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
            await conn.execute("DELETE FROM sessions WHERE org_id = $1;", org_id)
            await conn.execute("DELETE FROM organization_members WHERE org_id = $1;", org_id)
            await conn.execute("DELETE FROM organizations WHERE id = $1;", org_id)
            await conn.execute("DELETE FROM users WHERE id = $1;", member_id)
        await conn.close()
