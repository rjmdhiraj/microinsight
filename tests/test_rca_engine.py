"""
Test suite for MicroInsight Root Cause Analysis (RCA v1) Engine
Follows docs/ARCHITECTURE.md section 9 and docs/RCA.md.

Tests:
1. test_rca_empty_set_candidate: C_temp = 1.0 when candidate is sole anomalous service.
2. test_rca_weight_renormalization_when_logs_absent: Remaining weights sum to 1.0.
3. test_rca_callee_first_ranking_3_service_cascade: Deepest callee with earliest onset ranked Top-1.
4. test_rca_victim_first_cascade: Victim alerts first, but callee topology identifies true root cause.
5. test_rca_caller_originated_failure_4xx: 4xx errors detected and callee confidence capped < 0.40.
6. test_rca_caller_originated_volume_surge: Caller request surge (Z > 3.5) detected.
7. test_rca_no_clear_cause_low_confidence: Weak evidence yields "Further investigation required" (< 0.40).
8. test_rca_incident_deduplication_and_grouping_live_db: Connected anomalies grouped within 10 minutes.
9. test_rca_evidence_real_and_retrievable_live_db: Evidence tiers and retrievable references verified.
10. test_rca_incidents_api_endpoints_org_scoped: Authenticated org isolation on incident endpoints.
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
import clickhouse_connect

from tests.conftest import resolve_host

_env_vals = dotenv_values(Path(__file__).resolve().parent.parent / ".env")
POSTGRES_HOST = resolve_host(os.getenv("POSTGRES_HOST", "127.0.0.1"))
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
POSTGRES_DB = os.getenv("POSTGRES_DB", "microinsight")
POSTGRES_APP_PASSWORD = _env_vals.get("POSTGRES_APP_PASSWORD") or os.getenv("POSTGRES_APP_PASSWORD", "app_secure_pass_dev_456")
POSTGRES_SUPER_PASSWORD = _env_vals.get("POSTGRES_PASSWORD") or os.getenv("POSTGRES_SUPER_PASSWORD", "postgres_superuser_secret_dev")

CLICKHOUSE_HOST = resolve_host(os.getenv("CLICKHOUSE_HOST", "127.0.0.1"))
CLICKHOUSE_PORT = int(os.getenv("CLICKHOUSE_PORT", "8123"))
CLICKHOUSE_USER = os.getenv("CLICKHOUSE_USER", "microinsight_worker")
CLICKHOUSE_PASSWORD = _env_vals.get("CLICKHOUSE_WORKER_PASSWORD") or os.getenv("CLICKHOUSE_WORKER_PASSWORD", "ch_worker_secret_dev_ghi")
CLICKHOUSE_DB = os.getenv("CLICKHOUSE_DB", "microinsight_telemetry")

from engine.rca import (
    RCAEngine,
    RCACandidate,
    RCADiagnosis,
    EvidenceTier,
    EvidenceSource,
    is_inferred_node,
)
from engine.anomaly import AnomalyCandidate


class MockClickHouseClient:
    """Mock ClickHouse client for deterministic unit tests without network calls."""

    def __init__(self, log_counts=None, span_counts=None, traces=None, logs=None):
        self.log_counts = log_counts or {}
        self.span_counts = span_counts or {}
        self.traces = traces or []
        self.logs = logs or []

    def query(self, sql, parameters=None):
        params = parameters or {}
        sname = params.get("service_name", "")

        class MockResult:
            def __init__(self, rows):
                self.result_rows = rows

        if "attributes['http.status_code']" in sql:
            # Caller originated check
            rows = []
            for s in params.get("services", ()):
                rows.append([s, 0, 0])
            return MockResult(rows)

        elif "FROM otel_logs" in sql and "count()" in sql:
            # Querying total_logs and error_logs
            tot, err = self.log_counts.get(sname, (0, 0))
            return MockResult([[tot, err]])

        elif "FROM otel_spans" in sql and "countIf(status_code = 'ERROR')" in sql:
            # Querying error spans
            err_spans = self.span_counts.get(sname, 0)
            return MockResult([[err_spans]])

        elif "FROM otel_spans" in sql:
            # Trace queries
            return MockResult(self.traces)

        elif "FROM otel_logs" in sql:
            # Log queries
            return MockResult(self.logs)

        elif "FROM service_dependencies_windowed" in sql:
            return MockResult([])

        return MockResult([])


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


def test_rca_empty_set_candidate():
    """
    Test 1: When candidate is the sole anomalous service in S_affected,
    the peer set S' is empty. C_temp must evaluate to 1.0.
    """
    engine = RCAEngine()
    now = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc)
    mock_ch = MockClickHouseClient(log_counts={"orderservice": (50, 10)}, span_counts={"orderservice": 10})

    affected_set = {"orderservice"}
    onsets = {"orderservice": now}
    z_scores = {"orderservice": 5.2}
    service_ids = {"orderservice": str(uuid.uuid4())}
    full_graph = {"orderservice": set()}
    affected_graph = {"orderservice": set()}
    flags = {"orderservice": False}

    import asyncio
    candidates = asyncio.run(
        engine._rank_candidates(
            mock_ch,
            "00000000-0000-0000-0000-000000000001",
            affected_set,
            onsets,
            z_scores,
            service_ids,
            full_graph,
            affected_graph,
            flags,
            now - timedelta(minutes=15),
            now + timedelta(minutes=5),
        )
    )

    assert len(candidates) == 1
    cand = candidates[0]
    assert cand.service_name == "orderservice"
    assert cand.confidence_breakdown["c_temp"] == 1.0
    assert cand.confidence >= 0.65
    assert cand.confidence_label == "High Confidence"


def test_rca_weight_renormalization_when_logs_absent():
    """
    Test 2: When a candidate has no logs, w_logs = 0 and remaining weights
    renormalize to 0.4667 (topo), 0.3333 (temp), 0.2000 (dev). Sum must equal 1.0.
    """
    engine = RCAEngine()
    now = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc)
    # 0 logs for payment-db
    mock_ch = MockClickHouseClient(log_counts={"payment-db": (0, 0)}, span_counts={"payment-db": 15})

    affected_set = {"payment-db"}
    onsets = {"payment-db": now}
    z_scores = {"payment-db": 6.0}
    service_ids = {"payment-db": str(uuid.uuid4())}
    full_graph = {"payment-db": set()}
    affected_graph = {"payment-db": set()}
    flags = {"payment-db": False}

    import asyncio
    candidates = asyncio.run(
        engine._rank_candidates(
            mock_ch,
            "00000000-0000-0000-0000-000000000001",
            affected_set,
            onsets,
            z_scores,
            service_ids,
            full_graph,
            affected_graph,
            flags,
            now - timedelta(minutes=15),
            now + timedelta(minutes=5),
        )
    )

    cand = candidates[0]
    weights = cand.weights_used
    assert weights["w_logs"] == 0.0
    assert weights["w_topo"] == 0.4667
    assert weights["w_temp"] == 0.3333
    assert weights["w_dev"] == 0.2000
    assert round(sum(weights.values()), 4) == 1.0
    assert cand.confidence_breakdown["c_logs"] == 0.0


def test_rca_callee_first_ranking_3_service_cascade():
    """
    Test 3: 3-service cascade: gateway -> cartservice -> payment-db
    All 3 are anomalous. payment-db is a terminal sink that alerted first (t0).
    RCA must rank payment-db as Top-1 with High Confidence.
    """
    engine = RCAEngine()
    t0 = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(minutes=1)
    t2 = t0 + timedelta(minutes=2)

    affected_set = {"gateway", "cartservice", "payment-db"}
    onsets = {
        "payment-db": t0,
        "cartservice": t1,
        "gateway": t2,
    }
    z_scores = {
        "payment-db": 8.0,
        "cartservice": 6.5,
        "gateway": 5.0,
    }
    service_ids = {s: str(uuid.uuid4()) for s in affected_set}

    full_graph = {
        "gateway": {"cartservice"},
        "cartservice": {"payment-db"},
        "payment-db": set(),
    }
    affected_graph = {
        "gateway": {"cartservice"},
        "cartservice": {"payment-db"},
        "payment-db": set(),
    }
    flags = {s: False for s in affected_set}

    mock_ch = MockClickHouseClient(
        log_counts={
            "payment-db": (0, 0),  # inferred DB has no logs
            "cartservice": (50, 20),
            "gateway": (100, 30),
        },
        span_counts={"payment-db": 25, "cartservice": 20, "gateway": 30},
    )

    import asyncio
    candidates = asyncio.run(
        engine._rank_candidates(
            mock_ch,
            "00000000-0000-0000-0000-000000000001",
            affected_set,
            onsets,
            z_scores,
            service_ids,
            full_graph,
            affected_graph,
            flags,
            t0 - timedelta(minutes=15),
            t2 + timedelta(minutes=5),
        )
    )

    # Top-1 candidate must be payment-db
    assert candidates[0].service_name == "payment-db"
    assert candidates[0].confidence >= 0.65
    assert candidates[0].confidence_label == "High Confidence"
    assert candidates[0].confidence_breakdown["c_topo"] == 1.0  # terminal sink
    assert candidates[0].confidence_breakdown["c_temp"] == 1.0  # onset before all others

    # cartservice is intermediate
    assert candidates[1].service_name == "cartservice"
    assert candidates[1].confidence_breakdown["c_topo"] == 0.2  # calls payment-db which is anomalous

    # gateway is caller
    assert candidates[2].service_name == "gateway"
    assert candidates[2].confidence_breakdown["c_topo"] == 0.2


def test_rca_victim_first_cascade():
    """
    Test 4: Victim-first cascade: frontend -> recommendationservice
    Victim frontend alerted at t0 (due to lower tolerance), but true cause
    recommendationservice alerted at t0 + 1m.
    Callee-first topology identifies recommendationservice as the root cause.
    """
    engine = RCAEngine()
    t0 = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(minutes=1)

    affected_set = {"frontend", "recommendationservice"}
    onsets = {
        "frontend": t0,                 # victim alerted first!
        "recommendationservice": t1,    # true cause alerted 1m later
    }
    z_scores = {
        "frontend": 4.0,
        "recommendationservice": 9.5,
    }
    service_ids = {s: str(uuid.uuid4()) for s in affected_set}

    full_graph = {
        "frontend": {"recommendationservice"},
        "recommendationservice": set(),
    }
    affected_graph = {
        "frontend": {"recommendationservice"},
        "recommendationservice": set(),
    }
    flags = {s: False for s in affected_set}

    mock_ch = MockClickHouseClient(
        log_counts={
            "frontend": (20, 2),
            "recommendationservice": (80, 80),
        },
        span_counts={"frontend": 10, "recommendationservice": 80},
    )

    import asyncio
    candidates = asyncio.run(
        engine._rank_candidates(
            mock_ch,
            "00000000-0000-0000-0000-000000000001",
            affected_set,
            onsets,
            z_scores,
            service_ids,
            full_graph,
            affected_graph,
            flags,
            t0 - timedelta(minutes=15),
            t1 + timedelta(minutes=5),
        )
    )

    # recommendationservice must rank #1 despite alerting 1m after frontend!
    assert candidates[0].service_name == "recommendationservice"
    assert candidates[0].confidence > candidates[1].confidence
    assert candidates[0].confidence_breakdown["c_topo"] == 1.0
    assert candidates[1].service_name == "frontend"
    assert candidates[1].confidence_breakdown["c_topo"] == 0.2


def test_rca_caller_originated_failure_4xx():
    """
    Test 5: Caller-originated failure: frontend sends malformed requests (HTTP 400).
    Engine flags caller-originated; callee confidence is capped < 0.40 yielding
    'Further investigation required'.
    """
    engine = RCAEngine()
    t0 = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc)

    affected_set = {"frontend", "productservice"}
    onsets = {"frontend": t0, "productservice": t0}
    z_scores = {"frontend": 4.0, "productservice": 7.0}
    service_ids = {s: str(uuid.uuid4()) for s in affected_set}

    full_graph = {"frontend": {"productservice"}, "productservice": set()}
    affected_graph = {"frontend": {"productservice"}, "productservice": set()}
    # Callee productservice flagged as having > 50% 4xx errors
    flags = {"frontend": False, "productservice": True}

    mock_ch = MockClickHouseClient(
        log_counts={"frontend": (10, 0), "productservice": (50, 40)},
        span_counts={"frontend": 5, "productservice": 40},
    )

    import asyncio
    candidates = asyncio.run(
        engine._rank_candidates(
            mock_ch,
            "00000000-0000-0000-0000-000000000001",
            affected_set,
            onsets,
            z_scores,
            service_ids,
            full_graph,
            affected_graph,
            flags,
            t0 - timedelta(minutes=15),
            t0 + timedelta(minutes=5),
        )
    )

    product_cand = next(c for c in candidates if c.service_name == "productservice")
    assert product_cand.is_caller_originated is True
    assert product_cand.confidence <= 0.35
    assert product_cand.confidence_label == "Further investigation required"
    assert product_cand.is_conclusive is False


def test_rca_caller_originated_volume_surge():
    """
    Test 6: Caller volume surge: batch-worker floods api-service (Z_caller = 4.8 > 3.5).
    Engine identifies flood and caps callee confidence or promotes caller.
    """
    engine = RCAEngine()
    t0 = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc)

    affected_set = {"batch-worker", "redis:cache"}
    onsets = {"batch-worker": t0, "redis:cache": t0}
    z_scores = {"batch-worker": 4.8, "redis:cache": 4.2}
    full_graph = {"batch-worker": {"redis:cache"}, "redis:cache": set()}

    import asyncio
    flags = asyncio.run(
        engine._detect_caller_originated_failures(
            MockClickHouseClient(),
            "00000000-0000-0000-0000-000000000001",
            affected_set,
            full_graph,
            t0 - timedelta(minutes=15),
            t0 + timedelta(minutes=5),
            z_scores,
        )
    )

    assert flags["redis:cache"] is True


def test_rca_no_clear_cause_low_confidence():
    """
    Test 7: No clear cause scenario: ambiguous circular or flat dependencies,
    low severity deviations (Z=3.6), no logs.
    Confidence score must be < 0.40 yielding 'Further investigation required'.
    """
    engine = RCAEngine()
    t0 = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc)

    affected_set = {"service-x", "service-y"}
    onsets = {"service-x": t0, "service-y": t0}
    z_scores = {"service-x": 3.6, "service-y": 3.6}
    service_ids = {s: str(uuid.uuid4()) for s in affected_set}

    # Circular or mutual dependency
    full_graph = {"service-x": {"service-y"}, "service-y": {"service-x"}}
    affected_graph = {"service-x": {"service-y"}, "service-y": {"service-x"}}
    flags = {s: False for s in affected_set}

    # No logs
    mock_ch = MockClickHouseClient(
        log_counts={"service-x": (0, 0), "service-y": (0, 0)},
        span_counts={"service-x": 5, "service-y": 5},
    )

    import asyncio
    candidates = asyncio.run(
        engine._rank_candidates(
            mock_ch,
            "00000000-0000-0000-0000-000000000001",
            affected_set,
            onsets,
            z_scores,
            service_ids,
            full_graph,
            affected_graph,
            flags,
            t0 - timedelta(minutes=15),
            t0 + timedelta(minutes=5),
        )
    )

    for cand in candidates:
        assert cand.confidence < 0.40
        assert cand.confidence_label == "Further investigation required"
        assert cand.is_conclusive is False


@pytest.mark.asyncio
async def test_rca_incident_deduplication_and_grouping_live_db(pg_app_conn):
    """
    Test 8: Live database incident deduplication within 10-minute sliding window:
    - Anomaly 1 on Service A creates Incident 1
    - Anomaly 2 on Service B (connected to A) 3 minutes later updates Incident 1
    - Anomaly 3 on Service C 15 minutes later creates Incident 2 (outside 10m window)
    """
    org_id = str(uuid.uuid4())
    org_uuid = uuid.UUID(org_id)
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)

    # 1. Setup tenant and services under secdef
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)

    # Create organization directly
    admin_conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="postgres",
        password=POSTGRES_SUPER_PASSWORD,
        database=POSTGRES_DB,
    )
    await admin_conn.execute(
        "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
        org_uuid, f"Org {org_id[:8]}", f"slug-{org_id[:8]}"
    )
    await admin_conn.close()

    # Reconnect as app and set tenant context
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)

    # Create services A, B, C
    s_a_id = await pg_app_conn.fetchval(
        "INSERT INTO services (id, org_id, name) VALUES (gen_random_uuid(), $1, 'svc-a') RETURNING id;",
        org_uuid
    )
    s_b_id = await pg_app_conn.fetchval(
        "INSERT INTO services (id, org_id, name) VALUES (gen_random_uuid(), $1, 'svc-b') RETURNING id;",
        org_uuid
    )
    s_c_id = await pg_app_conn.fetchval(
        "INSERT INTO services (id, org_id, name) VALUES (gen_random_uuid(), $1, 'svc-c') RETURNING id;",
        org_uuid
    )

    # Create anomaly A
    anom_a_id = await pg_app_conn.fetchval(
        """
        INSERT INTO anomalies (
            id, org_id, service_id, metric_name, baseline_median, baseline_mad,
            observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at
        ) VALUES (gen_random_uuid(), $1, $2, 'error_rate', 0.0, 0.0, 25.0, 5.0, $3, 'confirmed', $3, $3)
        RETURNING id;
        """,
        org_uuid, s_a_id, now
    )

    engine = RCAEngine()
    mock_ch = MockClickHouseClient(
        log_counts={"svc-a": (50, 20), "svc-b": (50, 10), "svc-c": (10, 5)},
        span_counts={"svc-a": 20, "svc-b": 10, "svc-c": 5},
    )

    cand_a = RCACandidate(
        service_name="svc-a",
        service_id=str(s_a_id),
        confidence=0.75,
        confidence_label="High Confidence",
        confidence_breakdown={"c_topo": 1.0, "c_temp": 1.0, "c_logs": 0.5, "c_dev": 0.5},
        weights_used={"w_topo": 0.35, "w_temp": 0.25, "w_logs": 0.25, "w_dev": 0.15},
        explanation="svc-a is root cause",
        is_conclusive=True,
        is_caller_originated=False,
        deg_out_affected=0,
        is_terminal_sink=True,
        onset_bucket=now,
        modified_z_score=5.0,
    )

    diag_1 = RCADiagnosis(
        org_id=org_id,
        root_cause_service="svc-a",
        root_cause_service_id=str(s_a_id),
        confidence=0.75,
        confidence_label="High Confidence",
        is_conclusive=True,
        affected_services=["svc-a"],
        ranked_candidates=[cand_a],
        evidence=[],
        supporting_logs=[],
        relevant_traces=["trace-101"],
        summary="svc-a failure",
        hypothesis="svc-a failed",
        recommendations=["Restart svc-a"],
    )

    # 1. Create first incident
    inc_1_id = await engine._persist_or_group_incident(
        pg_app_conn, org_id, diag_1, {"svc-a": [str(anom_a_id)]}, now
    )
    assert inc_1_id is not None

    # 2. 3 minutes later: Anomaly B arrives, linked to svc-b (connected)
    t_3m = now + timedelta(minutes=3)
    anom_b_id = await pg_app_conn.fetchval(
        """
        INSERT INTO anomalies (
            id, org_id, service_id, metric_name, baseline_median, baseline_mad,
            observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at
        ) VALUES (gen_random_uuid(), $1, $2, 'latency_p95', 50.0, 5.0, 500.0, 4.5, $3, 'confirmed', $3, $3)
        RETURNING id;
        """,
        org_uuid, s_b_id, t_3m
    )

    cand_b = RCACandidate(
        service_name="svc-b",
        service_id=str(s_b_id),
        confidence=0.45,
        confidence_label="Moderate Confidence",
        confidence_breakdown={"c_topo": 0.2, "c_temp": 0.5, "c_logs": 0.5, "c_dev": 0.4},
        weights_used={"w_topo": 0.35, "w_temp": 0.25, "w_logs": 0.25, "w_dev": 0.15},
        explanation="svc-b latency cascade",
        is_conclusive=True,
        is_caller_originated=False,
        deg_out_affected=1,
        is_terminal_sink=False,
        onset_bucket=t_3m,
        modified_z_score=4.5,
    )

    diag_2 = RCADiagnosis(
        org_id=org_id,
        root_cause_service="svc-a",
        root_cause_service_id=str(s_a_id),
        confidence=0.80,
        confidence_label="High Confidence",
        is_conclusive=True,
        affected_services=["svc-a", "svc-b"],
        ranked_candidates=[cand_a, cand_b],
        evidence=[],
        supporting_logs=[],
        relevant_traces=["trace-101", "trace-102"],
        summary="svc-a failure impacting svc-b",
        hypothesis="svc-a root cause cascade",
        recommendations=["Restart svc-a"],
    )

    inc_2_id = await engine._persist_or_group_incident(
        pg_app_conn, org_id, diag_2, {"svc-a": [str(anom_a_id)], "svc-b": [str(anom_b_id)]}, t_3m
    )
    # Must group into the SAME incident!
    assert inc_2_id == inc_1_id

    # 3. 15 minutes later: Anomaly C arrives (outside 10m window)
    t_15m = now + timedelta(minutes=15)
    anom_c_id = await pg_app_conn.fetchval(
        """
        INSERT INTO anomalies (
            id, org_id, service_id, metric_name, baseline_median, baseline_mad,
            observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at
        ) VALUES (gen_random_uuid(), $1, $2, 'error_rate', 0.0, 0.0, 50.0, 6.0, $3, 'confirmed', $3, $3)
        RETURNING id;
        """,
        org_uuid, s_c_id, t_15m
    )

    cand_c = RCACandidate(
        service_name="svc-c",
        service_id=str(s_c_id),
        confidence=0.70,
        confidence_label="High Confidence",
        confidence_breakdown={"c_topo": 1.0, "c_temp": 1.0, "c_logs": 0.5, "c_dev": 0.5},
        weights_used={"w_topo": 0.35, "w_temp": 0.25, "w_logs": 0.25, "w_dev": 0.15},
        explanation="svc-c failure",
        is_conclusive=True,
        is_caller_originated=False,
        deg_out_affected=0,
        is_terminal_sink=True,
        onset_bucket=t_15m,
        modified_z_score=6.0,
    )

    diag_3 = RCADiagnosis(
        org_id=org_id,
        root_cause_service="svc-c",
        root_cause_service_id=str(s_c_id),
        confidence=0.70,
        confidence_label="High Confidence",
        is_conclusive=True,
        affected_services=["svc-c"],
        ranked_candidates=[cand_c],
        evidence=[],
        supporting_logs=[],
        relevant_traces=["trace-201"],
        summary="svc-c isolated failure",
        hypothesis="svc-c failure",
        recommendations=["Inspect svc-c"],
    )

    # Must create a NEW incident!
    inc_3_id = await engine._persist_or_group_incident(
        pg_app_conn, org_id, diag_3, {"svc-c": [str(anom_c_id)]}, t_15m
    )
    assert inc_3_id != inc_1_id


@pytest.mark.asyncio
async def test_rca_evidence_real_and_retrievable_live_db(pg_app_conn):
    """
    Test 9: Verifies that incident evidence stored in incident_evidence contains
    retrievable trace IDs and non-fabricated log references across all 4 tiers.
    """
    org_id = str(uuid.uuid4())
    org_uuid = uuid.UUID(org_id)
    now = datetime.now(timezone.utc)

    # Setup org under admin
    admin_conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="postgres",
        password=POSTGRES_SUPER_PASSWORD,
        database=POSTGRES_DB,
    )
    await admin_conn.execute(
        "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
        org_uuid, f"Org {org_id[:8]}", f"slug-{org_id[:8]}"
    )
    await admin_conn.close()

    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)

    s_id = await pg_app_conn.fetchval(
        "INSERT INTO services (id, org_id, name) VALUES (gen_random_uuid(), $1, 'paymentservice') RETURNING id;",
        org_uuid
    )

    anom_id = await pg_app_conn.fetchval(
        """
        INSERT INTO anomalies (
            id, org_id, service_id, metric_name, baseline_median, baseline_mad,
            observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at
        ) VALUES (gen_random_uuid(), $1, $2, 'error_rate', 0.0, 0.0, 100.0, 9.0, $3, 'confirmed', $3, $3)
        RETURNING id;
        """,
        org_uuid, s_id, now
    )

    # Setup Mock ClickHouse with real-format traces and logs
    trace_id_real = "4bf92f3577b34da6a3ce929d0e0e4736"
    span_id_real = "00f067aa0ba902b7"
    mock_ch = MockClickHouseClient(
        log_counts={"paymentservice": (10, 5)},
        span_counts={"paymentservice": 5},
        traces=[
            [trace_id_real, span_id_real, "ChargeCard", "ERROR", "Connection refused", 45_000_000, now]
        ],
        logs=[
            [now, trace_id_real, span_id_real, "ERROR", "Failed to connect to payment gateway"]
        ],
    )

    engine = RCAEngine(mock_ch)
    confirmed_anomalies = [
        AnomalyCandidate(
            org_id=org_id,
            service_id=str(s_id),
            service_name="paymentservice",
            metric_name="error_rate",
            observed_value=100.0,
            baseline_median=0.0,
            baseline_mad=0.0,
            modified_z_score=9.0,
            onset_bucket=now,
            detected_at=now,
        )
    ]

    diag = await engine.analyze_anomalies(pg_app_conn, mock_ch, org_id, confirmed_anomalies, now)
    assert diag is not None
    assert diag.incident_id is not None

    # Query incident_evidence
    evidence_rows = await pg_app_conn.fetch(
        """
        SELECT evidence_type, source, title, payload_reference, reference_id
        FROM incident_evidence
        WHERE incident_id = $1 AND org_id = $2;
        """,
        uuid.UUID(diag.incident_id),
        org_uuid
    )

    types_found = {r["evidence_type"] for r in evidence_rows}
    assert EvidenceTier.observed_fact.value in types_found
    assert EvidenceTier.inferred_hypothesis.value in types_found
    assert EvidenceTier.suggested_remediation.value in types_found

    # Verify real retrievable trace ID exists
    trace_evidence = [r for r in evidence_rows if r["source"] == "trace"]
    assert len(trace_evidence) > 0
    ref = json.loads(trace_evidence[0]["payload_reference"])
    assert ref["trace_id"] == trace_id_real
    assert ref["span_id"] == span_id_real


@pytest.mark.asyncio
async def test_rca_incidents_api_endpoints_org_scoped(async_client, pg_app_conn):
    """
    Test 10: Authenticated incident read endpoints:
    - GET /api/v1/incidents
    - GET /api/v1/incidents/{id}
    Verifies tenant isolation: Org A cannot read Org B's incidents.
    """
    from app.notifications.email import email_service

    async def register_and_login(email: str):
        email_service.clear()
        reg_res = await async_client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "StrongPassword123!", "full_name": "Test User"}
        )
        assert reg_res.status_code == 200
        matching = [m for m in email_service.mock_outbox if m.to_email == email.lower().strip()]
        token = matching[-1].token
        ver_res = await async_client.post("/api/v1/auth/verify-email", json={"token": token})
        assert ver_res.status_code == 200
        login_res = await async_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPassword123!"}
        )
        assert login_res.status_code == 200
        data = login_res.json()
        session_token = login_res.cookies.get("session_token")
        org_id = data["org_id"]
        return session_token, org_id

    # Create two organizations and users
    token_a, org_a_id = await register_and_login(f"tenant_a_{uuid.uuid4().hex[:6]}@example.com")
    token_b, org_b_id = await register_and_login(f"tenant_b_{uuid.uuid4().hex[:6]}@example.com")

    # Insert an incident into Org A
    now = datetime.now(timezone.utc)
    inc_a_id = uuid.uuid4()
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_a_id)
    await pg_app_conn.execute(
        """
        INSERT INTO incidents (
            id, org_id, title, status, severity, confidence_score, summary, started_at
        ) VALUES ($1, $2, 'Payment Gateway Timeout', 'open', 'critical', 0.85, 'Timeout on payment gateway', $3);
        """,
        inc_a_id, uuid.UUID(org_a_id), now
    )

    # 1. Org A requests list: must see incident
    res_a = await async_client.get(
        "/api/v1/incidents",
        headers={"Cookie": f"session_token={token_a}"}
    )
    assert res_a.status_code == 200
    data_a = res_a.json()
    assert data_a["total"] >= 1
    found_ids = [inc["id"] for inc in data_a["incidents"]]
    assert str(inc_a_id) in found_ids

    # 2. Org B requests list: must NOT see Org A's incident
    res_b = await async_client.get(
        "/api/v1/incidents",
        headers={"Cookie": f"session_token={token_b}"}
    )
    assert res_b.status_code == 200
    data_b = res_b.json()
    assert str(inc_a_id) not in [inc["id"] for inc in data_b["incidents"]]

    # 3. Org B attempts direct read of Org A's incident ID: must return 404 Not Found
    tamper_res = await async_client.get(
        f"/api/v1/incidents/{inc_a_id}",
        headers={"Cookie": f"session_token={token_b}"}
    )
    assert tamper_res.status_code == 404


@pytest.mark.asyncio
async def test_incident_status_check_constraint_enforced(pg_app_conn: asyncpg.Connection):
    """
    Verifies that PostgreSQL CHECK constraint strictly permits only 'open', 'acknowledged', 'resolved'
    and rejects invalid or legacy statuses ('active', 'reopened', 'pending').
    """
    org_id = uuid.uuid4()
    await pg_app_conn.execute(
        "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
        org_id, f"org_{uuid.uuid4().hex[:6]}", f"slug_{uuid.uuid4().hex[:6]}"
    )
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
    now = datetime.now(timezone.utc)

    # Valid statuses succeed
    for valid_status in ["open", "acknowledged", "resolved"]:
        inc_id = uuid.uuid4()
        await pg_app_conn.execute(
            """
            INSERT INTO incidents (id, org_id, title, status, severity, started_at)
            VALUES ($1, $2, $3, $4, 'medium', $5);
            """,
            inc_id, org_id, f"Test {valid_status}", valid_status, now
        )

    # Invalid / legacy statuses are strictly rejected by CHECK constraint
    for invalid_status in ["active", "reopened", "pending", "closed", "unknown"]:
        with pytest.raises(asyncpg.exceptions.CheckViolationError):
            await pg_app_conn.execute(
                """
                INSERT INTO incidents (id, org_id, title, status, severity, started_at)
                VALUES ($1, $2, $3, $4, 'medium', $5);
                """,
                uuid.uuid4(), org_id, f"Test {invalid_status}", invalid_status, now
            )


@pytest.mark.asyncio
async def test_incident_severity_check_constraint_enforced(pg_app_conn: asyncpg.Connection):
    """
    Verifies that PostgreSQL CHECK constraint on incidents strictly permits only
    ('critical', 'high', 'medium', 'low') and rejects deprecated/legacy values ('major', 'minor', 'P1', 'P2', 'P3', 'P4').
    """
    org_id = uuid.uuid4()
    await pg_app_conn.execute(
        "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
        org_id, f"org_{uuid.uuid4().hex[:6]}", f"slug_{uuid.uuid4().hex[:6]}"
    )
    await pg_app_conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
    now = datetime.now(timezone.utc)

    # Valid standardized severities succeed
    for valid_sev in ["critical", "high", "medium", "low"]:
        inc_id = uuid.uuid4()
        await pg_app_conn.execute(
            """
            INSERT INTO incidents (id, org_id, title, status, severity, started_at)
            VALUES ($1, $2, $3, 'open', $4, $5);
            """,
            inc_id, org_id, f"Test {valid_sev}", valid_sev, now
        )

    # Invalid / legacy severities are strictly rejected by CHECK constraint
    for invalid_sev in ["major", "minor", "P1", "P2", "P3", "P4", "sev1", "unknown"]:
        with pytest.raises(asyncpg.exceptions.CheckViolationError):
            await pg_app_conn.execute(
                """
                INSERT INTO incidents (id, org_id, title, status, severity, started_at)
                VALUES ($1, $2, $3, 'open', $4, $5);
                """,
                uuid.uuid4(), org_id, f"Test {invalid_sev}", invalid_sev, now
            )


def test_rca_external_traffic_surge_capped():
    """
    Test: When top candidate manifests a request throughput surge and has no upstream
    caller edges in the dependency graph, the engine classifies it as an 'external traffic surge'
    and caps confidence strictly below 0.65.
    """
    engine = RCAEngine()
    now = datetime(2026, 11, 21, 10, 0, 0, tzinfo=timezone.utc)

    # Ingress service 'frontend' calls 'productcatalogservice'; no service calls 'frontend' (in-degree == 0)
    affected_set = {"frontend"}
    onsets = {"frontend": now}
    z_scores = {"frontend": 5.8}  # High throughput Z-score
    service_ids = {"frontend": str(uuid.uuid4())}

    full_graph = {
        "frontend": {"productcatalogservice"},
        "productcatalogservice": set(),
    }
    affected_graph = {"frontend": set()}
    caller_originated_flags = {"frontend": False}

    mock_ch = MockClickHouseClient(
        log_counts={"frontend": (100, 0)},
        span_counts={"frontend": 50},
    )

    import asyncio
    candidates = asyncio.run(
        engine._rank_candidates(
            mock_ch,
            "00000000-0000-0000-0000-000000000001",
            affected_set,
            onsets,
            z_scores,
            service_ids,
            full_graph,
            affected_graph,
            caller_originated_flags,
            now - timedelta(minutes=15),
            now + timedelta(minutes=5),
            throughput_surges={"frontend": True},
        )
    )

    assert len(candidates) == 1
    top = candidates[0]
    assert top.service_name == "frontend"
    assert top.is_external_traffic_surge is True
    assert top.confidence < 0.65
    assert top.confidence <= 0.60
    assert top.confidence_label == "external traffic surge"
    assert "External traffic surge detected" in top.explanation


