import time
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, Query, HTTPException, status
from clickhouse_connect.driver.exceptions import DatabaseError

from app.api.auth import get_current_session, AuthenticatedSession
from app.ingest.auth import get_redis_client
from app.query.telemetry import telemetry_query_service
from app.schemas.telemetry import (
    LogListResponse,
    TraceDetailResponse,
    MetricListResponse,
)

router = APIRouter(prefix="/telemetry", tags=["Telemetry Explorers"])


async def check_telemetry_rate_limit(
    query: Optional[str] = Query(None),
    session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    """
    Enforces per-user rate limit on analytical telemetry endpoints:
    - 20 requests per minute for full-text log searches (query parameter supplied).
    - 60 requests per minute for general telemetry queries.
    Returns HTTP 429 with 'Retry-After: 60' when limit is exceeded.
    """
    redis = await get_redis_client()
    current_minute = int(time.time() // 60)
    is_search = bool(query and query.strip())
    limit = 20 if is_search else 60
    scope = "search" if is_search else "general"
    cache_key = f"ratelimit:telemetry:{scope}:{session.user_id}:{current_minute}"

    pipe = redis.pipeline()
    pipe.incr(cache_key)
    pipe.expire(cache_key, 65)
    results = await pipe.execute()

    count = results[0]
    if count > limit:
        action_name = "Log search" if is_search else "Telemetry query"
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"{action_name} rate limit exceeded ({limit} req/min). Please try again shortly.",
            headers={"Retry-After": "60"},
        )
    return session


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
    session: AuthenticatedSession = Depends(check_telemetry_rate_limit),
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
    except DatabaseError as e:
        err_msg = str(e)
        if "TIMEOUT_EXCEEDED" in err_msg:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Query execution timeout limit exceeded. Please narrow the time range and try again.",
            )
        if "TOO_MANY_ROWS" in err_msg or "MEMORY_LIMIT_EXCEEDED" in err_msg:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Query exceeded resource limits (too many rows or memory). Please narrow the time range and try again. {err_msg}",
            )
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Database query error")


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
    session: AuthenticatedSession = Depends(check_telemetry_rate_limit),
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
    except DatabaseError as e:
        err_msg = str(e)
        if "TIMEOUT_EXCEEDED" in err_msg:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Query execution timeout limit exceeded. Please narrow the time range and try again.",
            )
        if "TOO_MANY_ROWS" in err_msg or "MEMORY_LIMIT_EXCEEDED" in err_msg:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Query exceeded resource limits (too many rows or memory). Please narrow the time range and try again. {err_msg}",
            )
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Database query error")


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
    session: AuthenticatedSession = Depends(check_telemetry_rate_limit),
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
    except DatabaseError as e:
        err_msg = str(e)
        if "TIMEOUT_EXCEEDED" in err_msg:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Query execution timeout limit exceeded. Please narrow the time range and try again.",
            )
        if "TOO_MANY_ROWS" in err_msg or "MEMORY_LIMIT_EXCEEDED" in err_msg:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Query exceeded resource limits (too many rows or memory). Please narrow the time range and try again. {err_msg}",
            )
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Database query error")
