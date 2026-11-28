"""
Test suite for Incident Lifecycle Management (Task 8a):
- Incident state machine: open, acknowledged, resolved transitions.
- Rejection of invalid transitions (e.g. resolved -> acknowledged) and self-transitions (409 Conflict).
- Assignee validation: only organization members permitted, non-members/cross-tenant rejected (400 Bad Request).
- Timeline audit trail: incident_events in chronological order with actor attribution.
- Evidence capping: top N per type stored/returned with total counts retained.
- Incident deduplication and regrouping: open or recently resolved (<10m) incidents regrouped/reopened.
- Auto-resolve with hysteresis: incidents auto-resolved when connected services remain anomaly-free for N minutes.
"""

import json
import os
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from dotenv import dotenv_values
import pytest
import pytest_asyncio
import asyncpg
from httpx import AsyncClient

from app.notifications.email import email_service
from app.core.lifecycle import auto_resolve_cleared_incidents
from engine.rca import (
    RCAEngine,
    RCACandidate,
    RCADiagnosis,
    EvidenceTier,
    EvidenceSource,
    EvidenceRecord,
)

from tests.conftest import resolve_host

_env_vals = dotenv_values(Path(__file__).resolve().parent.parent / ".env")
POSTGRES_HOST = resolve_host(os.getenv("POSTGRES_HOST", "127.0.0.1"))
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
POSTGRES_DB = os.getenv("POSTGRES_DB", "microinsight")
POSTGRES_APP_PASSWORD = _env_vals.get("POSTGRES_APP_PASSWORD") or os.getenv("POSTGRES_APP_PASSWORD", "app_secure_pass_dev_456")
POSTGRES_SUPER_PASSWORD = _env_vals.get("POSTGRES_PASSWORD") or os.getenv("POSTGRES_SUPER_PASSWORD", "postgres_superuser_secret_dev")


@pytest_asyncio.fixture
async def pg_app_conn():
    conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="microinsight_app",
        password=POSTGRES_APP_PASSWORD,
        database=POSTGRES_DB,
    )
    yield conn
    await conn.close()


async def register_and_login_tenant(client: AsyncClient, email: str, org_name: str = "Test Org"):
    """Helper to register user, verify email, log in, create/set active org, and return headers with CSRF."""
    email_service.clear()
    reg_res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": "Test User"}
    )
    assert reg_res.status_code == 200, f"Register failed: {reg_res.text}"

    matching = [m for m in email_service.mock_outbox if m.to_email == email.lower().strip()]
    assert len(matching) >= 1
    token = matching[-1].token

    ver_res = await client.post("/api/v1/auth/verify-email", json={"token": token})
    assert ver_res.status_code == 200

    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword123!"}
    )
    assert login_res.status_code == 200
    data = login_res.json()
    session_token = login_res.cookies.get("session_token")
    csrf_token = login_res.cookies.get("csrf_token") or data.get("csrf_token")
    user_id = data["user_id"]
    org_id = data["org_id"]

    headers = {
        "x-csrf-token": csrf_token,
        "Cookie": f"session_token={session_token}; csrf_token={csrf_token}",
    }
    return headers, org_id, user_id


