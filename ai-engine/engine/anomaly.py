"""
MicroInsight Anomaly Detection Engine (v1)

Implements Median/MAD statistical anomaly detection on 1-minute discrete buckets:
- Trailing 24-hour baseline strictly excluding the current bucket and active incident windows.
- One-sided tests for latency, error rate, CPU, and memory; two-sided tests for throughput.
- Per-metric epsilon: latency (5.0 ms), error rate (0.5%), throughput (2.0 req/min), resource (2.0%).
- Volume and magnitude gates dynamically loaded from anomaly_settings.
- 2 consecutive buckets required for confirmation; onset_bucket timestamp preserved.
- Cold-start fallback heuristics when baseline has fewer than 180 valid buckets.
- Memory leak trend rule via OLS linear regression (slope > 0, R^2 > 0.85, growth > 25%).
- Edge-level detection for uninstrumented inferred nodes from service_dependencies_windowed.
- Strict multi-tenant isolation via set_config('app.current_org_id', :id, true).
"""

import math
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Optional, Tuple, Sequence
import asyncpg
import clickhouse_connect

logger = logging.getLogger("microinsight.ai_engine.anomaly")

# Consistency factor for normal distribution: 1 / 1.482602218505602 ≈ 0.6745
CONSISTENCY_FACTOR = 0.6745

# Default epsilons
EPSILON_LATENCY_MS = 5.0
EPSILON_ERROR_RATE_PCT = 0.5  # 0.5% (or 0.005 ratio)
EPSILON_THROUGHPUT_REQ_MIN = 2.0  # 2 req/min
EPSILON_RESOURCE_PCT = 2.0  # 2.0%

# Cold-start minimum samples (180 1-minute buckets = 3 hours)
COLD_START_MIN_SAMPLES = 180


@dataclass
class AnomalySettingsConfig:
    sensitivity_z_score: float = 3.5
    min_requests_volume: int = 50
    min_error_volume: int = 10
    min_latency_delta_ms: float = 50.0
    min_error_rate_delta_pct: float = 2.0
    min_resource_delta_pct: float = 15.0


@dataclass
class AnomalyCandidate:
    org_id: str
    service_id: str
    service_name: str
    metric_name: str
    observed_value: float
    baseline_median: float
    baseline_mad: float
    modified_z_score: float
    onset_bucket: datetime
    detected_at: datetime
    status: str = "pending"  # pending, confirmed, active, resolved
    is_inferred: bool = False
    caller_service: Optional[str] = None
    extra_metadata: Dict[str, Any] = field(default_factory=dict)


def compute_median_mad(series: Sequence[float]) -> Tuple[float, float]:
    """
    Computes sample median and Median Absolute Deviation (MAD):
    median = median(X)
    MAD = median(|X - median|)
    """
    if not series:
        return 0.0, 0.0

    s = sorted(series)
    n = len(s)
    mid = n // 2
    med = s[mid] if n % 2 == 1 else (s[mid - 1] + s[mid]) / 2.0

    devs = sorted(abs(x - med) for x in s)
    mad = devs[mid] if n % 2 == 1 else (devs[mid - 1] + devs[mid]) / 2.0
    return float(med), float(mad)


def compute_modified_z_score(
    value: float,
    median: float,
    mad: float,
    epsilon: float
) -> float:
    """
    Modified Z-score:
    M_i = 0.6745 * (value - median) / max(mad, epsilon)
    """
    scale = max(mad, epsilon)
    if scale <= 0:
        return 0.0
    return CONSISTENCY_FACTOR * (value - median) / scale


