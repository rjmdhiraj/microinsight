import uuid
from datetime import datetime, timezone, timedelta
import pytest
import clickhouse_connect
from httpx import AsyncClient

from app.config import settings
from app.ingest.auth import get_pg_pool
from app.core.security import hash_token
from engine.rollup import recompute_window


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


def insert_spans(span_rows):
    """Bulk insert span dicts into otel_spans as microinsight_ingest."""
    ch_ingest = get_ch_client(user="microinsight_ingest")
    data = []
    for s in span_rows:
        data.append([
            uuid.UUID(s["org_id"]),
            s["start_time"],
            s["service_name"],
            s.get("status_code", "OK"),
            s["trace_id"],
            s["span_id"],
            s.get("parent_span_id", ""),
            s.get("span_name", "test_op"),
            s.get("span_kind", "INTERNAL"),
            s.get("end_time", s["start_time"]),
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


def test_colliding_trace_and_span_ids_across_two_tenants():
    """
    Two tenants with deliberately COLLIDING trace and span IDs must never see each other's callers.
    Matching on parent_span_id must strictly enforce s.org_id = c.org_id.
    """
    ch = get_ch_client()
    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())

    shared_trace_id = "colliding_trace_9999999999999999"
    shared_client_span_id = "client_span_8888"
    shared_server_span_id = "server_span_7777"

    base_time = datetime(2026, 11, 20, 14, 0, 15, tzinfo=timezone.utc)
    w_start = datetime(2026, 11, 20, 14, 0, 0, tzinfo=timezone.utc)
    w_end = datetime(2026, 11, 20, 14, 1, 0, tzinfo=timezone.utc)

    # Tenant A: service-a (CLIENT) calls service-b (SERVER)
    spans_a = [
        {
            "org_id": org_a, "start_time": base_time, "service_name": "tenant-a-caller",
            "trace_id": shared_trace_id, "span_id": shared_client_span_id, "parent_span_id": "",
            "span_kind": "CLIENT", "attributes": {"peer.service": "tenant-a-callee"}
        },
        {
            "org_id": org_a, "start_time": base_time + timedelta(milliseconds=2), "service_name": "tenant-a-callee",
            "trace_id": shared_trace_id, "span_id": shared_server_span_id, "parent_span_id": shared_client_span_id,
            "span_kind": "SERVER", "attributes": {}
        }
    ]

    # Tenant B: tenant-b-client (CLIENT) calls tenant-b-target (SERVER) with IDENTICAL trace_id and span_ids
    spans_b = [
        {
            "org_id": org_b, "start_time": base_time, "service_name": "tenant-b-caller",
            "trace_id": shared_trace_id, "span_id": shared_client_span_id, "parent_span_id": "",
            "span_kind": "CLIENT", "attributes": {"peer.service": "tenant-b-callee"}
        },
        {
            "org_id": org_b, "start_time": base_time + timedelta(milliseconds=2), "service_name": "tenant-b-callee",
            "trace_id": shared_trace_id, "span_id": shared_server_span_id, "parent_span_id": shared_client_span_id,
            "span_kind": "SERVER", "attributes": {}
        }
    ]

    insert_spans(spans_a + spans_b)
    recompute_window(ch, w_start, w_end)

    # Check Tenant A dependencies in ClickHouse
    res_a = ch.query(
        f"SELECT caller_service, callee_service, call_count "
        f"FROM service_dependencies_windowed FINAL "
        f"WHERE org_id = '{org_a}' AND window_start = '{w_start.strftime('%Y-%m-%d %H:%M:%S')}'"
    )
    edges_a = {(r[0], r[1]): r[2] for r in res_a.result_rows}
    assert ("tenant-a-caller", "tenant-a-callee") in edges_a
    assert edges_a[("tenant-a-caller", "tenant-a-callee")] == 1
    # Verify Tenant A has NO knowledge of Tenant B
    assert not any("tenant-b" in f"{k[0]} {k[1]}" for k in edges_a)

    # Check Tenant B dependencies in ClickHouse
    res_b = ch.query(
        f"SELECT caller_service, callee_service, call_count "
        f"FROM service_dependencies_windowed FINAL "
        f"WHERE org_id = '{org_b}' AND window_start = '{w_start.strftime('%Y-%m-%d %H:%M:%S')}'"
    )
    edges_b = {(r[0], r[1]): r[2] for r in res_b.result_rows}
    assert ("tenant-b-caller", "tenant-b-callee") in edges_b
    assert edges_b[("tenant-b-caller", "tenant-b-callee")] == 1
    # Verify Tenant B has NO knowledge of Tenant A
    assert not any("tenant-a" in f"{k[0]} {k[1]}" for k in edges_b)


def test_idempotent_recompute_does_not_change_counts():
    """
    Recomputing the same window twice must not change any count (idempotence).
    ReplacingMergeTree(updated_at) deduplicates when queried with FINAL.
    """
    ch = get_ch_client()
    org_id = str(uuid.uuid4())
    trace_id = "trace_idempotency_1111"
    c_span = "c_span_1111"
    s_span = "s_span_1111"

    w_start = datetime(2026, 11, 20, 15, 0, 0, tzinfo=timezone.utc)
    w_end = datetime(2026, 11, 20, 15, 1, 0, tzinfo=timezone.utc)
    t = w_start + timedelta(seconds=10)

    spans = [
        {
            "org_id": org_id, "start_time": t, "service_name": "idemp-client",
            "trace_id": trace_id, "span_id": c_span, "parent_span_id": "",
            "span_kind": "CLIENT", "attributes": {}
        },
        {
            "org_id": org_id, "start_time": t + timedelta(milliseconds=5), "service_name": "idemp-server",
            "trace_id": trace_id, "span_id": s_span, "parent_span_id": c_span,
            "span_kind": "SERVER", "attributes": {}
        }
    ]
    insert_spans(spans)

    # Pass 1
    recompute_window(ch, w_start, w_end)
    res1_dep = ch.query(
        f"SELECT call_count FROM service_dependencies_windowed FINAL "
        f"WHERE org_id = '{org_id}' AND caller_service = 'idemp-client' AND callee_service = 'idemp-server'"
    )
    res1_metric = ch.query(
        f"SELECT request_count FROM service_metrics_1m FINAL "
        f"WHERE org_id = '{org_id}' AND service_name = 'idemp-server'"
    )
    assert res1_dep.result_rows[0][0] == 1
    assert res1_metric.result_rows[0][0] == 1

    # Pass 2: Recompute the EXACT SAME window
    recompute_window(ch, w_start, w_end)
    res2_dep = ch.query(
        f"SELECT call_count FROM service_dependencies_windowed FINAL "
        f"WHERE org_id = '{org_id}' AND caller_service = 'idemp-client' AND callee_service = 'idemp-server'"
    )
    res2_metric = ch.query(
        f"SELECT request_count FROM service_metrics_1m FINAL "
        f"WHERE org_id = '{org_id}' AND service_name = 'idemp-server'"
    )
    # Counts must NOT double; must remain strictly 1
    assert res2_dep.result_rows[0][0] == 1, "Idempotence failure: call_count changed on second recompute!"
    assert res2_metric.result_rows[0][0] == 1, "Idempotence failure: request_count changed on second recompute!"


def test_late_span_arrival_updates_window():
    """
    Late span arrival into a previously computed window updates the rollup accurately.
    """
    ch = get_ch_client()
    org_id = str(uuid.uuid4())
    w_start = datetime(2026, 11, 20, 16, 0, 0, tzinfo=timezone.utc)
    w_end = datetime(2026, 11, 20, 16, 1, 0, tzinfo=timezone.utc)
    t = w_start + timedelta(seconds=20)

    # Initial span
    insert_spans([{
        "org_id": org_id, "start_time": t, "service_name": "late-test-svc",
        "trace_id": "late_tr_1", "span_id": "sp_1", "parent_span_id": "",
        "span_kind": "SERVER", "attributes": {}
    }])
    recompute_window(ch, w_start, w_end)

    res_initial = ch.query(
        f"SELECT request_count FROM service_metrics_1m FINAL "
        f"WHERE org_id = '{org_id}' AND service_name = 'late-test-svc'"
    )
    assert res_initial.result_rows[0][0] == 1

    # Late span arrives for that same window
    insert_spans([{
        "org_id": org_id, "start_time": t + timedelta(seconds=5), "service_name": "late-test-svc",
        "trace_id": "late_tr_2", "span_id": "sp_2", "parent_span_id": "",
        "span_kind": "SERVER", "attributes": {}
    }])
    # Recomputing the window absorbs the late span
    recompute_window(ch, w_start, w_end)

    res_updated = ch.query(
        f"SELECT request_count FROM service_metrics_1m FINAL "
        f"WHERE org_id = '{org_id}' AND service_name = 'late-test-svc'"
    )
    assert res_updated.result_rows[0][0] == 2, "Late span was not correctly absorbed on recompute!"


def test_inferred_db_node_appears_once_and_no_double_counting():
    """
    1. Inferred nodes (DB, Cache) from CLIENT spans with no child SERVER span.
    2. Multiple DB queries to the same database produce ONE node and ONE edge with call_count = N.
    3. Calls between two instrumented services do NOT produce redundant hostname edges (LEFT ANTI JOIN).
    """
    ch = get_ch_client()
    org_id = str(uuid.uuid4())
    w_start = datetime(2026, 11, 20, 17, 0, 0, tzinfo=timezone.utc)
    w_end = datetime(2026, 11, 20, 17, 1, 0, tzinfo=timezone.utc)
    t = w_start + timedelta(seconds=15)

    spans = []

    # 1. 5 database calls to postgresql:orders_db with NO child server spans
    for i in range(5):
        spans.append({
            "org_id": org_id, "start_time": t + timedelta(seconds=i), "service_name": "order-service",
            "trace_id": f"db_trace_{i}", "span_id": f"db_span_{i}", "parent_span_id": "",
            "span_kind": "CLIENT",
            "attributes": {"db.system": "postgresql", "db.name": "orders_db", "server.address": "pg.internal"}
        })

    # 2. 1 instrumented call: order-service (CLIENT) -> payment-service (SERVER)
    # The client span has net.peer.name = 'payment-service.internal'
    spans.append({
        "org_id": org_id, "start_time": t, "service_name": "order-service",
        "trace_id": "inst_trace_1", "span_id": "inst_c_1", "parent_span_id": "",
        "span_kind": "CLIENT",
        "attributes": {"net.peer.name": "payment-service.internal"}
    })
    spans.append({
        "org_id": org_id, "start_time": t + timedelta(milliseconds=2), "service_name": "payment-service",
        "trace_id": "inst_trace_1", "span_id": "inst_s_1", "parent_span_id": "inst_c_1",
        "span_kind": "SERVER",
        "attributes": {}
    })

    insert_spans(spans)
    recompute_window(ch, w_start, w_end)

    res = ch.query(
        f"SELECT caller_service, callee_service, call_count "
        f"FROM service_dependencies_windowed FINAL "
        f"WHERE org_id = '{org_id}' AND window_start = '{w_start.strftime('%Y-%m-%d %H:%M:%S')}'"
    )
    edges = {(r[0], r[1]): r[2] for r in res.result_rows}

    # 1. Inferred DB node exists with exactly 5 calls
    assert ("order-service", "postgresql:orders_db") in edges
    assert edges[("order-service", "postgresql:orders_db")] == 5

    # 2. Instrumented service edge exists with 1 call
    assert ("order-service", "payment-service") in edges
    assert edges[("order-service", "payment-service")] == 1

    # 3. No double-counting: 'payment-service.internal' must NOT appear as an edge or inferred node!
    assert ("order-service", "payment-service.internal") not in edges
    assert not any("payment-service.internal" in k[1] for k in edges), \
        "Instrumented service call leaked as an inferred hostname edge!"


@pytest.mark.asyncio
async def test_topology_and_services_endpoints_org_scoped(async_client: AsyncClient):
    """
    Validates GET /api/v1/services/topology, GET /api/v1/services, GET /api/v1/overview/series:
    - Session authentication enforced (401 if missing/invalid)
    - Responses strictly org-scoped (Tenant A never sees Tenant B nodes/edges)
    - Returns proper schema shapes with nodes and edges
    """
    ch = get_ch_client()
    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    w_end = now
    w_start = now - timedelta(minutes=1)
    t = w_start + timedelta(seconds=10)

    # Org A: frontend -> api-gateway
    insert_spans([
        {"org_id": org_a, "start_time": t, "service_name": "org-a-fe", "trace_id": "tr_a", "span_id": "c_a", "span_kind": "CLIENT"},
        {"org_id": org_a, "start_time": t + timedelta(milliseconds=1), "service_name": "org-a-gw", "trace_id": "tr_a", "span_id": "s_a", "parent_span_id": "c_a", "span_kind": "SERVER"},
    ])

    # Org B: mobile-app -> auth-server
    insert_spans([
        {"org_id": org_b, "start_time": t, "service_name": "org-b-mobile", "trace_id": "tr_b", "span_id": "c_b", "span_kind": "CLIENT"},
        {"org_id": org_b, "start_time": t + timedelta(milliseconds=1), "service_name": "org-b-auth", "trace_id": "tr_b", "span_id": "s_b", "parent_span_id": "c_b", "span_kind": "SERVER"},
    ])

    recompute_window(ch, w_start, w_end)

    # 1. Unauthorized request without session token returns 401
    unauth_res = await async_client.get("/api/v1/services/topology")
    assert unauth_res.status_code == 401

    # 2. Authenticated requests with sessions
    token_a = await create_test_session(org_a)
    token_b = await create_test_session(org_b)

    # Org A topology request
    res_a = await async_client.get(
        "/api/v1/services/topology",
        headers={"Cookie": f"session_token={token_a}"}
    )
    assert res_a.status_code == 200
    data_a = res_a.json()
    edge_sources_a = [e["source"] for e in data_a["edges"]]
    edge_targets_a = [e["target"] for e in data_a["edges"]]
    assert "org-a-fe" in edge_sources_a
    assert "org-a-gw" in edge_targets_a
    # Ensure Org A sees ZERO nodes/edges from Org B
    assert not any("org-b" in e["source"] or "org-b" in e["target"] for e in data_a["edges"])

    # Org B topology request
    res_b = await async_client.get(
        "/api/v1/services/topology",
        headers={"Cookie": f"session_token={token_b}"}
    )
    assert res_b.status_code == 200
    data_b = res_b.json()
    edge_sources_b = [e["source"] for e in data_b["edges"]]
    edge_targets_b = [e["target"] for e in data_b["edges"]]
    assert "org-b-mobile" in edge_sources_b
    assert "org-b-auth" in edge_targets_b
    # Ensure Org B sees ZERO nodes/edges from Org A
    assert not any("org-a" in e["source"] or "org-a" in e["target"] for e in data_b["edges"])

    # 3. Test GET /api/v1/services
    svc_res_a = await async_client.get(
        "/api/v1/services",
        headers={"Cookie": f"session_token={token_a}"}
    )
    assert svc_res_a.status_code == 200
    svc_data_a = svc_res_a.json()
    assert len(svc_data_a["services"]) >= 1
    assert any(s["name"] == "org-a-gw" for s in svc_data_a["services"])
    assert not any("org-b" in s["name"] for s in svc_data_a["services"])

    # 4. Test GET /api/v1/overview/series
    overview_res_a = await async_client.get(
        "/api/v1/overview/series?time_range=1h&step_seconds=60",
        headers={"Cookie": f"session_token={token_a}"}
    )
    assert overview_res_a.status_code == 200
    overview_data = overview_res_a.json()
    assert overview_data["time_range"] == "1h"
    assert len(overview_data["points"]) >= 1


@pytest.mark.asyncio
async def test_trace_with_missing_client_span(async_client: AsyncClient):
    """
    Validates that a trace containing a SERVER span with a parent_span_id
    referencing a missing/dropped CLIENT span is handled gracefully:
    - Span aggregates into service_metrics_1m cleanly
    - No phantom or broken edges are created in service_dependencies_windowed
    - Service endpoints and topology endpoints respond with 200 OK
    """
    org_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    w_start = now - timedelta(minutes=10)
    w_end = w_start + timedelta(minutes=1)

    trace_id = f"trace_missing_client_{uuid.uuid4().hex[:12]}"
    server_span_id = uuid.uuid4().hex[:16]
    orphan_parent_id = "orphan_parent_0001"

    # Insert only the SERVER span (CLIENT span is intentionally omitted/missing)
    orphan_server_span = {
        "org_id": org_id,
        "start_time": w_start + timedelta(seconds=25),
        "service_name": "orphan-receiver-svc",
        "status_code": "OK",
        "trace_id": trace_id,
        "span_id": server_span_id,
        "parent_span_id": orphan_parent_id,
        "span_name": "handle_request",
        "span_kind": "SERVER",
        "duration_ns": 42_000_000,
    }
    insert_spans([orphan_server_span])

    # Recompute window
    ch_worker = get_ch_client(user="microinsight_worker")
    recompute_window(ch_worker, w_start, w_end)

    # Verify service_metrics_1m contains orphan-receiver-svc
    metrics_row = ch_worker.query(
        """
        SELECT service_name, request_count
        FROM service_metrics_1m FINAL
        WHERE org_id = %(org_id)s AND window_start = %(w_start)s AND service_name = 'orphan-receiver-svc'
        """,
        parameters={"org_id": org_id, "w_start": w_start}
    ).result_rows
    assert len(metrics_row) == 1
    assert metrics_row[0][0] == "orphan-receiver-svc"
    assert metrics_row[0][1] == 1

    # Verify no dependencies were matched for orphan-receiver-svc as a callee
    dep_rows = ch_worker.query(
        """
        SELECT caller_service, callee_service
        FROM service_dependencies_windowed FINAL
        WHERE org_id = %(org_id)s AND window_start = %(w_start)s AND callee_service = 'orphan-receiver-svc'
        """,
        parameters={"org_id": org_id, "w_start": w_start}
    ).result_rows
    assert len(dep_rows) == 0

    # Verify API endpoints work with session auth
    session_token = await create_test_session(org_id)
    svc_res = await async_client.get(
        "/api/v1/services",
        headers={"Cookie": f"session_token={session_token}"}
    )
    assert svc_res.status_code == 200
    svc_data = svc_res.json()
    assert any(s["name"] == "orphan-receiver-svc" for s in svc_data["services"])

    top_res = await async_client.get(
        "/api/v1/services/topology",
        headers={"Cookie": f"session_token={session_token}"}
    )
    assert top_res.status_code == 200
    top_data = top_res.json()
    # No phantom edges created for orphan-receiver-svc
    assert not any(e["target"] == "orphan-receiver-svc" for e in top_data["edges"])

