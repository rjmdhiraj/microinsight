import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Dict, List, Set, Tuple, Optional, Any
import asyncpg
import clickhouse_connect

logger = logging.getLogger("microinsight.ai_engine.rca")


class EvidenceTier(str, Enum):
    observed_fact = "observed_fact"
    correlated_evidence = "correlated_evidence"
    inferred_hypothesis = "inferred_hypothesis"
    suggested_remediation = "suggested_remediation"


class EvidenceSource(str, Enum):
    metric = "metric"
    log = "log"
    trace = "trace"
    graph = "graph"
    deployment = "deployment"


@dataclass
class EvidenceRecord:
    evidence_type: str
    source: str
    title: str
    description: str
    payload_reference: Dict[str, Any]
    snippet: Optional[str] = None
    reference_id: Optional[str] = None
    observed_at: Optional[datetime] = None


@dataclass
class RCACandidate:
    service_name: str
    service_id: Optional[str]
    confidence: float
    confidence_label: str
    confidence_breakdown: Dict[str, float]
    weights_used: Dict[str, float]
    explanation: str
    is_conclusive: bool
    is_caller_originated: bool
    deg_out_affected: int
    is_terminal_sink: bool
    onset_bucket: datetime
    modified_z_score: float
    is_external_traffic_surge: bool = False
    evidence: List[EvidenceRecord] = field(default_factory=list)


@dataclass
class RCADiagnosis:
    org_id: str
    root_cause_service: str
    root_cause_service_id: Optional[str]
    confidence: float
    confidence_label: str
    is_conclusive: bool
    affected_services: List[str]
    ranked_candidates: List[RCACandidate]
    evidence: List[EvidenceRecord]
    supporting_logs: List[Dict[str, Any]]
    relevant_traces: List[str]
    summary: str
    hypothesis: str
    recommendations: List[str]
    incident_id: Optional[str] = None
    evidence_counts: Dict[str, int] = field(default_factory=dict)


def is_inferred_node(name: str) -> bool:
    """Detects whether a node name represents an inferred uninstrumented node."""
    lower = name.lower()
    return (
        ":" in name
        or lower.startswith(("redis", "postgres", "mysql", "clickhouse", "mongodb", "http://", "https://"))
        or lower == "external-endpoint"
        or "." in name
    )


