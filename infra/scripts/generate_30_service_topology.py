#!/usr/bin/env python3
"""
Generates a realistic 30-service dependency graph through the real OTLP Ingest Gateway
into the 'Demo environment' organization.
Demonstrates:
- 30 distinct services across ingress, core, leaf, and inferred dependencies.
- Runtime edge metrics (throughput RPS, error rate, p95).
- Inferred databases, caches, and external endpoints.
- Unattributed service calls with empty / unknown_service names.
- Complete execution through the real HTTP ingest endpoint (/v1/traces).
"""

import asyncio
import hashlib
import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT_DIR / "backend"))
sys.path.insert(0, str(ROOT_DIR / "ai-engine"))

import httpx
import socket
import asyncpg
import clickhouse_connect
from app.config import settings
from engine.rollup import recompute_window


def resolve_host(host: str) -> str:
    try:
        socket.gethostbyname(host)
        return host
    except socket.gaierror:
        return "127.0.0.1"


settings.POSTGRES_HOST = resolve_host(settings.POSTGRES_HOST)
settings.CLICKHOUSE_HOST = resolve_host(settings.CLICKHOUSE_HOST)
settings.REDIS_HOST = resolve_host(settings.REDIS_HOST)

from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.proto.common.v1.common_pb2 import KeyValue, AnyValue

DEMO_API_KEY = "pk_live_demo_30_services_ingest_key_2026"
DEMO_ORG_SLUG = "demo-environment"

SERVICES_LIST = [
    # Tier 0: Ingress Gateways
    ("api-gateway", "public-api"),
    ("admin-gateway", "admin-api"),
    # Tier 1: Core Orchestration
    ("auth-service", "core"),
    ("user-service", "core"),
    ("cart-service", "core"),
    ("order-service", "core"),
    ("search-service", "core"),
    ("catalog-service", "core"),
    ("inventory-service", "core"),
    ("payment-service", "core"),
    # Tier 2: Domain Microservices
    ("shipping-service", "fulfillment"),
    ("notification-service", "messaging"),
    ("email-service", "messaging"),
    ("billing-service", "finance"),
    ("fraud-service", "finance"),
    ("pricing-service", "catalog"),
    ("discount-service", "promotions"),
    ("recommendation-service", "ml"),
    ("analytics-service", "data"),
    ("audit-service", "security"),
    ("warehouse-service", "logistics"),
    ("supplier-service", "logistics"),
    ("dispatch-service", "logistics"),
    ("tracking-service", "logistics"),
    ("reporting-service", "data"),
    ("invoice-service", "finance"),
    ("tax-service", "finance"),
    ("currency-service", "finance"),
    ("ratings-service", "catalog"),
    ("support-service", "crm"),
]

# Dependency links: (caller, callee, is_anomalous)
DEPENDENCY_EDGES = [
    ("api-gateway", "auth-service", False),
    ("api-gateway", "user-service", False),
    ("api-gateway", "cart-service", False),
    ("api-gateway", "order-service", True),
    ("api-gateway", "catalog-service", False),
    ("api-gateway", "search-service", False),
    ("admin-gateway", "audit-service", False),
    ("admin-gateway", "reporting-service", False),
    ("cart-service", "pricing-service", False),
    ("cart-service", "discount-service", False),
    ("order-service", "payment-service", True),
    ("order-service", "inventory-service", False),
    ("order-service", "shipping-service", False),
    ("order-service", "fraud-service", False),
    ("payment-service", "billing-service", True),
    ("payment-service", "invoice-service", False),
    ("payment-service", "tax-service", False),
    ("payment-service", "currency-service", False),
    ("shipping-service", "warehouse-service", False),
    ("shipping-service", "dispatch-service", False),
    ("shipping-service", "tracking-service", False),
    ("warehouse-service", "supplier-service", False),
    ("search-service", "catalog-service", False),
    ("catalog-service", "ratings-service", False),
    ("catalog-service", "recommendation-service", False),
    ("notification-service", "email-service", False),
    ("order-service", "notification-service", False),
    ("user-service", "support-service", False),
    ("user-service", "analytics-service", False),
]

