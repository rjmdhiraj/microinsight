import asyncio
from typing import Dict
from fastapi import FastAPI, Response, status
from pydantic import BaseModel
import asyncpg
import clickhouse_connect
import redis.asyncio as aioredis

from app.config import settings

app = FastAPI(
    title="MicroInsight Core API & Ingest Gateway",
    description="Explainable observability and root-cause analysis platform",
    version="0.1.0",
)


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
