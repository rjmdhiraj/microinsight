import os
import uuid
import pytest
import asyncpg


def resolve_host(host: str) -> str:
    try:
        import socket
        socket.gethostbyname(host)
        return host
    except socket.gaierror:
        return "127.0.0.1"


from pathlib import Path
from dotenv import dotenv_values

_env_vals = dotenv_values(Path(__file__).resolve().parent.parent / ".env")

POSTGRES_HOST = resolve_host(os.getenv("POSTGRES_HOST", "127.0.0.1"))
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
POSTGRES_DB = os.getenv("POSTGRES_DB", "microinsight")
POSTGRES_APP_PASSWORD = _env_vals.get("POSTGRES_APP_PASSWORD") or os.getenv("POSTGRES_APP_PASSWORD", "app_secure_pass_dev_456")
POSTGRES_SUPER_PASSWORD = _env_vals.get("POSTGRES_PASSWORD") or os.getenv("POSTGRES_SUPER_PASSWORD", "postgres_superuser_secret_dev")


async def get_app_conn():
    return await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="microinsight_app",
        password=POSTGRES_APP_PASSWORD,
        database=POSTGRES_DB,
    )


async def get_super_conn():
    return await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="postgres",
        password=POSTGRES_SUPER_PASSWORD,
        database=POSTGRES_DB,
    )


@pytest.mark.asyncio
async def test_runtime_role_privilege_boundary():
    """Verify microinsight_app is strictly non-superuser and has NOBYPASSRLS."""
    super_conn = await get_super_conn()
    try:
        row = await super_conn.fetchrow(
            "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'microinsight_app';"
        )
        assert row is not None, "Role 'microinsight_app' must exist in PostgreSQL"
        assert not row["rolsuper"], "Security violation: 'microinsight_app' MUST NOT be rolsuper"
        assert not row["rolbypassrls"], "Security violation: 'microinsight_app' MUST NOT have rolbypassrls"
    finally:
        await super_conn.close()


@pytest.mark.asyncio
async def test_alembic_version_cannot_be_modified_by_app():
    """Verify microinsight_app CANNOT insert, update, delete, or truncate alembic_version."""
    app_conn = await get_app_conn()
    try:
        # Can read alembic_version
        version_row = await app_conn.fetchrow("SELECT version_num FROM alembic_version;")
        assert version_row is not None, "alembic_version should be readable"

        # CANNOT insert into alembic_version
        with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
            await app_conn.execute("INSERT INTO alembic_version (version_num) VALUES ('rogue_ver');")

        # CANNOT update alembic_version
        with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
            await app_conn.execute("UPDATE alembic_version SET version_num = '9999';")

        # CANNOT delete from alembic_version
        with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
            await app_conn.execute("DELETE FROM alembic_version;")

        # CANNOT truncate alembic_version
        with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
            await app_conn.execute("TRUNCATE TABLE alembic_version;")
    finally:
        await app_conn.close()


