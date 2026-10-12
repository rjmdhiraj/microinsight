import asyncio
from datetime import datetime
from contextlib import asynccontextmanager
from typing import Dict, Optional
from fastapi import FastAPI, Response, status, Depends, HTTPException, Query
from pydantic import BaseModel
import asyncpg
import clickhouse_connect
import redis.asyncio as aioredis

from app.config import settings
from app.ingest.buffer import ingest_buffer
from app.api.ingest import router as ingest_router
from app.api.auth import router as auth_router, get_me as auth_get_me
from app.api.orgs import router as orgs_router, onboarding_router
from app.api.apikeys import router as apikeys_router
from app.core.auth import get_current_session, AuthenticatedSession
from app.query.telemetry import telemetry_query_service
from app.schemas import (
    ServiceItem,
    ServiceDetail,
    ServiceListResponse,
    ServiceTopologyResponse,
    AnomalyListResponse,
    IncidentListResponse,
    IncidentDetailResponse,
    OverviewSeriesResponse,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: start background flush loop for ingestion ring buffer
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
app.get("/auth/me", include_in_schema=False)(auth_get_me)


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
async def list_anomalies():
    """Lists recent statistical anomalies evaluated via rolling median and MAD."""
    raise NotImplementedError("Live anomaly list will be wired in future task")


@app.get(
    "/api/v1/incidents",
    response_model=IncidentListResponse,
    tags=["Incidents & RCA"],
    summary="List incidents with severity and confidence scores"
)
async def list_incidents():
    """Lists active and historical incidents with heuristic RCA confidence scores."""
    raise NotImplementedError("Live incident list will be wired in future task")


@app.get(
    "/api/v1/incidents/{incident_id}",
    response_model=IncidentDetailResponse,
    tags=["Incidents & RCA"],
    summary="Get incident diagnosis with multi-tiered evidence"
)
async def get_incident_detail(incident_id: str):
    """Fetches root cause hypothesis, categorized evidence, anomalies, and exemplar traces."""
    raise NotImplementedError("Live incident detail will be wired in future task")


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