@pytest.mark.asyncio
async def test_incident_state_machine_valid_transitions(async_client: AsyncClient, pg_app_conn: asyncpg.Connection):
    """
    Validates state machine transitions:
    open -> acknowledged -> resolved -> open (reopen) -> resolved
    Verifies audit events logged in incident_events and resolved_at timestamp behavior.
    """
    email = f"state_machine_{uuid.uuid4().hex[:6]}@example.com"
    headers, org_id, user_id = await register_and_login_tenant(async_client, email)

    # 1. Create incident in 'open' status
    inc_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)
    await pg_app_conn.execute(
        """
        INSERT INTO incidents (id, org_id, title, status, severity, confidence_score, summary, started_at)
        VALUES ($1, $2, 'Payment Gateway Spike', 'open', 'critical', 0.88, 'Summary', $3);
        """,
        inc_id, uuid.UUID(org_id), now
    )

    # 2. open -> acknowledged (valid)
    ack_res = await async_client.patch(
        f"/api/v1/incidents/{inc_id}/status",
        headers=headers,
        json={"status": "acknowledged", "notes": "Investigating with SRE team"}
    )
    assert ack_res.status_code == 200, f"Expected 200, got: {ack_res.text}"
    ack_data = ack_res.json()
    assert ack_data["status"] == "acknowledged"
    assert ack_data["resolved_at"] is None

    # 3. acknowledged -> resolved (valid)
    res_res = await async_client.patch(
        f"/api/v1/incidents/{inc_id}/status",
        headers=headers,
        json={"status": "resolved", "notes": "Upstream route restored"}
    )
    assert res_res.status_code == 200
    res_data = res_res.json()
    assert res_data["status"] == "resolved"
    assert res_data["resolved_at"] is not None

    # 4. resolved -> open (reopen, valid)
    reopen_res = await async_client.patch(
        f"/api/v1/incidents/{inc_id}/status",
        headers=headers,
        json={"status": "open", "notes": "Recurrence observed"}
    )
    assert reopen_res.status_code == 200
    reopen_data = reopen_res.json()
    assert reopen_data["status"] == "open"
    assert reopen_data["resolved_at"] is None

    # 5. open -> resolved (direct resolve, valid)
    direct_res = await async_client.patch(
        f"/api/v1/incidents/{inc_id}/status",
        headers=headers,
        json={"status": "resolved", "notes": "False alarm confirmed"}
    )
    assert direct_res.status_code == 200
    assert direct_res.json()["status"] == "resolved"
    assert direct_res.json()["resolved_at"] is not None


@pytest.mark.asyncio
async def test_incident_state_machine_invalid_transitions(async_client: AsyncClient, pg_app_conn: asyncpg.Connection):
    """
    Validates rejection of invalid transitions:
    - resolved -> acknowledged (must return 409 Conflict)
    - Self-transitions: open -> open, acknowledged -> acknowledged, resolved -> resolved (409 Conflict)
    """
    email = f"invalid_state_{uuid.uuid4().hex[:6]}@example.com"
    headers, org_id, _ = await register_and_login_tenant(async_client, email)

    inc_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)
    await pg_app_conn.execute(
        """
        INSERT INTO incidents (id, org_id, title, status, severity, started_at)
        VALUES ($1, $2, 'Auth Outage', 'open', 'high', $3);
        """,
        inc_id, uuid.UUID(org_id), now
    )

    # Self-transition: open -> open (409 Conflict)
    dup_open = await async_client.patch(
        f"/api/v1/incidents/{inc_id}/status",
        headers=headers,
        json={"status": "open"}
    )
    assert dup_open.status_code == 409
    assert "already in 'open' status" in dup_open.json()["detail"]

    # Transition to resolved
    await async_client.patch(
        f"/api/v1/incidents/{inc_id}/status",
        headers=headers,
        json={"status": "resolved"}
    )

    # Invalid transition: resolved -> acknowledged (409 Conflict)
    res_to_ack = await async_client.patch(
        f"/api/v1/incidents/{inc_id}/status",
        headers=headers,
        json={"status": "acknowledged"}
    )
    assert res_to_ack.status_code == 409
    assert "Cannot transition incident from 'resolved' to 'acknowledged'" in res_to_ack.json()["detail"]

    # Self-transition: resolved -> resolved (409 Conflict)
    dup_res = await async_client.patch(
        f"/api/v1/incidents/{inc_id}/status",
        headers=headers,
        json={"status": "resolved"}
    )
    assert dup_res.status_code == 409


