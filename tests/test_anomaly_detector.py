"""
Unit tests for MicroInsight Anomaly Detection Engine (v1)

Tests:
1. Known spike detected and confirmed via 2-consecutive bucket rule.
2. Normal noise not flagged (zero false positives).
3. Zero-variance series evaluated cleanly with epsilon without division by zero.
4. Sawtooth memory (periodic GC drops) vs monotonic memory leak.
5. Cold-start fallback heuristics when baseline has fewer than 180 buckets.
6. One-sided behavior (latency/error improvements ignored) vs two-sided throughput testing.
7. Database persistence and 2-consecutive bucket state reconciliation.
"""

import math
import os
import random
import uuid
from pathlib import Path
from datetime import datetime, timezone, timedelta
from dotenv import dotenv_values
import pytest
import pytest_asyncio
import asyncpg

from tests.conftest import resolve_host

_env_vals = dotenv_values(Path(__file__).resolve().parent.parent / ".env")
POSTGRES_HOST = resolve_host(os.getenv("POSTGRES_HOST", "127.0.0.1"))
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
POSTGRES_DB = os.getenv("POSTGRES_DB", "microinsight")
POSTGRES_APP_PASSWORD = _env_vals.get("POSTGRES_APP_PASSWORD") or os.getenv("POSTGRES_APP_PASSWORD", "app_secure_pass_dev_456")

from engine.anomaly import (
    compute_median_mad,
    compute_modified_z_score,
    evaluate_memory_trend,
    evaluate_metric_series,
    AnomalySettingsConfig,
    AnomalyCandidate,
    MedianMADAnomalyDetector,
    EPSILON_LATENCY_MS,
    EPSILON_ERROR_RATE_PCT,
    EPSILON_THROUGHPUT_REQ_MIN,
)


def test_compute_median_mad_basic():
    """Validates median and MAD calculation on standard known sets."""
    # Odd length: [1, 2, 3, 4, 5, 6, 7] -> median=4, devs=[0, 1, 1, 2, 2, 3, 3] -> MAD=2
    med, mad = compute_median_mad([1, 2, 3, 4, 5, 6, 7])
    assert med == 4.0
    assert mad == 2.0

    # Even length: [1, 2, 3, 4] -> median=2.5, devs=[0.5, 0.5, 1.5, 1.5] -> MAD=1.0
    med_even, mad_even = compute_median_mad([1, 2, 3, 4])
    assert med_even == 2.5
    assert mad_even == 1.0


def test_known_spike_detected():
    """
    Known spike detected:
    - 200 baseline buckets of normal latency (mean 20.0 ms, slight noise in [19.0, 21.0]).
    - Bucket 201 spikes to 150.0 ms.
    - Modified z-score must exceed 3.5 and anomaly must be flagged.
    """
    random.seed(42)
    baseline = [20.0 + random.uniform(-1.0, 1.0) for _ in range(200)]
    settings = AnomalySettingsConfig(
        sensitivity_z_score=3.5,
        min_requests_volume=50,
        min_latency_delta_ms=50.0
    )

    # Spike: 150.0 ms with volume 100 req/min
    is_anom, med, mad, z, reason = evaluate_metric_series(
        metric_name="latency_p95",
        baseline_series=baseline,
        current_value=150.0,
        current_volume=100,
        settings=settings
    )

    assert is_anom is True
    assert 19.5 <= med <= 20.5
    assert z > 3.5
    assert reason == "upper_one_sided_z_score_exceeded"


def test_normal_noise_not_flagged():
    """
    Normal noise not flagged:
    - 200 baseline buckets of operational noise around 25.0 ms.
    - Test points within normal operational variance must never be flagged.
    """
    random.seed(123)
    baseline = [25.0 + random.gauss(0, 1.5) for _ in range(200)]
    settings = AnomalySettingsConfig(
        sensitivity_z_score=3.5,
        min_requests_volume=50,
        min_latency_delta_ms=50.0
    )

    # Test several points within normal noise envelope
    for test_val in [25.5, 27.0, 23.0, 28.0]:
        is_anom, med, mad, z, reason = evaluate_metric_series(
            metric_name="latency_p95",
            baseline_series=baseline,
            current_value=test_val,
            current_volume=120,
            settings=settings
        )
        assert is_anom is False
        assert z < 3.5