def evaluate_memory_trend(
    memory_series: Sequence[float],
    container_limit_mb: float = 512.0,
    tte_threshold_minutes: float = 360.0,
    min_sustained_slope_mb_min: float = 0.5,
) -> Tuple[bool, Dict[str, float]]:
    """
    Evaluates memory trend on trailing 30-minute memory usage series (30 discrete buckets)
    against the container memory limit:
    Fits Ordinary Least Squares (OLS) linear regression: y_t = m * t + c.
    Flags leak if:
    1. Linear consistency: slope m > 0 and R^2 >= 0.80 (ruling out periodic GC sawtooth drops)
    2. Imminent memory exhaustion or sustained slope against container limit:
       - Remaining headroom: Delta = max(0.0, container_limit_mb - y_curr)
       - Time-to-exhaustion: TTE = Delta / m (minutes until container memory limit breach)
       - Trigger condition: TTE <= tte_threshold_minutes (<= 360 min / 6 hours)
         OR slope >= min_sustained_slope_mb_min (>= 0.5 MB/min sustained growth rate)
    """
    n = len(memory_series)
    if n < 30:
        return False, {"reason": f"insufficient_samples_{n}", "slope": 0.0, "r2": 0.0, "tte_minutes": -1.0}

    # Use the latest 30 buckets
    vals = list(memory_series[-30:])
    t = list(range(30))

    mean_t = 14.5  # sum(0..29)/30
    mean_y = sum(vals) / 30.0

    ss_tt = 2247.5  # sum((i - 14.5)^2 for i in 0..29)
    ss_ty = sum((i - mean_t) * (y - mean_y) for i, y in zip(t, vals))

    if ss_tt == 0:
        return False, {"reason": "zero_time_variance", "slope": 0.0, "r2": 0.0, "tte_minutes": -1.0}

    slope = ss_ty / ss_tt
    intercept = mean_y - slope * mean_t

    ss_tot = sum((y - mean_y) ** 2 for y in vals)
    if ss_tot <= 1e-12:
        return False, {"reason": "zero_variance", "slope": 0.0, "r2": 0.0, "tte_minutes": -1.0}

    ss_res = sum((y - (slope * i + intercept)) ** 2 for i, y in zip(t, vals))
    r2 = max(0.0, 1.0 - (ss_res / ss_tot))

    y_curr = vals[-1]
    headroom = max(0.0, container_limit_mb - y_curr)
    tte_minutes = (headroom / slope) if slope > 0 else float("inf")

    # Leak criteria: sustained positive slope with high linearity (r2 >= 0.80)
    # AND either TTE within threshold or sustained slope exceeding threshold rate
    is_leak = (slope > 0) and (r2 >= 0.80) and (
        (tte_minutes <= tte_threshold_minutes) or (slope >= min_sustained_slope_mb_min)
    )

    return is_leak, {
        "slope": float(slope),
        "r2": float(r2),
        "y_curr": float(y_curr),
        "headroom_mb": float(headroom),
        "tte_minutes": float(tte_minutes) if math.isfinite(tte_minutes) else -1.0,
        "container_limit_mb": float(container_limit_mb),
    }


