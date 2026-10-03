import os
import uuid
import socket
from datetime import datetime, timezone
import pytest
import httpx
import clickhouse_connect
from clickhouse_connect.driver.exceptions import DatabaseError


def resolve_host(host: str) -> str:
    try:
        socket.gethostbyname(host)
        return host
    except socket.gaierror:
        return "127.0.0.1"


from pathlib import Path
from dotenv import dotenv_values

_env_vals = dotenv_values(Path(__file__).resolve().parent.parent / ".env")

CLICKHOUSE_HOST = resolve_host(os.getenv("CLICKHOUSE_HOST", "127.0.0.1"))
CLICKHOUSE_PORT = int(os.getenv("CLICKHOUSE_PORT", "8123"))

CH_ADMIN_PASSWORD = _env_vals.get("CLICKHOUSE_ADMIN_PASSWORD") or os.getenv("CLICKHOUSE_ADMIN_PASSWORD", "ch_admin_secret_dev_789")
CH_INGEST_PASSWORD = _env_vals.get("CLICKHOUSE_INGEST_PASSWORD") or os.getenv("CLICKHOUSE_INGEST_PASSWORD", "ch_ingest_secret_dev_abc")
CH_APP_PASSWORD = _env_vals.get("CLICKHOUSE_APP_PASSWORD") or os.getenv("CLICKHOUSE_APP_PASSWORD", "ch_app_secret_dev_def")
CH_WORKER_PASSWORD = _env_vals.get("CLICKHOUSE_WORKER_PASSWORD") or os.getenv("CLICKHOUSE_WORKER_PASSWORD", "ch_worker_secret_dev_ghi")


def get_ch_client(username: str, password: str = ""):
    return clickhouse_connect.get_client(
        host=CLICKHOUSE_HOST,
        port=CLICKHOUSE_PORT,
        username=username,
        password=password,
    )


def test_clickhouse_role_privilege_boundaries():
    """Verify ClickHouse RBAC matrix:

    - ingest cannot SELECT
    - app cannot INSERT
    - worker cannot write otel_spans
    - default user is restricted
    """
    admin_client = get_ch_client("microinsight_admin", CH_ADMIN_PASSWORD)
    ingest_client = get_ch_client("microinsight_ingest", CH_INGEST_PASSWORD)
    app_client = get_ch_client("microinsight_app", CH_APP_PASSWORD)
    worker_client = get_ch_client("microinsight_worker", CH_WORKER_PASSWORD)

    test_org = str(uuid.uuid4())
    insert_sql = (
        "INSERT INTO microinsight_telemetry.otel_spans "
        "(org_id, start_time, service_name, status_code, trace_id, span_id, span_name, span_kind, end_time, duration_ns) "
        "VALUES"
    )
    insert_body = f"('{test_org}', now(), 'test-service', 'OK', 'trace-1', 'span-1', 'test-span', 'SERVER', now(), 1000000)"

    # 1. microinsight_ingest: CAN insert via HTTP, CANNOT select
    res = httpx.post(
        f"http://{CLICKHOUSE_HOST}:{CLICKHOUSE_PORT}/?query={insert_sql}",
        auth=("microinsight_ingest", CH_INGEST_PASSWORD),
        content=insert_body,
    )
    assert res.status_code == 200, f"Ingest INSERT failed: {res.text}"

    # Ingest CANNOT SELECT from otel_spans
    with pytest.raises(DatabaseError, match="(?i)(access denied|not enough privileges)"):
        ingest_client.query("SELECT * FROM microinsight_telemetry.otel_spans LIMIT 1;")

    # Ingest CANNOT SELECT from otel_logs
    with pytest.raises(DatabaseError, match="(?i)(access denied|not enough privileges)"):
        ingest_client.query("SELECT * FROM microinsight_telemetry.otel_logs LIMIT 1;")

    # Ingest CANNOT SELECT from otel_metrics
    with pytest.raises(DatabaseError, match="(?i)(access denied|not enough privileges)"):
        ingest_client.query("SELECT * FROM microinsight_telemetry.otel_metrics LIMIT 1;")

    # 2. microinsight_app: CAN select, CANNOT insert
    app_res = app_client.query(
        f"SELECT count() FROM microinsight_telemetry.otel_spans WHERE org_id = '{test_org}';"
    )
    assert app_res.result_rows[0][0] >= 1

    app_insert_res = httpx.post(
        f"http://{CLICKHOUSE_HOST}:{CLICKHOUSE_PORT}/?query={insert_sql}",
        auth=("microinsight_app", CH_APP_PASSWORD),
        content=insert_body,
    )
    assert app_insert_res.status_code != 200
    assert "not enough privileges" in app_insert_res.text.lower() or "access denied" in app_insert_res.text.lower()

    # 3. microinsight_worker: CAN select spans and logs, CANNOT write otel_spans
    worker_spans = worker_client.query(
        f"SELECT count() FROM microinsight_telemetry.otel_spans WHERE org_id = '{test_org}';"
    )
    assert worker_spans.result_rows[0][0] >= 1

    worker_logs = worker_client.query("SELECT count() FROM microinsight_telemetry.otel_logs;")
    assert worker_logs.result_rows is not None

    worker_span_insert = httpx.post(
        f"http://{CLICKHOUSE_HOST}:{CLICKHOUSE_PORT}/?query={insert_sql}",
        auth=("microinsight_worker", CH_WORKER_PASSWORD),
        content=insert_body,
    )
    assert worker_span_insert.status_code != 200
    assert "not enough privileges" in worker_span_insert.text.lower() or "access denied" in worker_span_insert.text.lower()

    # Worker CAN write to service_metrics_1m rollup
    worker_rollup_res = httpx.post(
        f"http://{CLICKHOUSE_HOST}:{CLICKHOUSE_PORT}/?query=INSERT+INTO+microinsight_telemetry.service_metrics_1m+(org_id,window_start,service_name,request_count,error_count,updated_at)+VALUES",
        auth=("microinsight_worker", CH_WORKER_PASSWORD),
        content=f"('{test_org}', toDateTime('2026-11-20 12:00:00'), 'test-service', 100, 2, now())",
    )
    assert worker_rollup_res.status_code == 200, f"Worker rollup insert failed: {worker_rollup_res.text}"

    # 4. default user is restricted from microinsight_telemetry
    default_res = httpx.get(
        f"http://{CLICKHOUSE_HOST}:{CLICKHOUSE_PORT}/?query=SELECT+count()+FROM+microinsight_telemetry.otel_spans",
        auth=("default", ""),
    )
    assert default_res.status_code in (401, 403, 500)
    assert any(term in default_res.text.lower() for term in ["access denied", "not enough privileges", "authentication failed"])


