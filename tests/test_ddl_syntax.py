import re
from pathlib import Path
import pytest


def test_postgres_init_sql_syntax():
    """Validates that infra/postgres/init_rls.sql keeps ONLY role creation,

    and that tables, RLS, functions, and grants are in Alembic migration.
    """
    sql_path = Path(__file__).resolve().parent.parent / "infra" / "postgres" / "init_rls.sql"
    assert sql_path.exists(), "infra/postgres/init_rls.sql must exist"

    content = sql_path.read_text()

    # 1. Verify required roles are created in init_rls.sql
    assert "microinsight_secdef_owner" in content
    assert "microinsight_migrator" in content
    assert "microinsight_app" in content
    assert "NOLOGIN NOINHERIT BYPASSRLS" in content
    assert "NOSUPERUSER" in content
    assert "NOBYPASSRLS" in content

    # 2. Verify tables and functions are NOT in init_rls.sql (moved to Alembic)
    assert "CREATE TABLE" not in content, "Tables must be moved out of init_rls.sql into Alembic migration"
    assert "SECURITY DEFINER" not in content, "Functions must be moved out of init_rls.sql into Alembic migration"

    # 3. Verify Alembic initial migration contains all tables, FORCE RLS, policies, and functions
    migration_path = (
        Path(__file__).resolve().parent.parent
        / "backend"
        / "alembic"
        / "versions"
        / "0001_initial_rls_schema.py"
    )
    assert migration_path.exists(), "Alembic initial migration must exist"
    migration_content = migration_path.read_text()

    tables = [
        "organizations", "users", "sessions", "tokens",
        "organization_members", "invitations", "anomaly_settings",
        "api_keys", "services", "incidents",
        "incident_anomalies", "incident_evidence", "incident_events",
        "incident_assignments", "alert_destinations", "alert_policies"
    ]
    for table in tables:
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration_content, f"Table {table} missing in Alembic migration"

    assert "FORCE ROW LEVEL SECURITY" in migration_content
    assert "ENABLE ROW LEVEL SECURITY" in migration_content
    assert "tenant_isolation_policy" in migration_content
    assert "app.current_org_id" in migration_content

    functions = [
        "lookup_api_key", "accept_invitation", "list_user_memberships", "list_active_org_ids"
    ]
    for func in functions:
        assert f"FUNCTION {func}" in migration_content, f"Function {func} missing in Alembic migration"
        assert "SECURITY DEFINER" in migration_content
        assert "SET search_path = public, pg_temp" in migration_content
        assert "OWNER TO microinsight_secdef_owner" in migration_content


def test_clickhouse_init_sql_syntax():
    """Validates structural and syntax integrity of infra/clickhouse/init_db.sql and init_users.sh."""
    sql_path = Path(__file__).resolve().parent.parent / "infra" / "clickhouse" / "init_db.sql"
    assert sql_path.exists(), "infra/clickhouse/init_db.sql must exist"

    content = sql_path.read_text()

    # 1. Verify Database
    assert "CREATE DATABASE IF NOT EXISTS microinsight_telemetry" in content

    # 2. Verify Tables
    ch_tables = [
        "otel_spans", "otel_logs", "otel_metrics",
        "service_metrics_1m", "service_dependencies_windowed"
    ]
    for table in ch_tables:
        assert f"CREATE TABLE IF NOT EXISTS {table}" in content, f"ClickHouse table {table} missing"

    # 3. Verify Sort Keys lead with time
    assert "ORDER BY (org_id, start_time, service_name, status_code)" in content
    assert "ORDER BY (org_id, timestamp, service_name, severity_number)" in content
    assert "ORDER BY (org_id, timestamp, metric_name, service_name)" in content

    # 4. Verify ReplacingMergeTree and TTLs
    assert "ReplacingMergeTree(updated_at)" in content
    assert "TTL window_start + INTERVAL 90 DAY" in content

    # 5. Verify Quantiles TDigest Syntax
    assert "quantilesTDigest(0.5, 0.95, 0.99)" in content

    # 6. Verify User Creation Script
    users_sh_path = Path(__file__).resolve().parent.parent / "infra" / "clickhouse" / "init_users.sh"
    assert users_sh_path.exists(), "infra/clickhouse/init_users.sh must exist"
    sh_content = users_sh_path.read_text()

    users = ["microinsight_admin", "microinsight_ingest", "microinsight_app", "microinsight_worker"]
    for user in users:
        assert f"CREATE USER IF NOT EXISTS {user}" in sh_content, f"User {user} missing in init_users.sh"
        assert f"CLICKHOUSE_{user.replace('microinsight_', '').upper()}_PASSWORD" in sh_content