# Inferred Dependencies: (caller, db/cache/external, db_system, peer)
INFERRED_DEPENDENCIES = [
    ("payment-service", "checkout-db:5432", "postgresql", "checkout-db:5432"),
    ("order-service", "order-db:5432", "postgresql", "order-db:5432"),
    ("cart-service", "redis-cache:6379", "redis", "redis-cache:6379"),
    ("payment-service", "stripe-gateway.external", "external", "stripe-gateway.external"),
    ("warehouse-service", "warehouse-mysql:3306", "mysql", "warehouse-mysql:3306"),
]


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def build_trace_batch(now: datetime, batch_idx: int) -> bytes:
    req = ExportTraceServiceRequest()
    nano_base = int(now.timestamp() * 1e9)

    for caller, callee, is_anom in DEPENDENCY_EDGES:
        trace_id = bytes.fromhex(f"{batch_idx:08x}{hash(caller) & 0xffffffff:08x}{hash(callee) & 0xffffffff:08x}{int(time.time()) & 0xffffffff:08x}")
        client_span_id = bytes.fromhex(f"{hash(caller) & 0xffffffff:08x}{batch_idx:08x}")
        server_span_id = bytes.fromhex(f"{hash(callee) & 0xffffffff:08x}{batch_idx:08x}")

        # 1. Caller CLIENT Span
        rs_caller = req.resource_spans.add()
        rs_caller.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value=caller)))
        ss_caller = rs_caller.scope_spans.add()
        s_c = ss_caller.spans.add()
        s_c.trace_id = trace_id
        s_c.span_id = client_span_id
        s_c.name = f"RPC call to {callee}"
        s_c.kind = 3  # CLIENT
        s_c.start_time_unix_nano = nano_base
        s_c.end_time_unix_nano = nano_base + (250_000_000 if is_anom else 35_000_000)
        s_c.status.code = 2 if is_anom else 1

        # 2. Callee SERVER Span
        rs_callee = req.resource_spans.add()
        rs_callee.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value=callee)))
        ss_callee = rs_callee.scope_spans.add()
        s_s = ss_callee.spans.add()
        s_s.trace_id = trace_id
        s_s.span_id = server_span_id
        s_s.parent_span_id = client_span_id
        s_s.name = f"Handle {callee} RPC"
        s_s.kind = 2  # SERVER
        s_s.start_time_unix_nano = nano_base + 2_000_000
        s_s.end_time_unix_nano = nano_base + (248_000_000 if is_anom else 33_000_000)
        s_s.status.code = 2 if is_anom else 1

    # Inferred spans (CLIENT span without downstream SERVER span)
    for caller, peer_name, db_system, peer_svc in INFERRED_DEPENDENCIES:
        trace_id = bytes.fromhex(f"{batch_idx:08x}{hash(caller) & 0xffffffff:08x}{hash(peer_name) & 0xffffffff:08x}{int(time.time()) & 0xffffffff:08x}")
        client_span_id = bytes.fromhex(f"{hash(peer_name) & 0xffffffff:08x}{batch_idx:08x}")

        rs_inf = req.resource_spans.add()
        rs_inf.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value=caller)))
        ss_inf = rs_inf.scope_spans.add()
        s_inf = ss_inf.spans.add()
        s_inf.trace_id = trace_id
        s_inf.span_id = client_span_id
        s_inf.name = f"Query {peer_name}"
        s_inf.kind = 3  # CLIENT
        s_inf.start_time_unix_nano = nano_base + 5_000_000
        s_inf.end_time_unix_nano = nano_base + 45_000_000
        s_inf.status.code = 1
        s_inf.attributes.append(KeyValue(key="db.system.name", value=AnyValue(string_value=db_system)))
        s_inf.attributes.append(KeyValue(key="peer.service", value=AnyValue(string_value=peer_svc)))

    # Unattributed Span (empty service name / unknown_service)
    rs_unatt = req.resource_spans.add()
    rs_unatt.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value="unknown_service")))
    ss_unatt = rs_unatt.scope_spans.add()
    s_unatt = ss_unatt.spans.add()
    s_unatt.trace_id = bytes.fromhex(f"ffffffff{batch_idx:08x}{int(time.time()) & 0xffffffff:08x}{batch_idx:08x}")
    s_unatt.span_id = bytes.fromhex(f"eeeedddd{batch_idx:08x}")
    s_unatt.name = "Unattributed Ingress Call"
    s_unatt.kind = 2  # SERVER
    s_unatt.start_time_unix_nano = nano_base
    s_unatt.end_time_unix_nano = nano_base + 12_000_000
    s_unatt.status.code = 1

    return req.SerializeToString()


