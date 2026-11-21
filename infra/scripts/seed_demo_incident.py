#!/usr/bin/env python3
"""
Seeds live demo incidents, service topology, deployment events, and telemetry
into PostgreSQL and ClickHouse in a dedicated organization labeled 'Demo environment'.
Zero mock data imports; real database rows consumed via real FastAPI endpoints.
"""

import asyncio
import json
import os
import sys
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

# Add project root and backend to path
ROOT_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT_DIR / "backend"))
sys.path.insert(0, str(ROOT_DIR / "ai-engine"))

import socket
import asyncpg
import clickhouse_connect
from app.config import settings
from app.core.security import hash_password


def resolve_host(host: str) -> str:
    try:
        socket.gethostbyname(host)
        return host
    except socket.gaierror:
        return "127.0.0.1"


settings.POSTGRES_HOST = resolve_host(settings.POSTGRES_HOST)
settings.CLICKHOUSE_HOST = resolve_host(settings.CLICKHOUSE_HOST)
settings.REDIS_HOST = resolve_host(settings.REDIS_HOST)


async def seed():
    # Fix (2): The demo seed runs only when ENVIRONMENT=development
    env = os.environ.get("ENVIRONMENT", getattr(settings, "ENVIRONMENT", "development"))
    if env != "development":
        sys.exit(f"Error: Demo seed is only permitted when ENVIRONMENT=development (got '{env}')")

    # Fix (2): Takes password from an environment variable and never prints it
    demo_pwd = os.environ.get("DEMO_USER_PASSWORD")
    if not demo_pwd:
        sys.exit("Error: DEMO_USER_PASSWORD environment variable must be set to run demo seed")

    print("Connecting to PostgreSQL and ClickHouse...")
    pg_conn = await asyncpg.connect(
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
        database=settings.POSTGRES_DB,
        host=settings.POSTGRES_HOST,
        port=settings.POSTGRES_PORT,
    )

    ch_client = clickhouse_connect.get_client(
        host=settings.CLICKHOUSE_HOST,
        port=settings.CLICKHOUSE_PORT,
        username=settings.CLICKHOUSE_USER,
        password=settings.CLICKHOUSE_PASSWORD,
        database=settings.CLICKHOUSE_DB if settings.CLICKHOUSE_DB != "default" else "microinsight_telemetry",
    )

    now = datetime.now(timezone.utc)
    demo_org_name = "Demo environment"
    demo_org_slug = "demo-environment"

    # 1. Create or retrieve Demo Organization
    org_row = await pg_conn.fetchrow(
        "SELECT id, name FROM organizations WHERE slug = $1;",
        demo_org_slug
    )
    if not org_row:
        org_id = uuid.uuid4()
        await pg_conn.execute(
            """
            INSERT INTO organizations (id, name, slug, is_active, created_at, updated_at)
            VALUES ($1, $2, $3, true, $4, $4);
            """,
            org_id, demo_org_name, demo_org_slug, now
        )
        print(f"Created organization '{demo_org_name}' ({org_id})")
    else:
        org_id = org_row["id"]
        print(f"Using existing organization '{demo_org_name}' ({org_id})")

    # Clean existing demo data for idempotency
    await pg_conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
    await pg_conn.execute("DELETE FROM incident_events WHERE org_id = $1;", org_id)
    await pg_conn.execute("DELETE FROM incident_evidence WHERE org_id = $1;", org_id)
    await pg_conn.execute("DELETE FROM incident_anomalies WHERE org_id = $1;", org_id)
    await pg_conn.execute("DELETE FROM incidents WHERE org_id = $1;", org_id)
    await pg_conn.execute("DELETE FROM anomalies WHERE org_id = $1;", org_id)
    await pg_conn.execute("DELETE FROM deployments WHERE org_id = $1;", org_id)
    await pg_conn.execute("DELETE FROM services WHERE org_id = $1;", org_id)

    # 2. Create Demo User (Owner)
    demo_email = "demo.user@example.com"
    hashed_pwd = hash_password(demo_pwd)

    user_row = await pg_conn.fetchrow("SELECT id FROM users WHERE email = $1;", demo_email)
    if not user_row:
        user_id = uuid.uuid4()
        await pg_conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified, created_at)
            VALUES ($1, $2, $3, 'Demo Operator', true, true, $4);
            """,
            user_id, demo_email, hashed_pwd, now
        )
    else:
        user_id = user_row["id"]
        await pg_conn.execute(
            "UPDATE users SET hashed_password = $1, is_verified = true, is_active = true WHERE id = $2;",
            hashed_pwd, user_id
        )

    # Ensure Owner membership
    await pg_conn.execute(
        """
        INSERT INTO organization_members (id, org_id, user_id, role, joined_at)
        VALUES (gen_random_uuid(), $1, $2, 'Owner', $3)
        ON CONFLICT (org_id, user_id) DO UPDATE SET role = 'Owner';
        """,
        org_id, user_id, now
    )

    # Also create a Member user for team assignment and RBAC verification
    member_email = "member.user@example.com"
    member_row = await pg_conn.fetchrow("SELECT id FROM users WHERE email = $1;", member_email)
    if not member_row:
        member_id = uuid.uuid4()
        await pg_conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified, created_at)
            VALUES ($1, $2, $3, 'Alex SRE', true, true, $4);
            """,
            member_id, member_email, hashed_pwd, now
        )
    else:
        member_id = member_row["id"]

    await pg_conn.execute(
        """
        INSERT INTO organization_members (id, org_id, user_id, role, joined_at)
        VALUES (gen_random_uuid(), $1, $2, 'Member', $3)
        ON CONFLICT (org_id, user_id) DO UPDATE SET role = 'Member';
        """,
        org_id, member_id, now
    )

    # 3. Insert Services
    services = [
        ("api-gateway", "HTTP Ingress & Routing Gateway"),
        ("order-service", "Order Checkout & Cart Orchestration"),
        ("payment-service", "Payment Processing & Settlement"),
        ("checkout-db", "PostgreSQL Order Database"),
    ]
    service_ids = {}
    for name, desc in services:
        sid = uuid.uuid4()
        await pg_conn.execute(
            """
            INSERT INTO services (id, org_id, name)
            VALUES ($1, $2, $3);
            """,
            sid, org_id, name
        )
        service_ids[name] = sid
        print(f"Created service '{name}' ({sid})")

    # 4. Insert Deployment Event (Correlated, Not Proven)
    # Deployed 8 minutes before incident onset
    dep_id = uuid.uuid4()
    deployed_time = now - timedelta(minutes=33)
    onset_time = now - timedelta(minutes=25)

    await pg_conn.execute(
        """
        INSERT INTO deployments (id, org_id, service_id, service_name, version, deployed_by, deployed_at, metadata, created_at)
        VALUES ($1, $2, $3, 'payment-service', 'v2.4.1', 'ci-deployer', $4, '{"pipeline_id": "deploy-8942", "change": "Bump asyncpg pool timeout", "environment": "production"}'::jsonb, $5);
        """,
        dep_id, org_id, service_ids["payment-service"], deployed_time, now
    )
    print("Seeded deployment event v2.4.1 on payment-service (correlated, not proven)")

    # 5. Insert Anomalies in PostgreSQL
    anom_ps_lat = uuid.uuid4()
    await pg_conn.execute(
        """
        INSERT INTO anomalies (id, org_id, service_id, metric_name, baseline_median, baseline_mad, observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at)
        VALUES ($1, $2, $3, 'latency_p95', 120.0, 15.0, 950.0, 8.5, $4, 'confirmed', $4, $4);
        """,
        anom_ps_lat, org_id, service_ids["payment-service"], onset_time
    )

    anom_ps_err = uuid.uuid4()
    await pg_conn.execute(
        """
        INSERT INTO anomalies (id, org_id, service_id, metric_name, baseline_median, baseline_mad, observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at)
        VALUES ($1, $2, $3, 'error_rate', 0.1, 0.05, 24.5, 9.2, $4, 'confirmed', $4, $4);
        """,
        anom_ps_err, org_id, service_ids["payment-service"], onset_time + timedelta(minutes=1)
    )

    anom_order_err = uuid.uuid4()
    await pg_conn.execute(
        """
        INSERT INTO anomalies (id, org_id, service_id, metric_name, baseline_median, baseline_mad, observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at)
        VALUES ($1, $2, $3, 'error_rate', 0.05, 0.02, 12.0, 6.4, $4, 'confirmed', $4, $4);
        """,
        anom_order_err, org_id, service_ids["order-service"], onset_time + timedelta(minutes=2)
    )

    anom_gw_err = uuid.uuid4()
    await pg_conn.execute(
        """
        INSERT INTO anomalies (id, org_id, service_id, metric_name, baseline_median, baseline_mad, observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at)
        VALUES ($1, $2, $3, 'error_rate', 0.02, 0.01, 4.8, 4.1, $4, 'confirmed', $4, $4);
        """,
        anom_gw_err, org_id, service_ids["api-gateway"], onset_time + timedelta(minutes=3)
    )

    # 6. Insert Primary High-Confidence Incident (94% High Confidence)
    inc_1_id = uuid.uuid4()
    conf_1 = 0.94
    inferred_hyp_1 = json.dumps({
        "confidence_breakdown": {
            "c_graph": 0.95,
            "c_temporal": 0.98,
            "c_log": 0.92,
            "c_metric": 0.91,
        },
        "root_cause_service": "payment-service",
    })

    await pg_conn.execute(
        """
        INSERT INTO incidents (
            id, org_id, title, status, severity, confidence_score, summary, hypothesis,
            inferred_hypothesis, recommendations, started_at, root_service_id, created_at, updated_at
        ) VALUES (
            $1, $2, 'Critical Latency Spike & Connection Pool Exhaustion on payment-service',
            'open', 'critical', $3,
            'payment-service connection pool timeout on checkout-db triggered cascading 502 errors upstream in order-service and api-gateway.',
            'Callee-first topological walk identified payment-service as deepest anomalous callee with earliest onset ΔB < 0.',
            $4,
            '["Increase PostgreSQL connection pool max_size from 20 to 50 on payment-service.", "Roll back payment-service to commit v2.4.0 pending connection leak patch."]',
            $5, $6, $5, $5
        );
        """,
        inc_1_id, org_id, conf_1, inferred_hyp_1, onset_time, service_ids["payment-service"]
    )
    print(f"Seeded primary incident '{inc_1_id}' (94% confidence)")

    # Link anomalies
    for aid, sid in [(anom_ps_lat, service_ids["payment-service"]), (anom_ps_err, service_ids["payment-service"]), (anom_order_err, service_ids["order-service"]), (anom_gw_err, service_ids["api-gateway"])]:
        await pg_conn.execute(
            """
            INSERT INTO incident_anomalies (incident_id, anomaly_id, service_id, org_id)
            VALUES ($1, $2, $3, $4);
            """,
            inc_1_id, aid, sid, org_id
        )

    # 7. Insert Evidence Items across all 4 tiers (12 total items to exercise capping & count reporting)
    trace_id_1 = "4bf92f3577b34da6a3ce929d0e0e4736"
    trace_id_2 = "7cf81a2488c25eb7b4df81f21f1e5847"
    trace_id_3 = "1ae39b8209d14fc682bd79c19d9d3625"

    evidence_data = [
        # Tier 1: Observed Facts
        ("observed_fact", "metric", "Observed p95 latency spike (+8.5x MAD)", "payment-service p95 latency escalated from baseline 120ms to 950ms.", {"service": "payment-service", "value": "950ms", "baseline": "120ms"}, onset_time),
        ("observed_fact", "metric", "Error rate surge on payment-service (+9.2x MAD)", "Error rate escalated from 0.1% to 24.5% during onset window.", {"service": "payment-service", "value": "24.5%", "baseline": "0.1%"}, onset_time + timedelta(minutes=1)),
        ("observed_fact", "metric", "Earliest temporal onset window", "Earliest anomaly detected at 12:21:00 UTC on payment-service, strictly preceding all peers.", {"onset_bucket": onset_time.isoformat()}, onset_time),

        # Tier 2: Correlated Evidence
        ("correlated_evidence", "deployment", "Correlated production deployment (correlated, not proven)", "payment-service v2.4.1 deployed 8 minutes prior to incident onset. (Note: Correlated evidence only; not mathematically proven cause).", {"version": "v2.4.1", "deployed_by": "ci-deployer", "status": "correlated_not_proven"}, deployed_time),
        ("correlated_evidence", "metric", "Cascading downstream error rate on order-service", "order-service error rate surged to 12.0% due to 502 responses from /v1/charge.", {"service": "order-service", "upstream": "payment-service"}, onset_time + timedelta(minutes=2)),
        ("correlated_evidence", "trace", "Exemplar trace 4bf92f35... captured timeout", "Client span on order-service timed out awaiting response from payment-service /v1/charge.", {"trace_id": trace_id_1, "span_id": "00f067aa0ba902b7", "service": "order-service"}, onset_time + timedelta(minutes=2)),
        ("correlated_evidence", "trace", "Exemplar trace 7cf81a24... connection drop", "payment-service dropped connection to checkout-db during active checkout flow.", {"trace_id": trace_id_2, "span_id": "a902b700f0674bf9", "service": "payment-service"}, onset_time + timedelta(minutes=3)),

        # Tier 3: Rule-Based Inference
        ("inferred_hypothesis", "graph", "Deepest anomalous sink in dependency graph", "Callee-first topological walk identified payment-service as deepest callee with earliest onset ΔB < 0.", {"algorithm": "callee_first_sink", "confidence": "0.95"}, onset_time + timedelta(minutes=3)),
        ("inferred_hypothesis", "graph", "Upstream caller failure boundary confirmed", "All failing requests originate from callers invoking /v1/charge; non-payment endpoints remained healthy.", {"boundary": "caller_isolated"}, onset_time + timedelta(minutes=3)),
        ("inferred_hypothesis", "log", "PoolTimeoutError correlated with server spans", "412 ERROR logs matched failing server spans, indicating internal database client bottleneck.", {"source_log": "asyncpg.PoolTimeoutError"}, onset_time + timedelta(minutes=4)),

        # Tier 4: Suggested Remediation
        ("suggested_remediation", "graph", "Remediation: Increase connection pool limit", "Scale asyncpg max_size from 20 to 50 to accommodate peak checkout transaction throughput.", {"action": "config_update", "target": "payment-service"}, onset_time + timedelta(minutes=4)),
        ("suggested_remediation", "graph", "Remediation: Roll back to v2.4.0", "Execute rollback to v2.4.0 commit 3a49f12 if connection pool exhaustion persists.", {"action": "rollback", "target": "v2.4.0"}, onset_time + timedelta(minutes=4)),
    ]

    for ev_type, source, title, desc, pref, obs_time in evidence_data:
        await pg_conn.execute(
            """
            INSERT INTO incident_evidence (id, org_id, incident_id, evidence_type, source, title, description, payload_reference, observed_at)
            VALUES (gen_random_uuid(), $1, $2, $3, $4, $5, $6, $7::jsonb, $8);
            """,
            org_id, inc_1_id, ev_type, source, title, desc, json.dumps(pref), obs_time
        )
    print(f"Seeded {len(evidence_data)} multi-tiered evidence items")

    # 8. Insert Timeline Events in incident_events
    timeline_events = [
        ("created", None, "Incident automatically opened from confirmed anomaly cluster (Confidence: 94%)", {"engine": "rca_v1", "confidence": 0.94}, onset_time),
        ("status_change", None, "Incident workflow status initialized to open", {"from_status": None, "to_status": "open"}, onset_time + timedelta(seconds=10)),
        ("comment", None, "Deployment v2.4.1 correlated within 15-minute onset window (correlated, not proven)", {"version": "v2.4.1", "service": "payment-service"}, onset_time + timedelta(minutes=1)),
        ("assigned", user_id, "Incident assigned to on-call operator", {"assigned_user_id": str(user_id)}, onset_time + timedelta(minutes=2)),
    ]

    for etype, actor, desc, pdata, ctime in timeline_events:
        await pg_conn.execute(
            """
            INSERT INTO incident_events (id, org_id, incident_id, event_type, actor_user_id, description, payload, created_at)
            VALUES (gen_random_uuid(), $1, $2, $3, $4, $5, $6::jsonb, $7);
            """,
            org_id, inc_1_id, etype, actor, desc, json.dumps(pdata), ctime
        )
    print("Seeded incident timeline events")

    # 9. Insert Low-Confidence Incident (<40% -> "Further investigation required")
    inc_2_id = uuid.uuid4()
    conf_2 = 0.32
    inferred_hyp_2 = json.dumps({
        "confidence_breakdown": {
            "c_graph": 0.30,
            "c_temporal": 0.35,
            "c_log": 0.25,
            "c_metric": 0.38,
        },
        "root_cause_service": "order-service",
    })
    await pg_conn.execute(
        """
        INSERT INTO incidents (
            id, org_id, title, status, severity, confidence_score, summary, hypothesis,
            inferred_hypothesis, recommendations, started_at, root_service_id, created_at, updated_at
        ) VALUES (
            $1, $2, 'Intermittent Cache Latency Fluctuations on order-service',
            'open', 'low', $3,
            'Inconclusive telemetry deviation across distributed cache nodes; weak correlation.',
            'Ambiguous multi-service latency jitter; root cause inconclusive (<40% threshold).',
            $4,
            '["Collect additional trace exemplars with higher sampling rate.", "Inspect network switch drop counters."]',
            $5, $6, $5, $5
        );
        """,
        inc_2_id, org_id, conf_2, inferred_hyp_2, onset_time - timedelta(hours=1), service_ids["order-service"]
    )
    print(f"Seeded low-confidence incident '{inc_2_id}' (32% - Further investigation required)")

    # 10. Insert Acknowledged Incident
    inc_3_id = uuid.uuid4()
    await pg_conn.execute(
        """
        INSERT INTO incidents (
            id, org_id, title, status, severity, confidence_score, summary, hypothesis,
            inferred_hypothesis, recommendations, started_at, root_service_id, assigned_user_id, created_at, updated_at
        ) VALUES (
            $1, $2, 'Transient 504 Gateway Timeouts during Traffic Spike',
            'acknowledged', 'high', 0.76,
            'api-gateway experienced upstream socket timeout from order-service.',
            'Upstream caller load surge exceeded thread pool limit.',
            '{"confidence_breakdown": {"c_graph": 0.80, "c_temporal": 0.75, "c_log": 0.70, "c_metric": 0.80}}',
            '["Scale horizontal replicas for api-gateway."]',
            $3, $4, $5, $3, $3
        );
        """,
        inc_3_id, org_id, onset_time - timedelta(hours=2), service_ids["api-gateway"], member_id
    )

    # 11. Insert Resolved Incident
    inc_4_id = uuid.uuid4()
    await pg_conn.execute(
        """
        INSERT INTO incidents (
            id, org_id, title, status, severity, confidence_score, summary, hypothesis,
            inferred_hypothesis, recommendations, started_at, resolved_at, root_service_id, assigned_user_id, created_at, updated_at
        ) VALUES (
            $1, $2, 'Memory Leak & OOM Restart on order-service',
            'resolved', 'critical', 0.91,
            'Order service memory leak caused node OOM kill; resolved by container restart.',
            'Unbounded in-memory cart buffer accumulated unevicted items.',
            '{"confidence_breakdown": {"c_graph": 0.90, "c_temporal": 0.92, "c_log": 0.95, "c_metric": 0.88}}',
            '["Deploy patch v2.4.2 with LRU eviction for cart cache."]',
            $3, $4, $5, $6, $3, $4
        );
        """,
        inc_4_id, org_id, onset_time - timedelta(hours=4), onset_time - timedelta(hours=3), service_ids["order-service"], user_id
    )
    print("Seeded acknowledged and resolved incidents for filtering and pagination")

    # 12. Seed ClickHouse Telemetry
    try:
        # Check if otel_spans table exists
        ch_client.command(f"""
            INSERT INTO {settings.CLICKHOUSE_DB}.otel_spans (
                timestamp, trace_id, span_id, parent_span_id, service_name, span_name,
                span_kind, duration_ns, status_code, status_message, org_id, attributes
            ) VALUES
            ('{onset_time.strftime("%Y-%m-%d %H:%M:%S")}', '{trace_id_1}', '00f067aa0ba902b7', '', 'order-service', 'HTTP POST /v1/checkout', 'SERVER', 850000000, 'ERROR', 'HTTP 502 Bad Gateway', '{org_id}', {{'http.status_code': '502'}}),
            ('{onset_time.strftime("%Y-%m-%d %H:%M:%S")}', '{trace_id_2}', 'a902b700f0674bf9', '00f067aa0ba902b7', 'payment-service', 'POST /v1/charge', 'SERVER', 950000000, 'ERROR', 'asyncpg.PoolTimeoutError', '{org_id}', {{'http.status_code': '500'}}),
            ('{onset_time.strftime("%Y-%m-%d %H:%M:%S")}', '{trace_id_3}', '1ae39b8209d14fc6', '', 'api-gateway', 'POST /api/orders', 'SERVER', 1100000000, 'ERROR', 'Gateway Timeout', '{org_id}', {{'http.status_code': '504'}})
        """)

        # Logs in ClickHouse
        ch_client.command(f"""
            INSERT INTO {settings.CLICKHOUSE_DB}.otel_logs (
                timestamp, trace_id, span_id, service_name, severity_text, body, org_id, attributes
            ) VALUES
            ('{onset_time.strftime("%Y-%m-%d %H:%M:%S")}', '{trace_id_1}', '00f067aa0ba902b7', 'payment-service', 'ERROR', 'PoolTimeoutError: could not obtain connection within 5.0s (active=20, waiters=14)', '{org_id}', {{'error.type': 'PoolTimeoutError'}}),
            ('{(onset_time + timedelta(seconds=2)).strftime("%Y-%m-%d %H:%M:%S")}', '{trace_id_2}', 'a902b700f0674bf9', 'payment-service', 'ERROR', 'Postgres connection acquisition timeout on checkout-db:5432', '{org_id}', {{'db.system': 'postgresql'}}),
            ('{(onset_time + timedelta(seconds=5)).strftime("%Y-%m-%d %H:%M:%S")}', '{trace_id_3}', '1ae39b8209d14fc6', 'order-service', 'ERROR', 'HTTP 502 received from upstream payment-service during charge settlement', '{org_id}', {{'http.status_code': '502'}})
        """)
        print("Seeded correlated traces and logs into ClickHouse")
    except Exception as e:
        print(f"Note: ClickHouse seed skipped or errored ({e}); PostgreSQL records seeded successfully.")

    await pg_conn.close()
    ch_client.close()

    print("\n" + "=" * 60)
    print("DEMO INCIDENT DATA SUCCESSFULLY SEEDED")
    print("=" * 60)
    print(f"Organization:  {demo_org_name} ({org_id})")
    print(f"Demo Owner:    {demo_email}")
    print(f"Demo Member:   {member_email}")
    print(f"Primary Inc:   {inc_1_id} (94% confidence, 12 evidence items)")
    print(f"Low-Conf Inc:  {inc_2_id} (32% confidence, 'Further investigation required')")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(seed())
