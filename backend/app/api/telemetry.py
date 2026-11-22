from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, Query, HTTPException, status

from app.api.auth import get_current_session, AuthenticatedSession
from app.query.telemetry import telemetry_query_service
from app.schemas.telemetry import (
    LogListResponse,
    TraceDetailResponse,
    MetricListResponse,
)

router = APIRouter(prefix="/telemetry", tags=["Telemetry Explorers"])


@router.get(
    "/logs",
    response_model=LogListResponse,
    summary="Query structured application and infrastructure logs",
)
async def get_telemetry_logs(
    service: Optional[str] = Query(None, description="Filter by service name"),
    severity: Optional[str] = Query(None, description="Filter by severity text (DEBUG, INFO, WARN, ERROR)"),
    time_range: str = Query("1h", description="Relative time window (1h, 6h, 24h, 7d)"),
    start_time: Optional[str] = Query(None, description="Explicit ISO 8601 window start"),
    end_time: Optional[str] = Query(None, description="Explicit ISO 8601 window end"),
    query: Optional[str] = Query(None, description="Full-text search in log body or attributes"),
    trace_id: Optional[str] = Query(None, description="Filter by correlated trace ID"),
    cursor: Optional[str] = Query(None, description="Pagination cursor / offset"),
    limit: int = Query(50, ge=1, le=500, description="Page limit (max 500)"),
    session: AuthenticatedSession = Depends(get_current_session),
):
    """
    Queries ClickHouse otel_logs with mandatory tenant isolation, parameterized filters,
    and a hard 30-day range cap.
    """
    st = datetime.fromisoformat(start_time) if start_time else None
    et = datetime.fromisoformat(end_time) if end_time else None
    offset = int(cursor) if cursor and cursor.isdigit() else 0

    try:
        return telemetry_query_service.get_logs(
            org_id=session.org_id,
            service=service,
            severity=severity,
            query=query,
            trace_id=trace_id,
            time_range=time_range,
            start_time=st,
            end_time=et,
            limit=limit,
            offset=offset,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get(
    "/spans/{trace_id}",
    response_model=TraceDetailResponse,
    summary="Fetch hierarchical span tree for a distributed trace",
)
async def get_trace_tree(
    trace_id: str,
    time_range: str = Query("7d", description="Time range hint to prevent unbounded scans (max 30d)"),
    start_time: Optional[str] = Query(None, description="Explicit ISO 8601 window start"),
    end_time: Optional[str] = Query(None, description="Explicit ISO 8601 window end"),
    session: AuthenticatedSession = Depends(get_current_session),
):
    """
    Returns full span waterfall and hierarchy for the requested trace ID.
    Enforces tenant isolation and requires a time-range hint capped at 30 days.
    """
    st = datetime.fromisoformat(start_time) if start_time else None
    et = datetime.fromisoformat(end_time) if end_time else None

    try:
        return telemetry_query_service.get_trace_tree(
            org_id=session.org_id,
            trace_id=trace_id,
            time_range=time_range,
            start_time=st,
            end_time=et,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get(
    "/metrics",
    response_model=MetricListResponse,
    summary="Query service-level CPU and memory time-series metrics",
)
async def get_telemetry_metrics(
    service: Optional[str] = Query(None, description="Filter by service name"),
    metric_name: Optional[str] = Query(None, description="Metric name (e.g. process.cpu.utilization)"),
    time_range: str = Query("1h", description="Time range window (1h, 6h, 24h, 7d)"),
    start_time: Optional[str] = Query(None, description="Explicit ISO 8601 window start"),
    end_time: Optional[str] = Query(None, description="Explicit ISO 8601 window end"),
    step_seconds: Optional[int] = Query(None, description="Custom downsampling interval in seconds"),
    session: AuthenticatedSession = Depends(get_current_session),
):
    """
    Queries ClickHouse otel_metrics with automatic downsampling and strict org scoping.
    """
    st = datetime.fromisoformat(start_time) if start_time else None
    et = datetime.fromisoformat(end_time) if end_time else None

    try:
        return telemetry_query_service.get_metrics(
            org_id=session.org_id,
            service=service,
            metric_name=metric_name,
            time_range=time_range,
            start_time=st,
            end_time=et,
            step_seconds=step_seconds,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
