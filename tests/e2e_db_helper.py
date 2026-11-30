#!/usr/bin/env python3
"""
Direct Database and Redis helper for Playwright E2E tests.
Allows tests to manage test fixtures, tokens, lockouts, and cleanup
without adding test routes to the backend application.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import socket
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

# Load .env
root_dir = Path(__file__).resolve().parent.parent
from dotenv import load_dotenv
load_dotenv(dotenv_path=root_dir / ".env")

sys.path.insert(0, str(root_dir / "backend"))
sys.path.insert(0, str(root_dir / "ai-engine"))

import asyncpg
import redis.asyncio as aioredis
from app.config import settings
from app.core.security import hash_password, hash_token


def resolve_host(host: str) -> str:
    try:
        socket.gethostbyname(host)
        return host
    except socket.gaierror:
        return "127.0.0.1"


settings.POSTGRES_HOST = resolve_host(settings.POSTGRES_HOST)
settings.REDIS_HOST = resolve_host(settings.REDIS_HOST)


async def get_pg_conn():
    return await asyncpg.connect(
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
        database=settings.POSTGRES_DB,
        host=settings.POSTGRES_HOST,
        port=settings.POSTGRES_PORT,
    )


async def get_redis_client():
    return aioredis.from_url(
        settings.REDIS_URL.replace("redis://", f"redis://:{settings.REDIS_PASSWORD}@")
        if settings.REDIS_PASSWORD and "@" not in settings.REDIS_URL
        else settings.REDIS_URL,
        decode_responses=True,
    )


async def cmd_clear_outbox():
    r = await get_redis_client()
    await r.delete("mock_email_outbox")
    await r.aclose()
    print(json.dumps({"status": "ok"}))


async def cmd_get_latest_email(email: str):
    r = await get_redis_client()
    items = await r.lrange("mock_email_outbox", 0, -1)
    await r.aclose()
    email_norm = email.lower().strip()
    match = None
    for item in reversed(items):
        try:
            data = json.loads(item)
            if data.get("to_email", "").lower().strip() == email_norm:
                match = data
                break
        except Exception:
            continue
    if match:
        print(json.dumps({"status": "ok", "email": match}))
    else:
        print(json.dumps({"status": "not_found", "email": None}))


async def cmd_clear_lockout(email: str):
    r = await get_redis_client()
    email_norm = email.lower().strip()
    keys = await r.keys(f"ratelimit:login:*:{email_norm}")
    keys.append(f"ratelimit:login:email:{email_norm}")
    for k in keys:
        await r.delete(k)
    await r.aclose()
    print(json.dumps({"status": "ok", "cleared": len(keys)}))


async def cmd_expire_token(email: str, token_type: str = "email_verify"):
    conn = await get_pg_conn()
    email_norm = email.lower().strip()
    await conn.execute(
        """
        UPDATE tokens
        SET expires_at = now() - INTERVAL '1 hour'
        WHERE user_id = (SELECT id FROM users WHERE email = $1)
          AND token_type = $2;
        """,
        email_norm,
        token_type,
    )
    await conn.close()
    print(json.dumps({"status": "ok"}))


async def cmd_get_user_id(email: str):
    conn = await get_pg_conn()
    row = await conn.fetchrow("SELECT id FROM users WHERE email = $1;", email.lower().strip())
    await conn.close()
    if row:
        print(json.dumps({"status": "ok", "user_id": str(row["id"])}))
    else:
        print(json.dumps({"status": "not_found", "user_id": None}))


async def cmd_cleanup_by_id(org_id: Optional[str] = None, org_ids: Optional[list] = None, user_ids: Optional[list] = None):
    conn = await get_pg_conn()
    all_org_uuids = set()
    if org_id:
        all_org_uuids.add(uuid.UUID(org_id))
    if org_ids:
        for o in org_ids:
            all_org_uuids.add(uuid.UUID(o))
    user_uuids = [uuid.UUID(u) for u in user_ids] if user_ids else []

    async with conn.transaction():
        # ONLY delete explicitly passed test organizations - NEVER discover other orgs
        org_list = list(all_org_uuids)

        if org_list:
            await conn.execute("DELETE FROM incident_events WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM incident_evidence WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM incident_assignments WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM incident_anomalies WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM incidents WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM anomalies WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM anomaly_settings WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM deployments WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM alert_dispatches WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM alert_policies WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM alert_destinations WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM api_keys WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM invitations WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM services WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM sessions WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM organization_members WHERE org_id = ANY($1::uuid[]);", org_list)
            await conn.execute("DELETE FROM organizations WHERE id = ANY($1::uuid[]);", org_list)

        # For test users: remove their memberships from any other org, then delete user records
        if user_uuids:
            await conn.execute("DELETE FROM organization_members WHERE user_id = ANY($1::uuid[]);", user_uuids)
            await conn.execute(
                "DELETE FROM incident_assignments WHERE assigned_to_user_id = ANY($1::uuid[]) OR assigned_by_user_id = ANY($1::uuid[]);",
                user_uuids
            )
            await conn.execute("DELETE FROM sessions WHERE user_id = ANY($1::uuid[]);", user_uuids)
            await conn.execute("DELETE FROM tokens WHERE user_id = ANY($1::uuid[]);", user_uuids)
            await conn.execute(
                """
                DELETE FROM invitations
                WHERE invited_by_user_id = ANY($1::uuid[])
                   OR email IN (SELECT email FROM users WHERE id = ANY($1::uuid[]));
                """,
                user_uuids,
            )
            await conn.execute("DELETE FROM users WHERE id = ANY($1::uuid[]);", user_uuids)

    await conn.close()
    print(json.dumps({"status": "ok", "deleted_orgs": [str(o) for o in org_list], "deleted_users": [str(u) for u in user_uuids]}))


async def cmd_get_baseline_counts():
    conn = await get_pg_conn()
    users_count = await conn.fetchval("SELECT count(*) FROM users;")
    orgs_count = await conn.fetchval("SELECT count(*) FROM organizations;")
    await conn.close()
    print(json.dumps({"status": "ok", "users_count": users_count, "orgs_count": orgs_count}))


async def cmd_seed_test_org(org_name: str, org_slug: str, owner_email: str, owner_pwd: str, member_email: str, member_pwd: str):
    conn = await get_pg_conn()
    now = datetime.now(timezone.utc)
    org_id = uuid.uuid4()

    async with conn.transaction():
        # 1. Create Organization
        await conn.execute(
            """
            INSERT INTO organizations (id, name, slug, is_active, created_at, updated_at)
            VALUES ($1, $2, $3, true, $4, $4);
            """,
            org_id, org_name, org_slug, now
        )

        # 2. Create Owner User & Membership
        owner_id = uuid.uuid4()
        owner_hashed = hash_password(owner_pwd)
        await conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified, created_at)
            VALUES ($1, $2, $3, 'Test Owner', true, true, $4);
            """,
            owner_id, owner_email.lower().strip(), owner_hashed, now
        )
        await conn.execute(
            """
            INSERT INTO organization_members (id, org_id, user_id, role, joined_at)
            VALUES (gen_random_uuid(), $1, $2, 'Owner', $3);
            """,
            org_id, owner_id, now
        )

        # 3. Create Member User & Membership
        member_id = uuid.uuid4()
        member_hashed = hash_password(member_pwd)
        await conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified, created_at)
            VALUES ($1, $2, $3, 'Test Member', true, true, $4);
            """,
            member_id, member_email.lower().strip(), member_hashed, now
        )
        await conn.execute(
            """
            INSERT INTO organization_members (id, org_id, user_id, role, joined_at)
            VALUES (gen_random_uuid(), $1, $2, 'Member', $3);
            """,
            org_id, member_id, now
        )

        # Set tenant context
        await conn.execute("SELECT set_config('app.current_org_id', $1, true);", str(org_id))

        # 4. Insert Services
        svc_gw = uuid.uuid4()
        svc_order = uuid.uuid4()
        svc_pay = uuid.uuid4()
        svc_db = uuid.uuid4()

        await conn.execute("INSERT INTO services (id, org_id, name) VALUES ($1, $2, 'api-gateway');", svc_gw, org_id)
        await conn.execute("INSERT INTO services (id, org_id, name) VALUES ($1, $2, 'order-service');", svc_order, org_id)
        await conn.execute("INSERT INTO services (id, org_id, name) VALUES ($1, $2, 'payment-service');", svc_pay, org_id)
        await conn.execute("INSERT INTO services (id, org_id, name) VALUES ($1, $2, 'checkout-db');", svc_db, org_id)

        # 5. Seed Deployment Event
        dep_id = uuid.uuid4()
        dep_time = now - timedelta(minutes=18)
        await conn.execute(
            """
            INSERT INTO deployments (id, org_id, service_id, service_name, version, deployed_by, deployed_at, metadata)
            VALUES ($1, $2, $3, 'payment-service', 'v2.4.1', 'deployer-bot', $4, '{"change_type": "hotfix", "environment": "production", "commit_sha": "a1b2c3d4e5f6"}'::jsonb);
            """,
            dep_id, org_id, svc_pay, dep_time
        )

        # 6. Primary Incident (94% confidence, critical)
        inc_1_id = uuid.uuid4()
        onset_time = now - timedelta(minutes=14)
        anom_1_id = uuid.uuid4()
        await conn.execute(
            """
            INSERT INTO anomalies (id, org_id, service_id, metric_name, baseline_median, baseline_mad, observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at)
            VALUES ($1, $2, $3, 'db_connection_wait_duration_seconds', 0.12, 0.05, 4.85, 8.5, $4, 'confirmed', $4, $4);
            """,
            anom_1_id, org_id, svc_pay, onset_time
        )
        inferred_hyp = json.dumps({
            "confidence_breakdown": {
                "c_graph": 0.35,
                "c_temporal": 0.25,
                "c_log": 0.25,
                "c_metric": 0.15,
            },
            "root_cause_service": "payment-service",
        })
        await conn.execute(
            """
            INSERT INTO incidents (
                id, org_id, service_id, root_service_id, title, status, severity, confidence_score,
                summary, hypothesis, inferred_hypothesis, recommendations, started_at, created_at, updated_at
            ) VALUES (
                $1, $2, $3, $3,
                'Critical Latency Spike & Connection Pool Exhaustion on payment-service',
                'open', 'critical', 0.94,
                'Downstream payment processing degraded with elevated connection wait times.',
                'Exhaustion of database connection pool on checkout-db driven by payment-service v2.4.1.',
                $4,
                '["Rollback payment-service to v2.4.0", "Increase max_connections on checkout-db"]'::jsonb,
                $5, $5, $5
            );
            """,
            inc_1_id, org_id, svc_pay, inferred_hyp, onset_time
        )
        await conn.execute(
            """
            INSERT INTO incident_anomalies (incident_id, anomaly_id, service_id, org_id)
            VALUES ($1, $2, $3, $4);
            """,
            inc_1_id, anom_1_id, svc_pay, org_id
        )

        # Evidence tiers
        tiers = [
            ("observed_fact", "metric", "Spike in DB Connection Pool Wait Time on payment-service", "Metric db_connection_wait_duration_seconds exceeded 4.85s (baseline 0.12s)", {"service": "payment-service"}),
            ("observed_fact", "metric", "HTTP 504 Gateway Timeout spike on api-gateway", "5xx error rate breached 24.5% on ingress route /api/v1/checkout", {"service": "api-gateway"}),
            ("observed_fact", "metric", "Thread Pool Saturation on order-service", "Active worker threads reached 100% capacity", {"service": "order-service"}),
            ("correlated_evidence", "deployment", "Deployment of payment-service v2.4.1 (correlated, not proven)", "Deployed 18m ago (within 15m before onset)", {"service": "payment-service", "version": "v2.4.1"}),
            ("correlated_evidence", "log", "PostgreSQL lock contention log spike on checkout-db", "ClickHouse correlated logs show 34 deadlock warnings during charge capture", {"service": "checkout-db"}),
            ("inferred_hypothesis", "graph", "Deepest Anomalous Callee (Callee-First Graph Traversal)", "Topology callee walk identified payment-service as root cause candidate", {"algorithm": "callee_first"}),
            ("suggested_remediation", "metric", "Rollback payment-service to v2.4.0", "Recommended hotfix revert command: helm rollback payment-service 42", {}),
            ("suggested_remediation", "metric", "Increase max_connections pool size on checkout-db", "Scale connection pool from 50 to 120", {}),
        ]
        for ev_type, src, title, desc, pref in tiers:
            await conn.execute(
                """
                INSERT INTO incident_evidence (id, org_id, incident_id, evidence_type, source, title, description, payload_reference, observed_at)
                VALUES (gen_random_uuid(), $1, $2, $3, $4, $5, $6, $7::jsonb, $8);
                """,
                org_id, inc_1_id, ev_type, src, title, desc, json.dumps(pref), now
            )

        # Timeline events
        await conn.execute(
            """
            INSERT INTO incident_events (id, org_id, incident_id, event_type, actor_user_id, description, payload, created_at)
            VALUES (gen_random_uuid(), $1, $2, 'created', NULL, 'Incident automatically detected by Anomaly & RCA Engine', '{"algorithm": "callee_first_v1", "confidence": 0.94}'::jsonb, $3);
            """,
            org_id, inc_1_id, onset_time
        )

        # 7. Low confidence incident (32%, minor)
        inc_2_id = uuid.uuid4()
        await conn.execute(
            """
            INSERT INTO incidents (
                id, org_id, service_id, root_service_id, title, status, severity, confidence_score,
                summary, hypothesis, recommendations, started_at, created_at, updated_at
            ) VALUES (
                $1, $2, $3, $3,
                'Intermittent Cache Latency Fluctuations on order-service',
                'open', 'low', 0.32,
                'Mild latency fluctuations observed on cache get operations.',
                'Inconclusive hypothesis. Multiple leaf nodes exhibit similar variance.',
                '["Monitor cache eviction metrics"]'::jsonb,
                $4, $4, $4
            );
            """,
            inc_2_id, org_id, svc_order, now - timedelta(hours=2)
        )

        # 8. Resolved incident
        inc_3_id = uuid.uuid4()
        await conn.execute(
            """
            INSERT INTO incidents (
                id, org_id, service_id, root_service_id, title, status, severity, confidence_score,
                summary, hypothesis, started_at, resolved_at, created_at, updated_at
            ) VALUES (
                $1, $2, $3, $3,
                'Memory Leak & OOM Restart on order-service',
                'resolved', 'high', 0.88,
                'Container memory exhaustion resulted in SIGKILL and pod restart.',
                'Unbounded cache accumulation in order-service heap.',
                $4, $5, $4, $5
            );
            """,
            inc_3_id, org_id, svc_order, now - timedelta(days=1), now - timedelta(hours=22)
        )

        # 9. Acknowledged incident
        inc_4_id = uuid.uuid4()
        await conn.execute(
            """
            INSERT INTO incidents (
                id, org_id, service_id, root_service_id, title, status, severity, confidence_score,
                summary, hypothesis, started_at, created_at, updated_at
            ) VALUES (
                $1, $2, $3, $3,
                'Transient 504 Gateway Timeouts during Traffic Spike',
                'acknowledged', 'medium', 0.72,
                'Brief period of 504 gateway timeouts.',
                'Transient downstream saturation.',
                $4, $4, $4
            );
            """,
            inc_4_id, org_id, svc_gw, now - timedelta(hours=5)
        )

    await conn.close()
    print(json.dumps({
        "status": "ok",
        "org_id": str(org_id),
        "owner_id": str(owner_id),
        "member_id": str(member_id),
        "primary_incident_id": str(inc_1_id),
        "low_conf_incident_id": str(inc_2_id),
        "resolved_incident_id": str(inc_3_id),
        "acknowledged_incident_id": str(inc_4_id),
    }))


def cmd_send_otlp(api_key: str, service_name: str = "ecommerce-checkout"):
    import time
    import httpx
    from opentelemetry.proto.trace.v1 import trace_pb2
    from opentelemetry.proto.common.v1 import common_pb2

    req = trace_pb2.TracesData()
    rs = req.resource_spans.add()
    rs.resource.attributes.append(common_pb2.KeyValue(key="service.name", value=common_pb2.AnyValue(string_value=service_name)))
    ss = rs.scope_spans.add()

    # Root span
    span1 = ss.spans.add()
    span1.trace_id = bytes.fromhex("4bf92f3577b34da6a3ce929d0e0e4736")
    span1.span_id = bytes.fromhex("00f067aa0ba902b7")
    span1.parent_span_id = b""
    span1.name = "POST /checkout"
    span1.kind = trace_pb2.Span.SPAN_KIND_SERVER
    now_ns = int(time.time() * 1e9)
    span1.start_time_unix_nano = now_ns - 200_000_000
    span1.end_time_unix_nano = now_ns
    span1.status.code = trace_pb2.Status.STATUS_CODE_OK

    # Child span with parent link
    span2 = ss.spans.add()
    span2.trace_id = bytes.fromhex("4bf92f3577b34da6a3ce929d0e0e4736")
    span2.span_id = bytes.fromhex("5fb397be34d23b0f")
    span2.parent_span_id = bytes.fromhex("00f067aa0ba902b7")
    span2.name = "process_payment"
    span2.kind = trace_pb2.Span.SPAN_KIND_INTERNAL
    span2.start_time_unix_nano = now_ns - 150_000_000
    span2.end_time_unix_nano = now_ns - 50_000_000
    span2.status.code = trace_pb2.Status.STATUS_CODE_OK

    payload = req.SerializeToString()
    backend_url = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")
    res = httpx.post(
        f"{backend_url}/v1/traces",
        content=payload,
        headers={
            "x-microinsight-api-key": api_key,
            "content-type": "application/x-protobuf"
        },
        timeout=10.0
    )
    if res.status_code == 200:
        print(json.dumps({"status": "ok", "service_name": service_name}))
    else:
        print(json.dumps({"status": "error", "code": res.status_code, "text": res.text}))


STATE_FILE = Path("/tmp/e2e-self-contained-state.json")


async def dispatch_real_pipeline_telemetry(api_key: str):
    import time
    import httpx
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
    from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
    from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
    from opentelemetry.proto.common.v1.common_pb2 import KeyValue, AnyValue

    backend_url = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")
    headers = {
        "x-microinsight-api-key": api_key,
        "content-type": "application/x-protobuf",
    }

    trace_req = ExportTraceServiceRequest()
    now_ns = int(time.time() * 1e9)
    first_tid = None
    first_pid = None

    for i in range(15):
        tid = uuid.uuid4().bytes
        cid = uuid.uuid4().bytes[:8]
        sid = uuid.uuid4().bytes[:8]
        pid = uuid.uuid4().bytes[:8]

        if first_tid is None:
            first_tid = tid
            first_pid = pid

        span_start = now_ns - (15 - i) * 60_000_000_000

        # 1. api-gateway (CLIENT calling order-service)
        rs1 = trace_req.resource_spans.add()
        rs1.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value="api-gateway")))
        ss1 = rs1.scope_spans.add()
        sp1 = ss1.spans.add()
        sp1.trace_id = tid
        sp1.span_id = cid
        sp1.name = "POST /checkout"
        sp1.kind = 3  # CLIENT
        sp1.start_time_unix_nano = span_start
        sp1.end_time_unix_nano = span_start + 45_000_000
        sp1.status.code = 1

        # 2. order-service (SERVER receiving from api-gateway)
        rs2 = trace_req.resource_spans.add()
        rs2.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value="order-service")))
        ss2 = rs2.scope_spans.add()
        sp2 = ss2.spans.add()
        sp2.trace_id = tid
        sp2.span_id = sid
        sp2.parent_span_id = cid
        sp2.name = "process_order"
        sp2.kind = 2  # SERVER
        sp2.start_time_unix_nano = span_start + 2_000_000
        sp2.end_time_unix_nano = span_start + 40_000_000
        sp2.status.code = 1

        # 3. order-service (CLIENT calling payment-service)
        cid_pay = uuid.uuid4().bytes[:8]
        sp2_client = ss2.spans.add()
        sp2_client.trace_id = tid
        sp2_client.span_id = cid_pay
        sp2_client.parent_span_id = sid
        sp2_client.name = "POST /charge"
        sp2_client.kind = 3  # CLIENT
        sp2_client.start_time_unix_nano = span_start + 4_000_000
        sp2_client.end_time_unix_nano = span_start + 35_000_000
        sp2_client.status.code = 1

        # 4. payment-service (SERVER receiving from order-service)
        rs3 = trace_req.resource_spans.add()
        rs3.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value="payment-service")))
        ss3 = rs3.scope_spans.add()
        sp3 = ss3.spans.add()
        sp3.trace_id = tid
        sp3.span_id = pid
        sp3.parent_span_id = cid_pay
        sp3.name = "capture_payment"
        sp3.kind = 2  # SERVER
        sp3.start_time_unix_nano = span_start + 5_000_000
        sp3.end_time_unix_nano = span_start + 32_000_000
        sp3.status.code = 2 if i % 2 == 0 else 1

    # 2. Logs
    logs_req = ExportLogsServiceRequest()
    rl = logs_req.resource_logs.add()
    rl.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value="payment-service")))
    sl = rl.scope_logs.add()

    lr1 = sl.log_records.add()
    lr1.time_unix_nano = now_ns - 10_000_000_000
    lr1.severity_number = 17  # ERROR
    lr1.severity_text = "ERROR"
    lr1.body.string_value = "Critical pool exhaustion: connection checkout timeout on checkout-db"
    if first_tid:
        lr1.trace_id = first_tid
    if first_pid:
        lr1.span_id = first_pid

    lr2 = sl.log_records.add()
    lr2.time_unix_nano = now_ns - 5_000_000_000
    lr2.severity_number = 13  # WARN
    lr2.severity_text = "WARN"
    lr2.body.string_value = "Slow query detected in transaction commit: 4.85s"
    if first_tid:
        lr2.trace_id = first_tid
    if first_pid:
        lr2.span_id = first_pid

    # 3. Metrics
    metrics_req = ExportMetricsServiceRequest()
    rm1 = metrics_req.resource_metrics.add()
    rm1.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value="payment-service")))
    sm1 = rm1.scope_metrics.add()

    # process.cpu.utilization
    m_cpu = sm1.metrics.add()
    m_cpu.name = "process.cpu.utilization"
    for j in range(12):
        dp = m_cpu.gauge.data_points.add()
        dp.time_unix_nano = now_ns - (12 - j) * 60_000_000_000
        dp.as_double = 0.65 + (j * 0.02)

    # process.memory.usage
    m_mem = sm1.metrics.add()
    m_mem.name = "process.memory.usage"
    for j in range(12):
        dp = m_mem.gauge.data_points.add()
        dp.time_unix_nano = now_ns - (12 - j) * 60_000_000_000
        dp.as_int = 524_288_000 + (j * 10_485_760)

    # http.requests.total
    rm2 = metrics_req.resource_metrics.add()
    rm2.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value="api-gateway")))
    sm2 = rm2.scope_metrics.add()
    m_req = sm2.metrics.add()
    m_req.name = "http.requests.total"
    for j in range(12):
        dp = m_req.sum.data_points.add()
        dp.time_unix_nano = now_ns - (12 - j) * 60_000_000_000
        dp.as_int = 100 + (j * 25)

    async with httpx.AsyncClient(timeout=10.0) as client:
        r1 = await client.post(f"{backend_url}/v1/traces", content=trace_req.SerializeToString(), headers=headers)
        r1.raise_for_status()
        r2 = await client.post(f"{backend_url}/v1/logs", content=logs_req.SerializeToString(), headers=headers)
        r2.raise_for_status()
        r3 = await client.post(f"{backend_url}/v1/metrics", content=metrics_req.SerializeToString(), headers=headers)
        r3.raise_for_status()


async def compute_self_contained_rollups():
    import clickhouse_connect
    from engine.rollup import recompute_window

    ch_worker = clickhouse_connect.get_client(
        host=settings.CLICKHOUSE_HOST,
        port=settings.CLICKHOUSE_PORT,
        username=os.getenv("CLICKHOUSE_USER", "microinsight_worker"),
        password=os.getenv("CLICKHOUSE_PASSWORD", "ch_worker_secret_dev_ghi"),
        database=settings.CLICKHOUSE_DB,
    )
    window_start = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=15)
    window_end = window_start + timedelta(minutes=20)
    recompute_window(ch_worker, window_start, window_end)
    ch_worker.close()


async def cmd_seed_self_contained_e2e():
    conn = await get_pg_conn()
    now = datetime.now(timezone.utc)
    org_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    member_id = uuid.uuid4()
    owner_email = "demo.user@example.com"
    member_email = "demo.member@example.com"
    owner_pwd = os.getenv("DEMO_USER_PASSWORD", "DemoSecretPass123!")
    member_pwd = "DemoSecretPass123!"
    owner_hashed = hash_password(owner_pwd)
    member_hashed = hash_password(member_pwd)

    api_key_raw = "pk_live_demo_30_services_ingest_key_2026"
    key_hash = hashlib.sha256(api_key_raw.encode("utf-8")).hexdigest()

    # Clear cached API key in Redis so the backend maps immediately to this new org_id
    try:
        r = await get_redis_client()
        await r.delete(f"apikey:{key_hash}")
        await r.aclose()
    except Exception:
        pass

    async with conn.transaction():
        # Clean any existing demo org or user
        await conn.execute("DELETE FROM users WHERE email IN ($1, $2);", owner_email, member_email)
        await conn.execute("DELETE FROM organizations WHERE slug = 'demo-environment';")

        await conn.execute(
            """
            INSERT INTO organizations (id, name, slug, is_active, created_at)
            VALUES ($1, 'Demo Platform Org', 'demo-environment', true, $2);
            """,
            org_id, now
        )
        await conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified, created_at)
            VALUES ($1, $2, $3, 'Demo User', true, true, $4);
            """,
            owner_id, owner_email, owner_hashed, now
        )
        await conn.execute(
            """
            INSERT INTO organization_members (id, org_id, user_id, role, joined_at)
            VALUES (gen_random_uuid(), $1, $2, 'Owner', $3);
            """,
            org_id, owner_id, now
        )
        await conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified, created_at)
            VALUES ($1, $2, $3, 'Demo Member', true, true, $4);
            """,
            member_id, member_email, member_hashed, now
        )
        await conn.execute(
            """
            INSERT INTO organization_members (id, org_id, user_id, role, joined_at)
            VALUES (gen_random_uuid(), $1, $2, 'Member', $3);
            """,
            org_id, member_id, now
        )

        await conn.execute("SELECT set_config('app.current_org_id', $1, true);", str(org_id))

        key_id = uuid.uuid4()
        await conn.execute(
            """
            INSERT INTO api_keys (id, org_id, name, key_prefix, key_hash, is_seed, is_active, created_at)
            VALUES ($1, $2, 'Demo Ingest Key', 'pk_live_demo', $3, false, true, $4);
            """,
            key_id, org_id, key_hash, now
        )

        svc_gw = uuid.uuid4()
        svc_order = uuid.uuid4()
        svc_pay = uuid.uuid4()
        svc_db = uuid.uuid4()

        await conn.execute("INSERT INTO services (id, org_id, name) VALUES ($1, $2, 'api-gateway');", svc_gw, org_id)
        await conn.execute("INSERT INTO services (id, org_id, name) VALUES ($1, $2, 'order-service');", svc_order, org_id)
        await conn.execute("INSERT INTO services (id, org_id, name) VALUES ($1, $2, 'payment-service');", svc_pay, org_id)
        await conn.execute("INSERT INTO services (id, org_id, name) VALUES ($1, $2, 'checkout-db');", svc_db, org_id)

        # Primary Incident
        inc_1_id = uuid.uuid4()
        onset_time = now - timedelta(minutes=14)
        anom_1_id = uuid.uuid4()
        await conn.execute(
            """
            INSERT INTO anomalies (id, org_id, service_id, metric_name, baseline_median, baseline_mad, observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at)
            VALUES ($1, $2, $3, 'db_connection_wait_duration_seconds', 0.12, 0.05, 4.85, 8.5, $4, 'confirmed', $4, $4);
            """,
            anom_1_id, org_id, svc_pay, onset_time
        )
        inferred_hyp = json.dumps({
            "confidence_breakdown": {"c_graph": 0.35, "c_temporal": 0.25, "c_log": 0.25, "c_metric": 0.15},
            "root_cause_service": "payment-service",
        })
        await conn.execute(
            """
            INSERT INTO incidents (
                id, org_id, service_id, root_service_id, title, status, severity, confidence_score,
                summary, hypothesis, inferred_hypothesis, recommendations, started_at, created_at, updated_at
            ) VALUES (
                $1, $2, $3, $3,
                'Critical Latency Spike & Connection Pool Exhaustion on payment-service',
                'open', 'critical', 0.94,
                'Downstream payment processing degraded with elevated connection wait times.',
                'Exhaustion of database connection pool on checkout-db driven by payment-service v2.4.1.',
                $4,
                '["Rollback payment-service to v2.4.0", "Increase max_connections on checkout-db"]'::jsonb,
                $5, $5, $5
            );
            """,
            inc_1_id, org_id, svc_pay, inferred_hyp, onset_time
        )
        await conn.execute(
            """
            INSERT INTO incident_anomalies (incident_id, anomaly_id, service_id, org_id)
            VALUES ($1, $2, $3, $4);
            """,
            inc_1_id, anom_1_id, svc_pay, org_id
        )

        tiers = [
            ("observed_fact", "metric", "Spike in DB Connection Pool Wait Time on payment-service", "Metric db_connection_wait_duration_seconds exceeded 4.85s (baseline 0.12s)", {"service": "payment-service"}),
            ("observed_fact", "metric", "HTTP 504 Gateway Timeout spike on api-gateway", "5xx error rate breached 24.5% on ingress route /api/v1/checkout", {"service": "api-gateway"}),
            ("observed_fact", "metric", "Thread Pool Saturation on order-service", "Active worker threads reached 100% capacity", {"service": "order-service"}),
            ("correlated_evidence", "deployment", "Deployment of payment-service v2.4.1 (correlated, not proven)", "Deployed 18m ago (within 15m before onset)", {"service": "payment-service", "version": "v2.4.1"}),
            ("correlated_evidence", "log", "PostgreSQL lock contention log spike on checkout-db", "ClickHouse correlated logs show 34 deadlock warnings during charge capture", {"service": "checkout-db"}),
            ("inferred_hypothesis", "graph", "Deepest Anomalous Callee (Callee-First Graph Traversal)", "Topology callee walk identified payment-service as root cause candidate", {"algorithm": "callee_first"}),
            ("suggested_remediation", "metric", "Rollback payment-service to v2.4.0", "Recommended hotfix revert command: helm rollback payment-service 42", {}),
            ("suggested_remediation", "metric", "Increase max_connections pool size on checkout-db", "Scale connection pool from 50 to 120", {}),
        ]
        for ev_type, src, title, desc, pref in tiers:
            await conn.execute(
                """
                INSERT INTO incident_evidence (id, org_id, incident_id, evidence_type, source, title, description, payload_reference, observed_at)
                VALUES (gen_random_uuid(), $1, $2, $3, $4, $5, $6, $7::jsonb, $8);
                """,
                org_id, inc_1_id, ev_type, src, title, desc, json.dumps(pref), now
            )

        await conn.execute(
            """
            INSERT INTO incident_events (id, org_id, incident_id, event_type, actor_user_id, description, payload, created_at)
            VALUES (gen_random_uuid(), $1, $2, 'created', NULL, 'Incident automatically detected by Anomaly & RCA Engine', '{"algorithm": "callee_first_v1", "confidence": 0.94}'::jsonb, $3);
            """,
            org_id, inc_1_id, onset_time
        )

        inc_2_id = uuid.uuid4()
        await conn.execute(
            """
            INSERT INTO incidents (
                id, org_id, service_id, root_service_id, title, status, severity, confidence_score,
                summary, hypothesis, recommendations, started_at, created_at, updated_at
            ) VALUES (
                $1, $2, $3, $3,
                'Intermittent Cache Latency Fluctuations on order-service',
                'open', 'low', 0.32,
                'Mild latency fluctuations observed on cache get operations.',
                'Inconclusive hypothesis. Multiple leaf nodes exhibit similar variance.',
                '["Monitor cache eviction metrics"]'::jsonb,
                $4, $4, $4
            );
            """,
            inc_2_id, org_id, svc_order, now - timedelta(hours=2)
        )

        inc_3_id = uuid.uuid4()
        await conn.execute(
            """
            INSERT INTO incidents (
                id, org_id, service_id, root_service_id, title, status, severity, confidence_score,
                summary, hypothesis, started_at, resolved_at, created_at, updated_at
            ) VALUES (
                $1, $2, $3, $3,
                'Memory Leak & OOM Restart on order-service',
                'resolved', 'high', 0.88,
                'Container memory exhaustion resulted in SIGKILL and pod restart.',
                'Unbounded cache accumulation in order-service heap.',
                $4, $5, $4, $5
            );
            """,
            inc_3_id, org_id, svc_order, now - timedelta(days=1), now - timedelta(hours=22)
        )

        inc_4_id = uuid.uuid4()
        await conn.execute(
            """
            INSERT INTO incidents (
                id, org_id, service_id, root_service_id, title, status, severity, confidence_score,
                summary, hypothesis, started_at, created_at, updated_at
            ) VALUES (
                $1, $2, $3, $3,
                'Transient 504 Gateway Timeouts during Traffic Spike',
                'acknowledged', 'medium', 0.72,
                'Brief period of 504 gateway timeouts.',
                'Transient downstream saturation.',
                $4, $4, $4
            );
            """,
            inc_4_id, org_id, svc_gw, now - timedelta(hours=5)
        )

    await conn.close()

    try:
        await dispatch_real_pipeline_telemetry(api_key_raw)
        await asyncio.sleep(3.5)
        await compute_self_contained_rollups()
    except Exception as e:
        print(f"Telemetry dispatch notice: {e}", file=sys.stderr)

    STATE_FILE.write_text(json.dumps({
        "org_id": str(org_id),
        "user_ids": [str(owner_id), str(member_id)],
        "api_key": api_key_raw,
    }))
    print(json.dumps({"status": "ok", "org_id": str(org_id), "owner_id": str(owner_id)}))


async def cmd_cleanup_self_contained_e2e():
    try:
        r = await get_redis_client()
        key_hash = hashlib.sha256("pk_live_demo_30_services_ingest_key_2026".encode("utf-8")).hexdigest()
        await r.delete(f"apikey:{key_hash}")
        await r.aclose()
    except Exception:
        pass

    if not STATE_FILE.exists():
        print(json.dumps({"status": "ok", "message": "no state file found"}))
        return

    data = json.loads(STATE_FILE.read_text())
    org_id = data.get("org_id")
    user_ids = data.get("user_ids", [])

    await cmd_cleanup_by_id(org_id=org_id, org_ids=[org_id] if org_id else [], user_ids=user_ids)
    if STATE_FILE.exists():
        STATE_FILE.unlink()
    print(json.dumps({"status": "ok", "cleaned_org": org_id}))


def main():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    subparsers.add_parser("clear-outbox")

    p_email = subparsers.add_parser("get-latest-email")
    p_email.add_argument("email")

    p_lockout = subparsers.add_parser("clear-lockout")
    p_lockout.add_argument("email")

    p_expire = subparsers.add_parser("expire-token")
    p_expire.add_argument("email")
    p_expire.add_argument("--type", default="email_verify")

    p_clean_id = subparsers.add_parser("cleanup-by-id")
    p_clean_id.add_argument("--org-id", default=None)
    p_clean_id.add_argument("--org-ids", nargs="*", default=[])
    p_clean_id.add_argument("--user-ids", nargs="*", default=[])

    subparsers.add_parser("baseline-counts")

    p_uid = subparsers.add_parser("get-user-id")
    p_uid.add_argument("email")

    p_seed = subparsers.add_parser("seed-test-org")
    p_seed.add_argument("org_name")
    p_seed.add_argument("org_slug")
    p_seed.add_argument("owner_email")
    p_seed.add_argument("owner_pwd")
    p_seed.add_argument("member_email")
    p_seed.add_argument("member_pwd")

    p_otlp = subparsers.add_parser("send-otlp")
    p_otlp.add_argument("api_key")
    p_otlp.add_argument("--service", default="ecommerce-checkout")

    subparsers.add_parser("seed-self-contained-e2e")
    subparsers.add_parser("cleanup-self-contained-e2e")

    args = parser.parse_args()

    if args.cmd == "clear-outbox":
        asyncio.run(cmd_clear_outbox())
    elif args.cmd == "seed-self-contained-e2e":
        asyncio.run(cmd_seed_self_contained_e2e())
    elif args.cmd == "cleanup-self-contained-e2e":
        asyncio.run(cmd_cleanup_self_contained_e2e())
    elif args.cmd == "baseline-counts":
        asyncio.run(cmd_get_baseline_counts())
    elif args.cmd == "get-latest-email":
        asyncio.run(cmd_get_latest_email(args.email))
    elif args.cmd == "get-user-id":
        asyncio.run(cmd_get_user_id(args.email))
    elif args.cmd == "clear-lockout":
        asyncio.run(cmd_clear_lockout(args.email))
    elif args.cmd == "expire-token":
        asyncio.run(cmd_expire_token(args.email, args.type))
    elif args.cmd == "cleanup-by-id":
        asyncio.run(cmd_cleanup_by_id(args.org_id, args.org_ids, args.user_ids))
    elif args.cmd == "seed-test-org":
        asyncio.run(cmd_seed_test_org(args.org_name, args.org_slug, args.owner_email, args.owner_pwd, args.member_email, args.member_pwd))
    elif args.cmd == "send-otlp":
        cmd_send_otlp(args.api_key, args.service)


if __name__ == "__main__":
    main()