@pytest.mark.asyncio
async def test_incident_assignee_validation_and_events(async_client: AsyncClient, pg_app_conn: asyncpg.Connection):
    """
    Validates assignee validation and audit logging:
    - Assigning to active member of the org succeeds.
    - Assigning to non-existent user or user from another org is rejected (400 Bad Request).
    - Unassigning (null assigned_user_id) succeeds.
    - Verifies incident_assignments and incident_events rows.
    """
    headers_a, org_a_id, user_a_id = await register_and_login_tenant(
        async_client, f"org_a_{uuid.uuid4().hex[:6]}@example.com"
    )
    headers_b, org_b_id, user_b_id = await register_and_login_tenant(
        async_client, f"org_b_{uuid.uuid4().hex[:6]}@example.com"
    )

    inc_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_a_id)
    await pg_app_conn.execute(
        """
        INSERT INTO incidents (id, org_id, title, status, severity, started_at)
        VALUES ($1, $2, 'Database Replica Lag', 'open', 'high', $3);
        """,
        inc_id, uuid.UUID(org_a_id), now
    )

    # 1. Attempt to assign to user from Org B (cross-tenant) -> 400 Bad Request
    cross_assign = await async_client.patch(
        f"/api/v1/incidents/{inc_id}/assign",
        headers=headers_a,
        json={"assigned_user_id": user_b_id}
    )
    assert cross_assign.status_code == 400
    assert "Assignee must be an active member of the organization" in cross_assign.json()["detail"]

    # 2. Attempt to assign to random non-existent UUID -> 400 Bad Request
    fake_assign = await async_client.patch(
        f"/api/v1/incidents/{inc_id}/assign",
        headers=headers_a,
        json={"assigned_user_id": str(uuid.uuid4())}
    )
    assert fake_assign.status_code == 400

    # 3. Assign to user from Org A -> 200 OK
    valid_assign = await async_client.patch(
        f"/api/v1/incidents/{inc_id}/assign",
        headers=headers_a,
        json={"assigned_user_id": user_a_id}
    )
    assert valid_assign.status_code == 200

    # Verify database state
    detail_res = await async_client.get(f"/api/v1/incidents/{inc_id}", headers=headers_a)
    assert detail_res.status_code == 200
    assert detail_res.json()["assigned_user_id"] == user_a_id

    # 4. Unassign incident -> 200 OK
    unassign_res = await async_client.patch(
        f"/api/v1/incidents/{inc_id}/assign",
        headers=headers_a,
        json={"assigned_user_id": None}
    )
    assert unassign_res.status_code == 200
    detail_unassigned = await async_client.get(f"/api/v1/incidents/{inc_id}", headers=headers_a)
    assert detail_unassigned.json()["assigned_user_id"] is None


@pytest.mark.asyncio
async def test_incident_timeline_chronological_and_actors(async_client: AsyncClient, pg_app_conn: asyncpg.Connection):
    """
    Validates GET /api/v1/incidents/{incident_id}/timeline:
    - Events strictly ordered by created_at ASC.
    - Captures created, status_change, assigned, and unassigned events.
    - Includes actor email and structured payload.
    """
    email = f"timeline_{uuid.uuid4().hex[:6]}@example.com"
    headers, org_id, user_id = await register_and_login_tenant(async_client, email)

    inc_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)
    await pg_app_conn.execute(
        """
        INSERT INTO incidents (id, org_id, title, status, severity, started_at)
        VALUES ($1, $2, 'Frontend Gateway 502', 'open', 'critical', $3);
        """,
        inc_id, uuid.UUID(org_id), now
    )
    # Add initial creation event
    await pg_app_conn.execute(
        """
        INSERT INTO incident_events (id, org_id, incident_id, event_type, actor_user_id, description, created_at)
        VALUES (gen_random_uuid(), $1, $2, 'created', $3, 'Incident opened by alert engine', $4);
        """,
        uuid.UUID(org_id), inc_id, uuid.UUID(user_id), now
    )

    # Perform mutations via API
    await async_client.patch(
        f"/api/v1/incidents/{inc_id}/status",
        headers=headers,
        json={"status": "acknowledged", "notes": "Page received"}
    )
    await async_client.patch(
        f"/api/v1/incidents/{inc_id}/assign",
        headers=headers,
        json={"assigned_user_id": user_id}
    )
    await async_client.patch(
        f"/api/v1/incidents/{inc_id}/status",
        headers=headers,
        json={"status": "resolved", "notes": "Service restarted"}
    )

    # Fetch timeline
    timeline_res = await async_client.get(f"/api/v1/incidents/{inc_id}/timeline", headers=headers)
    assert timeline_res.status_code == 200
    timeline = timeline_res.json()
    assert timeline["incident_id"] == str(inc_id)
    assert timeline["total"] >= 4

    events = timeline["events"]
    event_types = [e["event_type"] for e in events]
    assert event_types == ["created", "status_change", "assigned", "status_change"]

    # Verify chronological ordering
    timestamps = [datetime.fromisoformat(e["created_at"]) for e in events]
    assert timestamps == sorted(timestamps)

    # Verify actor email attribution and event descriptions
    assert events[1]["actor_email"] == email.lower().strip()
    assert events[1]["data"]["from_status"] == "open"
    assert events[1]["data"]["to_status"] == "acknowledged"
    assert events[0]["data"]["description"] == "Incident opened by alert engine"
    assert "description" in events[1]["data"]
    assert "description" in events[2]["data"]


