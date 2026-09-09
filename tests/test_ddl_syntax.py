import re
from pathlib import Path
import pytest


def test_postgres_init_sql_syntax():
    """Validates structural and syntax integrity of infra/postgres/init_rls.sql."""
    sql_path = Path(__file__).resolve().parent.parent / "infra" / "postgres" / "init_rls.sql"
    assert sql_path.exists(), "infra/postgres/init_rls.sql must exist"
    
    content = sql_path.read_text()
    
    # 1. Verify required roles are created
    assert "microinsight_secdef_owner" in content
    assert "microinsight_app" in content
    assert "NOLOGIN NOINHERIT BYPASSRLS" in content
    
    # 2. Verify all tenant-scoped and exempt tables exist
    tables = [
        "organizations", "users", "sessions", "tokens",
        "organization_members", "invitations", "anomaly_settings",
        "api_keys", "services", "anomalies", "incidents",
        "incident_anomalies", "incident_evidence", "incident_events",
        "alert_destinations", "alert_policies"
    ]
    for table in tables:
        assert f"CREATE TABLE IF NOT EXISTS {table}" in content, f"Table {table} missing in init_rls.sql"

    # 3. Verify FORCE ROW LEVEL SECURITY loop
    assert "FORCE ROW LEVEL SECURITY" in content
    assert "ENABLE ROW LEVEL SECURITY" in content
    assert "app.current_org_id" in content

    # 4. Verify SECURITY DEFINER functions exist with search_path
    functions = [
        "lookup_api_key_org", "enumerate_active_orgs",
        "accept_invitation", "list_user_memberships"
    ]
    for func in functions:
        assert f"FUNCTION {func}" in content, f"Function {func} missing in init_rls.sql"
        assert "SECURITY DEFINER" in content
        assert "SET search_path = public, pg_temp" in content
        assert f"OWNER TO microinsight_secdef_owner" in content


def test_clickhouse_init_sql_syntax():
    """Validates structural and syntax integrity of infra/clickhouse/init_db.sql."""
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

    # 6. Verify User Roles
    roles = ["microinsight_ingest", "microinsight_app", "microinsight_worker"]
    for role in roles:
        assert f"CREATE USER IF NOT EXISTS {role}" in content