def test_zero_variance_series():
    """
    Zero-variance series:
    - 200 identical values of 10.0 ms (MAD = 0.0).
    - Prevents division by zero by substituting max(MAD, epsilon).
    - Ensures magnitude gate prevents trivial shifts from triggering false alarms.
    """
    baseline = [10.0] * 200
    settings = AnomalySettingsConfig(
        sensitivity_z_score=3.5,
        min_requests_volume=50,
        min_latency_delta_ms=50.0
    )

    # Identical value: z-score is exactly 0.0
    is_anom, med, mad, z, reason = evaluate_metric_series(
        metric_name="latency_p95",
        baseline_series=baseline,
        current_value=10.0,
        current_volume=100,
        settings=settings
    )
    assert is_anom is False
    assert med == 10.0
    assert mad == 0.0
    assert z == 0.0

    # Minor shift to 20.0 ms: delta=10 ms < min_latency_delta_ms(50 ms) -> Magnitude gate blocks it
    is_anom_minor, _, _, z_minor, reason_minor = evaluate_metric_series(
        metric_name="latency_p95",
        baseline_series=baseline,
        current_value=20.0,
        current_volume=100,
        settings=settings
    )
    assert is_anom_minor is False
    assert reason_minor == "magnitude_gate_below_latency_delta"

    # Significant shift to 80.0 ms: delta=70 ms >= 50 ms -> Flagged cleanly using epsilon
    is_anom_major, _, _, z_major, reason_major = evaluate_metric_series(
        metric_name="latency_p95",
        baseline_series=baseline,
        current_value=80.0,
        current_volume=100,
        settings=settings
    )
    assert is_anom_major is True
    # delta = 70.0, scale = max(0, 5.0) = 5.0. z = 0.6745 * 70 / 5 = 9.443
    assert z_major == pytest.approx(0.6745 * 70.0 / EPSILON_LATENCY_MS, rel=1e-3)
    assert z_major > 3.5


def test_sawtooth_memory_vs_leak():
    """
    Sawtooth memory (periodic GC drops) vs monotonic memory leak:
    - Sawtooth: memory ramps then drops sharply on garbage collection every 6 minutes.
      R^2 collapses below 0.80 -> must NOT be flagged as a leak!
    - Monotonic leak: memory steadily ramps from 100 MB to 150 MB over 30 minutes.
      m > 0, R^2 >= 0.80, TTE <= 360 min against 512 MB limit -> MUST be flagged as a leak!
    """
    # 1. Sawtooth pattern across 30 buckets (5 cycles of 0..5 ramp then drop)
    sawtooth = []
    for cycle in range(5):
        sawtooth.extend([100.0, 108.0, 116.0, 124.0, 130.0, 100.0])
    assert len(sawtooth) == 30

    is_saw_leak, saw_metrics = evaluate_memory_trend(sawtooth, container_limit_mb=512.0)
    assert is_saw_leak is False
    assert saw_metrics["r2"] < 0.80

    # 2. Monotonic memory leak across 30 buckets: 100 MB -> 150 MB (m ~ 1.7 MB/min)
    random.seed(99)
    leak = [100.0 + (i * 1.7) + random.uniform(-0.2, 0.2) for i in range(30)]
    assert len(leak) == 30

    is_mon_leak, leak_metrics = evaluate_memory_trend(leak, container_limit_mb=512.0)
    assert is_mon_leak is True
    assert leak_metrics["slope"] > 0
    assert leak_metrics["r2"] >= 0.80
    assert 0 < leak_metrics["tte_minutes"] <= 360.0