class RCAEngine:
    """
    Explainable, deterministic Root Cause Analysis Engine (v1).
    - Traverses dependency graph callee-first over affected set S_affected
    - Computes deterministic heuristic confidence score (NOT a probability)
    - Renormalizes weights when logs are absent
    - Disambiguates caller-originated failures (HTTP 4xx vs 5xx, caller volume surge)
    - Generates multi-tiered evidence referencing non-fabricated, retrievable trace and log IDs
    - Deduplicates and groups connected incidents within a 10-minute sliding window
    """

    DEFAULT_W_TOPO = 0.35
    DEFAULT_W_TEMP = 0.25
    DEFAULT_W_LOGS = 0.25
    DEFAULT_W_DEV = 0.15

    CONFIDENCE_HIGH_THRESHOLD = 0.65
    CONFIDENCE_MODERATE_THRESHOLD = 0.40

    def __init__(self, ch_client: Optional[clickhouse_connect.driver.Client] = None):
        self.ch_client = ch_client

    async def analyze_anomalies(
        self,
        conn: asyncpg.Connection,
        ch_client: clickhouse_connect.driver.Client,
        org_id: str,
        confirmed_anomalies: List[Any],
        target_bucket: datetime,
    ) -> Optional[RCADiagnosis]:
        """
        Main entry point invoked by ARQ worker when anomalies confirm:
        1. Builds affected set and dependency subgraphs
        2. Ranks candidate root causes with heuristic confidence formula
        3. Generates real, retrievable evidence
        4. Groups and persists into incidents, incident_anomalies, and incident_evidence
        """
        if not confirmed_anomalies:
            return None

        self.ch_client = ch_client

        # Window boundaries: [t_bucket - 15m, t_bucket + 5m]
        window_start = target_bucket - timedelta(minutes=15)
        window_end = target_bucket + timedelta(minutes=5)

        # 1. Build affected set and topological graph
        affected_set, onsets, z_scores, anomaly_ids, service_ids, full_graph, affected_graph, throughput_surges = (
            await self._build_affected_graph(conn, ch_client, org_id, confirmed_anomalies, window_start, window_end)
        )

        if not affected_set:
            return None

        # 2. Check for caller-originated failure patterns
        caller_originated_flags = await self._detect_caller_originated_failures(
            ch_client, org_id, affected_set, full_graph, window_start, window_end, z_scores, throughput_surges
        )

        # 3. Evaluate each candidate in the affected set
        ranked_candidates = await self._rank_candidates(
            ch_client,
            org_id,
            affected_set,
            onsets,
            z_scores,
            service_ids,
            full_graph,
            affected_graph,
            caller_originated_flags,
            window_start,
            window_end,
            throughput_surges,
        )

        if not ranked_candidates:
            return None

        top_candidate = ranked_candidates[0]

        # 4. Generate multi-tiered evidence
        evidence_list, supporting_logs, relevant_traces, evidence_counts = await self._generate_evidence(
            ch_client,
            org_id,
            top_candidate,
            ranked_candidates,
            affected_graph,
            window_start,
            window_end,
            conn=conn,
            affected_set=affected_set,
        )

        # 5. Build Diagnosis Object
        summary = self._generate_summary(top_candidate, affected_set)
        hypothesis = top_candidate.explanation
        recommendations = self._generate_recommendations(top_candidate, ch_client, org_id, window_start, window_end)

        if top_candidate.is_external_traffic_surge:
            summary = f"External traffic surge detected on '{top_candidate.service_name}'. Ingress point experienced request surge with no upstream callers."

        diagnosis = RCADiagnosis(
            org_id=org_id,
            root_cause_service=top_candidate.service_name,
            root_cause_service_id=top_candidate.service_id,
            confidence=top_candidate.confidence,
            confidence_label=top_candidate.confidence_label,
            is_conclusive=top_candidate.is_conclusive,
            affected_services=sorted(list(affected_set)),
            ranked_candidates=ranked_candidates,
            evidence=evidence_list,
            supporting_logs=supporting_logs,
            relevant_traces=relevant_traces,
            summary=summary,
            hypothesis=hypothesis,
            recommendations=recommendations,
            evidence_counts=evidence_counts,
        )

        # 6. Group and persist incident in PostgreSQL
        incident_id = await self._persist_or_group_incident(
            conn, org_id, diagnosis, anomaly_ids, target_bucket
        )
        diagnosis.incident_id = str(incident_id)

        return diagnosis

    async def _build_affected_graph(
        self,
        conn: asyncpg.Connection,
        ch_client: clickhouse_connect.driver.Client,
        org_id: str,
        anchor_anomalies: List[Any],
        window_start: datetime,
        window_end: datetime,
    ) -> Tuple[
        Set[str],
        Dict[str, datetime],
        Dict[str, float],
        Dict[str, List[str]],
        Dict[str, str],
        Dict[str, Set[str]],
        Dict[str, Set[str]],
        Dict[str, bool],
    ]:
        """
        Extracts active/confirmed anomalies and dependency edges to build:
        - S_affected: Connected anomalous services within window
        - onsets: Earliest onset bucket per service
        - z_scores: Max absolute modified Z-score per service
        - full_graph: Full directed adjacency caller -> callees
        - affected_graph: Induced subgraph G[S_affected]
        - throughput_surges: Services manifesting request throughput spikes
        """
        # Fetch active or confirmed anomalies from PostgreSQL within window
        rows = await conn.fetch(
            """
            SELECT a.id, a.service_id, s.name AS service_name, a.metric_name,
                   a.onset_bucket, a.modified_z_score, a.status
            FROM anomalies a
            JOIN services s ON s.id = a.service_id
            WHERE a.org_id = $1
              AND a.status IN ('confirmed', 'active')
              AND a.onset_bucket >= $2
              AND a.onset_bucket <= $3;
            """,
            org_id,
            window_start,
            window_end,
        )

        anomalous_services: Set[str] = set()
        onsets: Dict[str, datetime] = {}
        z_scores: Dict[str, float] = {}
        anomaly_ids: Dict[str, List[str]] = {}
        service_ids: Dict[str, str] = {}
        throughput_surges: Dict[str, bool] = {}

        for r in rows:
            sname = r["service_name"]
            anomalous_services.add(sname)
            service_ids[sname] = str(r["service_id"])
            anomaly_ids.setdefault(sname, []).append(str(r["id"]))

            onset = r["onset_bucket"]
            if onset.tzinfo is None:
                onset = onset.replace(tzinfo=timezone.utc)
            if sname not in onsets or onset < onsets[sname]:
                onsets[sname] = onset

            z = abs(float(r["modified_z_score"]))
            if sname not in z_scores or z > z_scores[sname]:
                z_scores[sname] = z

            if r["metric_name"] in ("throughput_rps", "throughput") and z > 3.5:
                throughput_surges[sname] = True

        # Include anchor anomalies passed directly
        for a in anchor_anomalies:
            sname = getattr(a, "service_name", None)
            if sname:
                anomalous_services.add(sname)
                sid = getattr(a, "service_id", None)
                if sid:
                    service_ids[sname] = str(sid)
                onset = getattr(a, "onset_bucket", window_start)
                if onset.tzinfo is None:
                    onset = onset.replace(tzinfo=timezone.utc)
                if sname not in onsets or onset < onsets[sname]:
                    onsets[sname] = onset
                z = abs(float(getattr(a, "modified_z_score", 3.5)))
                if sname not in z_scores or z > z_scores[sname]:
                    z_scores[sname] = z
                mname = getattr(a, "metric_name", "")
                if mname in ("throughput_rps", "throughput") and z > 3.5:
                    throughput_surges[sname] = True

        # Fetch dependency edges from ClickHouse
        dep_query = """
        SELECT caller_service, callee_service
        FROM service_dependencies_windowed FINAL
        WHERE org_id = %(org_id)s
          AND window_start >= %(start_time)s
          AND window_start <= %(end_time)s
        GROUP BY caller_service, callee_service;
        """
        dep_result = ch_client.query(
            dep_query,
            parameters={
                "org_id": org_id,
                "start_time": window_start.strftime("%Y-%m-%d %H:%M:%S"),
                "end_time": window_end.strftime("%Y-%m-%d %H:%M:%S"),
            },
        )

        full_graph: Dict[str, Set[str]] = {}
        undirected_adj: Dict[str, Set[str]] = {}

        for row in dep_result.result_rows:
            caller = row[0]
            callee = row[1]
            full_graph.setdefault(caller, set()).add(callee)
            undirected_adj.setdefault(caller, set()).add(callee)
            undirected_adj.setdefault(callee, set()).add(caller)

        # Determine connected component containing the anchor anomalies
        anchor_names = {getattr(a, "service_name", "") for a in anchor_anomalies if getattr(a, "service_name", "")}
        if not anchor_names:
            anchor_names = anomalous_services

        affected_set: Set[str] = set()
        for anchor in anchor_names:
            if anchor not in anomalous_services:
                continue
            # BFS on undirected graph restricted to reachable anomalous nodes
            queue = [anchor]
            visited = {anchor}
            while queue:
                curr = queue.pop(0)
                affected_set.add(curr)
                for neighbor in undirected_adj.get(curr, set()):
                    if neighbor in anomalous_services and neighbor not in visited:
                        visited.add(neighbor)
                        queue.append(neighbor)

        # Build induced subgraph G[S_affected]
        affected_graph: Dict[str, Set[str]] = {}
        for node in affected_set:
            outgoing = full_graph.get(node, set())
            affected_graph[node] = {c for c in outgoing if c in affected_set}

        return affected_set, onsets, z_scores, anomaly_ids, service_ids, full_graph, affected_graph, throughput_surges

    async def _detect_caller_originated_failures(
        self,
        ch_client: clickhouse_connect.driver.Client,
        org_id: str,
        affected_set: Set[str],
        full_graph: Dict[str, Set[str]],
        window_start: datetime,
        window_end: datetime,
        z_scores: Dict[str, float],
        throughput_surges: Optional[Dict[str, bool]] = None,
    ) -> Dict[str, bool]:
        """
        Checks for caller-originated failures across affected services:
        1. 4xx vs 5xx: If callee error spans are dominated by HTTP 4xx, blame caller.
        2. Caller Throughput Spike: If caller experienced a flood (Z > 3.5), caller is blamed.
        Returns a dict mapping candidate_service -> is_caller_originated (bool).
        """
        flags: Dict[str, bool] = {s: False for s in affected_set}

        # Query HTTP status codes for callee services
        query = """
        SELECT
            service_name,
            countIf(startsWith(attributes['http.status_code'], '4') OR startsWith(attributes['http.response.status_code'], '4')) AS count_4xx,
            countIf(status_code = 'ERROR') AS count_total_errors
        FROM otel_spans
        WHERE org_id = %(org_id)s
          AND service_name IN %(services)s
          AND start_time >= %(start_time)s
          AND start_time <= %(end_time)s
          AND span_kind = 'SERVER'
        GROUP BY service_name;
        """
        services_list = list(affected_set)
        if not services_list:
            return flags

        res = ch_client.query(
            query,
            parameters={
                "org_id": org_id,
                "services": tuple(services_list),
                "start_time": window_start.strftime("%Y-%m-%d %H:%M:%S"),
                "end_time": window_end.strftime("%Y-%m-%d %H:%M:%S"),
            },
        )

        for row in res.result_rows:
            sname = row[0]
            c_4xx = row[1]
            c_tot = row[2]
            if c_tot > 0 and (c_4xx / c_tot) > 0.50:
                flags[sname] = True
                logger.info(f"Caller-originated failure detected on {sname}: {c_4xx}/{c_tot} errors are HTTP 4xx")

        # Check caller request volume surges (only when caller manifested a request throughput surge)
        for caller, callees in full_graph.items():
            is_surge = (
                throughput_surges.get(caller, False)
                if throughput_surges is not None
                else (z_scores.get(caller, 0) > 3.5)
            )
            if caller in affected_set and is_surge:
                # If caller surged throughput, downstream callees may be victims of flood
                for callee in callees:
                    if callee in affected_set:
                        flags[callee] = True
                        logger.info(f"Caller flood detected: {caller} surged throughput; flooded {callee}")

        return flags

    async def _rank_candidates(
        self,
        ch_client: clickhouse_connect.driver.Client,
        org_id: str,
        affected_set: Set[str],
        onsets: Dict[str, datetime],
        z_scores: Dict[str, float],
        service_ids: Dict[str, str],
        full_graph: Dict[str, Set[str]],
        affected_graph: Dict[str, Set[str]],
        caller_originated_flags: Dict[str, bool],
        window_start: datetime,
        window_end: datetime,
        throughput_surges: Optional[Dict[str, bool]] = None,
    ) -> List[RCACandidate]:
        """
        Ranks each candidate in S_affected using the deterministic Heuristic Confidence Formula.
        """
        candidates: List[RCACandidate] = []

        for cand in affected_set:
            # 1. C_topo: Topological Isolation
            deg_out_aff = len(affected_graph.get(cand, set()))
            is_term = is_inferred_node(cand) or len(full_graph.get(cand, set())) == 0

            if deg_out_aff == 0:
                c_topo = 1.0 if is_term else 0.7
            else:
                c_topo = 0.2

            # If candidate is an upstream caller that flooded a downstream callee, it is the root cause source
            callees = full_graph.get(cand, set())
            is_flood_source = any(caller_originated_flags.get(c, False) for c in callees)
            if is_flood_source:
                c_topo = 1.0  # Caller is the origin of the traffic flood

            # 2. C_temp: Temporal Precedence in 1-Minute Buckets
            peers = affected_set - {cand}
            has_peers = len(peers) > 0
            if not has_peers:
                # Empty-Set Case: Candidate is the sole anomalous service
                c_temp = 1.0
                delta_b = 0
            else:
                min_peer_onset = min(onsets[p] for p in peers)
                cand_onset = onsets[cand]
                delta_sec = (cand_onset - min_peer_onset).total_seconds()
                delta_b = int(round(delta_sec / 60.0))

                if delta_b < 0:
                    c_temp = 1.0  # strictly preceded all peers
                elif delta_b == 0:
                    c_temp = 0.6  # simultaneous onset in same bucket
                else:
                    c_temp = max(0.1, 0.5 - 0.2 * delta_b)  # onset lagged behind

            # 3. C_dev: Anomaly Severity Magnitude
            m_i = z_scores.get(cand, 3.5)
            c_dev = min(1.0, max(0.0, (m_i - 3.5) / 6.5))

            # 4. C_logs: Error Log Correlation & Weight Renormalization
            log_metrics = self._query_log_metrics(ch_client, org_id, cand, window_start, window_end)
            has_logs = log_metrics["total_logs"] > 0

            if not has_logs:
                # Renormalize weights when logs are absent (rounded to 4 decimals for exact reproduction)
                w_logs = 0.0
                c_logs = 0.0
                w_topo = 0.4667
                w_temp = 0.3333
                w_dev = 0.2000
            else:
                w_topo = self.DEFAULT_W_TOPO
                w_temp = self.DEFAULT_W_TEMP
                w_logs = self.DEFAULT_W_LOGS
                w_dev = self.DEFAULT_W_DEV
                c_logs = min(1.0, log_metrics["error_logs"] / max(1, log_metrics["error_spans"]))

            c_topo = round(c_topo, 4)
            c_temp = round(c_temp, 4)
            c_logs = round(c_logs, 4)
            c_dev = round(c_dev, 4)

            # Compute Heuristic Confidence Score C using exact stored weights
            c_raw = (w_topo * c_topo) + (w_temp * c_temp) + (w_logs * c_logs) + (w_dev * c_dev)
            c_score = round(min(1.0, max(0.0, c_raw)), 4)

            # Check for External Traffic Surge:
            # If candidate shows its own throughput surge and has no upstream caller edges in full_graph:
            has_no_upstream = not any(cand in callees for caller, callees in full_graph.items() if caller != cand)
            is_surge = bool(throughput_surges and throughput_surges.get(cand, False))
            is_external_surge = is_surge and has_no_upstream

            # Apply Caller-Originated Failure Mitigation
            is_caller_orig = caller_originated_flags.get(cand, False)
            if is_caller_orig:
                # Cap confidence below 0.40 yielding "Further investigation required"
                c_score = min(c_score, 0.25)

            # Determine Confidence Classification Tier and apply External Traffic Surge capping (< 0.65)
            if is_external_surge:
                c_score = min(c_score, 0.60)
                conf_label = "external traffic surge"
                is_conclusive = True
            elif c_score >= self.CONFIDENCE_HIGH_THRESHOLD:
                conf_label = "High Confidence"
                is_conclusive = True
            elif c_score >= self.CONFIDENCE_MODERATE_THRESHOLD:
                conf_label = "Moderate Confidence"
                is_conclusive = True
            else:
                conf_label = "Further investigation required"
                is_conclusive = False

            # Build explainable reasoning chain
            explanation = self._build_candidate_explanation(
                cand, c_score, conf_label, c_topo, c_temp, c_logs, c_dev,
                has_logs, deg_out_aff, is_term, has_peers, delta_b, is_caller_orig,
                is_external_surge=is_external_surge,
            )

            weights_used = {
                "w_topo": round(w_topo, 4),
                "w_temp": round(w_temp, 4),
                "w_logs": round(w_logs, 4),
                "w_dev": round(w_dev, 4),
            }
            breakdown = {
                "c_topo": round(c_topo, 4),
                "c_temp": round(c_temp, 4),
                "c_logs": round(c_logs, 4),
                "c_dev": round(c_dev, 4),
            }

            candidates.append(
                RCACandidate(
                    service_name=cand,
                    service_id=service_ids.get(cand),
                    confidence=c_score,
                    confidence_label=conf_label,
                    confidence_breakdown=breakdown,
                    weights_used=weights_used,
                    explanation=explanation,
                    is_conclusive=is_conclusive,
                    is_caller_originated=is_caller_orig,
                    deg_out_affected=deg_out_aff,
                    is_terminal_sink=is_term,
                    onset_bucket=onsets[cand],
                    modified_z_score=m_i,
                    is_external_traffic_surge=is_external_surge,
                )
            )

        # Sort candidates descending by confidence score (callee-first ranking)
        candidates.sort(key=lambda x: x.confidence, reverse=True)
        return candidates

    def _query_log_metrics(
        self,
        ch_client: clickhouse_connect.driver.Client,
        org_id: str,
        service_name: str,
        window_start: datetime,
        window_end: datetime,
    ) -> Dict[str, int]:
        """Queries ClickHouse for log and span counts for a specific service."""
        try:
            log_q = """
            SELECT
                count() AS total_logs,
                countIf(severity_number >= 17) AS error_logs
            FROM otel_logs
            WHERE org_id = %(org_id)s
              AND service_name = %(service_name)s
              AND timestamp >= %(start_time)s
              AND timestamp <= %(end_time)s;
            """
            lres = ch_client.query(
                log_q,
                parameters={
                    "org_id": org_id,
                    "service_name": service_name,
                    "start_time": window_start.strftime("%Y-%m-%d %H:%M:%S"),
                    "end_time": window_end.strftime("%Y-%m-%d %H:%M:%S"),
                },
            )
            total_logs, error_logs = lres.result_rows[0] if lres.result_rows else (0, 0)

            span_q = """
            SELECT
                countIf(status_code = 'ERROR') AS error_spans
            FROM otel_spans
            WHERE org_id = %(org_id)s
              AND service_name = %(service_name)s
              AND start_time >= %(start_time)s
              AND start_time <= %(end_time)s;
            """
            sres = ch_client.query(
                span_q,
                parameters={
                    "org_id": org_id,
                    "service_name": service_name,
                    "start_time": window_start.strftime("%Y-%m-%d %H:%M:%S"),
                    "end_time": window_end.strftime("%Y-%m-%d %H:%M:%S"),
                },
            )
            error_spans = sres.result_rows[0][0] if sres.result_rows else 0

            return {
                "total_logs": int(total_logs),
                "error_logs": int(error_logs),
                "error_spans": int(error_spans),
            }
        except Exception as e:
            logger.warning(f"Failed querying log metrics for {service_name}: {e}")
            return {"total_logs": 0, "error_logs": 0, "error_spans": 0}

    def _build_candidate_explanation(
        self,
        service_name: str,
        confidence: float,
        confidence_label: str,
        c_topo: float,
        c_temp: float,
        c_logs: float,
        c_dev: float,
        has_logs: bool,
        deg_out_aff: int,
        is_term: bool,
        has_peers: bool,
        delta_b: int,
        is_caller_orig: bool,
        is_external_surge: bool = False,
    ) -> str:
        """Constructs a deterministic, explainable reasoning narrative."""
        reasons = []

        if is_caller_orig:
            reasons.append(
                "Downstream errors are caller-originated (predominantly HTTP 4xx or caller request volume flood). "
                "Confidence capped below 0.40 yielding 'Further investigation required'."
            )
            return " ".join(reasons)

        if is_external_surge:
            reasons.append(
                f"External traffic surge detected: entry service '{service_name}' experienced throughput surge with no upstream callers (confidence capped below 0.65)."
            )

        # Topological isolation explanation
        if deg_out_aff == 0 and is_term:
            reasons.append(
                f"Candidate '{service_name}' is a terminal dependency sink with no downstream callees (C_topo = {c_topo:.2f})."
            )
        elif deg_out_aff == 0:
            reasons.append(
                f"Candidate '{service_name}' has no downstream anomalous callees in the affected subgraph (C_topo = {c_topo:.2f})."
            )
        else:
            reasons.append(
                f"Candidate '{service_name}' calls {deg_out_aff} other anomalous callee(s); failure may originate deeper (C_topo = {c_topo:.2f})."
            )

        # Temporal precedence explanation
        if not has_peers:
            reasons.append(
                f"Candidate '{service_name}' is the sole anomalous service detected in this incident (C_temp = {c_temp:.2f})."
            )
        elif delta_b < 0:
            reasons.append(f"Manifested anomalies {abs(delta_b)} minute(s) before peer services (C_temp = {c_temp:.2f}).")
        elif delta_b == 0:
            reasons.append(f"Anomalies appeared simultaneously across peer services within the same 1-minute bucket (C_temp = {c_temp:.2f}).")
        else:
            reasons.append(f"Anomalies lagged {delta_b} minute(s) behind peer services (C_temp = {c_temp:.2f}).")

        # Log correlation explanation
        if not has_logs:
            reasons.append(
                "Telemetry logs absent for this service; confidence weights renormalized across topology, timing, and severity."
            )
        else:
            reasons.append(f"Correlated error log to span ratio evaluated at C_logs = {c_logs:.2f}.")

        reasons.append(f"Anomaly severity magnitude C_dev = {c_dev:.2f}.")
        reasons.append(f"Overall heuristic confidence score C = {confidence:.2f} ({confidence_label}).")
        return " ".join(reasons)

    async def _generate_evidence(
        self,
        ch_client: clickhouse_connect.driver.Client,
        org_id: str,
        top_candidate: RCACandidate,
        ranked_candidates: List[RCACandidate],
        affected_graph: Dict[str, Set[str]],
        window_start: datetime,
        window_end: datetime,
        conn: Optional[asyncpg.Connection] = None,
        affected_set: Optional[Set[str]] = None,
    ) -> Tuple[List[EvidenceRecord], List[Dict[str, Any]], List[str], Dict[str, int]]:
        """
        Generates structured multi-tiered evidence containing real, retrievable ClickHouse trace IDs and logs:
        - Tier 1: Observed Facts
        - Tier 2: Correlated Evidence
        - Tier 3: Inferred Hypothesis (Rule-Based Inference)
        - Tier 4: Suggested Remediation
        """
        evidence: List[EvidenceRecord] = []
        supporting_logs: List[Dict[str, Any]] = []
        relevant_traces: List[str] = []

        now_utc = datetime.now(timezone.utc)
        target_service = top_candidate.service_name

        # 1. Fetch Exemplar Error Traces from ClickHouse
        trace_q = """
        SELECT trace_id, span_id, span_name, status_code, status_message, duration_ns, start_time
        FROM otel_spans
        WHERE org_id = %(org_id)s
          AND service_name = %(service_name)s
          AND start_time >= %(start_time)s
          AND start_time <= %(end_time)s
          AND status_code = 'ERROR'
        ORDER BY start_time DESC
        LIMIT 5;
        """
        trace_res = ch_client.query(
            trace_q,
            parameters={
                "org_id": org_id,
                "service_name": target_service,
                "start_time": window_start.strftime("%Y-%m-%d %H:%M:%S"),
                "end_time": window_end.strftime("%Y-%m-%d %H:%M:%S"),
            },
        )

        # Fallback to any recent span if no error spans found (guarantee retrievability)
        if not trace_res.result_rows:
            fallback_q = """
            SELECT trace_id, span_id, span_name, status_code, status_message, duration_ns, start_time
            FROM otel_spans
            WHERE org_id = %(org_id)s
              AND service_name = %(service_name)s
              AND start_time >= %(start_time)s
              AND start_time <= %(end_time)s
            ORDER BY start_time DESC
            LIMIT 3;
            """
            trace_res = ch_client.query(
                fallback_q,
                parameters={
                    "org_id": org_id,
                    "service_name": target_service,
                    "start_time": window_start.strftime("%Y-%m-%d %H:%M:%S"),
                    "end_time": window_end.strftime("%Y-%m-%d %H:%M:%S"),
                },
            )

        for row in trace_res.result_rows:
            tid, sid, sname, scode, smsg, dur, stime = row
            relevant_traces.append(tid)
            dur_ms = round(dur / 1_000_000.0, 2)
            evidence.append(
                EvidenceRecord(
                    evidence_type=EvidenceTier.observed_fact.value,
                    source=EvidenceSource.trace.value,
                    title=f"Error Span on {target_service}:{sname}",
                    description=f"Span '{sname}' failed with status '{scode}' ({smsg or 'error'}) taking {dur_ms}ms.",
                    payload_reference={
                        "trace_id": tid,
                        "span_id": sid,
                        "duration_ms": dur_ms,
                        "service": target_service,
                    },
                    snippet=f"trace_id={tid} span_id={sid} status={scode}",
                    reference_id=tid,
                    observed_at=stime if isinstance(stime, datetime) else now_utc,
                )
            )

        # 2. Fetch Supporting Error Logs from ClickHouse
        log_q = """
        SELECT timestamp, trace_id, span_id, severity_text, body
        FROM otel_logs
        WHERE org_id = %(org_id)s
          AND service_name = %(service_name)s
          AND timestamp >= %(start_time)s
          AND timestamp <= %(end_time)s
          AND severity_number >= 17
        ORDER BY timestamp DESC
        LIMIT 5;
        """
        log_res = ch_client.query(
            log_q,
            parameters={
                "org_id": org_id,
                "service_name": target_service,
                "start_time": window_start.strftime("%Y-%m-%d %H:%M:%S"),
                "end_time": window_end.strftime("%Y-%m-%d %H:%M:%S"),
            },
        )

        for row in log_res.result_rows:
            ltime, ltid, lsid, lsev, lbody = row
            log_item = {
                "timestamp": ltime.isoformat() if isinstance(ltime, datetime) else str(ltime),
                "severity": lsev or "ERROR",
                "body": str(lbody)[:500],
                "trace_id": ltid or "",
            }
            supporting_logs.append(log_item)
            evidence.append(
                EvidenceRecord(
                    evidence_type=EvidenceTier.observed_fact.value,
                    source=EvidenceSource.log.value,
                    title=f"{lsev or 'ERROR'} Log Recorded on {target_service}",
                    description=str(lbody)[:300],
                    payload_reference={
                        "service": target_service,
                        "timestamp": log_item["timestamp"],
                        "trace_id": ltid,
                        "span_id": lsid,
                    },
                    snippet=str(lbody)[:150],
                    reference_id=ltid or target_service,
                    observed_at=ltime if isinstance(ltime, datetime) else now_utc,
                )
            )

        # 3. Add Metric Observed Facts
        for cand in ranked_candidates:
            evidence.append(
                EvidenceRecord(
                    evidence_type=EvidenceTier.observed_fact.value,
                    source=EvidenceSource.metric.value,
                    title=f"Statistical Anomaly on {cand.service_name}",
                    description=f"Service '{cand.service_name}' exceeded anomaly detection threshold with Modified Z-Score = {cand.modified_z_score:.2f} at {cand.onset_bucket.isoformat()}.",
                    payload_reference={
                        "service": cand.service_name,
                        "modified_z_score": cand.modified_z_score,
                        "onset_bucket": cand.onset_bucket.isoformat(),
                    },
                    reference_id=cand.service_name,
                    observed_at=cand.onset_bucket,
                )
            )

        # 4. Add Correlated Evidence (Propagation along Edges)
        for caller, callees in affected_graph.items():
            for callee in callees:
                evidence.append(
                    EvidenceRecord(
                        evidence_type=EvidenceTier.correlated_evidence.value,
                        source=EvidenceSource.graph.value,
                        title=f"Propagation Edge: {caller} -> {callee}",
                        description=f"Failure propagated upstream along dependency edge from callee '{callee}' to caller '{caller}'.",
                        payload_reference={"caller": caller, "callee": callee},
                        reference_id=f"{caller}->{callee}",
                        observed_at=top_candidate.onset_bucket,
                    )
                )

        # 4b. Add Correlated Evidence (Recent Deployments within 15 minutes before onset)
        if conn is not None:
            services_to_search = list(affected_set) if affected_set else [target_service]
            onset = top_candidate.onset_bucket
            dep_start = onset - timedelta(minutes=15)
            dep_end = onset
            try:
                org_uuid = uuid.UUID(org_id) if isinstance(org_id, str) else org_id
                await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_uuid))
                dep_rows = await conn.fetch(
                    """
                    SELECT id, service_name, version, deployed_by, deployed_at, metadata
                    FROM deployments
                    WHERE org_id = $1
                      AND service_name = ANY($2)
                      AND deployed_at >= $3
                      AND deployed_at <= $4
                    ORDER BY deployed_at DESC
                    LIMIT 5;
                    """,
                    org_uuid,
                    services_to_search,
                    dep_start,
                    dep_end,
                )
                for dep in dep_rows:
                    d_id = str(dep["id"])
                    s_name = dep["service_name"]
                    ver = dep["version"]
                    deployer = dep["deployed_by"] or "unknown"
                    dep_time = dep["deployed_at"]
                    meta = dep["metadata"]
                    meta_dict = json.loads(meta) if isinstance(meta, str) else (meta or {})
                    evidence.append(
                        EvidenceRecord(
                            evidence_type=EvidenceTier.correlated_evidence.value,
                            source=EvidenceSource.deployment.value,
                            title=f"Recent Deployment: {s_name} ({ver})",
                            description=(
                                f"Service '{s_name}' was deployed to version '{ver}' by {deployer} at "
                                f"{dep_time.isoformat()} (within 15m prior to anomaly onset {onset.isoformat()})."
                            ),
                            payload_reference={
                                "deployment_id": d_id,
                                "service_name": s_name,
                                "version": ver,
                                "deployed_by": deployer,
                                "deployed_at": dep_time.isoformat() if hasattr(dep_time, "isoformat") else str(dep_time),
                                "metadata": meta_dict,
                            },
                            snippet=f"deployment_id={d_id} service={s_name} version={ver}",
                            reference_id=d_id,
                            observed_at=dep_time if isinstance(dep_time, datetime) else now_utc,
                        )
                    )
            except Exception as e:
                logger.warning(f"Failed to query deployment events for RCA correlation: {e}")

        # 5. Add Rule-Based Inference (Inferred Hypothesis)
        evidence.append(
            EvidenceRecord(
                evidence_type=EvidenceTier.inferred_hypothesis.value,
                source=EvidenceSource.graph.value,
                title=f"RCA Hypothesis: {top_candidate.service_name}",
                description=top_candidate.explanation,
                payload_reference={
                    "candidate_service": top_candidate.service_name,
                    "confidence": top_candidate.confidence,
                    "confidence_label": top_candidate.confidence_label,
                    "confidence_breakdown": top_candidate.confidence_breakdown,
                    "weights": top_candidate.weights_used,
                },
                reference_id=top_candidate.service_name,
                observed_at=top_candidate.onset_bucket,
            )
        )

        # 6. Add Suggested Remediation
        remediations = self._generate_recommendations(top_candidate, ch_client, org_id, window_start, window_end)
        for idx, rec in enumerate(remediations, 1):
            evidence.append(
                EvidenceRecord(
                    evidence_type=EvidenceTier.suggested_remediation.value,
                    source=EvidenceSource.graph.value,
                    title=f"Remediation Action {idx}",
                    description=rec,
                    payload_reference={"action_index": idx, "service": top_candidate.service_name},
                    reference_id=f"remediation-{idx}",
                    observed_at=now_utc,
                )
            )

        # Cap evidence records to 5 per type and track counts
        MAX_EVIDENCE_PER_TYPE = 5
        evidence_counts: Dict[str, int] = {}
        capped_evidence: List[EvidenceRecord] = []
        by_type: Dict[str, List[EvidenceRecord]] = {}
        for ev in evidence:
            by_type.setdefault(ev.evidence_type, []).append(ev)

        for etype, items in by_type.items():
            evidence_counts[f"{etype}_total"] = len(items)
            capped = items[:MAX_EVIDENCE_PER_TYPE]
            evidence_counts[f"{etype}_stored"] = len(capped)
            capped_evidence.extend(capped)

        evidence_counts["total_observed"] = len(evidence)
        evidence_counts["total_stored"] = len(capped_evidence)

        return capped_evidence, supporting_logs, relevant_traces, evidence_counts

    def _generate_summary(self, top_candidate: RCACandidate, affected_set: Set[str]) -> str:
        cascade_count = len(affected_set) - 1
        if cascade_count > 0:
            return (
                f"Root cause identified as '{top_candidate.service_name}' with {top_candidate.confidence_label.lower()} "
                f"(score {top_candidate.confidence:.2f}), causing cascading failures across {cascade_count} downstream service(s)."
            )
        return (
            f"Isolated incident detected on '{top_candidate.service_name}' with {top_candidate.confidence_label.lower()} "
            f"(score {top_candidate.confidence:.2f})."
        )

    def _generate_recommendations(
        self,
        top_candidate: RCACandidate,
        ch_client: clickhouse_connect.driver.Client,
        org_id: str,
        window_start: datetime,
        window_end: datetime,
    ) -> List[str]:
        """Produces concrete, actionable remediation steps."""
        sname = top_candidate.service_name
        recs = []

        if is_inferred_node(sname):
            recs.append(f"Inspect connection pool limits, active queries, and lock contention on database/resource '{sname}'.")
            recs.append("Verify network connectivity and latency to external endpoints.")
        elif top_candidate.is_caller_originated:
            recs.append("Inspect recent client deployments and API request payloads for malformed 4xx arguments.")
            recs.append("Verify client retry configurations and backoff parameters to prevent downstream request floods.")
        else:
            recs.append(f"Inspect recent error logs and exception stack traces for service '{sname}'.")
            recs.append(f"Check memory utilization and container restart events for service '{sname}'.")
            recs.append(f"If a recent deployment occurred on '{sname}', consider initiating an immediate rollback.")

        return recs

    async def _persist_or_group_incident(
        self,
        conn: asyncpg.Connection,
        org_id: str,
        diagnosis: RCADiagnosis,
        anomaly_ids: Dict[str, List[str]],
        target_bucket: datetime,
    ) -> uuid.UUID:
        """
        Deduplicates across connected services within a 10-minute sliding window:
        - If an active incident contains a connected anomalous service updated within 10m:
          updates the incident and links new anomalies.
        - Otherwise, creates a new incident.
        """
        window_10m = target_bucket - timedelta(minutes=10)

        # Search for incident for this org within 10 minutes (open, acknowledged, or recently resolved)
        existing_rows = await conn.fetch(
            """
            SELECT i.id, i.started_at, i.status, i.confidence_score, i.title,
                   array_agg(DISTINCT ia.service_id) AS service_ids
            FROM incidents i
            LEFT JOIN incident_anomalies ia ON ia.incident_id = i.id
            WHERE i.org_id = $1
              AND (i.status IN ('open', 'acknowledged') OR (i.status = 'resolved' AND i.resolved_at >= $2))
              AND i.updated_at >= $2
            GROUP BY i.id, i.started_at, i.status, i.confidence_score, i.title;
            """,
            org_id,
            window_10m,
        )

        matched_incident_id: Optional[uuid.UUID] = None
        matched_status: Optional[str] = None
        current_service_ids = {
            diagnosis.root_cause_service_id
        } | {
            cand.service_id for cand in diagnosis.ranked_candidates if cand.service_id
        }
        current_service_ids.discard(None)

        for row in existing_rows:
            inc_sids = set(str(s) for s in (row["service_ids"] or []) if s is not None)
            # If any service overlaps, group into this incident
            if inc_sids.intersection(current_service_ids):
                matched_incident_id = row["id"]
                matched_status = row["status"]
                break

        now_utc = datetime.now(timezone.utc)
        severity = "critical" if len(diagnosis.affected_services) > 1 or diagnosis.confidence >= 0.65 else "medium"

        top_cand = diagnosis.ranked_candidates[0] if diagnosis.ranked_candidates else None
        inferred_payload = json.dumps({
            "explanation": diagnosis.hypothesis,
            "confidence_breakdown": top_cand.confidence_breakdown if top_cand else {},
            "weights": top_cand.weights_used if top_cand else {},
            "confidence": diagnosis.confidence,
            "evidence_counts": diagnosis.evidence_counts,
        })

        if matched_incident_id:
            incident_id = matched_incident_id
            if matched_status == "resolved":
                # Reopen recently resolved incident and regroup
                await conn.execute(
                    """
                    UPDATE incidents
                    SET status = 'open',
                        resolved_at = NULL,
                        confidence_score = $1,
                        summary = $2,
                        hypothesis = $3,
                        inferred_hypothesis = $4,
                        recommendations = $5,
                        severity = $6,
                        updated_at = $7
                    WHERE id = $8;
                    """,
                    diagnosis.confidence,
                    diagnosis.summary,
                    diagnosis.hypothesis,
                    inferred_payload,
                    json.dumps(diagnosis.recommendations),
                    severity,
                    now_utc,
                    matched_incident_id,
                )
                await conn.execute(
                    """
                    INSERT INTO incident_events (
                        id, org_id, incident_id, event_type, actor_user_id, description, payload, created_at
                    ) VALUES (
                        gen_random_uuid(), $1, $2, 'regrouped', NULL,
                        'Incident reopened and regrouped with new incoming cascade anomalies',
                        $3::jsonb, $4
                    );
                    """,
                    org_id,
                    matched_incident_id,
                    json.dumps({"reopened": True, "anomalies_count": sum(len(v) for v in anomaly_ids.values())}),
                    now_utc
                )
                logger.info(f"Reopened and regrouped into resolved incident {incident_id} (10m window)")
            else:
                # Update existing open/acknowledged incident
                await conn.execute(
                    """
                    UPDATE incidents
                    SET confidence_score = $1,
                        summary = $2,
                        hypothesis = $3,
                        inferred_hypothesis = $4,
                        recommendations = $5,
                        severity = $6,
                        updated_at = $7
                    WHERE id = $8;
                    """,
                    diagnosis.confidence,
                    diagnosis.summary,
                    diagnosis.hypothesis,
                    inferred_payload,
                    json.dumps(diagnosis.recommendations),
                    severity,
                    now_utc,
                    matched_incident_id,
                )
                await conn.execute(
                    """
                    INSERT INTO incident_events (
                        id, org_id, incident_id, event_type, actor_user_id, description, payload, created_at
                    ) VALUES (
                        gen_random_uuid(), $1, $2, 'regrouped', NULL,
                        'Incident regrouped with new cascade anomalies',
                        $3::jsonb, $4
                    );
                    """,
                    org_id,
                    matched_incident_id,
                    json.dumps({"reopened": False, "anomalies_count": sum(len(v) for v in anomaly_ids.values())}),
                    now_utc
                )
                logger.info(f"Grouped anomalies into existing open incident {incident_id} (10m window)")
        else:
            # Create new incident
            title = f"High error rate / latency on {diagnosis.root_cause_service}"
            if len(diagnosis.affected_services) > 1:
                title += f" impacting {len(diagnosis.affected_services)} services"

            root_sid = uuid.UUID(diagnosis.root_cause_service_id) if diagnosis.root_cause_service_id else None

            row = await conn.fetchrow(
                """
                INSERT INTO incidents (
                    id, org_id, service_id, root_service_id, title, status, severity,
                    confidence_score, summary, hypothesis, inferred_hypothesis,
                    recommendations, started_at, created_at, updated_at
                ) VALUES (
                    gen_random_uuid(), $1, $2, $2, $3, 'open', $4,
                    $5, $6, $7, $8, $9, $10, $11, $11
                ) RETURNING id;
                """,
                org_id,
                root_sid,
                title,
                severity,
                diagnosis.confidence,
                diagnosis.summary,
                diagnosis.hypothesis,
                inferred_payload,
                json.dumps(diagnosis.recommendations),
                target_bucket,
                now_utc,
            )
            incident_id = row["id"]

            # Record creation event
            await conn.execute(
                """
                INSERT INTO incident_events (
                    id, org_id, incident_id, event_type, description, created_at
                ) VALUES (
                    gen_random_uuid(), $1, $2, 'created', 'Incident auto-created by MicroInsight RCA Engine', $3
                );
                """,
                org_id,
                incident_id,
                now_utc,
            )
            logger.info(f"Created new incident {incident_id} for org {org_id}")

        # Link anomalies in incident_anomalies
        for sname, aids in anomaly_ids.items():
            sid = uuid.UUID(diagnosis.ranked_candidates[0].service_id) if diagnosis.ranked_candidates[0].service_id else None
            is_root = (sname == diagnosis.root_cause_service)
            for aid in aids:
                await conn.execute(
                    """
                    INSERT INTO incident_anomalies (
                        id, org_id, incident_id, anomaly_id, service_id, is_root_cause, created_at
                    ) VALUES (
                        gen_random_uuid(), $1, $2, $3, $4, $5, $6
                    ) ON CONFLICT (incident_id, anomaly_id) DO NOTHING;
                    """,
                    org_id,
                    incident_id,
                    uuid.UUID(aid),
                    sid,
                    is_root,
                    now_utc,
                )

        # Count existing evidence per type for this incident
        existing_ev_counts: Dict[str, int] = {}
        ev_count_rows = await conn.fetch(
            """
            SELECT evidence_type, count(*) AS cnt
            FROM incident_evidence
            WHERE incident_id = $1 AND org_id = $2
            GROUP BY evidence_type;
            """,
            incident_id,
            org_id
        )
        for r in ev_count_rows:
            existing_ev_counts[r["evidence_type"]] = r["cnt"]

        # Insert new evidence items into incident_evidence up to cap (5 per type)
        MAX_EVIDENCE_PER_TYPE = 5
        for ev in diagnosis.evidence:
            curr_cnt = existing_ev_counts.get(ev.evidence_type, 0)
            if curr_cnt >= MAX_EVIDENCE_PER_TYPE:
                continue
            await conn.execute(
                """
                INSERT INTO incident_evidence (
                    id, org_id, incident_id, evidence_type, source, title,
                    description, snippet, reference_id, payload_reference, observed_at, captured_at
                ) VALUES (
                    gen_random_uuid(), $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11
                );
                """,
                org_id,
                incident_id,
                ev.evidence_type,
                ev.source,
                ev.title,
                ev.description,
                ev.snippet,
                ev.reference_id,
                json.dumps(ev.payload_reference),
                ev.observed_at or now_utc,
                now_utc,
            )
            existing_ev_counts[ev.evidence_type] = curr_cnt + 1

        return incident_id