def test_clickhouse_tenant_isolation():
    """Verify that ClickHouse queries parameterized by tenant A never return tenant B rows."""
    app_client = get_ch_client("microinsight_app", CH_APP_PASSWORD)

    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())

    insert_sql = (
        "INSERT INTO microinsight_telemetry.otel_spans "
        "(org_id, start_time, service_name, status_code, trace_id, span_id, span_name, span_kind, end_time, duration_ns) "
        "VALUES"
    )

    # Insert rows for Org A and Org B
    res_a_post = httpx.post(
        f"http://{CLICKHOUSE_HOST}:{CLICKHOUSE_PORT}/?query={insert_sql}",
        auth=("microinsight_ingest", CH_INGEST_PASSWORD),
        content=f"('{org_a}', now(), 'svc-a', 'OK', 'trace-a-1', 'span-a-1', 'req-a', 'SERVER', now(), 500000)",
    )
    assert res_a_post.status_code == 200

    res_b_post = httpx.post(
        f"http://{CLICKHOUSE_HOST}:{CLICKHOUSE_PORT}/?query={insert_sql}",
        auth=("microinsight_ingest", CH_INGEST_PASSWORD),
        content=f"('{org_b}', now(), 'svc-b', 'ERROR', 'trace-b-1', 'span-b-1', 'req-b', 'SERVER', now(), 900000)",
    )
    assert res_b_post.status_code == 200

    # Query for Org A
    res_a = app_client.query(
        f"SELECT DISTINCT org_id, service_name, trace_id FROM microinsight_telemetry.otel_spans WHERE org_id = '{org_a}';"
    )
    assert len(res_a.result_rows) >= 1
    for row in res_a.result_rows:
        assert str(row[0]) == org_a, f"Tenant leakage! Org A query returned row belonging to {row[0]}"
        assert row[1] == "svc-a"
        assert row[2] == "trace-a-1"

    # Query for Org B
    res_b = app_client.query(
        f"SELECT DISTINCT org_id, service_name, trace_id FROM microinsight_telemetry.otel_spans WHERE org_id = '{org_b}';"
    )
    assert len(res_b.result_rows) >= 1
    for row in res_b.result_rows:
        assert str(row[0]) == org_b, f"Tenant leakage! Org B query returned row belonging to {row[0]}"
        assert row[1] == "svc-b"
        assert row[2] == "trace-b-1"
