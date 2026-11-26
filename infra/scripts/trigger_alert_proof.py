#!/usr/bin/env python3
"""Dispatch-Path Test: Tests direct dispatch path from PostgreSQL incident row through worker ARQ task to receiver container."""

import asyncio
import json
import os
import subprocess
import time
import uuid
import asyncpg
import redis.asyncio as aioredis
from arq import create_pool
from arq.connections import RedisSettings

# Import encryption from backend
from app.core.encryption import encrypt_destination_config

DEMO_ORG_ID = "010b238b-29cd-4322-b178-2810d6b768c2"
WEBHOOK_SECRET = "demo_webhook_signing_secret_12345"
RECEIVER_URL = "http://alert-receiver/webhook"

POSTGRES_DSN = os.getenv(
    "DATABASE_URL",
    "postgresql://microinsight_app:app_secure_pass_dev_456@postgres:5432/microinsight"
).replace("postgresql+asyncpg://", "postgresql://")

REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "redis_auth_secret_dev_xyz")


async def main():
    print("=" * 70)
    print("DISPATCH-PATH TEST: DIRECT INCIDENT DISPATCH -> WORKER -> SIGNED WEBHOOK")
    print("=" * 70)

    # 1. Connect to PostgreSQL
    conn = await asyncpg.connect(POSTGRES_DSN)
    org_uuid = uuid.UUID(DEMO_ORG_ID)
    await conn.execute("SELECT set_config('app.current_org_id', $1, false);", DEMO_ORG_ID)

    # 2. Setup Webhook Alert Destination
    dest_id = uuid.uuid4()
    raw_config = {
        "url": RECEIVER_URL,
        "signing_secret": WEBHOOK_SECRET,
    }
    encrypted_blob = encrypt_destination_config(raw_config, DEMO_ORG_ID, str(dest_id))

    await conn.execute(
        """
        INSERT INTO alert_destinations (
            id, org_id, destination_type, name, config_encrypted, is_active, created_at, updated_at
        ) VALUES (
            $1, $2, 'webhook', 'Compose Network Test Receiver', $3, true, now(), now()
        );
        """,
        dest_id, org_uuid, encrypted_blob
    )
    print(f"[+] Alert Destination registered: {dest_id} -> {RECEIVER_URL}")

    # 3. Setup Alert Policy
    policy_id = uuid.uuid4()
    await conn.execute(
        """
        INSERT INTO alert_policies (
            id, org_id, destination_id, name, severity_threshold, cooldown_minutes,
            escalation_minutes, is_enabled, created_at, updated_at
        ) VALUES (
            $1, $2, $3, 'Compose Test Policy', 'critical', 1, 0, true, now(), now()
        );
        """,
        policy_id, org_uuid, dest_id
    )
    print(f"[+] Alert Policy registered: {policy_id} (threshold: critical)")

    # 4. Create Confirmed Incident
    incident_id = uuid.uuid4()
    # Find a service for demo org
    svc = await conn.fetchrow("SELECT id, name FROM services WHERE org_id = $1 LIMIT 1;", org_uuid)
    svc_id = svc["id"] if svc else None
    svc_name = svc["name"] if svc else "payment-service"

    await conn.execute(
        """
        INSERT INTO incidents (
            id, org_id, service_id, root_service_id, title, status, severity,
            confidence_score, summary, hypothesis, inferred_hypothesis, started_at, created_at, updated_at
        ) VALUES (
            $1, $2, $3, $3, $4, 'open', 'critical',
            0.96, 'Cascade failure in payment pipeline', 'Database connection pool saturation', true, now(), now(), now()
        );
        """,
        incident_id, org_uuid, svc_id, f"Critical Outage on {svc_name}"
    )
    print(f"[+] Confirmed Incident created: {incident_id} (severity: critical)")

    # 5. Enqueue ARQ task to microinsight-worker
    redis_settings = RedisSettings(
        host=REDIS_HOST,
        port=REDIS_PORT,
        password=REDIS_PASSWORD
    )
    redis_pool = await create_pool(redis_settings)
    print(f"[+] Enqueueing dispatch_incident_alerts_task on ARQ worker...")
    job = await redis_pool.enqueue_job(
        "dispatch_incident_alerts_task",
        incident_id=str(incident_id),
        org_id=DEMO_ORG_ID,
    )
    print(f"[+] ARQ job enqueued: {job.job_id}")

    # Wait for job completion
    job_result = await job.result(timeout=15, poll_delay=0.5)
    print(f"[+] ARQ worker execution finished: {job_result}")

    # 6. Verify alert_dispatches audit row in DB
    dispatch_row = await conn.fetchrow(
        """
        SELECT id, destination_id, status, attempt_count, dispatched_at, error_message
        FROM alert_dispatches
        WHERE org_id = $1 AND incident_id = $2;
        """,
        org_uuid, incident_id
    )
    assert dispatch_row is not None, "Alert dispatch row missing from database!"
    print(f"[+] Database Alert Dispatch Recorded: status={dispatch_row['status']}, attempts={dispatch_row['attempt_count']}")
    assert dispatch_row["status"] == "delivered", f"Expected delivered, got {dispatch_row['status']}: {dispatch_row['error_message']}"

    # Teardown test rows
    await conn.execute("DELETE FROM alert_dispatches WHERE incident_id = $1;", incident_id)
    await conn.execute("DELETE FROM alert_policies WHERE id = $1;", policy_id)
    await conn.execute("DELETE FROM alert_destinations WHERE id = $1;", dest_id)
    await conn.execute("DELETE FROM incidents WHERE id = $1;", incident_id)
    await conn.close()
    await redis_pool.close()

    print("\n[+] Verification successful! Querying alert-receiver container logs...\n")


if __name__ == "__main__":
    asyncio.run(main())