def test_cold_start_rules():
    """
    Cold-start rules when baseline samples N < 180 (fewer than 3 hours of operation):
    - Statistical median/MAD is bypassed.
    - Error rate: triggers only if observed value > 5.0%.
    - Latency: triggers only if observed value > 2000 ms AND > 3x median.
    """
    # 50 buckets of baseline (< 180)
    baseline_small = [15.0] * 50
    settings = AnomalySettingsConfig(sensitivity_z_score=3.5)

    # 1. Error rate test
    # Small error rate (1.5%) - would fail z-score if variance is 0, but bypassed under cold start
    is_err_low, _, _, _, reason_low = evaluate_metric_series(
        metric_name="error_rate",
        baseline_series=[0.0] * 50,
        current_value=1.5,
        current_volume=100,
        settings=settings
    )
    assert is_err_low is False
    assert reason_low == "cold_start_normal"

    # High error rate (7.5% > 5.0%) - triggers cold start heuristic
    is_err_high, _, _, _, reason_high = evaluate_metric_series(
        metric_name="error_rate",
        baseline_series=[0.0] * 50,
        current_value=7.5,
        current_volume=100,
        settings=settings
    )
    assert is_err_high is True
    assert reason_high == "cold_start_error_rate_exceeded"

    # 2. Latency test
    # Moderate spike (800 ms) - below 2000 ms cold start threshold
    is_lat_low, _, _, _, reason_lat_low = evaluate_metric_series(
        metric_name="latency_p95",
        baseline_series=baseline_small,
        current_value=800.0,
        current_volume=100,
        settings=settings
    )
    assert is_lat_low is False
    assert reason_lat_low == "cold_start_normal"

    # Severe spike (2500 ms) - exceeds 2000 ms AND > 3 * 15 ms (45 ms)
    is_lat_high, _, _, _, reason_lat_high = evaluate_metric_series(
        metric_name="latency_p95",
        baseline_series=baseline_small,
        current_value=2500.0,
        current_volume=100,
        settings=settings
    )
    assert is_lat_high is True
    assert reason_lat_high == "cold_start_latency_exceeded"


def test_one_sided_behavior():
    """
    Directional tests:
    - Latency: Upper one-sided test. Drops in latency (performance improvements) are NOT anomalies.
    - Error Rate: Upper one-sided test. Drops in error rate are NOT anomalies.
    - Throughput: Two-sided test. Both traffic floods (spikes) and traffic collapses (drops) ARE anomalies.
    """
    baseline_lat = [100.0] * 200
    baseline_err = [5.0] * 200
    baseline_rps = [100.0] * 200
    settings = AnomalySettingsConfig(
        sensitivity_z_score=3.5,
        min_requests_volume=50,
        min_latency_delta_ms=20.0,
        min_error_rate_delta_pct=1.0,
    )

    # 1. Latency drop to 10.0 ms: delta = -90 ms, z is negative -> NOT an anomaly
    is_lat_drop, _, _, z_lat_drop, reason_lat_drop = evaluate_metric_series(
        metric_name="latency_p95",
        baseline_series=baseline_lat,
        current_value=10.0,
        current_volume=100,
        settings=settings
    )
    assert is_lat_drop is False
    assert z_lat_drop < 0
    assert reason_lat_drop == "normal_one_sided"

    # 2. Error rate drop to 0.1%: delta = -4.9%, z is negative -> NOT an anomaly
    is_err_drop, _, _, z_err_drop, reason_err_drop = evaluate_metric_series(
        metric_name="error_rate",
        baseline_series=baseline_err,
        current_value=0.1,
        current_volume=100,
        settings=settings
    )
    assert is_err_drop is False
    assert z_err_drop < 0
    assert reason_err_drop == "normal_one_sided"

    # 3. Throughput drop to 5.0 RPS: traffic collapse -> TWO-SIDED anomaly!
    is_tps_drop, _, _, z_tps_drop, reason_tps_drop = evaluate_metric_series(
        metric_name="throughput_rps",
        baseline_series=baseline_rps,
        current_value=5.0,
        current_volume=100,
        settings=settings
    )
    assert is_tps_drop is True
    assert z_tps_drop < -3.5
    assert reason_tps_drop == "two_sided_traffic_collapse"

    # 4. Throughput spike to 250.0 RPS: traffic flood -> TWO-SIDED anomaly!
    is_tps_spike, _, _, z_tps_spike, reason_tps_spike = evaluate_metric_series(
        metric_name="throughput_rps",
        baseline_series=baseline_rps,
        current_value=250.0,
        current_volume=100,
        settings=settings
    )
    assert is_tps_spike is True
    assert z_tps_spike > 3.5
    assert reason_tps_spike == "two_sided_traffic_flood"