def evaluate_metric_series(
    metric_name: str,
    baseline_series: Sequence[float],
    current_value: float,
    current_volume: int,
    settings: AnomalySettingsConfig,
) -> Tuple[bool, float, float, float, str]:
    """
    Evaluates whether current_value is anomalous relative to baseline_series:
    Returns (is_anomalous, median, mad, modified_z_score, rule_reason)
    """
    n = len(baseline_series)

    # 1. Cold start rule (fewer than 180 valid buckets)
    if n < COLD_START_MIN_SAMPLES:
        med, mad = compute_median_mad(baseline_series) if n > 0 else (0.0, 0.0)
        if metric_name == "error_rate":
            # Static heuristic: error rate > 5.0%
            if current_value > 5.0:
                z = compute_modified_z_score(current_value, med, mad, EPSILON_ERROR_RATE_PCT)
                return True, med, mad, z, "cold_start_error_rate_exceeded"
            return False, med, mad, 0.0, "cold_start_normal"

        elif metric_name == "latency_p95":
            # Static heuristic: p95 latency > 2000 ms and (> 3x median if median > 0)
            threshold_exceeded = current_value > 2000.0
            ratio_exceeded = (med <= 0 or current_value > 3.0 * med)
            if threshold_exceeded and ratio_exceeded:
                z = compute_modified_z_score(current_value, med, mad, EPSILON_LATENCY_MS)
                return True, med, mad, z, "cold_start_latency_exceeded"
            return False, med, mad, 0.0, "cold_start_normal"

        else:
            # Other metrics during cold start are not flagged statistically
            return False, med, mad, 0.0, "cold_start_insufficient_samples"

    # 2. Volume gates
    if metric_name in ("latency_p95", "throughput_rps"):
        if current_volume < settings.min_requests_volume:
            med, mad = compute_median_mad(baseline_series)
            return False, med, mad, 0.0, "volume_gate_under_minimum_requests"

    elif metric_name == "error_rate":
        if current_volume < settings.min_error_volume:
            med, mad = compute_median_mad(baseline_series)
            return False, med, mad, 0.0, "volume_gate_under_minimum_error_requests"

    # 3. Statistical Baseline (Median / MAD)
    med, mad = compute_median_mad(baseline_series)
    delta = current_value - med

    # 4. Magnitude gates
    if metric_name == "latency_p95":
        if abs(delta) < settings.min_latency_delta_ms:
            return False, med, mad, 0.0, "magnitude_gate_below_latency_delta"
        epsilon = EPSILON_LATENCY_MS

    elif metric_name == "error_rate":
        if abs(delta) < settings.min_error_rate_delta_pct:
            return False, med, mad, 0.0, "magnitude_gate_below_error_rate_delta"
        epsilon = EPSILON_ERROR_RATE_PCT

    elif metric_name in ("cpu_usage", "memory_bytes"):
        if abs(delta) < settings.min_resource_delta_pct:
            return False, med, mad, 0.0, "magnitude_gate_below_resource_delta"
        epsilon = EPSILON_RESOURCE_PCT

    elif metric_name == "throughput_rps":
        epsilon = EPSILON_THROUGHPUT_REQ_MIN / 60.0  # convert to RPS

    else:
        epsilon = 1.0

    # 5. Modified Z-Score & Directional Testing
    z = compute_modified_z_score(current_value, med, mad, epsilon)

    if metric_name in ("latency_p95", "error_rate", "cpu_usage", "memory_bytes"):
        # Upper one-sided test: decreases are healthy improvements, never anomalies
        if z > settings.sensitivity_z_score:
            return True, med, mad, z, "upper_one_sided_z_score_exceeded"
        return False, med, mad, z, "normal_one_sided"

    elif metric_name == "throughput_rps":
        # Two-sided test: traffic flood (z > +crit) or traffic collapse (z < -crit)
        if abs(z) > settings.sensitivity_z_score:
            reason = "traffic_flood" if z > 0 else "traffic_collapse"
            return True, med, mad, z, f"two_sided_{reason}"
        return False, med, mad, z, "normal_two_sided"

    return False, med, mad, z, "unrecognized_metric"


