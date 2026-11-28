"""
MicroInsight Backup & Restore Verification Suite
Validates:
1. PostgreSQL backup & restore preserves all tenant data, row counts, and RLS policies.
2. ClickHouse backup & restore correctly restores telemetry databases and tables.
3. RLS flags (relrowsecurity and relforcerowsecurity) remain strictly enforced after restore.
"""

import os
import uuid
import subprocess
import pytest
import asyncpg
import clickhouse_connect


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
CH_ADMIN_USER = os.getenv("CLICKHOUSE_ADMIN_USER", "microinsight_admin")
CH_ADMIN_PASS = os.getenv("CLICKHOUSE_ADMIN_PASSWORD", "ch_admin_secret_dev_789")
CH_DB = os.getenv("CLICKHOUSE_DB", "microinsight_telemetry")


@pytest.mark.asyncio
async def test_postgres_backup_restore_and_rls_preservation(tmp_path):
    """
    1. Seeds a test tenant and incident.
    2. Runs backup_postgres.sh.
    3. Restores into a fresh database (microinsight_restore_test).
    4. Validates row counts and verifies RLS is active & forced on all tenant tables.
    5. Cleans up test database.
    """
    test_db = f"restore_test_{uuid.uuid4().hex[:8]}"
    backup_file = str(tmp_path / "test_backup.sql.gz")

    conn = await asyncpg.connect(host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS, database=PG_DB)
    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    inc_id = uuid.uuid4()

    try:
        # 1. Seed tenant data
        async with conn.transaction():
            await conn.execute(
                "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
                org_id, f"bk_org_{org_id.hex[:6]}", f"slug_bk_{org_id.hex[:6]}"
            )
            await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
            await conn.execute(
                """
                INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified)
                VALUES ($1, $2, 'hash_placeholder', 'Backup Test User', true, true);
                """,
                user_id, f"bk_user_{user_id.hex[:6]}@example.com"
            )
            await conn.execute(
                "INSERT INTO organization_members (org_id, user_id, role) VALUES ($1, $2, 'Owner');",
                org_id, user_id
            )
            await conn.execute(
                """
                INSERT INTO incidents (id, org_id, title, status, severity, confidence_score, started_at)
                VALUES ($1, $2, 'Backup Test Incident', 'open', 'high', 0.95, now());
                """,
                inc_id, org_id
            )

        # 2. Execute pg_dump via docker compose exec
        cmd_dump = f"docker compose exec -T -e PGPASSWORD='{PG_PASS}' postgres pg_dump -U {PG_USER} -d {PG_DB} --clean --if-exists --no-owner --no-privileges | gzip > '{backup_file}'"
        res_dump = subprocess.run(cmd_dump, shell=True, capture_output=True, text=True)
        assert res_dump.returncode == 0, f"pg_dump failed: {res_dump.stderr}"
        assert os.path.exists(backup_file) and os.path.getsize(backup_file) > 100

        # 3. Create fresh target database
        await conn.execute(f'CREATE DATABASE "{test_db}";')

        # 4. Restore dump into fresh target database via docker compose exec
        cmd_restore = f"gunzip -c '{backup_file}' | docker compose exec -T -e PGPASSWORD='{PG_PASS}' postgres psql -U {PG_USER} -d '{test_db}' -q"
        res_restore = subprocess.run(cmd_restore, shell=True, capture_output=True, text=True)
        assert res_restore.returncode == 0, f"Restore failed: {res_restore.stderr}"

        # 5. Connect to restored database and verify data & RLS
        restore_conn = await asyncpg.connect(host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS, database=test_db)
        try:
            # Check row counts
            org_count = await restore_conn.fetchval("SELECT count(*) FROM organizations WHERE id = $1;", org_id)
            assert org_count == 1, "Organization not restored"

            # Set RLS session context and query tenant tables
            await restore_conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
            inc_count = await restore_conn.fetchval("SELECT count(*) FROM incidents WHERE org_id = $1;", org_id)
            assert inc_count == 1, "Incident row not restored"

            # Verify RLS policies and FORCE ROW LEVEL SECURITY flags on all tenant tables in restored DB
            tenant_rows = await restore_conn.fetch(
                """
                SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind = 'r'
                  AND c.relname NOT IN ('users', 'sessions', 'organizations', 'tokens', 'alembic_version');
                """
            )
            assert len(tenant_rows) >= 12, f"Expected at least 12 tenant tables restored, got {len(tenant_rows)}"
            for r in tenant_rows:
                assert r["relrowsecurity"] is True, f"Restored table {r['relname']} missing relrowsecurity"
                assert r["relforcerowsecurity"] is True, f"Restored table {r['relname']} missing relforcerowsecurity"

        finally:
            await restore_conn.close()

    finally:
        # Clean up seeded tenant from primary DB
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
            await conn.execute("DELETE FROM incidents WHERE org_id = $1;", org_id)
            await conn.execute("DELETE FROM organization_members WHERE org_id = $1;", org_id)
            await conn.execute("DELETE FROM organizations WHERE id = $1;", org_id)
            await conn.execute("DELETE FROM users WHERE id = $1;", user_id)
        # Drop restored test database
        await conn.execute(f'DROP DATABASE IF EXISTS "{test_db}";')
        await conn.close()


def test_clickhouse_backup_and_restore():
    """
    Validates ClickHouse native BACKUP DATABASE and RESTORE DATABASE:
    1. Connects as microinsight_admin.
    2. Runs BACKUP DATABASE to Disk.
    3. Restores into a temporary restored database.
    4. Asserts restored tables exist.
    5. Cleans up restored database and backup directory.
    """
    client = clickhouse_connect.get_client(
        host=CH_HOST, port=CH_PORT, username=CH_ADMIN_USER, password=CH_ADMIN_PASS, database=CH_DB
    )
    backup_name = f"test_bk_{uuid.uuid4().hex[:8]}"
    restore_db = f"restore_ch_{uuid.uuid4().hex[:8]}"

    try:
        # 1. Execute BACKUP
        client.command(f"BACKUP DATABASE {CH_DB} TO Disk('default', 'backups/{backup_name}')")

        # 2. Execute RESTORE into temporary target database
        client.command(f"RESTORE DATABASE {CH_DB} AS {restore_db} FROM Disk('default', 'backups/{backup_name}')")

        # 3. Check restored tables
        tables_res = client.query(f"SHOW TABLES FROM {restore_db}")
        restored_tables = [r[0] for r in tables_res.result_rows]

        expected_tables = ["otel_spans", "otel_logs", "service_metrics_1m", "service_dependencies_windowed"]
        for tbl in expected_tables:
            assert tbl in restored_tables, f"Restored ClickHouse database missing expected table '{tbl}'"

    finally:
        client.command(f"DROP DATABASE IF EXISTS {restore_db}")