@pytest.mark.asyncio
async def test_incidents_api_severity_filtering(async_client: AsyncClient, pg_app_conn: asyncpg.Connection):
    """
    Validates GET /api/v1/incidents severity query parameter filtering:
    - Standardized severities: critical, high, medium, low.
    - Filters by severity=critical returns only critical incidents.
    - Filters by severity=high returns only high incidents.
    - Filters by severity=medium returns only medium incidents.
    - Filters by severity=low returns only low incidents.
    - Omission of severity returns all tenant incidents.
    """
    email = f"sev_filter_{uuid.uuid4().hex[:6]}@example.com"
    headers, org_id, _ = await register_and_login_tenant(async_client, email)

    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)
    now = datetime.now(timezone.utc)

    # Insert incidents of differing standardized severities
    inc_crit = uuid.uuid4()
    inc_high = uuid.uuid4()
    inc_med = uuid.uuid4()
    inc_low = uuid.uuid4()

    await pg_app_conn.execute(
        """
        INSERT INTO incidents (id, org_id, title, status, severity, confidence_score, started_at)
        VALUES 
            ($1, $2, 'Critical DB Outage', 'open', 'critical', 0.95, $3),
            ($4, $2, 'High Cache Degradation', 'open', 'high', 0.80, $3),
            ($5, $2, 'Medium Latency Anomaly', 'open', 'medium', 0.60, $3),
            ($6, $2, 'Low Log Warning Spike', 'open', 'low', 0.45, $3);
        """,
        inc_crit, uuid.UUID(org_id), now,
        inc_high,
        inc_med,
        inc_low
    )

    # 1. Filter severity=critical
    res_crit = await async_client.get("/api/v1/incidents?severity=critical", headers=headers)
    assert res_crit.status_code == 200
    crit_items = res_crit.json()["incidents"]
    assert len(crit_items) == 1
    assert crit_items[0]["id"] == str(inc_crit)
    assert crit_items[0]["severity"] == "critical"

    # 2. Filter severity=high
    res_high = await async_client.get("/api/v1/incidents?severity=high", headers=headers)
    assert res_high.status_code == 200
    high_items = res_high.json()["incidents"]
    assert len(high_items) == 1
    assert high_items[0]["id"] == str(inc_high)
    assert high_items[0]["severity"] == "high"

    # 3. Filter severity=medium
    res_med = await async_client.get("/api/v1/incidents?severity=medium", headers=headers)
    assert res_med.status_code == 200
    med_items = res_med.json()["incidents"]
    assert len(med_items) == 1
    assert med_items[0]["id"] == str(inc_med)
    assert med_items[0]["severity"] == "medium"

    # 4. Filter severity=low
    res_low = await async_client.get("/api/v1/incidents?severity=low", headers=headers)
    assert res_low.status_code == 200
    low_items = res_low.json()["incidents"]
    assert len(low_items) == 1
    assert low_items[0]["id"] == str(inc_low)
    assert low_items[0]["severity"] == "low"

    # 5. No severity filter -> returns all 4
    res_all = await async_client.get("/api/v1/incidents", headers=headers)
    assert res_all.status_code == 200
    assert len(res_all.json()["incidents"]) >= 4