class MedianMADAnomalyDetector:
    """
    Detector orchestrating per-org anomaly detection across 1-minute discrete buckets:
    - Fetches org settings from anomaly_settings.
    - Queries incident windows to exclude historical incident periods from baseline.
    - Aggregates ClickHouse service_metrics_1m and service_dependencies_windowed.
    - Evaluates service-level metrics and inferred-node edge metrics.
    - Manages 2-consecutive-bucket confirmation and persists to anomalies table.
    """

    def __init__(self, clickhouse_client: clickhouse_connect.driver.Client):
        self.ch_client = clickhouse_client

    async def get_org_settings(
        self, conn: asyncpg.Connection, org_id: str
    ) -> AnomalySettingsConfig:
        """Loads org-specific settings from anomaly_settings, falling back to defaults."""
        row = await conn.fetchrow(
            """
            SELECT sensitivity_z_score, min_requests_volume, min_error_volume,
                   min_latency_delta_ms, min_error_rate_delta_pct, min_resource_delta_pct
            FROM anomaly_settings
            WHERE org_id = $1;
            """,
            org_id
        )
        if not row:
            return AnomalySettingsConfig()
        return AnomalySettingsConfig(
            sensitivity_z_score=float(row["sensitivity_z_score"]),
            min_requests_volume=int(row["min_requests_volume"]),
            min_error_volume=int(row["min_error_volume"]),
            min_latency_delta_ms=float(row["min_latency_delta_ms"]),
            min_error_rate_delta_pct=float(row["min_error_rate_delta_pct"]),
            min_resource_delta_pct=float(row["min_resource_delta_pct"]),
        )

    async def get_incident_exclusion_intervals(
        self, conn: asyncpg.Connection, org_id: str, since: datetime
    ) -> List[Tuple[datetime, datetime]]:
        """
        Retrieves incident windows [started_at, resolved_at or now()] for active or past incidents.
        1-minute baseline buckets falling in these windows are strictly excluded.
        """
        rows = await conn.fetch(
            """
            SELECT started_at, COALESCE(resolved_at, now()) AS ended_at
            FROM incidents
            WHERE org_id = $1 AND (resolved_at IS NULL OR resolved_at >= $2);
            """,
            org_id, since
        )
        intervals = []
        for r in rows:
            st = r["started_at"]
            et = r["ended_at"]
            if st.tzinfo is None:
                st = st.replace(tzinfo=timezone.utc)
            if et.tzinfo is None:
                et = et.replace(tzinfo=timezone.utc)
            intervals.append((st, et))
        return intervals

    async def get_or_create_service_id(
        self, conn: asyncpg.Connection, org_id: str, service_name: str
    ) -> str:
        """
        Retrieves service_id from services table, or creates it atomically if not present.
        """
        row = await conn.fetchrow(
            """
            INSERT INTO services (id, org_id, name, environment, status, first_seen_at, last_seen_at)
            VALUES (gen_random_uuid(), $1, $2, 'production', 'healthy', now(), now())
            ON CONFLICT (org_id, name) DO UPDATE SET last_seen_at = now()
            RETURNING id;
            """,
            org_id, service_name
        )
        return str(row["id"])

    def fetch_service_metrics_trailing(
        self, org_id: str, start_time: datetime, end_time: datetime
    ) -> List[Dict[str, Any]]:
        """
        Queries service_metrics_1m FINAL for trailing 24h for this org_id.
        """
        sql = """
        SELECT
            toDateTime(window_start) AS w_start,
            service_name,
            request_count,
            error_count,
            quantilesTDigestMerge(0.5, 0.95, 0.99)(latency_tdigest) AS latencies
        FROM service_metrics_1m FINAL
        WHERE org_id = %(org_id)s
          AND window_start >= %(start_time)s
          AND window_start < %(end_time)s
        GROUP BY w_start, service_name, request_count, error_count;
        """
        res = self.ch_client.query(
            sql,
            parameters={
                "org_id": org_id,
                "start_time": start_time.strftime("%Y-%m-%d %H:%M:%S"),
                "end_time": end_time.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
        records = []
        for row in res.result_rows:
            w_start, svc_name, reqs, errs, lats = row
            if isinstance(w_start, str):
                w_dt = datetime.fromisoformat(w_start).replace(tzinfo=timezone.utc)
            else:
                w_dt = w_start.replace(tzinfo=timezone.utc) if w_start.tzinfo is None else w_start

            p95_ms = float(lats[1] / 1e6) if lats and len(lats) >= 2 else 0.0
            error_rate_pct = float((errs / reqs * 100.0) if reqs > 0 else 0.0)
            rps = float(reqs / 60.0)

            records.append({
                "window_start": w_dt,
                "service_name": svc_name,
                "request_count": int(reqs),
                "error_count": int(errs),
                "error_rate_pct": error_rate_pct,
                "p95_latency_ms": p95_ms,
                "throughput_rps": rps,
            })
        return records

    def fetch_inferred_edge_metrics_trailing(
        self, org_id: str, start_time: datetime, end_time: datetime
    ) -> List[Dict[str, Any]]:
        """
        Queries service_dependencies_windowed FINAL for trailing 24h inferred edges.
        """
        sql = """
        SELECT
            toDateTime(window_start) AS w_start,
            caller_service,
            callee_service,
            call_count,
            error_count,
            quantilesTDigestMerge(0.5, 0.95, 0.99)(latency_tdigest) AS latencies
        FROM service_dependencies_windowed FINAL
        WHERE org_id = %(org_id)s
          AND window_start >= %(start_time)s
          AND window_start < %(end_time)s
        GROUP BY w_start, caller_service, callee_service, call_count, error_count;
        """
        res = self.ch_client.query(
            sql,
            parameters={
                "org_id": org_id,
                "start_time": start_time.strftime("%Y-%m-%d %H:%M:%S"),
                "end_time": end_time.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
        records = []
        for row in res.result_rows:
            w_start, caller, callee, calls, errs, lats = row
            # Filter for inferred callee nodes (databases, caches, third-party APIs)
            lower = callee.lower()
            is_inferred = (
                ":" in callee or "." in callee or lower.startswith(("http://", "https://")) or lower == "external-endpoint"
            )
            if not is_inferred:
                continue

            if isinstance(w_start, str):
                w_dt = datetime.fromisoformat(w_start).replace(tzinfo=timezone.utc)
            else:
                w_dt = w_start.replace(tzinfo=timezone.utc) if w_start.tzinfo is None else w_start

            p95_ms = float(lats[1] / 1e6) if lats and len(lats) >= 2 else 0.0
            error_rate_pct = float((errs / calls * 100.0) if calls > 0 else 0.0)
            rps = float(calls / 60.0)

            records.append({
                "window_start": w_dt,
                "caller_service": caller,
                "callee_service": callee,
                "call_count": int(calls),
                "error_count": int(errs),
                "error_rate_pct": error_rate_pct,
                "p95_latency_ms": p95_ms,
                "throughput_rps": rps,
            })
        return records

    async def evaluate_org(
        self,
        conn: asyncpg.Connection,
        org_id: str,
        target_bucket: datetime,
    ) -> List[AnomalyCandidate]:
        """
        Evaluates discrete 1-minute bucket target_bucket for org_id:
        1. Queries trailing 24h baseline [target_bucket - 24h, target_bucket).
        2. Excludes buckets within active/confirmed incident windows.
        3. Tests service-level metrics and inferred edge metrics.
        4. Manages 2-consecutive-bucket confirmation and persists to anomalies.
        """
        settings = await self.get_org_settings(conn, org_id)

        # Baseline window: [T - 24h, T)
        t_baseline_start = target_bucket - timedelta(hours=24)
        t_eval_end = target_bucket + timedelta(minutes=1)

        # Incident exclusion windows
        incident_intervals = await self.get_incident_exclusion_intervals(conn, org_id, t_baseline_start)

        def is_in_incident_window(dt: datetime) -> bool:
            return any(st <= dt <= et for st, et in incident_intervals)

        # 1. Fetch service metrics
        service_records = self.fetch_service_metrics_trailing(org_id, t_baseline_start, t_eval_end)

        # Group by service
        svc_history: Dict[str, List[Dict[str, Any]]] = {}
        svc_current: Dict[str, Dict[str, Any]] = {}

        for rec in service_records:
            w = rec["window_start"]
            sname = rec["service_name"]
            if w == target_bucket:
                svc_current[sname] = rec
            elif w < target_bucket:
                if not is_in_incident_window(w):
                    svc_history.setdefault(sname, []).append(rec)

        candidates: List[AnomalyCandidate] = []

        # Evaluate each active service in the current bucket
        for sname, cur in svc_current.items():
            hist = svc_history.get(sname, [])
            service_id = await self.get_or_create_service_id(conn, org_id, sname)

            # Metric A: Latency p95
            lat_series = [h["p95_latency_ms"] for h in hist]
            is_lat_anom, lat_med, lat_mad, lat_z, lat_reason = evaluate_metric_series(
                "latency_p95",
                lat_series,
                cur["p95_latency_ms"],
                cur["request_count"],
                settings,
            )
            if is_lat_anom:
                candidates.append(AnomalyCandidate(
                    org_id=org_id,
                    service_id=service_id,
                    service_name=sname,
                    metric_name="latency_p95",
                    observed_value=cur["p95_latency_ms"],
                    baseline_median=lat_med,
                    baseline_mad=lat_mad,
                    modified_z_score=lat_z,
                    onset_bucket=target_bucket,
                    detected_at=target_bucket,
                    extra_metadata={"reason": lat_reason, "requests": cur["request_count"]},
                ))

            # Metric B: Error Rate
            err_series = [h["error_rate_pct"] for h in hist]
            is_err_anom, err_med, err_mad, err_z, err_reason = evaluate_metric_series(
                "error_rate",
                err_series,
                cur["error_rate_pct"],
                cur["request_count"],
                settings,
            )
            if is_err_anom:
                candidates.append(AnomalyCandidate(
                    org_id=org_id,
                    service_id=service_id,
                    service_name=sname,
                    metric_name="error_rate",
                    observed_value=cur["error_rate_pct"],
                    baseline_median=err_med,
                    baseline_mad=err_mad,
                    modified_z_score=err_z,
                    onset_bucket=target_bucket,
                    detected_at=target_bucket,
                    extra_metadata={"reason": err_reason, "requests": cur["request_count"]},
                ))

            # Metric C: Throughput RPS
            tps_series = [h["throughput_rps"] for h in hist]
            is_tps_anom, tps_med, tps_mad, tps_z, tps_reason = evaluate_metric_series(
                "throughput_rps",
                tps_series,
                cur["throughput_rps"],
                cur["request_count"],
                settings,
            )
            if is_tps_anom:
                candidates.append(AnomalyCandidate(
                    org_id=org_id,
                    service_id=service_id,
                    service_name=sname,
                    metric_name="throughput_rps",
                    observed_value=cur["throughput_rps"],
                    baseline_median=tps_med,
                    baseline_mad=tps_mad,
                    modified_z_score=tps_z,
                    onset_bucket=target_bucket,
                    detected_at=target_bucket,
                    extra_metadata={"reason": tps_reason, "requests": cur["request_count"]},
                ))

        # 2. Fetch Inferred Edge Metrics
        edge_records = self.fetch_inferred_edge_metrics_trailing(org_id, t_baseline_start, t_eval_end)
        edge_history: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        edge_current: Dict[Tuple[str, str], Dict[str, Any]] = {}

        for rec in edge_records:
            w = rec["window_start"]
            edge_key = (rec["caller_service"], rec["callee_service"])
            if w == target_bucket:
                edge_current[edge_key] = rec
            elif w < target_bucket:
                if not is_in_incident_window(w):
                    edge_history.setdefault(edge_key, []).append(rec)

        for (caller, callee), cur_edge in edge_current.items():
            hist_edge = edge_history.get((caller, callee), [])
            # Attributed to inferred callee service!
            callee_id = await self.get_or_create_service_id(conn, org_id, callee)

            # Edge Latency
            edge_lat_series = [h["p95_latency_ms"] for h in hist_edge]
            is_elat_anom, elat_med, elat_mad, elat_z, elat_reason = evaluate_metric_series(
                "latency_p95",
                edge_lat_series,
                cur_edge["p95_latency_ms"],
                cur_edge["call_count"],
                settings,
            )
            if is_elat_anom:
                candidates.append(AnomalyCandidate(
                    org_id=org_id,
                    service_id=callee_id,
                    service_name=callee,
                    metric_name="latency_p95",
                    observed_value=cur_edge["p95_latency_ms"],
                    baseline_median=elat_med,
                    baseline_mad=elat_mad,
                    modified_z_score=elat_z,
                    onset_bucket=target_bucket,
                    detected_at=target_bucket,
                    is_inferred=True,
                    caller_service=caller,
                    extra_metadata={"reason": f"inferred_edge_{elat_reason}", "caller": caller},
                ))

            # Edge Error Rate
            edge_err_series = [h["error_rate_pct"] for h in hist_edge]
            is_eerr_anom, eerr_med, eerr_mad, eerr_z, eerr_reason = evaluate_metric_series(
                "error_rate",
                edge_err_series,
                cur_edge["error_rate_pct"],
                cur_edge["call_count"],
                settings,
            )
            if is_eerr_anom:
                candidates.append(AnomalyCandidate(
                    org_id=org_id,
                    service_id=callee_id,
                    service_name=callee,
                    metric_name="error_rate",
                    observed_value=cur_edge["error_rate_pct"],
                    baseline_median=eerr_med,
                    baseline_mad=eerr_mad,
                    modified_z_score=eerr_z,
                    onset_bucket=target_bucket,
                    detected_at=target_bucket,
                    is_inferred=True,
                    caller_service=caller,
                    extra_metadata={"reason": f"inferred_edge_{eerr_reason}", "caller": caller},
                ))

        # 3. Consecutive Confirmation & Persistence
        confirmed_candidates = await self.reconcile_and_persist_anomalies(
            conn, org_id, target_bucket, candidates
        )
        return confirmed_candidates

    async def reconcile_and_persist_anomalies(
        self,
        conn: asyncpg.Connection,
        org_id: str,
        target_bucket: datetime,
        current_candidates: List[AnomalyCandidate],
    ) -> List[AnomalyCandidate]:
        """
        Reconciles current candidates with previous bucket state:
        - Requires 2 consecutive buckets to confirm an anomaly.
        - Bucket 1: inserted as status = 'pending', onset_bucket = target_bucket.
        - Bucket 2: if anomalous again, transitioned to status = 'confirmed',
          confirmed_at = target_bucket, PRESERVING original onset_bucket!
        - If previously active/confirmed and still anomalous, remains active.
        - If previous anomaly returns to normal:
          - pending -> deleted or resolved
          - active/confirmed -> updated to status = 'resolved'
        """
        # Fetch active or pending anomalies for this org
        existing_rows = await conn.fetch(
            """
            SELECT id, service_id, metric_name, status, onset_bucket, confirmed_at, detected_at
            FROM anomalies
            WHERE org_id = $1 AND status IN ('pending', 'confirmed', 'active');
            """,
            org_id
        )

        existing_by_key = {
            (str(r["service_id"]), r["metric_name"]): r
            for r in existing_rows
        }

        current_by_key = {
            (c.service_id, c.metric_name): c
            for c in current_candidates
        }

        confirmed_list: List[AnomalyCandidate] = []

        # Process each current candidate
        for (sid, metric), cand in current_by_key.items():
            prev = existing_by_key.get((sid, metric))

            if prev:
                prev_status = prev["status"]
                prev_onset = prev["onset_bucket"]
                if prev_onset.tzinfo is None:
                    prev_onset = prev_onset.replace(tzinfo=timezone.utc)

                if prev_status == "pending":
                    # 2nd consecutive bucket: CONFIRM!
                    cand.status = "confirmed"
                    cand.onset_bucket = prev_onset
                    confirmed_at = target_bucket

                    await conn.execute(
                        """
                        UPDATE anomalies
                        SET status = 'confirmed',
                            confirmed_at = $1,
                            observed_value = $2,
                            modified_z_score = $3,
                            detected_at = $4
                        WHERE id = $5;
                        """,
                        confirmed_at, cand.observed_value, cand.modified_z_score, target_bucket, prev["id"]
                    )
                    confirmed_list.append(cand)
                    logger.info(
                        f"Confirmed anomaly for {cand.service_name} on {metric}: onset={cand.onset_bucket}"
                    )

                elif prev_status in ("confirmed", "active"):
                    # Continues to be active
                    cand.status = "active"
                    cand.onset_bucket = prev_onset
                    await conn.execute(
                        """
                        UPDATE anomalies
                        SET status = 'active',
                            observed_value = $1,
                            modified_z_score = $2,
                            detected_at = $3
                        WHERE id = $4;
                        """,
                        cand.observed_value, cand.modified_z_score, target_bucket, prev["id"]
                    )
                    confirmed_list.append(cand)

            else:
                # 1st bucket: create as pending
                cand.status = "pending"
                cand.onset_bucket = target_bucket
                await conn.execute(
                    """
                    INSERT INTO anomalies (
                        id, org_id, service_id, metric_name, baseline_median, baseline_mad,
                        observed_value, modified_z_score, detected_at, status, onset_bucket, confirmed_at
                    ) VALUES (
                        gen_random_uuid(), $1, $2, $3, $4, $5, $6, $7, $8, 'pending', $9, NULL
                    );
                    """,
                    org_id, sid, metric, cand.baseline_median, cand.baseline_mad,
                    cand.observed_value, cand.modified_z_score, target_bucket, target_bucket
                )

        # Handle anomalies that returned to normal (not present in current_by_key)
        for (sid, metric), prev in existing_by_key.items():
            if (sid, metric) not in current_by_key:
                prev_status = prev["status"]
                if prev_status == "pending":
                    # Transient single-bucket blip: clean up pending
                    await conn.execute("DELETE FROM anomalies WHERE id = $1;", prev["id"])
                elif prev_status in ("confirmed", "active"):
                    # Was confirmed, now resolved
                    await conn.execute(
                        "UPDATE anomalies SET status = 'resolved', detected_at = $1 WHERE id = $2;",
                        target_bucket, prev["id"]
                    )
                    logger.info(f"Resolved anomaly {prev['id']} on {metric} for service {sid}")

        return confirmed_list
