import uuid
from datetime import datetime, timezone, timedelta
import pytest
from httpx import AsyncClient, ASGITransport
import clickhouse_connect

from app.main import app
from app.config import settings
from app.ingest.auth import get_pg_pool
from app.core.security import hash_token


def get_ch_client(user: str = "microinsight_worker"):
    if user == "microinsight_ingest":
        pwd = settings.CLICKHOUSE_INGEST_PASSWORD
    elif user == "microinsight_app":
        pwd = settings.CLICKHOUSE_PASSWORD
    else:
        pwd = settings.CLICKHOUSE_WORKER_PASSWORD

    return clickhouse_connect.get_client(
        host=settings.CLICKHOUSE_HOST,
        port=settings.CLICKHOUSE_PORT,
        username=user,
        password=pwd,
        database=settings.CLICKHOUSE_DB if settings.CLICKHOUSE_DB != "default" else "microinsight_telemetry",
    )


async def create_test_session(org_id: str) -> str:
    """Helper creating a valid PostgreSQL session for testing session-authenticated endpoints."""
    pool = await get_pg_pool()
    token = f"sess_{uuid.uuid4().hex}"
    token_hash = hash_token(token)
    user_id = uuid.uuid4()
    org_uuid = uuid.UUID(org_id)

    async with pool.acquire() as conn:
        # Ensure org exists
        await conn.execute(
            """
            INSERT INTO organizations (id, name, slug, is_active)
            VALUES ($1, $2, $3, true)
            ON CONFLICT (id) DO NOTHING;
            """,
            org_uuid, f"Org {org_id[:8]}", f"org-{org_id[:8]}"
        )
        # Ensure user exists
        await conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified)
            VALUES ($1, $2, 'test_hash', 'Test User', true, true)
            ON CONFLICT (email) DO NOTHING;
            """,
            user_id, f"test_{user_id.hex[:8]}@example.com"
        )
        # Ensure organization membership exists under local tenant RLS context
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", str(org_uuid))
            await conn.execute(
                """
                INSERT INTO organization_members (org_id, user_id, role)
                VALUES ($1, $2, 'Owner')
                ON CONFLICT (org_id, user_id) DO NOTHING;
                """,
                org_uuid, user_id
            )
        # Create session
        await conn.execute(
            """
            INSERT INTO sessions (id, user_id, org_id, session_token_hash, expires_at)
            VALUES (gen_random_uuid(), $1, $2, $3, now() + INTERVAL '1 day');
            """,
            user_id, org_uuid, token_hash
        )
    return token


def _to_utc_dt(val):
    if isinstance(val, str):
        try:
            dt = datetime.fromisoformat(val)
        except ValueError:
            dt = datetime.strptime(val, "%Y-%m-%d %H:%M:%S")
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    if isinstance(val, datetime) and val.tzinfo is None:
        return val.replace(tzinfo=timezone.utc)
    return val


def insert_spans(span_rows):
    """Bulk insert span dicts into otel_spans as microinsight_ingest."""
    ch_ingest = get_ch_client(user="microinsight_ingest")
    data = []
    for s in span_rows:
        data.append([
            uuid.UUID(s["org_id"]),
            _to_utc_dt(s["start_time"]),
            s["service_name"],
            s.get("status_code", "OK"),
            s["trace_id"],
            s["span_id"],
            s.get("parent_span_id", ""),
            s.get("span_name", "test_op"),
            s.get("span_kind", "INTERNAL"),
            _to_utc_dt(s.get("end_time", s["start_time"])),
            s.get("duration_ns", 50_000_000),
            s.get("status_message", ""),
            s.get("attributes", {}),
        ])

    ch_ingest.insert(
        table="otel_spans",
        data=data,
        column_names=[
            "org_id", "start_time", "service_name", "status_code",
            "trace_id", "span_id", "parent_span_id", "span_name",
            "span_kind", "end_time", "duration_ns", "status_message",
            "attributes"
        ]
    )
    ch_ingest.close()


def insert_logs(log_rows):
    """Bulk insert log dicts into otel_logs as microinsight_ingest."""
    ch_ingest = get_ch_client(user="microinsight_ingest")
    data = []
    for l in log_rows:
        ts = _to_utc_dt(l["timestamp"])
        data.append([
            uuid.UUID(l["org_id"]),
            ts,
            l["service_name"],
            l.get("severity_number", 9),
            _to_utc_dt(l.get("observed_timestamp", l["timestamp"])),
            l.get("trace_id", ""),
            l.get("span_id", ""),
            l.get("severity_text", "INFO"),
            l["body"],
            l.get("attributes", {}),
            l.get("resources", {}),
        ])

    ch_ingest.insert(
        table="otel_logs",
        data=data,
        column_names=[
            "org_id", "timestamp", "service_name", "severity_number",
            "observed_timestamp", "trace_id", "span_id", "severity_text",
            "body", "attributes", "resources"
        ]
    )
    ch_ingest.close()


def insert_metrics(metric_rows):
    """Bulk insert metric dicts into otel_metrics as microinsight_ingest."""
    ch_ingest = get_ch_client(user="microinsight_ingest")
    data = []
    for m in metric_rows:
        data.append([
            uuid.UUID(m["org_id"]),
            _to_utc_dt(m["timestamp"]),
            m["metric_name"],
            m["service_name"],
            float(m["value"]),
            m.get("attributes", {}),
        ])

    ch_ingest.insert(
        table="otel_metrics",
        data=data,
        column_names=[
            "org_id", "timestamp", "metric_name", "service_name",
            "value", "attributes"
        ]
    )
    ch_ingest.close()


@pytest.mark.asyncio
async def test_cross_tenant_isolation_telemetry_explorers():
    """
    Validates strict cross-tenant isolation on logs, trace tree, and metrics.
    Tenant B cannot view Tenant A's telemetry under any circumstance.
    """
    tenant_a = str(uuid.uuid4())
    tenant_b = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    ts_str = now.strftime("%Y-%m-%d %H:%M:%S")

    # 1. Insert telemetry for Tenant A
    trace_id_a = uuid.uuid4().hex
    insert_logs([
        {
            "org_id": tenant_a,
            "timestamp": ts_str,
            "service_name": "tenant-a-service",
            "severity_number": 9,
            "severity_text": "INFO",
            "body": "Tenant A secret log message",
            "trace_id": trace_id_a,
            "attributes": {"tenant": "A"},
        }
    ])
    insert_spans([
        {
            "org_id": tenant_a,
            "start_time": ts_str,
            "service_name": "tenant-a-service",
            "trace_id": trace_id_a,
            "span_id": "span_a_001",
            "span_name": "Tenant A Operation",
            "attributes": {"confidential": "true"},
        }
    ])
    insert_metrics([
        {
            "org_id": tenant_a,
            "timestamp": ts_str,
            "service_name": "tenant-a-service",
            "metric_name": "process.cpu.utilization",
            "value": 0.42,
            "attributes": {"env": "prod"},
        }
    ])

    # 2. Authenticate as Tenant B
    token_b = await create_test_session(tenant_b)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", cookies={"session_token": token_b}) as client:
        # Query Logs as Tenant B
        res_logs = await client.get("/api/v1/telemetry/logs?time_range=1h")
        assert res_logs.status_code == 200
        logs_data = res_logs.json()
        assert len(logs_data["logs"]) == 0

        # Query Trace Tree as Tenant B for Tenant A's trace_id
        res_trace = await client.get(f"/api/v1/telemetry/spans/{trace_id_a}?time_range=1h")
        assert res_trace.status_code == 200
        trace_data = res_trace.json()
        assert trace_data["span_count"] == 0
        assert len(trace_data["spans"]) == 0

        # Query Metrics as Tenant B
        res_metrics = await client.get("/api/v1/telemetry/metrics?time_range=1h")
        assert res_metrics.status_code == 200
        metrics_data = res_metrics.json()
        assert len(metrics_data["metrics"]) == 0

    # 3. Authenticate as Tenant A and confirm Tenant A can see its own telemetry
    token_a = await create_test_session(tenant_a)
    async with AsyncClient(transport=transport, base_url="http://test", cookies={"session_token": token_a}) as client:
        res_logs_a = await client.get("/api/v1/telemetry/logs?time_range=1h")
        assert res_logs_a.status_code == 200
        assert len(res_logs_a.json()["logs"]) >= 1
        assert res_logs_a.json()["logs"][0]["service_name"] == "tenant-a-service"

        res_trace_a = await client.get(f"/api/v1/telemetry/spans/{trace_id_a}?time_range=1h")
        assert res_trace_a.status_code == 200
        assert res_trace_a.json()["span_count"] >= 1
        assert res_trace_a.json()["root_service"] == "tenant-a-service"

        res_metrics_a = await client.get("/api/v1/telemetry/metrics?time_range=1h")
        assert res_metrics_a.status_code == 200
        assert len(res_metrics_a.json()["metrics"]) >= 1


@pytest.mark.asyncio
async def test_sql_injection_payloads_in_all_filters():
    """
    Validates that malicious SQL injection strings in any query parameter
    are strictly parameterized and do not compromise ClickHouse.
    """
    org_id = str(uuid.uuid4())
    token = await create_test_session(org_id)

    sqli_payloads = [
        "' OR '1'='1",
        "'; DROP TABLE otel_logs; --",
        "' UNION SELECT * FROM otel_spans --",
        "admin'--",
        "1; SELECT sleep(5); --",
        "\" OR \"\"=\"",
    ]

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", cookies={"session_token": token}) as client:
        for payload in sqli_payloads:
            # 1. Logs filters (safe parameterized query, non-matching trace_id skipped here)
            res = await client.get(
                "/api/v1/telemetry/logs",
                params={"service": payload, "severity": payload, "query": payload},
            )
            assert res.status_code == 200, f"SQLi failed in logs: {payload}"
            assert "logs" in res.json()

            # 2. Trace tree filter: non-hex payload is rejected with 400 before DB scan
            res_trace = await client.get(
                f"/api/v1/telemetry/spans/{payload}",
                params={"time_range": "1h"},
            )
            assert res_trace.status_code == 400, f"Expected 400 for malformed trace ID: {payload}"
            assert "trace_id" in res_trace.json()["detail"].lower()

            # 3. Metrics filters
            res_metrics = await client.get(
                "/api/v1/telemetry/metrics",
                params={"service": payload, "metric_name": payload, "time_range": "1h"},
            )
            assert res_metrics.status_code == 200, f"SQLi failed in metrics: {payload}"
            assert "metrics" in res_metrics.json()


@pytest.mark.asyncio
async def test_oversized_time_range_rejected():
    """
    Validates that queries with time windows > 30 days are rejected with HTTP 400.
    """
    org_id = str(uuid.uuid4())
    token = await create_test_session(org_id)

    now = datetime.now(timezone.utc)
    start_oversized = (now - timedelta(days=35)).isoformat()
    end_curr = now.isoformat()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", cookies={"session_token": token}) as client:
        # 1. Logs > 30d
        res_logs = await client.get(
            "/api/v1/telemetry/logs",
            params={"start_time": start_oversized, "end_time": end_curr},
        )
        assert res_logs.status_code == 400
        assert "30-day" in res_logs.json()["detail"]

        # 2. Trace Tree > 30d
        res_trace = await client.get(
            "/api/v1/telemetry/spans/0123456789abcdef0123456789abcdef",
            params={"start_time": start_oversized, "end_time": end_curr},
        )
        assert res_trace.status_code == 400
        assert "30-day" in res_trace.json()["detail"]

        # 3. Metrics > 30d
        res_metrics = await client.get(
            "/api/v1/telemetry/metrics",
            params={"start_time": start_oversized, "end_time": end_curr},
        )
        assert res_metrics.status_code == 400
        assert "30-day" in res_metrics.json()["detail"]


@pytest.mark.asyncio
async def test_logs_pagination_correctness():
    """
    Validates cursor-based pagination on /api/v1/telemetry/logs.
    """
    org_id = str(uuid.uuid4())
    token = await create_test_session(org_id)
    now = datetime.now(timezone.utc)

    # Insert 6 distinct logs
    log_rows = []
    for idx in range(6):
        t = now - timedelta(seconds=idx * 10)
        log_rows.append({
            "org_id": org_id,
            "timestamp": t.strftime("%Y-%m-%d %H:%M:%S"),
            "service_name": "pagination-svc",
            "severity_number": 9,
            "severity_text": "INFO",
            "body": f"Pageable log item index {idx:02d}",
        })
    insert_logs(log_rows)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", cookies={"session_token": token}) as client:
        # Page 1: limit 2
        res1 = await client.get(
            "/api/v1/telemetry/logs",
            params={"service": "pagination-svc", "limit": 2},
        )
        assert res1.status_code == 200
        data1 = res1.json()
        assert len(data1["logs"]) == 2
        assert data1["next_cursor"] == "2"
        p1_bodies = [l["body"] for l in data1["logs"]]

        # Page 2: limit 2, cursor 2
        res2 = await client.get(
            "/api/v1/telemetry/logs",
            params={"service": "pagination-svc", "limit": 2, "cursor": data1["next_cursor"]},
        )
        assert res2.status_code == 200
        data2 = res2.json()
        assert len(data2["logs"]) == 2
        assert data2["next_cursor"] == "4"
        p2_bodies = [l["body"] for l in data2["logs"]]

        # Verify page sets do not overlap
        assert set(p1_bodies).isdisjoint(set(p2_bodies))


@pytest.mark.asyncio
async def test_trace_tree_hierarchy_assembly():
    """
    Validates that spans belonging to a distributed trace are properly assembled
    into a hierarchical tree with children attached to parent spans.
    """
    org_id = str(uuid.uuid4())
    token = await create_test_session(org_id)
    trace_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    ts_str = now.strftime("%Y-%m-%d %H:%M:%S")

    # Root span -> child client span -> grandchild server span
    spans = [
        {
            "org_id": org_id,
            "start_time": ts_str,
            "service_name": "root-gateway",
            "trace_id": trace_id,
            "span_id": "span_root",
            "parent_span_id": "",
            "span_name": "GET /checkout",
            "span_kind": "SERVER",
            "duration_ns": 120_000_000,
        },
        {
            "org_id": org_id,
            "start_time": ts_str,
            "service_name": "root-gateway",
            "trace_id": trace_id,
            "span_id": "span_client_call",
            "parent_span_id": "span_root",
            "span_name": "RPC call payment",
            "span_kind": "CLIENT",
            "duration_ns": 90_000_000,
        },
        {
            "org_id": org_id,
            "start_time": ts_str,
            "service_name": "payment-backend",
            "trace_id": trace_id,
            "span_id": "span_server_exec",
            "parent_span_id": "span_client_call",
            "span_name": "Process Payment",
            "span_kind": "SERVER",
            "duration_ns": 85_000_000,
        },
    ]
    insert_spans(spans)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", cookies={"session_token": token}) as client:
        res = await client.get(f"/api/v1/telemetry/spans/{trace_id}?time_range=1h")
        assert res.status_code == 200
        data = res.json()
        assert data["trace_id"] == trace_id
        assert data["root_service"] == "root-gateway"
        assert data["span_count"] == 3
        assert len(data["spans"]) == 1  # 1 top-level root span
        root = data["spans"][0]
        assert root["span_id"] == "span_root"
        assert len(root["children"]) == 1
        client_child = root["children"][0]
        assert client_child["span_id"] == "span_client_call"
        assert len(client_child["children"]) == 1
        grandchild = client_child["children"][0]
        assert grandchild["span_id"] == "span_server_exec"
        assert grandchild["service_name"] == "payment-backend"


@pytest.mark.asyncio
async def test_trace_id_validation_malformed_returns_400():
    """
    Validates that any non-32-hex trace ID is rejected upfront with HTTP 400
    on both /api/v1/telemetry/spans/{trace_id} and /api/v1/telemetry/logs?trace_id={trace_id}.
    """
    import urllib.parse
    org_id = str(uuid.uuid4())
    token = await create_test_session(org_id)

    malformed_trace_ids = [
        "short",
        "12345",
        "xyz_not_hex_0123456789abcdef0123",
        "0123456789abcdef0123456789abcdef0",  # 33 chars
        "0123456789abcdef0123456789abcde",   # 31 chars
        "..etc.passwd",
        "' OR 1=1 --",
        "span; DROP TABLE otel_spans;",
    ]

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", cookies={"session_token": token}) as client:
        for malformed in malformed_trace_ids:
            # 1. Spans trace tree (URL-encoded path param)
            encoded = urllib.parse.quote(malformed, safe="")
            res_trace = await client.get(f"/api/v1/telemetry/spans/{encoded}")
            assert res_trace.status_code == 400, f"Expected 400 for trace ID '{malformed}'"
            assert "must be 32 hexadecimal characters" in res_trace.json()["detail"]

            # 2. Logs trace_id filter
            res_logs = await client.get("/api/v1/telemetry/logs", params={"trace_id": malformed})
            assert res_logs.status_code == 400, f"Expected 400 for log trace_id '{malformed}'"
            assert "must be 32 hexadecimal characters" in res_logs.json()["detail"]


@pytest.mark.asyncio
async def test_clickhouse_query_limits_enforced():
    """
    Validates that queries exceeding max_rows_to_read or attempting to modify settings
    are stopped by ClickHouse read-only user limits on microinsight_app (DB::Exception code 158 / 164).
    """
    from app.query.telemetry import telemetry_query_service
    from clickhouse_connect.driver.exceptions import DatabaseError

    client = telemetry_query_service._get_client()

    # 1. Server-side max_rows_to_read limit (1,000,000 max rows)
    with pytest.raises(DatabaseError) as exc_info_rows:
        client.query("SELECT count() FROM numbers(2000000)")
    assert "TOO_MANY_ROWS" in str(exc_info_rows.value) or "158" in str(exc_info_rows.value)

    # 2. Server-side readonly = 1 limit (cannot modify settings in readonly mode)
    with pytest.raises(DatabaseError) as exc_info_ro:
        client.query("SET max_rows_to_read = 50")
    assert "READONLY" in str(exc_info_ro.value) or "164" in str(exc_info_ro.value)

    client.close()


@pytest.mark.asyncio
async def test_telemetry_rate_limiting_per_user():
    """
    Validates per-user rate limiting on analytical telemetry endpoints:
    - 60 requests per minute allowed
    - 61st request rejected with HTTP 429 and 'Retry-After: 60'
    - Another user is not impacted (per-user scoping)
    """
    org_id_1 = str(uuid.uuid4())
    org_id_2 = str(uuid.uuid4())
    token_1 = await create_test_session(org_id_1)
    token_2 = await create_test_session(org_id_2)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", cookies={"session_token": token_1}) as client_1, \
               AsyncClient(transport=transport, base_url="http://test", cookies={"session_token": token_2}) as client_2:
        # User 1 issues 60 requests -> all 200 OK
        for _ in range(60):
            res = await client_1.get("/api/v1/telemetry/logs?time_range=1h")
            assert res.status_code == 200

        # User 1 issues 61st request -> HTTP 429
        res_blocked = await client_1.get("/api/v1/telemetry/logs?time_range=1h")
        assert res_blocked.status_code == 429
        assert res_blocked.headers.get("retry-after") == "60"
        assert "rate limit exceeded" in res_blocked.json()["detail"].lower()

        # User 2 makes a request -> 200 OK (not throttled by User 1's usage)
        res_user2 = await client_2.get("/api/v1/telemetry/logs?time_range=1h")
        assert res_user2.status_code == 200

        # User 2 tests log search rate limit (20 req/min when query parameter is supplied)
        for _ in range(20):
            res_search = await client_2.get("/api/v1/telemetry/logs?query=timeout")
            assert res_search.status_code == 200

        # User 2 21st search request -> HTTP 429
        res_search_blocked = await client_2.get("/api/v1/telemetry/logs?query=timeout")
        assert res_search_blocked.status_code == 429
        assert "log search rate limit exceeded (20 req/min)" in res_search_blocked.json()["detail"].lower()


@pytest.mark.asyncio
async def test_attribute_redaction_at_ingest_and_log_explorer():
    """
    Validates that arbitrary attribute keys containing authorization, cookie, set-cookie,
    or password are redacted to [REDACTED] at ingestion, and the log explorer endpoint
    never exposes sensitive credentials.
    """
    from app.ingest.redaction import redact_and_truncate_attributes

    raw_attributes = {
        "http.authorization": "Bearer super_secret_token_12345",
        "auth.cookie": "session_id=abcdef123456",
        "response.set-cookie": "remember_token=xyz987",
        "user.password": "P@ssw0rd1234!",
        "custom_password_field": "SuperSecret!",
        "service.name": "payment-auth-gateway",
        "environment": "production",
    }

    # 1. Pipeline redaction function verification
    cleaned = redact_and_truncate_attributes(raw_attributes)
    assert cleaned["http.authorization"] == "[REDACTED]"
    assert cleaned["auth.cookie"] == "[REDACTED]"
    assert cleaned["response.set-cookie"] == "[REDACTED]"
    assert cleaned["user.password"] == "[REDACTED]"
    assert cleaned["custom_password_field"] == "[REDACTED]"
    assert cleaned["service.name"] == "payment-auth-gateway"
    assert cleaned["environment"] == "production"

    # 2. Ingest into ClickHouse otel_logs and verify via API endpoint
    org_id = str(uuid.uuid4())
    token = await create_test_session(org_id)
    now = datetime.now(timezone.utc)
    ts_str = now.strftime("%Y-%m-%d %H:%M:%S")

    insert_logs([
        {
            "org_id": org_id,
            "timestamp": ts_str,
            "service_name": "redaction-test-service",
            "severity_number": 9,
            "severity_text": "INFO",
            "body": "User login attempt with credentials",
            "attributes": cleaned,
        }
    ])

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", cookies={"session_token": token}) as client:
        res = await client.get("/api/v1/telemetry/logs?service=redaction-test-service")
        assert res.status_code == 200
        logs = res.json()["logs"]
        assert len(logs) >= 1
        log_attrs = logs[0]["attributes"]
        assert log_attrs["http.authorization"] == "[REDACTED]"
        assert log_attrs["auth.cookie"] == "[REDACTED]"
        assert log_attrs["response.set-cookie"] == "[REDACTED]"
        assert log_attrs["user.password"] == "[REDACTED]"
        assert log_attrs["custom_password_field"] == "[REDACTED]"
        assert log_attrs["service.name"] == "payment-auth-gateway"
        # Confirm no plaintext sensitive values leaked
        raw_values = [
            "Bearer super_secret_token_12345",
            "session_id=abcdef123456",
            "remember_token=xyz987",
            "P@ssw0rd1234!",
            "SuperSecret!",
        ]
        for val in raw_values:
            assert val not in str(log_attrs)