@pytest.mark.asyncio
async def test_tenant_isolation_all_tables():
    """Verify tenant isolation across all 13 tenant tables:

    - Org A cannot read Org B rows
    - Org A cannot update Org B rows
    - Inserting with another org's ID is rejected (WITH CHECK)
    - Query without org context returns zero rows
    """
    super_conn = await get_super_conn()
    app_conn = await get_app_conn()

    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())
    user_a = str(uuid.uuid4())
    user_b = str(uuid.uuid4())

    try:
        # Create test organizations & users as superuser
        await super_conn.execute(
            """
            INSERT INTO organizations (id, name, slug) VALUES
                ($1, 'Org Alpha', $2),
                ($3, 'Org Beta', $4);
            """,
            org_a, f"org-alpha-{org_a[:8]}",
            org_b, f"org-beta-{org_b[:8]}",
        )
        await super_conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, full_name, is_verified) VALUES
                ($1, $2, 'hash1', 'User A', true),
                ($3, $4, 'hash2', 'User B', true);
            """,
            user_a, f"user-a-{user_a[:8]}@example.com",
            user_b, f"user-b-{user_b[:8]}@example.com",
        )

        # Base references
        service_a_id = str(uuid.uuid4())
        dest_a_id = str(uuid.uuid4())
        inc_a_id = str(uuid.uuid4())
        anom_a_id = str(uuid.uuid4())

        # Populate Org A rows across all 13 tenant-scoped tables
        await super_conn.execute(
            "INSERT INTO organization_members (org_id, user_id, role) VALUES ($1, $2, 'Owner');",
            org_a, user_a
        )
        await super_conn.execute(
            "INSERT INTO invitations (org_id, email, role, token_hash, expires_at) VALUES ($1, 'invite@a.com', 'Member', $2, now() + interval '1 day');",
            org_a, f"token-hash-{uuid.uuid4()}"
        )
        await super_conn.execute(
            "INSERT INTO anomaly_settings (org_id, sensitivity_z_score) VALUES ($1, 3.5);",
            org_a
        )
        await super_conn.execute(
            "INSERT INTO api_keys (org_id, name, key_hash, key_prefix) VALUES ($1, 'Key A', $2, 'pk_live_a');",
            org_a, f"key-hash-{uuid.uuid4()}"
        )
        await super_conn.execute(
            "INSERT INTO services (id, org_id, name, status) VALUES ($1, $2, 'svc-alpha', 'healthy');",
            service_a_id, org_a
        )
        await super_conn.execute(
            "INSERT INTO anomalies (id, org_id, service_id, metric_name, baseline_median, baseline_mad, observed_value, modified_z_score, detected_at, status, onset_bucket) VALUES ($1, $2, $3, 'latency_p95', 100.0, 10.0, 250.0, 4.5, now(), 'active', now());",
            anom_a_id, org_a, service_a_id
        )
        await super_conn.execute(
            "INSERT INTO alert_destinations (id, org_id, destination_type, name, config_encrypted) VALUES ($1, $2, 'slack', 'Slack A', 'enc_cfg');",
            dest_a_id, org_a
        )
        await super_conn.execute(
            "INSERT INTO alert_policies (org_id, destination_id, name, severity_threshold) VALUES ($1, $2, 'Policy A', 'high');",
            org_a, dest_a_id
        )
        await super_conn.execute(
            "INSERT INTO incidents (id, org_id, service_id, root_service_id, title, status, severity, started_at) VALUES ($1, $2, $3, $3, 'Incident A', 'open', 'critical', now());",
            inc_a_id, org_a, service_a_id
        )
        await super_conn.execute(
            "INSERT INTO incident_events (org_id, incident_id, event_type, description) VALUES ($1, $2, 'created', 'Incident created');",
            org_a, inc_a_id
        )
        await super_conn.execute(
            "INSERT INTO incident_evidence (org_id, incident_id, evidence_type, source, description) VALUES ($1, $2, 'observed_fact', 'metric', 'Latency elevated');",
            org_a, inc_a_id
        )
        await super_conn.execute(
            "INSERT INTO incident_assignments (org_id, incident_id, assigned_to_user_id) VALUES ($1, $2, $3);",
            org_a, inc_a_id, user_a
        )
        await super_conn.execute(
            "INSERT INTO incident_anomalies (org_id, incident_id, anomaly_id, service_id, metric_name) VALUES ($1, $2, $3, $4, 'latency_p95');",
            org_a, inc_a_id, anom_a_id, service_a_id
        )

        all_tenant_tables = [
            "organization_members", "invitations", "anomaly_settings",
            "api_keys", "services", "anomalies", "alert_destinations", "alert_policies",
            "incidents", "incident_events", "incident_evidence",
            "incident_assignments", "incident_anomalies"
        ]

        # 1. NO ORG CONTEXT: MUST RETURN ZERO ROWS ON EVERY TABLE
        await app_conn.execute("RESET app.current_org_id;")
        for table in all_tenant_tables:
            count = await app_conn.fetchval(f"SELECT COUNT(*) FROM {table};")
            assert count == 0, f"Table '{table}' leaked {count} rows with NO org context!"

        # Empty string org context: MUST RETURN ZERO ROWS
        await app_conn.execute("SET app.current_org_id = '';")
        for table in all_tenant_tables:
            count = await app_conn.fetchval(f"SELECT COUNT(*) FROM {table};")
            assert count == 0, f"Table '{table}' leaked {count} rows with empty org context!"

        # 2. ORG B CONTEXT: MUST NOT READ ORG A ROWS
        await app_conn.execute(f"SET app.current_org_id = '{org_b}';")
        for table in all_tenant_tables:
            count = await app_conn.fetchval(f"SELECT COUNT(*) FROM {table};")
            assert count == 0, f"Table '{table}' leaked Org A rows to Org B!"

        # 3. ORG B CONTEXT: MUST NOT UPDATE ORG A ROWS
        for table in all_tenant_tables:
            result = await app_conn.execute(f"UPDATE {table} SET org_id = '{org_b}';")
            # Number of updated rows must be 0
            assert "UPDATE 0" in result, f"Org B was able to update rows in '{table}'!"

        # 4. CROSS-ORG INSERT REJECTION:
        # Org B context cannot insert row with org_id = org_a (WITH CHECK rejects it with InsufficientPrivilegeError)
        with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
            await app_conn.execute(
                f"INSERT INTO services (org_id, name, status) VALUES ('{org_a}', 'svc-spoof', 'healthy');"
            )

        with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
            await app_conn.execute(
                f"INSERT INTO api_keys (org_id, name, key_hash, key_prefix) VALUES ('{org_a}', 'Spoof Key', 'fakehash', 'pk_live_f');"
            )

        # 5. ORG A CONTEXT: CAN READ AND INSERT ITS OWN ROWS
        await app_conn.execute(f"SET app.current_org_id = '{org_a}';")
        svc_count = await app_conn.fetchval("SELECT COUNT(*) FROM services;")
        assert svc_count >= 1, "Org A should see its own service"
        inc_count = await app_conn.fetchval("SELECT COUNT(*) FROM incidents;")
        assert inc_count >= 1, "Org A should see its own incident"

    finally:
        await app_conn.close()
        # Clean up test data
        await super_conn.execute("DELETE FROM organizations WHERE id IN ($1, $2);", org_a, org_b)
        await super_conn.execute("DELETE FROM users WHERE id IN ($1, $2);", user_a, user_b)
        await super_conn.close()


@pytest.mark.asyncio
async def test_security_definer_functions_as_app():
    """Verify each SECURITY DEFINER function works as microinsight_app,

    and accept_invitation strictly rejects email mismatches and unverified users.
    """
    super_conn = await get_super_conn()
    app_conn = await get_app_conn()

    org_id = str(uuid.uuid4())
    verified_user_id = str(uuid.uuid4())
    unverified_user_id = str(uuid.uuid4())
    key_hash = f"test-hash-{uuid.uuid4()}"
    token_hash = f"tok-hash-{uuid.uuid4()}"
    verified_email = f"verified-{verified_user_id[:8]}@example.com"
    unverified_email = f"unverified-{unverified_user_id[:8]}@example.com"

    try:
        # Setup data as superuser
        await super_conn.execute(
            "INSERT INTO organizations (id, name, slug) VALUES ($1, 'SecDef Org', $2);",
            org_id, f"secdef-org-{org_id[:8]}"
        )
        await super_conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, full_name, is_verified) VALUES
                ($1, $2, 'hash1', 'Verified User', true),
                ($3, $4, 'hash2', 'Unverified User', false);
            """,
            verified_user_id, verified_email,
            unverified_user_id, unverified_email
        )
        await super_conn.execute(
            "INSERT INTO api_keys (org_id, name, key_hash, key_prefix) VALUES ($1, 'Test Key', $2, 'pk_live_t');",
            org_id, key_hash
        )
        await super_conn.execute(
            "INSERT INTO invitations (org_id, email, role, token_hash, expires_at) VALUES ($1, $2, 'Member', $3, now() + interval '1 day');",
            org_id, verified_email, token_hash
        )

        # 1. lookup_api_key works under microinsight_app (no org context needed)
        await app_conn.execute("RESET app.current_org_id;")
        key_res = await app_conn.fetchrow("SELECT * FROM lookup_api_key($1);", key_hash)
        assert key_res is not None, "lookup_api_key should find active key"
        assert str(key_res["org_id"]) == org_id
        assert key_res["is_active"] is True

        # Non-existent key returns nothing
        bad_key = await app_conn.fetchrow("SELECT * FROM lookup_api_key('nonexistent');")
        assert bad_key is None

        # 2. list_active_org_ids works under microinsight_app
        org_rows = await app_conn.fetch("SELECT * FROM list_active_org_ids();")
        org_ids = [str(r["org_id"]) for r in org_rows]
        assert org_id in org_ids

        # 3. accept_invitation REJECTS email mismatch
        with pytest.raises(asyncpg.exceptions.RaiseError, match="Invalid, expired, or email mismatch"):
            await app_conn.execute(
                "SELECT accept_invitation($1, $2, $3);",
                token_hash, verified_user_id, "wrong-email@example.com"
            )

        # 4. accept_invitation REJECTS unverified user
        unverified_token = f"tok-unverified-{uuid.uuid4()}"
        await super_conn.execute(
            "INSERT INTO invitations (org_id, email, role, token_hash, expires_at) VALUES ($1, $2, 'Member', $3, now() + interval '1 day');",
            org_id, unverified_email, unverified_token
        )
        with pytest.raises(asyncpg.exceptions.RaiseError, match="User must be verified"):
            await app_conn.execute(
                "SELECT accept_invitation($1, $2, $3);",
                unverified_token, unverified_user_id, unverified_email
            )

        # 5. accept_invitation SUCCEEDS with verified user and matching email
        accepted_org = await app_conn.fetchval(
            "SELECT accept_invitation($1, $2, $3);",
            token_hash, verified_user_id, verified_email
        )
        assert str(accepted_org) == org_id

        # 6. list_user_memberships works under microinsight_app
        memberships = await app_conn.fetch("SELECT * FROM list_user_memberships($1);", verified_user_id)
        assert len(memberships) >= 1
        assert str(memberships[0]["org_id"]) == org_id
        assert memberships[0]["role"] == "Member"

    finally:
        await app_conn.close()
        await super_conn.execute("DELETE FROM organizations WHERE id = $1;", org_id)
        await super_conn.execute("DELETE FROM users WHERE id IN ($1, $2);", verified_user_id, unverified_user_id)
        await super_conn.close()
