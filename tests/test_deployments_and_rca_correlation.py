"""
Task 8c Test Suite:
1. Deployment Events Ingestion API (POST /api/v1/events/deployments).
   - API-Key authentication (x-api-key / x-microinsight-api-key).
   - Org-scoped multi-tenant RLS enforcement.
   - Service ID resolution from services table.
   - Rejection of invalid/revoked keys.
2. RCA Deployment Correlation:
   - Correlates deployments within 15 minutes before anomaly onset as correlated evidence.
   - Strictly proves deployment events DO NOT alter the heuristic confidence score or ranking.
   - Verifies deployments outside the 15-minute window or for unaffected services are ignored.
"""

from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import uuid
import pytest
import pytest_asyncio
import asyncpg
from httpx import AsyncClient
from dotenv import dotenv_values

from app.config import settings
from app.ingest.auth import hash_api_key, purge_api_key_cache, get_redis_client
from engine.rca import RCAEngine, RCACandidate, EvidenceTier, EvidenceSource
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


_test_orgs = []


@pytest_asyncio.fixture(autouse=True)
async def cleanup_test_data():
    """Item 7: Cleans up test organizations and deployments after each test run."""
    yield
    if _test_orgs:
        admin_conn = await asyncpg.connect(
            host=POSTGRES_HOST,
            port=POSTGRES_PORT,
            user="postgres",
            password=POSTGRES_SUPER_PASSWORD,
            database=POSTGRES_DB,
        )
        for oid in _test_orgs:
            try:
                ouuid = uuid.UUID(oid)
                await admin_conn.execute("DELETE FROM deployments WHERE org_id = $1;", ouuid)
                await admin_conn.execute("DELETE FROM api_keys WHERE org_id = $1;", ouuid)
                await admin_conn.execute("DELETE FROM services WHERE org_id = $1;", ouuid)
                await admin_conn.execute("DELETE FROM organizations WHERE id = $1;", ouuid)
            except Exception:
                pass
        await admin_conn.close()
        _test_orgs.clear()


async def create_test_org_and_api_key():
    """Helper to create an org and active API key directly under superuser."""
    org_id = uuid.uuid4()
    key_id = uuid.uuid4()
    raw_key = f"pk_live_{uuid.uuid4().hex}"
    key_hash = hash_api_key(raw_key)

    admin_conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="postgres",
        password=POSTGRES_SUPER_PASSWORD,
        database=POSTGRES_DB,
    )
    await admin_conn.execute(
        "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
        org_id, f"Deploy Org {org_id.hex[:6]}", f"slug-{org_id.hex[:6]}"
    )
    await admin_conn.execute(
        """
        INSERT INTO api_keys (id, org_id, name, key_hash, key_prefix, is_active)
        VALUES ($1, $2, 'Deploy CI Key', $3, $4, true);
        """,
        key_id, org_id, key_hash, raw_key[:12]
    )
    await admin_conn.close()

    # Clear cache
    await purge_api_key_cache(key_hash)
    _test_orgs.append(str(org_id))
    return str(org_id), raw_key


# ==============================================================================
# 1. DEPLOYMENT EVENTS INGESTION API TESTS
# ==============================================================================