async def main():
    print("Initializing 30-service topology generation...")
    pg_conn = await asyncpg.connect(
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
        database=settings.POSTGRES_DB,
        host=settings.POSTGRES_HOST,
        port=settings.POSTGRES_PORT,
    )

    # 1. Retrieve or verify Demo Org
    row = await pg_conn.fetchrow("SELECT id FROM organizations WHERE slug = $1;", DEMO_ORG_SLUG)
    if not row:
        demo_org_id = uuid.uuid4()
        now = datetime.now(timezone.utc)
        await pg_conn.execute(
            "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, 'Demo environment', $2, true);",
            demo_org_id, DEMO_ORG_SLUG
        )
    else:
        demo_org_id = row["id"]

    print(f"Target organization: {demo_org_id} ('{DEMO_ORG_SLUG}')")

    # 2. Register / Ensure Ingest API Key
    key_hash = hash_api_key(DEMO_API_KEY)
    await pg_conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(demo_org_id))
    await pg_conn.execute(
        """
        INSERT INTO api_keys (id, org_id, name, key_prefix, key_hash, is_seed, is_active)
        VALUES (gen_random_uuid(), $1, 'Demo 30 Services Ingest Key', 'pk_live_demo_', $2, true, true)
        ON CONFLICT (key_hash) DO NOTHING;
        """,
        demo_org_id, key_hash
    )
    await pg_conn.close()

    # 3. Post traces to real HTTP Ingest Gateway endpoint (/v1/traces)
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    ingest_url = "http://127.0.0.1:8000/v1/traces"

    async with httpx.AsyncClient(timeout=15.0) as client:
        print(f"Streaming OTLP traces across {len(SERVICES_LIST)} services into {ingest_url}...")
        for batch_idx in range(5):
            payload = build_trace_batch(now - timedelta(minutes=batch_idx * 2), batch_idx)
            res = await client.post(
                ingest_url,
                content=payload,
                headers={
                    "Content-Type": "application/x-protobuf",
                    "x-microinsight-api-key": DEMO_API_KEY,
                }
            )
            if res.status_code != 200:
                print(f"Ingest failed (status {res.status_code}): {res.text}")
            else:
                print(f"  Batch {batch_idx + 1}/5 ingested successfully.")

    # Allow buffer flush to ClickHouse
    await asyncio.sleep(1.0)

    # 4. Trigger rollups across the active window
    w_start = now - timedelta(hours=1)
    w_end = now + timedelta(minutes=5)
    print(f"Recomputing rollups from {w_start} to {w_end} in ClickHouse...")
    ch_client = clickhouse_connect.get_client(
        host=settings.CLICKHOUSE_HOST,
        port=settings.CLICKHOUSE_PORT,
        username=settings.CLICKHOUSE_WORKER_USER,
        password=settings.CLICKHOUSE_WORKER_PASSWORD,
        database=settings.CLICKHOUSE_DB if settings.CLICKHOUSE_DB != "default" else "microinsight_telemetry",
    )
    recompute_window(ch_client, w_start, w_end)
    ch_client.close()

    print("30-service topology generation successfully completed!")


if __name__ == "__main__":
    asyncio.run(main())
