import asyncio
import json
import uuid
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, Response, status, Depends, HTTPException, Query
from pydantic import BaseModel
import asyncpg
import clickhouse_connect
import redis.asyncio as aioredis

from app.config import settings, is_deployed_environment
from app.ingest.auth import get_pg_pool
from app.ingest.buffer import ingest_buffer
from app.api.ingest import router as ingest_router
from app.api.auth import router as auth_router
from app.api.orgs import router as orgs_router, onboarding_router
from app.api.apikeys import router as apikeys_router
from app.api.alerts import router as alerts_router
from app.api.events import router as events_router
from app.api.telemetry import router as telemetry_router
from app.core.auth import get_current_session, AuthenticatedSession, tenant_transaction
from app.core.security import verify_deployed_passwords, verify_clickhouse_default_user_disabled
from app.core.lifecycle import auto_resolve_cleared_incidents
from app.core.encryption import verify_encryption_key_at_startup
from app.query.telemetry import telemetry_query_service
from app.schemas import (
    ServiceDetail,
    ServiceListResponse,
    ServiceTopologyResponse,
    AnomalyMetric,
    AnomalySeverity,
    AnomalyItem,
    AnomalyListResponse,
    IncidentSeverity,
    IncidentStatus,
    EvidenceType,
    EvidenceSource,
    EvidenceItem,
    IncidentHypothesis,
    IncidentItem,
    IncidentListResponse,
    IncidentDetailResponse,
    OverviewSeriesResponse,
)
from app.schemas.incidents import (
    IncidentStatusUpdateRequest,
    IncidentAssignRequest,
    IncidentEventItem,
    IncidentTimelineResponse,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: verify encryption configuration and start background flush loop
    verify_encryption_key_at_startup()

    # Refuse to start in deployed environments if insecure defaults or seeded API keys exist
    if is_deployed_environment():
        verify_deployed_passwords(settings)
        await verify_clickhouse_default_user_disabled(settings)
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            seed_count = await conn.fetchval("SELECT count_seeded_api_keys();")
            if seed_count and seed_count > 0:
                raise RuntimeError(
                    f"Refusing to start in deployed environment ('{settings.ENVIRONMENT}') with {seed_count} seeded API key(s) in database."
                )

    ingest_buffer.start()
    yield
    # Shutdown: flush remaining items
    await ingest_buffer.stop()


app = FastAPI(
    title="MicroInsight Core API & Ingest Gateway",
    description="Explainable observability and root-cause analysis platform",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(ingest_router)
app.include_router(auth_router)
app.include_router(orgs_router)
app.include_router(onboarding_router)
app.include_router(apikeys_router)
app.include_router(alerts_router)
app.include_router(events_router)
app.include_router(telemetry_router, prefix="/api/v1")


class HealthResponse(BaseModel):
    status: str
    service: str


class ReadinessResponse(BaseModel):
    status: str
    checks: Dict[str, str]


@app.get("/healthz", response_model=HealthResponse, tags=["Health"])
async def healthz():
    """Liveness probe: returns 200 OK if the FastAPI process is alive."""
    return HealthResponse(status="ok", service="microinsight-backend")


@app.get("/readyz", response_model=ReadinessResponse, tags=["Health"])
async def readyz(response: Response):
    """
    Readiness probe: validates connectivity to PostgreSQL, ClickHouse, and Redis.
    Returns 200 if all services are reachable, or 503 if any service check fails.
    """
    checks = {
        "postgres": "unknown",
        "clickhouse": "unknown",
        "redis": "unknown"
    }

    if settings.MOCK_INFRA_IN_TEST:
        checks["postgres"] = "ok (mocked)"
        checks["clickhouse"] = "ok (mocked)"
        checks["redis"] = "ok (mocked)"
        return ReadinessResponse(status="ready", checks=checks)

    all_ready = True

    # 1. Check PostgreSQL
    try:
        conn = await asyncio.wait_for(
            asyncpg.connect(
                user=settings.POSTGRES_USER,
                password=settings.POSTGRES_PASSWORD,
                database=settings.POSTGRES_DB,
                host=settings.POSTGRES_HOST,
                port=settings.POSTGRES_PORT,
            ),
            timeout=2.0
        )
        await conn.execute("SELECT 1")
        await conn.close()
        checks["postgres"] = "ok"
    except Exception as e:
        checks["postgres"] = f"error: {type(e).__name__}"
        all_ready = False

    # 2. Check ClickHouse
    try:
        client = clickhouse_connect.get_client(
            host=settings.CLICKHOUSE_HOST,
            port=settings.CLICKHOUSE_PORT,
            username=settings.CLICKHOUSE_USER,
            password=settings.CLICKHOUSE_PASSWORD,
            database=settings.CLICKHOUSE_DB,
            connect_timeout=2
        )
        res = client.command("SELECT 1")
        if res == 1:
            checks["clickhouse"] = "ok"
        else:
            checks["clickhouse"] = "unexpected_response"
            all_ready = False
    except Exception as e:
        checks["clickhouse"] = f"error: {type(e).__name__}"
        all_ready = False

    # 3. Check Redis
    try:
        r = aioredis.from_url(settings.REDIS_URL, socket_timeout=2.0)
        pong = await r.ping()
        await r.aclose()
        if pong:
            checks["redis"] = "ok"
        else:
            checks["redis"] = "unexpected_response"
            all_ready = False
    except Exception as e:
        checks["redis"] = f"error: {type(e).__name__}"
        all_ready = False

    if not all_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(status="not_ready", checks=checks)

    return ReadinessResponse(status="ready", checks=checks)


@app.get("/")
async def root():
    return {
        "name": "MicroInsight API",
        "status": "online",
        "documentation": "/docs"
    }


# ============================================================================
# Core Observability & RCA API Endpoints (Type Schema Registry)
# ============================================================================

@app.get(
    "/api/v1/services/topology",
    response_model=ServiceTopologyResponse,
    tags=["Services & Topology"],
    summary="Get service dependency graph with runtime edge metrics"
)
async def get_service_topology(
    window_start: Optional[str] = Query(None, description="ISO 8601 window start"),
    window_end: Optional[str] = Query(None, description="ISO 8601 window end"),
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Returns directed dependency topology with inferred nodes and runtime edge rates."""
    w_start = datetime.fromisoformat(window_start) if window_start else None
    w_end = datetime.fromisoformat(window_end) if window_end else None
    return telemetry_query_service.get_topology(org_id=session.org_id, window_start=w_start, window_end=w_end)


@app.get(
    "/api/v1/services",
    response_model=ServiceListResponse,
    tags=["Services & Topology"],
    summary="List registered and discovered microservices"
)
async def list_services(
    window_start: Optional[str] = Query(None, description="ISO 8601 window start"),
    window_end: Optional[str] = Query(None, description="ISO 8601 window end"),
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Lists services with current rolling error rates, p95 latencies, and status."""
    w_start = datetime.fromisoformat(window_start) if window_start else None
    w_end = datetime.fromisoformat(window_end) if window_end else None
    return telemetry_query_service.get_services(org_id=session.org_id, window_start=w_start, window_end=w_end)


@app.get(
    "/api/v1/services/{service_id}",
    response_model=ServiceDetail,
    tags=["Services & Topology"],
    summary="Get service details and dependency connections"
)
async def get_service_detail(
    service_id: str,
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Fetches single service details, callers, and callee dependencies."""
    detail = telemetry_query_service.get_service_detail(org_id=session.org_id, service_id_or_name=service_id)
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{service_id}' not found"
        )
    return detail


@app.get(
    "/api/v1/anomalies",
    response_model=AnomalyListResponse,
    tags=["Anomalies"],
    summary="List statistical anomalies detected by AI engine"
)
async def list_anomalies(
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Lists recent statistical anomalies evaluated via rolling median and MAD."""
    async with tenant_transaction(session.org_id) as conn:
        rows = await conn.fetch(
            """
            SELECT a.id, a.service_id, s.name AS service_name, a.metric_name,
                   a.onset_bucket, a.observed_value, a.baseline_median, a.modified_z_score, a.status
            FROM anomalies a
            JOIN services s ON s.id = a.service_id
            WHERE a.org_id = $1
            ORDER BY a.detected_at DESC
            LIMIT 100;
            """,
            uuid.UUID(session.org_id)
        )

    items = []
    for r in rows:
        m_name = r["metric_name"]
        metric_enum = AnomalyMetric.latency_p95
        unit = "ms"
        if m_name == "error_rate":
            metric_enum = AnomalyMetric.error_rate
            unit = "%"
        elif m_name == "throughput_rps":
            metric_enum = AnomalyMetric.throughput_rps
            unit = "req/s"
        elif m_name == "memory_bytes":
            metric_enum = AnomalyMetric.memory_bytes
            unit = "MB"
        elif m_name == "cpu_usage":
            metric_enum = AnomalyMetric.cpu_usage
            unit = "%"

        z = abs(float(r["modified_z_score"]))
        sev = AnomalySeverity.critical if z >= 6.0 else (AnomalySeverity.warning if z >= 3.5 else AnomalySeverity.info)
        onset_str = r["onset_bucket"].isoformat() if r["onset_bucket"] else ""

        items.append(
            AnomalyItem(
                id=str(r["id"]),
                service_id=str(r["service_id"]),
                service_name=r["service_name"],
                metric=metric_enum,
                severity=sev,
                onset_time=onset_str,
                observed_value=float(r["observed_value"]),
                baseline_median=float(r["baseline_median"]),
                deviation_mad_multiple=round(z, 2),
                unit=unit,
                is_active=(r["status"] in ("pending", "confirmed", "active")),
            )
        )
    return AnomalyListResponse(anomalies=items, total=len(items))


@app.get(
    "/api/v1/incidents",
    response_model=IncidentListResponse,
    tags=["Incidents & RCA"],
    summary="List incidents with severity and confidence scores"
)
async def list_incidents(
    status_filter: Optional[str] = Query(None, alias="status"),
    severity_filter: Optional[str] = Query(None, alias="severity"),
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Lists active and historical incidents with heuristic RCA confidence scores."""
    async with tenant_transaction(session.org_id) as conn:
        query = """
        SELECT i.id, i.title, i.status, i.severity, i.confidence_score, i.started_at, i.resolved_at,
               s.name AS root_service_name
        FROM incidents i
        LEFT JOIN services s ON s.id = i.root_service_id
        WHERE i.org_id = $1
        """
        params: List[Any] = [uuid.UUID(session.org_id)]
        if status_filter:
            params.append(status_filter)
            query += f" AND i.status = ${len(params)}"
        if severity_filter:
            params.append(severity_filter)
            query += f" AND i.severity = ${len(params)}"
        query += " ORDER BY i.started_at DESC LIMIT 50;"

        inc_rows = await conn.fetch(query, *params)

        inc_ids = [r["id"] for r in inc_rows]
        affected_map: Dict[uuid.UUID, List[str]] = {}
        if inc_ids:
            aff_rows = await conn.fetch(
                """
                SELECT ia.incident_id, s.name AS service_name
                FROM incident_anomalies ia
                JOIN services s ON s.id = ia.service_id
                WHERE ia.incident_id = ANY($1);
                """,
                inc_ids
            )
            for ar in aff_rows:
                affected_map.setdefault(ar["incident_id"], []).append(ar["service_name"])

    items = []
    for r in inc_rows:
        conf = float(r["confidence_score"] or 0.0)
        if conf >= 0.65:
            conf_label = "High Confidence"
        elif conf >= 0.40:
            conf_label = "Moderate Confidence"
        else:
            conf_label = "Further investigation required"

        aff = affected_map.get(r["id"], [])
        root_name = r["root_service_name"] or (aff[0] if aff else "unknown")
        if root_name not in aff:
            aff = [root_name] + aff

        status_val = IncidentStatus.open
        if r["status"] == "acknowledged":
            status_val = IncidentStatus.acknowledged
        elif r["status"] == "resolved":
            status_val = IncidentStatus.resolved

        sev_val = IncidentSeverity(r["severity"]) if r["severity"] in IncidentSeverity._value2member_map_ else IncidentSeverity.medium

        items.append(
            IncidentItem(
                id=str(r["id"]),
                title=r["title"],
                status=status_val,
                severity=sev_val,
                root_cause_service=root_name,
                confidence=conf,
                confidence_label=conf_label,
                affected_services=aff,
                started_at=r["started_at"].isoformat() if r["started_at"] else "",
                resolved_at=r["resolved_at"].isoformat() if r["resolved_at"] else None,
            )
        )
    return IncidentListResponse(incidents=items, total=len(items))


@app.get(
    "/api/v1/incidents/{incident_id}",
    response_model=IncidentDetailResponse,
    tags=["Incidents & RCA"],
    summary="Get incident diagnosis with multi-tiered evidence"
)
async def get_incident_detail(
    incident_id: str,
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Fetches root cause hypothesis, categorized evidence, anomalies, and exemplar traces."""
    inc_uuid = uuid.UUID(incident_id)
    async with tenant_transaction(session.org_id) as conn:
        inc = await conn.fetchrow(
            """
            SELECT i.id, i.title, i.status, i.severity, i.confidence_score, i.summary,
                   i.hypothesis, i.inferred_hypothesis, i.recommendations,
                   i.started_at, i.resolved_at, i.assigned_user_id, s.name AS root_service_name
            FROM incidents i
            LEFT JOIN services s ON s.id = i.root_service_id
            WHERE i.id = $1 AND i.org_id = $2;
            """,
            inc_uuid,
            uuid.UUID(session.org_id)
        )
        if not inc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Incident '{incident_id}' not found"
            )

        evidence_rows = await conn.fetch(
            """
            SELECT id, evidence_type, source, title, description, payload_reference, observed_at
            FROM incident_evidence
            WHERE incident_id = $1 AND org_id = $2
            ORDER BY observed_at ASC;
            """,
            inc_uuid,
            uuid.UUID(session.org_id)
        )

        anomaly_rows = await conn.fetch(
            """
            SELECT a.id, a.service_id, s.name AS service_name, a.metric_name,
                   a.onset_bucket, a.observed_value, a.baseline_median, a.modified_z_score, a.status
            FROM incident_anomalies ia
            JOIN anomalies a ON a.id = ia.anomaly_id
            JOIN services s ON s.id = a.service_id
            WHERE ia.incident_id = $1 AND ia.org_id = $2;
            """,
            inc_uuid,
            uuid.UUID(session.org_id)
        )

    # Process evidence items with capping per evidence_type (top 5 per type, with counts for rest)
    evidence_items = []
    supporting_logs = []
    relevant_traces_set = set()
    evidence_type_counts: Dict[str, int] = {}
    evidence_type_stored: Dict[str, int] = {}

    for er in evidence_rows:
        etype = er["evidence_type"]
        evidence_type_counts[etype] = evidence_type_counts.get(etype, 0) + 1

        pref = er["payload_reference"] or {}
        if isinstance(pref, str):
            pref = json.loads(pref)
        pref_str = {k: str(v) for k, v in pref.items()}

        if "trace_id" in pref and pref["trace_id"]:
            relevant_traces_set.add(str(pref["trace_id"]))

        src = er["source"]
        if src == "log":
            supporting_logs.append({
                "timestamp": str(pref.get("timestamp", "")),
                "severity": str(pref.get("severity", "ERROR")),
                "body": str(er["description"]),
                "trace_id": str(pref.get("trace_id", "")),
            })

        # Cap items included in detailed evidence list to 5 per evidence_type
        if evidence_type_stored.get(etype, 0) >= 5:
            continue
        evidence_type_stored[etype] = evidence_type_stored.get(etype, 0) + 1

        ev_type_enum = EvidenceType.observed_fact
        if etype == "correlated_evidence":
            ev_type_enum = EvidenceType.correlated_evidence
        elif etype == "inferred_hypothesis":
            ev_type_enum = EvidenceType.inferred_hypothesis
        elif etype == "suggested_remediation":
            ev_type_enum = EvidenceType.suggested_remediation

        src_enum = EvidenceSource.graph
        if src == "metric":
            src_enum = EvidenceSource.metric
        elif src == "log":
            src_enum = EvidenceSource.log
        elif src == "trace":
            src_enum = EvidenceSource.trace

        evidence_items.append(
            EvidenceItem(
                id=str(er["id"]),
                evidence_type=ev_type_enum,
                source=src_enum,
                title=er["title"] or "Evidence Item",
                description=er["description"] or "",
                observed_at=er["observed_at"].isoformat() if er["observed_at"] else "",
                payload_reference=pref_str,
            )
        )

    # Build evidence counts summary
    evidence_counts: Dict[str, int] = {}
    for etype, total in evidence_type_counts.items():
        evidence_counts[f"{etype}_total"] = total
        evidence_counts[f"{etype}_stored"] = evidence_type_stored.get(etype, 0)
    evidence_counts["total_observed"] = len(evidence_rows)
    evidence_counts["total_stored"] = len(evidence_items)

    related_anomalies = []
    affected_services_set = set()
    for ar in anomaly_rows:
        sname = ar["service_name"]
        affected_services_set.add(sname)
        m_name = ar["metric_name"]
        metric_enum = AnomalyMetric.latency_p95
        unit = "ms"
        if m_name == "error_rate":
            metric_enum = AnomalyMetric.error_rate
            unit = "%"
        elif m_name == "throughput_rps":
            metric_enum = AnomalyMetric.throughput_rps
            unit = "req/s"
        elif m_name == "memory_bytes":
            metric_enum = AnomalyMetric.memory_bytes
            unit = "MB"
        elif m_name == "cpu_usage":
            metric_enum = AnomalyMetric.cpu_usage
            unit = "%"

        z = abs(float(ar["modified_z_score"]))
        sev = AnomalySeverity.critical if z >= 6.0 else (AnomalySeverity.warning if z >= 3.5 else AnomalySeverity.info)

        related_anomalies.append(
            AnomalyItem(
                id=str(ar["id"]),
                service_id=str(ar["service_id"]),
                service_name=sname,
                metric=metric_enum,
                severity=sev,
                onset_time=ar["onset_bucket"].isoformat() if ar["onset_bucket"] else "",
                observed_value=float(ar["observed_value"]),
                baseline_median=float(ar["baseline_median"]),
                deviation_mad_multiple=round(z, 2),
                unit=unit,
                is_active=(ar["status"] in ("pending", "confirmed", "active")),
            )
        )

    conf = float(inc["confidence_score"] or 0.0)
    if conf >= 0.65:
        conf_label = "High Confidence"
    elif conf >= 0.40:
        conf_label = "Moderate Confidence"
    else:
        conf_label = "Further investigation required"

    root_name = inc["root_service_name"] or "unknown"
    affected_services = sorted(list(affected_services_set | {root_name}))

    status_val = IncidentStatus.open
    if inc["status"] == "acknowledged":
        status_val = IncidentStatus.acknowledged
    elif inc["status"] == "resolved":
        status_val = IncidentStatus.resolved

    sev_val = IncidentSeverity(inc["severity"]) if inc["severity"] in IncidentSeverity._value2member_map_ else IncidentSeverity.medium

    breakdown = {"c_score": conf}
    if inc["inferred_hypothesis"]:
        try:
            parsed = json.loads(inc["inferred_hypothesis"])
            if isinstance(parsed, dict) and "confidence_breakdown" in parsed:
                breakdown = parsed["confidence_breakdown"]
        except (json.JSONDecodeError, TypeError):
            pass

    hypothesis_obj = IncidentHypothesis(
        candidate_service=root_name,
        confidence=conf,
        confidence_breakdown=breakdown,
        explanation=inc["hypothesis"] or inc["summary"] or "Deterministic callee-first root cause analysis",
        is_conclusive=(conf >= 0.40),
    )

    return IncidentDetailResponse(
        id=str(inc["id"]),
        title=inc["title"],
        status=status_val,
        severity=sev_val,
        root_cause_service=root_name,
        confidence=conf,
        confidence_label=conf_label,
        affected_services=affected_services,
        started_at=inc["started_at"].isoformat() if inc["started_at"] else "",
        resolved_at=inc["resolved_at"].isoformat() if inc["resolved_at"] else None,
        hypothesis=hypothesis_obj,
        evidence=evidence_items,
        related_anomalies=related_anomalies,
        supporting_logs=supporting_logs,
        relevant_traces=sorted(list(relevant_traces_set)),
        assigned_user_id=str(inc["assigned_user_id"]) if inc["assigned_user_id"] else None,
        evidence_counts=evidence_counts,
    )


VALID_STATUS_TRANSITIONS = {
    IncidentStatus.open: {IncidentStatus.acknowledged, IncidentStatus.resolved},
    IncidentStatus.acknowledged: {IncidentStatus.open, IncidentStatus.resolved},
    IncidentStatus.resolved: {IncidentStatus.open},
}


@app.patch(
    "/api/v1/incidents/{incident_id}/status",
    response_model=IncidentItem,
    tags=["Incidents & RCA"],
    summary="Update incident workflow status with state machine enforcement"
)
async def update_incident_status(
    incident_id: str,
    req: IncidentStatusUpdateRequest,
    session: AuthenticatedSession = Depends(get_current_session)
):
    """
    Enforces incident state machine transitions:
    - open -> acknowledged, resolved
    - acknowledged -> resolved, open
    - resolved -> open (reopen)
    Rejects invalid transitions and self-transitions with 409 Conflict.
    Writes an audit entry to incident_events.
    """
    try:
        inc_uuid = uuid.UUID(incident_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid UUID '{incident_id}'")

    async with tenant_transaction(session.org_id) as conn:
        inc = await conn.fetchrow(
            """
            SELECT i.id, i.title, i.status, i.severity, i.confidence_score, i.started_at, i.resolved_at,
                   s.name AS root_service_name
            FROM incidents i
            LEFT JOIN services s ON s.id = i.root_service_id
            WHERE i.id = $1 AND i.org_id = $2;
            """,
            inc_uuid,
            uuid.UUID(session.org_id)
        )
        if not inc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Incident '{incident_id}' not found")

        current_status_str = inc["status"]
        try:
            current_status = IncidentStatus(current_status_str)
        except ValueError:
            current_status = IncidentStatus.open

        if current_status == req.status:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Incident is already in '{current_status.value}' status"
            )

        allowed = VALID_STATUS_TRANSITIONS.get(current_status, set())
        if req.status not in allowed:
            allowed_names = sorted([s.value for s in allowed])
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot transition incident from '{current_status.value}' to '{req.status.value}'. Allowed transitions: {allowed_names}"
            )

        now_utc = datetime.now(timezone.utc)
        resolved_at_val = inc["resolved_at"]
        if req.status == IncidentStatus.resolved:
            resolved_at_val = now_utc
            await conn.execute(
                """
                UPDATE incidents
                SET status = 'resolved', resolved_at = $1, updated_at = $1
                WHERE id = $2 AND org_id = $3;
                """,
                now_utc,
                inc_uuid,
                uuid.UUID(session.org_id)
            )
        elif current_status == IncidentStatus.resolved and req.status == IncidentStatus.open:
            resolved_at_val = None
            await conn.execute(
                """
                UPDATE incidents
                SET status = 'open', resolved_at = NULL, updated_at = $1
                WHERE id = $2 AND org_id = $3;
                """,
                now_utc,
                inc_uuid,
                uuid.UUID(session.org_id)
            )
        else:
            await conn.execute(
                """
                UPDATE incidents
                SET status = $1, updated_at = $2
                WHERE id = $3 AND org_id = $4;
                """,
                req.status.value,
                now_utc,
                inc_uuid,
                uuid.UUID(session.org_id)
            )

        # Insert audit row into incident_events
        desc = f"Status changed from {current_status.value} to {req.status.value}"
        if req.notes:
            desc += f": {req.notes}"
        payload_data = {
            "from_status": current_status.value,
            "to_status": req.status.value,
            "notes": req.notes,
        }
        await conn.execute(
            """
            INSERT INTO incident_events (
                id, org_id, incident_id, event_type, actor_user_id, description, payload, created_at
            ) VALUES (
                gen_random_uuid(), $1, $2, 'status_change', $3, $4, $5::jsonb, $6
            );
            """,
            uuid.UUID(session.org_id),
            inc_uuid,
            uuid.UUID(session.user_id) if session.user_id else None,
            desc,
            json.dumps(payload_data),
            now_utc
        )

        # Get affected services for item response
        aff_rows = await conn.fetch(
            """
            SELECT s.name AS service_name
            FROM incident_anomalies ia
            JOIN services s ON s.id = ia.service_id
            WHERE ia.incident_id = $1 AND ia.org_id = $2;
            """,
            inc_uuid,
            uuid.UUID(session.org_id)
        )
        affected = [r["service_name"] for r in aff_rows]
        root_name = inc["root_service_name"] or (affected[0] if affected else "unknown")
        if root_name not in affected:
            affected = [root_name] + affected

        conf = float(inc["confidence_score"] or 0.0)
        conf_label = "High Confidence" if conf >= 0.65 else ("Moderate Confidence" if conf >= 0.40 else "Further investigation required")
        sev_val = IncidentSeverity(inc["severity"]) if inc["severity"] in IncidentSeverity._value2member_map_ else IncidentSeverity.medium

        return IncidentItem(
            id=str(inc["id"]),
            title=inc["title"],
            status=req.status,
            severity=sev_val,
            root_cause_service=root_name,
            confidence=conf,
            confidence_label=conf_label,
            affected_services=affected,
            started_at=inc["started_at"].isoformat() if inc["started_at"] else "",
            resolved_at=resolved_at_val.isoformat() if resolved_at_val else None,
        )


@app.patch(
    "/api/v1/incidents/{incident_id}/assign",
    response_model=IncidentItem,
    tags=["Incidents & RCA"],
    summary="Assign or unassign an incident to an organization member"
)
async def assign_incident(
    incident_id: str,
    req: IncidentAssignRequest,
    session: AuthenticatedSession = Depends(get_current_session)
):
    """
    Assigns an incident to an active organization member or unassigns it.
    Rejects assignees from other organizations or non-existent users with 400 Bad Request.
    Writes an audit entry to incident_events.
    """
    try:
        inc_uuid = uuid.UUID(incident_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid UUID '{incident_id}'")

    async with tenant_transaction(session.org_id) as conn:
        inc = await conn.fetchrow(
            """
            SELECT i.id, i.title, i.status, i.severity, i.confidence_score, i.started_at, i.resolved_at,
                   i.assigned_user_id, s.name AS root_service_name
            FROM incidents i
            LEFT JOIN services s ON s.id = i.root_service_id
            WHERE i.id = $1 AND i.org_id = $2;
            """,
            inc_uuid,
            uuid.UUID(session.org_id)
        )
        if not inc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Incident '{incident_id}' not found")

        now_utc = datetime.now(timezone.utc)
        user_uuid: Optional[uuid.UUID] = None

        if req.assigned_user_id:
            try:
                user_uuid = uuid.UUID(req.assigned_user_id)
            except ValueError:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid UUID '{req.assigned_user_id}'")

            # Validate membership in organization
            is_member = await conn.fetchval(
                """
                SELECT 1 FROM organization_members
                WHERE org_id = $1 AND user_id = $2;
                """,
                uuid.UUID(session.org_id),
                user_uuid
            )
            if not is_member:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Assignee must be an active member of the organization"
                )

            # Update incidents table
            await conn.execute(
                """
                UPDATE incidents
                SET assigned_user_id = $1, updated_at = $2
                WHERE id = $3 AND org_id = $4;
                """,
                user_uuid,
                now_utc,
                inc_uuid,
                uuid.UUID(session.org_id)
            )

            # Upsert into incident_assignments
            await conn.execute(
                """
                INSERT INTO incident_assignments (
                    id, org_id, incident_id, assigned_to_user_id, assigned_by_user_id, assigned_at
                ) VALUES (
                    gen_random_uuid(), $1, $2, $3, $4, $5
                ) ON CONFLICT (incident_id) DO UPDATE SET
                    assigned_to_user_id = EXCLUDED.assigned_to_user_id,
                    assigned_by_user_id = EXCLUDED.assigned_by_user_id,
                    assigned_at = EXCLUDED.assigned_at;
                """,
                uuid.UUID(session.org_id),
                inc_uuid,
                user_uuid,
                uuid.UUID(session.user_id) if session.user_id else None,
                now_utc
            )

            # Write event
            await conn.execute(
                """
                INSERT INTO incident_events (
                    id, org_id, incident_id, event_type, actor_user_id, description, payload, created_at
                ) VALUES (
                    gen_random_uuid(), $1, $2, 'assigned', $3, $4, $5::jsonb, $6
                );
                """,
                uuid.UUID(session.org_id),
                inc_uuid,
                uuid.UUID(session.user_id) if session.user_id else None,
                f"Incident assigned to user {req.assigned_user_id}",
                json.dumps({"assigned_user_id": str(req.assigned_user_id)}),
                now_utc
            )
        else:
            # Unassign
            await conn.execute(
                """
                UPDATE incidents
                SET assigned_user_id = NULL, updated_at = $1
                WHERE id = $2 AND org_id = $3;
                """,
                now_utc,
                inc_uuid,
                uuid.UUID(session.org_id)
            )

            await conn.execute(
                """
                DELETE FROM incident_assignments
                WHERE incident_id = $1 AND org_id = $2;
                """,
                inc_uuid,
                uuid.UUID(session.org_id)
            )

            await conn.execute(
                """
                INSERT INTO incident_events (
                    id, org_id, incident_id, event_type, actor_user_id, description, payload, created_at
                ) VALUES (
                    gen_random_uuid(), $1, $2, 'unassigned', $3, 'Incident unassigned', '{"assigned_user_id": null}'::jsonb, $4
                );
                """,
                uuid.UUID(session.org_id),
                inc_uuid,
                uuid.UUID(session.user_id) if session.user_id else None,
                now_utc
            )

        # Get affected services for item response
        aff_rows = await conn.fetch(
            """
            SELECT s.name AS service_name
            FROM incident_anomalies ia
            JOIN services s ON s.id = ia.service_id
            WHERE ia.incident_id = $1 AND ia.org_id = $2;
            """,
            inc_uuid,
            uuid.UUID(session.org_id)
        )
        affected = [r["service_name"] for r in aff_rows]
        root_name = inc["root_service_name"] or (affected[0] if affected else "unknown")
        if root_name not in affected:
            affected = [root_name] + affected

        conf = float(inc["confidence_score"] or 0.0)
        conf_label = "High Confidence" if conf >= 0.65 else ("Moderate Confidence" if conf >= 0.40 else "Further investigation required")
        status_val = IncidentStatus(inc["status"]) if inc["status"] in ("open", "acknowledged", "resolved") else IncidentStatus.open
        sev_val = IncidentSeverity(inc["severity"]) if inc["severity"] in IncidentSeverity._value2member_map_ else IncidentSeverity.medium

        return IncidentItem(
            id=str(inc["id"]),
            title=inc["title"],
            status=status_val,
            severity=sev_val,
            root_cause_service=root_name,
            confidence=conf,
            confidence_label=conf_label,
            affected_services=affected,
            started_at=inc["started_at"].isoformat() if inc["started_at"] else "",
            resolved_at=inc["resolved_at"].isoformat() if inc["resolved_at"] else None,
        )


@app.get(
    "/api/v1/incidents/{incident_id}/timeline",
    response_model=IncidentTimelineResponse,
    tags=["Incidents & RCA"],
    summary="Get chronological incident timeline with audit events"
)
async def get_incident_timeline(
    incident_id: str,
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Returns chronological audit timeline for an incident including status changes and assignments."""
    try:
        inc_uuid = uuid.UUID(incident_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid UUID '{incident_id}'")

    async with tenant_transaction(session.org_id) as conn:
        inc_exists = await conn.fetchval(
            "SELECT 1 FROM incidents WHERE id = $1 AND org_id = $2;",
            inc_uuid,
            uuid.UUID(session.org_id)
        )
        if not inc_exists:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Incident '{incident_id}' not found")

        event_rows = await conn.fetch(
            """
            SELECT ie.id, ie.incident_id, ie.event_type, ie.actor_user_id, ie.description,
                   ie.payload, ie.created_at, u.email AS actor_email
            FROM incident_events ie
            LEFT JOIN users u ON u.id = ie.actor_user_id
            WHERE ie.incident_id = $1 AND ie.org_id = $2
            ORDER BY ie.created_at ASC;
            """,
            inc_uuid,
            uuid.UUID(session.org_id)
        )

    items = []
    for r in event_rows:
        payload_data = r["payload"]
        if isinstance(payload_data, str):
            try:
                payload_data = json.loads(payload_data)
            except Exception:
                payload_data = {}
        elif not isinstance(payload_data, dict):
            payload_data = {}

        if "description" not in payload_data and r["description"]:
            payload_data["description"] = r["description"]

        items.append(
            IncidentEventItem(
                id=str(r["id"]),
                incident_id=str(r["incident_id"]),
                event_type=r["event_type"],
                actor_id=str(r["actor_user_id"]) if r["actor_user_id"] else None,
                actor_email=r["actor_email"],
                data=payload_data,
                created_at=r["created_at"].isoformat() if r["created_at"] else "",
            )
        )

    return IncidentTimelineResponse(
        incident_id=str(inc_uuid),
        events=items,
        total=len(items)
    )


@app.post(
    "/api/v1/incidents/auto-resolve",
    tags=["Incidents & RCA"],
    summary="Evaluate and auto-resolve cleared incidents based on hysteresis"
)
async def trigger_auto_resolve(
    quiet_minutes: int = Query(15, ge=1, le=1440),
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Auto-resolves open/acknowledged incidents whose linked services have stayed anomaly-free for quiet_minutes."""
    async with tenant_transaction(session.org_id) as conn:
        resolved = await auto_resolve_cleared_incidents(conn, session.org_id, quiet_minutes=quiet_minutes)
    return {"resolved_incident_ids": [str(rid) for rid in resolved], "total_resolved": len(resolved)}


@app.get(
    "/api/v1/overview/series",
    response_model=OverviewSeriesResponse,
    tags=["Overview"],
    summary="Aggregated time-series metrics for overview dashboard"
)
async def get_overview_series(
    time_range: str = Query("1h", description="Query duration (1h, 6h, 24h, 7d)"),
    step_seconds: int = Query(60, description="Bucket resolution in seconds"),
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Fetches time-series data for RPS, error rate, p95 latency, availability, and active incidents."""
    return telemetry_query_service.get_overview_series(
        org_id=session.org_id,
        time_range=time_range,
        step_seconds=step_seconds,
    )