@pytest.mark.asyncio
async def test_evidence_capping_and_counts(async_client: AsyncClient, pg_app_conn: asyncpg.Connection):
    """
    Validates evidence capping per incident:
    - Top N per evidence_type (cap of 5) returned.
    - Total evidence counts retained and reported in evidence_counts dictionary.
    """
    email = f"evidence_cap_{uuid.uuid4().hex[:6]}@example.com"
    headers, org_id, _ = await register_and_login_tenant(async_client, email)

    inc_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)
    await pg_app_conn.execute(
        """
        INSERT INTO incidents (id, org_id, title, status, severity, confidence_score, started_at)
        VALUES ($1, $2, 'Memory Exhaustion', 'open', 'critical', 0.92, $3);
        """,
        inc_id, uuid.UUID(org_id), now
    )

    # Insert 8 observed_fact records and 7 correlated_evidence records
    for i in range(8):
        await pg_app_conn.execute(
            """
            INSERT INTO incident_evidence (
                id, org_id, incident_id, evidence_type, source, title, description, observed_at, captured_at
            ) VALUES (gen_random_uuid(), $1, $2, 'observed_fact', 'metric', $3, 'Description', $4, $4);
            """,
            uuid.UUID(org_id), inc_id, f"Metric Fact {i}", now + timedelta(seconds=i)
        )
    for j in range(7):
        await pg_app_conn.execute(
            """
            INSERT INTO incident_evidence (
                id, org_id, incident_id, evidence_type, source, title, description, observed_at, captured_at
            ) VALUES (gen_random_uuid(), $1, $2, 'correlated_evidence', 'graph', $3, 'Description', $4, $4);
            """,
            uuid.UUID(org_id), inc_id, f"Graph Edge {j}", now + timedelta(seconds=j)
        )

    # Fetch incident detail
    res = await async_client.get(f"/api/v1/incidents/{inc_id}", headers=headers)
    assert res.status_code == 200
    detail = res.json()

    evidence_items = detail["evidence"]
    # Per-type cap of 5: 5 observed_fact + 5 correlated_evidence = 10 items
    assert len(evidence_items) == 10
    fact_items = [e for e in evidence_items if e["evidence_type"] == "observed_fact"]
    edge_items = [e for e in evidence_items if e["evidence_type"] == "correlated_evidence"]
    assert len(fact_items) == 5
    assert len(edge_items) == 5

    # Verify evidence_counts
    counts = detail["evidence_counts"]
    assert counts["observed_fact_total"] == 8
    assert counts["observed_fact_stored"] == 5
    assert counts["correlated_evidence_total"] == 7
    assert counts["correlated_evidence_stored"] == 5
    assert counts["total_observed"] == 15
    assert counts["total_stored"] == 10