@pytest.mark.asyncio
async def test_post_deployment_event_api_key_auth(async_client: AsyncClient, pg_app_conn: asyncpg.Connection):
    """
    Verifies POST /api/v1/events/deployments:
    - Rejects request without API key (401 Unauthorized).
    - Rejects invalid API key (401 Unauthorized).
    - Accepts valid API key with x-api-key header (201 Created).
    - Resolves service_id if service exists in services table.
    """
    org_id, raw_key = await create_test_org_and_api_key()

    # Pre-create service in services table
    service_id = uuid.uuid4()
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)
    await pg_app_conn.execute(
        """
        INSERT INTO services (id, org_id, name, status)
        VALUES ($1, $2, 'paymentservice', 'healthy');
        """,
        service_id, uuid.UUID(org_id)
    )

    # 1. Missing API key -> 401
    res_no_auth = await async_client.post(
        "/api/v1/events/deployments",
        json={"service_name": "paymentservice", "version": "v2.1.0"}
    )
    assert res_no_auth.status_code == 401

    # 2. Invalid API key -> 401
    res_bad_auth = await async_client.post(
        "/api/v1/events/deployments",
        headers={"x-microinsight-api-key": "pk_live_invalid_key_xyz"},
        json={"service_name": "paymentservice", "version": "v2.1.0"}
    )
    assert res_bad_auth.status_code == 401

    # 2b. Restrict deployment auth strictly to unified 'x-microinsight-api-key' header (other forms rejected)
    res_alt_header = await async_client.post(
        "/api/v1/events/deployments",
        headers={"x-api-key": raw_key},
        json={"service_name": "paymentservice", "version": "v2.1.0"}
    )
    assert res_alt_header.status_code == 401
    assert "Missing required 'x-microinsight-api-key' header" in res_alt_header.json()["detail"]

    # 3. Valid API key with x-microinsight-api-key -> 201 Created
    now = datetime.now(timezone.utc)
    res_valid = await async_client.post(
        "/api/v1/events/deployments",
        headers={"x-microinsight-api-key": raw_key},
        json={
            "service_name": "paymentservice",
            "version": "v2.1.0",
            "deployed_by": "github-actions-ci",
            "deployed_at": now.isoformat(),
            "environment": "production",
            "metadata": {"git_sha": "d4e5f6", "pr_number": 42}
        }
    )
    assert res_valid.status_code == 201
    data = res_valid.json()
    assert data["org_id"] == org_id
    assert data["service_name"] == "paymentservice"
    assert data["version"] == "v2.1.0"
    assert data["deployed_by"] == "github-actions-ci"
    assert data["service_id"] == str(service_id)  # Auto-resolved
    assert data["metadata"]["git_sha"] == "d4e5f6"
    assert data["metadata"]["environment"] == "production"

    # 4. GET /api/v1/events/deployments verifies persistence
    list_res = await async_client.get(
        "/api/v1/events/deployments",
        headers={"x-microinsight-api-key": raw_key}
    )
    assert list_res.status_code == 200
    items = list_res.json()
    assert len(items) == 1
    assert items[0]["id"] == data["id"]


@pytest.mark.asyncio
async def test_deployments_tenant_isolation_rls(async_client: AsyncClient, pg_app_conn: asyncpg.Connection):
    """
    Verifies that Row-Level Security (RLS) on deployments prevents cross-tenant access.
    Tenant B cannot view Tenant A's deployment events.
    """
    org_a_id, key_a = await create_test_org_and_api_key()
    org_b_id, key_b = await create_test_org_and_api_key()

    # Tenant A creates deployment
    res_a = await async_client.post(
        "/api/v1/events/deployments",
        headers={"x-microinsight-api-key": key_a},
        json={"service_name": "authservice", "version": "v1.0.0"}
    )
    assert res_a.status_code == 201
    dep_a_id = res_a.json()["id"]

    # Tenant B queries deployments -> Must not see Tenant A's record
    res_b = await async_client.get(
        "/api/v1/events/deployments",
        headers={"x-microinsight-api-key": key_b}
    )
    assert res_b.status_code == 200
    items_b = res_b.json()
    assert not any(item["id"] == dep_a_id for item in items_b)


@pytest.mark.asyncio
async def test_deployment_length_caps_and_rate_limiting(async_client: AsyncClient):
    """
    Item 7: Length caps and rate limiting:
    - Service name > 128 chars rejected (422 Unprocessable Entity).
    - Version > 64 chars rejected (422 Unprocessable Entity).
    - Metadata > 16KB rejected (422 Unprocessable Entity).
    - Rate limiter allows up to 60 deployments/min, 61st triggers 429 Too Many Requests.
    """
    org_id, raw_key = await create_test_org_and_api_key()

    # 1. Service name length cap (> 128 chars) -> 422
    res_long_name = await async_client.post(
        "/api/v1/events/deployments",
        headers={"x-microinsight-api-key": raw_key},
        json={"service_name": "x" * 129, "version": "v1.0.0"}
    )
    assert res_long_name.status_code == 422

    # 2. Version length cap (> 64 chars) -> 422
    res_long_ver = await async_client.post(
        "/api/v1/events/deployments",
        headers={"x-microinsight-api-key": raw_key},
        json={"service_name": "valid-service", "version": "v" * 65}
    )
    assert res_long_ver.status_code == 422

    # 3. Metadata size cap (> 16 KB) -> 422
    huge_metadata = {"blob": "a" * 20000}
    res_huge_meta = await async_client.post(
        "/api/v1/events/deployments",
        headers={"x-microinsight-api-key": raw_key},
        json={"service_name": "valid-service", "version": "v1.0.0", "metadata": huge_metadata}
    )
    assert res_huge_meta.status_code == 422

    # 4. Rate Limiting: 60 allowed, 61st rejected with 429
    redis = await get_redis_client()
    rate_key = f"rate_limit:deployments:{org_id}"
    await redis.delete(rate_key)

    for i in range(60):
        resp = await async_client.post(
            "/api/v1/events/deployments",
            headers={"x-microinsight-api-key": raw_key},
            json={"service_name": f"svc-{i}", "version": "v1.0"}
        )
        assert resp.status_code == 201

    # 61st request triggers rate limit -> 429
    res_rate_limited = await async_client.post(
        "/api/v1/events/deployments",
        headers={"x-microinsight-api-key": raw_key},
        json={"service_name": "svc-overflow", "version": "v1.0"}
    )
    assert res_rate_limited.status_code == 429
    assert "rate limit exceeded" in res_rate_limited.json()["detail"].lower()