@pytest.mark.asyncio
async def test_reconcile_and_persist_anomalies_live_db():
    """
    Live PostgreSQL container test verifying:
    1. Bucket 1 anomaly candidate is stored as 'pending' with onset_bucket = t1.
    2. Bucket 2 consecutive anomaly candidate confirms the anomaly:
       status = 'confirmed', confirmed_at = t2, onset_bucket = t1 (PRESERVED!).
    3. Bucket 3 return-to-normal marks the anomaly as 'resolved'.
    """
    # Create test organization
    org_id = str(uuid.uuid4())
    org_slug = f"test-anomaly-org-{org_id[:8]}"
    service_id = str(uuid.uuid4())
    service_name = "payment-gateway"

    # Use microinsight_app credentials
    conn = await asyncpg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user="microinsight_app",
        password=POSTGRES_APP_PASSWORD,
        database=POSTGRES_DB
    )

    try:
        # Create org and service within tenant context
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", org_id)
            # Create org
            await conn.execute(
                "INSERT INTO organizations (id, name, slug) VALUES ($1, $2, $3);",
                uuid.UUID(org_id), "Anomaly Test Org", org_slug
            )
            # Create service
            await conn.execute(
                """
                INSERT INTO services (id, org_id, name, environment, status)
                VALUES ($1, $2, $3, 'production', 'healthy');
                """,
                uuid.UUID(service_id), uuid.UUID(org_id), service_name
            )

        detector = MedianMADAnomalyDetector(clickhouse_client=None)

        t1 = datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc)
        t2 = t1 + timedelta(minutes=1)
        t3 = t2 + timedelta(minutes=1)

        # 1. Bucket 1: first anomalous bucket
        cand_t1 = AnomalyCandidate(
            org_id=org_id,
            service_id=service_id,
            service_name=service_name,
            metric_name="latency_p95",
            observed_value=250.0,
            baseline_median=20.0,
            baseline_mad=1.5,
            modified_z_score=15.5,
            onset_bucket=t1,
            detected_at=t1,
        )

        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", org_id)
            res1 = await detector.reconcile_and_persist_anomalies(conn, org_id, t1, [cand_t1])

        # Bucket 1 should be pending, not confirmed yet
        assert len(res1) == 0

        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", org_id)
            rows1 = await conn.fetch("SELECT * FROM anomalies WHERE org_id = $1;", uuid.UUID(org_id))
            assert len(rows1) == 1
            assert rows1[0]["status"] == "pending"
            assert rows1[0]["onset_bucket"] == t1
            assert rows1[0]["confirmed_at"] is None

        # 2. Bucket 2: second consecutive anomalous bucket -> CONFIRM!
        cand_t2 = AnomalyCandidate(
            org_id=org_id,
            service_id=service_id,
            service_name=service_name,
            metric_name="latency_p95",
            observed_value=270.0,
            baseline_median=20.0,
            baseline_mad=1.5,
            modified_z_score=16.8,
            onset_bucket=t2,
            detected_at=t2,
        )

        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", org_id)
            res2 = await detector.reconcile_and_persist_anomalies(conn, org_id, t2, [cand_t2])

        # Bucket 2 confirmed the anomaly
        assert len(res2) == 1
        assert res2[0].status == "confirmed"
        assert res2[0].onset_bucket == t1  # Onset preserved from t1!

        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", org_id)
            rows2 = await conn.fetch("SELECT * FROM anomalies WHERE org_id = $1;", uuid.UUID(org_id))
            assert len(rows2) == 1
            assert rows2[0]["status"] == "confirmed"
            assert rows2[0]["onset_bucket"] == t1  # Preserved!
            assert rows2[0]["confirmed_at"] == t2

        # 3. Bucket 3: metric returned to normal (no candidate passed)
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", org_id)
            res3 = await detector.reconcile_and_persist_anomalies(conn, org_id, t3, [])

        assert len(res3) == 0

        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", org_id)
            rows3 = await conn.fetch("SELECT * FROM anomalies WHERE org_id = $1;", uuid.UUID(org_id))
            assert len(rows3) == 1
            assert rows3[0]["status"] == "resolved"
            assert rows3[0]["onset_bucket"] == t1

    finally:
        await conn.close()