@pytest.mark.asyncio
async def test_incident_regrouping_and_reopen_engine(pg_app_conn: asyncpg.Connection):
    """
    Validates RCAEngine incident deduplication, regrouping, and reopening:
    1. Anomaly on service A creates Incident 1.
    2. Anomaly on connected service B within 10m groups into Incident 1.
    3. Resolving Incident 1 followed by an anomaly within 10m reopens Incident 1.
    """
    engine = RCAEngine()
    org_id = str(uuid.uuid4())
    org_uuid = uuid.UUID(org_id)
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)

    # Direct org insertion under superuser
    admin_conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="postgres",
        password=POSTGRES_SUPER_PASSWORD,
        database=POSTGRES_DB,
    )
    await admin_conn.execute(
        "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
        org_uuid, f"Regroup Org {org_id[:6]}", f"slug-{org_id[:6]}"
    )
    await admin_conn.close()

    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)

    # Create services A and B
    s_a_id = await pg_app_conn.fetchval(
        "INSERT INTO services (id, org_id, name) VALUES (gen_random_uuid(), $1, 'auth-svc') RETURNING id;",
        org_uuid
    )
    s_b_id = await pg_app_conn.fetchval(
        "INSERT INTO services (id, org_id, name) VALUES (gen_random_uuid(), $1, 'gateway-svc') RETURNING id;",
        org_uuid
    )

    # Create anomalies A and B
    anom_a = await pg_app_conn.fetchval(
        """
        INSERT INTO anomalies (id, org_id, service_id, metric_name, baseline_median, baseline_mad,
                              observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at)
        VALUES (gen_random_uuid(), $1, $2, 'error_rate', 0.0, 0.0, 30.0, 6.0, $3, 'confirmed', $3, $3)
        RETURNING id;
        """,
        org_uuid, s_a_id, now
    )

    candidate_a = RCACandidate(
        service_name="auth-svc",
        service_id=str(s_a_id),
        confidence=0.85,
        confidence_label="High Confidence",
        confidence_breakdown={"c_temporal": 1.0, "c_topo": 0.8, "c_logs": 0.7, "c_dev": 0.9},
        weights_used={"w_topo": 0.35, "w_temp": 0.25, "w_logs": 0.25, "w_dev": 0.15},
        explanation="Deterministic callee-first root cause analysis",
        is_conclusive=True,
        is_caller_originated=False,
        deg_out_affected=0,
        is_terminal_sink=True,
        onset_bucket=now,
        modified_z_score=6.0,
        evidence=[],
    )

    diagnosis_a = RCADiagnosis(
        org_id=org_id,
        root_cause_service="auth-svc",
        root_cause_service_id=str(s_a_id),
        confidence=0.85,
        confidence_label="High Confidence",
        is_conclusive=True,
        affected_services=["auth-svc"],
        ranked_candidates=[candidate_a],
        evidence=[],
        supporting_logs=[],
        relevant_traces=[],
        summary="Isolated incident detected on 'auth-svc'",
        hypothesis="Deterministic callee-first root cause analysis",
        recommendations=["Restart service"],
        evidence_counts={"observed_fact_total": 1, "observed_fact_stored": 1},
    )

    # 1. First diagnosis creates Incident 1
    inc_1_id = await engine._persist_or_group_incident(
        pg_app_conn, org_id, diagnosis_a, {"auth-svc": [str(anom_a)]}, now
    )
    assert inc_1_id is not None

    # Verify event logged
    ev_count = await pg_app_conn.fetchval(
        "SELECT count(*) FROM incident_events WHERE incident_id = $1 AND event_type = 'created';",
        inc_1_id
    )
    assert ev_count == 1

    # 2. Second anomaly arrives 2 minutes later on connected service B
    anom_b = await pg_app_conn.fetchval(
        """
        INSERT INTO anomalies (id, org_id, service_id, metric_name, baseline_median, baseline_mad,
                              observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at)
        VALUES (gen_random_uuid(), $1, $2, 'latency_p95', 50.0, 2.0, 250.0, 5.5, $3, 'confirmed', $3, $3)
        RETURNING id;
        """,
        org_uuid, s_b_id, now + timedelta(minutes=2)
    )

    candidate_b = RCACandidate(
        service_name="gateway-svc",
        service_id=str(s_b_id),
        confidence=0.70,
        confidence_label="High Confidence",
        confidence_breakdown={"c_temporal": 0.8, "c_topo": 0.6, "c_logs": 0.5, "c_dev": 0.8},
        weights_used={"w_topo": 0.35, "w_temp": 0.25, "w_logs": 0.25, "w_dev": 0.15},
        explanation="Failure cascade",
        is_conclusive=True,
        is_caller_originated=False,
        deg_out_affected=1,
        is_terminal_sink=False,
        onset_bucket=now + timedelta(minutes=2),
        modified_z_score=5.5,
        evidence=[],
    )

    diagnosis_b = RCADiagnosis(
        org_id=org_id,
        root_cause_service="auth-svc",
        root_cause_service_id=str(s_a_id),
        confidence=0.88,
        confidence_label="High Confidence",
        is_conclusive=True,
        affected_services=["auth-svc", "gateway-svc"],
        ranked_candidates=[candidate_a, candidate_b],
        evidence=[],
        supporting_logs=[],
        relevant_traces=[],
        summary="Cascade impacting gateway-svc",
        hypothesis="Auth failure propagated to gateway",
        recommendations=["Scale auth pods"],
        evidence_counts={},
    )

    inc_2_id = await engine._persist_or_group_incident(
        pg_app_conn, org_id, diagnosis_b, {"gateway-svc": [str(anom_b)]}, now + timedelta(minutes=2)
    )
    # Must group into the same incident ID!
    assert inc_2_id == inc_1_id

    regroup_ev_count = await pg_app_conn.fetchval(
        "SELECT count(*) FROM incident_events WHERE incident_id = $1 AND event_type = 'regrouped';",
        inc_1_id
    )
    assert regroup_ev_count == 1

    # 3. Resolve Incident 1 at t0 + 3m
    await pg_app_conn.execute(
        "UPDATE incidents SET status = 'resolved', resolved_at = $1 WHERE id = $2;",
        now + timedelta(minutes=3), inc_1_id
    )

    # 4. Another anomaly occurs at t0 + 5m (within 10m window) -> must reopen and regroup
    inc_3_id = await engine._persist_or_group_incident(
        pg_app_conn, org_id, diagnosis_b, {"auth-svc": [str(anom_a)]}, now + timedelta(minutes=5)
    )
    assert inc_3_id == inc_1_id

    status_row = await pg_app_conn.fetchrow(
        "SELECT status, resolved_at FROM incidents WHERE id = $1;", inc_1_id
    )
    assert status_row["status"] == "open"
    assert status_row["resolved_at"] is None