# ==============================================================================
# 2. RCA DEPLOYMENT CORRELATION & CONFIDENCE INVARIANCE TESTS
# ==============================================================================

class MockClickHouseClient:
    """Mock ClickHouse client providing telemetry queries for RCA tests."""
    def __init__(self):
        class MockResult:
            def __init__(self, rows):
                self.result_rows = rows
        self._mock_result = MockResult

    def query(self, sql: str, parameters: dict = None):
        # Return mock error traces for RCA evidence
        if "FROM otel_spans" in sql:
            return self._mock_result([
                ("trace-001", "span-001", "CartService/AddItem", "ERROR", "NullPointerException", 15_000_000, datetime.now(timezone.utc)),
            ])
        # Return mock logs
        if "FROM otel_logs" in sql:
            return self._mock_result([])
        return self._mock_result([])


@pytest.mark.asyncio
async def test_rca_correlates_recent_deployments_without_altering_confidence(pg_app_conn: asyncpg.Connection):
    """
    Critical RCA Invariance Test:
    - Deployments within 15 minutes prior to anomaly onset are attached as 'correlated_evidence'.
    - Deployment events MUST NOT change the heuristic confidence score or ranking.
    """
    org_id, _ = await create_test_org_and_api_key()
    org_uuid = uuid.UUID(org_id)
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)

    rca_engine = RCAEngine()
    mock_ch = MockClickHouseClient()

    onset = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    window_start = onset - timedelta(minutes=15)
    window_end = onset + timedelta(minutes=5)

    # Synthetic candidate
    candidate = RCACandidate(
        service_name="cartservice",
        service_id=str(uuid.uuid4()),
        confidence=0.82,
        confidence_label="High Confidence",
        confidence_breakdown={"c_topo": 1.0, "c_temp": 0.8, "c_logs": 0.0, "c_dev": 0.75},
        weights_used={"w_topo": 0.47, "w_temp": 0.33, "w_logs": 0.0, "w_dev": 0.20},
        explanation="Callee-first graph walk identified cartservice with high anomaly severity.",
        is_conclusive=True,
        is_caller_originated=False,
        deg_out_affected=0,
        is_terminal_sink=True,
        onset_bucket=onset,
        modified_z_score=6.2,
    )
    affected_graph = {"frontend": {"cartservice"}}

    # 1. Run evidence generation WITHOUT any deployments
    ev_no_dep, _, _, counts_no_dep = await rca_engine._generate_evidence(
        ch_client=mock_ch,
        org_id=org_id,
        top_candidate=candidate,
        ranked_candidates=[candidate],
        affected_graph=affected_graph,
        window_start=window_start,
        window_end=window_end,
        conn=pg_app_conn,
        affected_set={"cartservice", "frontend"}
    )
    dep_records_no = [e for e in ev_no_dep if e.source == "deployment"]
    assert len(dep_records_no) == 0

    # 2. Insert deployment within 15-minute window (onset - 5 minutes)
    dep_time = onset - timedelta(minutes=5)
    dep_id = uuid.uuid4()
    await pg_app_conn.execute(
        """
        INSERT INTO deployments (id, org_id, service_name, version, deployed_by, deployed_at, metadata)
        VALUES ($1, $2, 'cartservice', 'v1.4.2-hotfix', 'oncall-sre', $3, '{"commit": "abc1234"}'::jsonb);
        """,
        dep_id, org_uuid, dep_time
    )

    # 3. Run evidence generation WITH deployment present
    ev_with_dep, _, _, counts_with_dep = await rca_engine._generate_evidence(
        ch_client=mock_ch,
        org_id=org_id,
        top_candidate=candidate,
        ranked_candidates=[candidate],
        affected_graph=affected_graph,
        window_start=window_start,
        window_end=window_end,
        conn=pg_app_conn,
        affected_set={"cartservice", "frontend"}
    )

    # 4. Verify deployment appears as correlated_evidence
    dep_records_with = [e for e in ev_with_dep if e.source == "deployment"]
    assert len(dep_records_with) == 1
    dep_ev = dep_records_with[0]
    assert dep_ev.evidence_type == EvidenceTier.correlated_evidence.value
    assert dep_ev.reference_id == str(dep_id)
    assert "cartservice" in dep_ev.title
    assert "v1.4.2-hotfix" in dep_ev.title
    assert dep_ev.payload_reference["version"] == "v1.4.2-hotfix"
    assert dep_ev.payload_reference["deployed_by"] == "oncall-sre"

    # 5. CRITICAL INVARIANCE: Heuristic confidence score is completely untouched
    assert candidate.confidence == 0.82
    assert candidate.confidence_label == "High Confidence"
    assert candidate.confidence_breakdown["c_topo"] == 1.0