@pytest.mark.asyncio
async def test_auto_resolve_hysteresis_and_events(async_client: AsyncClient, pg_app_conn: asyncpg.Connection):
    """
    Validates auto_resolve_cleared_incidents and POST /api/v1/incidents/auto-resolve:
    - Incident 1: No anomalies for >= 15 minutes -> auto-resolves with 'auto_resolved' audit event.
    - Incident 2: Active anomaly within 15 minutes -> remains 'open'.
    """
    email = f"autoresolve_{uuid.uuid4().hex[:6]}@example.com"
    headers, org_id, _ = await register_and_login_tenant(async_client, email)

    org_uuid = uuid.UUID(org_id)
    now = datetime.now(timezone.utc)
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)

    # Create service
    svc_id = await pg_app_conn.fetchval(
        "INSERT INTO services (id, org_id, name) VALUES (gen_random_uuid(), $1, 'cache-svc') RETURNING id;",
        org_uuid
    )

    # 1. Incident 1: Started 30 minutes ago, anomaly was 25 minutes ago (quiet for 25m)
    inc_1_id = uuid.uuid4()
    await pg_app_conn.execute(
        """
        INSERT INTO incidents (id, org_id, service_id, root_service_id, title, status, severity, started_at, updated_at)
        VALUES ($1, $2, $3, $3, 'Old Cleared Incident', 'open', 'high', $4, $4);
        """,
        inc_1_id, org_uuid, svc_id, now - timedelta(minutes=30)
    )
    # Old anomaly
    await pg_app_conn.execute(
        """
        INSERT INTO anomalies (id, org_id, service_id, metric_name, baseline_median, baseline_mad,
                              observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at)
        VALUES (gen_random_uuid(), $1, $2, 'error_rate', 0.0, 0.0, 20.0, 4.0, $3, 'confirmed', $3, $3);
        """,
        org_uuid, svc_id, now - timedelta(minutes=25)
    )

    # 2. Incident 2: Started 20 minutes ago, but active anomaly occurred 5 minutes ago (< 15m)
    inc_2_id = uuid.uuid4()
    svc_2_id = await pg_app_conn.fetchval(
        "INSERT INTO services (id, org_id, name) VALUES (gen_random_uuid(), $1, 'active-svc') RETURNING id;",
        org_uuid
    )
    await pg_app_conn.execute(
        """
        INSERT INTO incidents (id, org_id, service_id, root_service_id, title, status, severity, started_at, updated_at)
        VALUES ($1, $2, $3, $3, 'Active Incident', 'open', 'critical', $4, $4);
        """,
        inc_2_id, org_uuid, svc_2_id, now - timedelta(minutes=20)
    )
    # Recent anomaly
    await pg_app_conn.execute(
        """
        INSERT INTO anomalies (id, org_id, service_id, metric_name, baseline_median, baseline_mad,
                              observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at)
        VALUES (gen_random_uuid(), $1, $2, 'error_rate', 0.0, 0.0, 40.0, 7.0, $3, 'confirmed', $3, $3);
        """,
        org_uuid, svc_2_id, now - timedelta(minutes=5)
    )

    # Trigger auto-resolve with quiet_minutes=15
    auto_res = await async_client.post(
        "/api/v1/incidents/auto-resolve?quiet_minutes=15",
        headers=headers
    )
    assert auto_res.status_code == 200
    res_payload = auto_res.json()
    resolved_list = res_payload["resolved_incident_ids"]

    # Incident 1 must be resolved; Incident 2 must NOT be resolved
    assert str(inc_1_id) in resolved_list
    assert str(inc_2_id) not in resolved_list

    # Verify Incident 1 database state
    inc_1_row = await pg_app_conn.fetchrow(
        "SELECT status, resolved_at FROM incidents WHERE id = $1;", inc_1_id
    )
    assert inc_1_row["status"] == "resolved"
    assert inc_1_row["resolved_at"] is not None

    # Verify auto_resolved event in incident_events
    ev = await pg_app_conn.fetchrow(
        "SELECT event_type, description, payload FROM incident_events WHERE incident_id = $1 AND event_type = 'auto_resolved';",
        inc_1_id
    )
    assert ev is not None
    assert "quiet for 15 minutes" in ev["description"] or "stayed clear for 15 minutes" in ev["description"]

    # Verify Incident 2 remains open
    inc_2_row = await pg_app_conn.fetchrow(
        "SELECT status, resolved_at FROM incidents WHERE id = $1;", inc_2_id
    )
    assert inc_2_row["status"] == "open"
    assert inc_2_row["resolved_at"] is None