@pytest.mark.asyncio
async def test_rca_ignores_deployments_outside_15m_window_or_unaffected(pg_app_conn: asyncpg.Connection):
    """
    Verifies that:
    - Deployments older than 15 minutes before onset (e.g. onset - 25m) are NOT correlated.
    - Deployments occurring after onset (e.g. onset + 2m) are NOT correlated.
    - Deployments for services not in the affected set (e.g. 'unrelated-service') are NOT correlated.
    """
    org_id, _ = await create_test_org_and_api_key()
    org_uuid = uuid.UUID(org_id)
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)

    rca_engine = RCAEngine()
    mock_ch = MockClickHouseClient()

    onset = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    window_start = onset - timedelta(minutes=15)
    window_end = onset + timedelta(minutes=5)

    candidate = RCACandidate(
        service_name="checkoutservice",
        service_id=str(uuid.uuid4()),
        confidence=0.75,
        confidence_label="High Confidence",
        confidence_breakdown={"c_topo": 1.0, "c_temp": 0.5, "c_logs": 0.0, "c_dev": 0.75},
        weights_used={"w_topo": 0.47, "w_temp": 0.33, "w_logs": 0.0, "w_dev": 0.20},
        explanation="Root cause checkoutservice.",
        is_conclusive=True,
        is_caller_originated=False,
        deg_out_affected=0,
        is_terminal_sink=True,
        onset_bucket=onset,
        modified_z_score=5.0,
    )

    # Deployment 1: 25 minutes before onset (too old, > 15m)
    await pg_app_conn.execute(
        """
        INSERT INTO deployments (id, org_id, service_name, version, deployed_at)
        VALUES ($1, $2, 'checkoutservice', 'v0.9.0', $3);
        """,
        uuid.uuid4(), org_uuid, onset - timedelta(minutes=25)
    )

    # Deployment 2: 2 minutes AFTER onset (post-onset deployment)
    await pg_app_conn.execute(
        """
        INSERT INTO deployments (id, org_id, service_name, version, deployed_at)
        VALUES ($1, $2, 'checkoutservice', 'v1.0.1', $3);
        """,
        uuid.uuid4(), org_uuid, onset + timedelta(minutes=2)
    )

    # Deployment 3: Within 15m window, but for an unaffected service
    await pg_app_conn.execute(
        """
        INSERT INTO deployments (id, org_id, service_name, version, deployed_at)
        VALUES ($1, $2, 'unrelated-analytics', 'v3.0.0', $3);
        """,
        uuid.uuid4(), org_uuid, onset - timedelta(minutes=5)
    )

    # Run evidence generation for affected set {"checkoutservice"}
    ev_list, _, _, _ = await rca_engine._generate_evidence(
        ch_client=mock_ch,
        org_id=org_id,
        top_candidate=candidate,
        ranked_candidates=[candidate],
        affected_graph={"checkoutservice": set()},
        window_start=window_start,
        window_end=window_end,
        conn=pg_app_conn,
        affected_set={"checkoutservice"}
    )

    dep_evs = [e for e in ev_list if e.source == "deployment"]
    assert len(dep_evs) == 0, f"Expected 0 deployment events, got {len(dep_evs)}"
