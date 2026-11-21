"""Deployment events API endpoints.

Enforces:
- Deployment Ingestion API-key authentication restricted strictly to 'x-api-key' header.
- Per-tenant rate limiting (maximum 60 deployment events per minute).
- Multi-tenant isolation with forced Row-Level Security (RLS) on deployments table.
- Correlation tracking for Root Cause Analysis (RCA).
"""

from datetime import datetime, timezone
import json
import logging
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
import asyncpg
import redis.asyncio as aioredis

from app.config import settings, is_deployed_environment
from app.ingest.auth import hash_api_key, check_rate_limit, get_redis_client, get_pg_pool, AuthenticatedTenant
from app.schemas.events import DeploymentEventRequest, DeploymentEventResponse

logger = logging.getLogger("microinsight.api.events")
router = APIRouter(prefix="/api/v1/events", tags=["Events & Deployments"])


async def authenticate_deployment_key(request: Request) -> AuthenticatedTenant:
    """
    Strictly authenticates deployment events using unified 'x-microinsight-api-key' header only.
    Rejects any other header forms, query parameters, or cookies.
    """
    raw_key = request.headers.get("x-microinsight-api-key")
    if not raw_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing required 'x-microinsight-api-key' header for deployment ingestion"
        )

    if is_deployed_environment() and (raw_key.startswith("pk_live_test_key") or "test" in raw_key.lower()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Test API keys are strictly prohibited in production and deployed environments"
        )

    key_hash = hash_api_key(raw_key)
    redis = await get_redis_client()
    cache_key = f"apikey:{key_hash}"

    # 1. Check Redis cache
    cached_val = await redis.get(cache_key)
    if cached_val:
        try:
            cached_data = json.loads(cached_val)
            if cached_data.get("is_active"):
                await check_rate_limit(key_hash)
                return AuthenticatedTenant(
                    org_id=str(cached_data["org_id"]),
                    key_id=str(cached_data["key_id"]),
                    key_hash=key_hash
                )
        except Exception:
            pass

    # 2. Database lookup
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT org_id, key_id, is_active FROM lookup_api_key($1);", key_hash)

    if not row or not row["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid, inactive, or revoked API key"
        )

    org_id = str(row["org_id"])
    key_id = str(row["key_id"])

    # 3. Cache in Redis with 300s TTL
    await redis.set(
        cache_key,
        json.dumps({"org_id": org_id, "key_id": key_id, "is_active": True}),
        ex=300
    )

    await check_rate_limit(key_hash)
    return AuthenticatedTenant(org_id=org_id, key_id=key_id, key_hash=key_hash)


@router.post("/deployments", response_model=DeploymentEventResponse, status_code=status.HTTP_201_CREATED)
async def record_deployment_event(
    req: DeploymentEventRequest,
    tenant: AuthenticatedTenant = Depends(authenticate_deployment_key)
):
    """
    Records a deployment event for a service.
    Authenticated strictly via x-api-key header.
    Rate limited to 60 deployments per minute per organization.
    Enforces tenant isolation and forced RLS.
    """
    # Rate Limiting: max 60 per minute per organization
    redis = await get_redis_client()
    rate_key = f"rate_limit:deployments:{tenant.org_id}"
    req_count = await redis.incr(rate_key)
    if req_count == 1:
        await redis.expire(rate_key, 60)
    if req_count > 60:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Deployment event rate limit exceeded (maximum 60 per minute)"
        )

    org_uuid = uuid.UUID(tenant.org_id)
    dep_id = uuid.uuid4()
    now_utc = datetime.now(timezone.utc)
    deployed_at = req.deployed_at or now_utc

    metadata = dict(req.metadata or {})
    if req.environment:
        metadata.setdefault("environment", req.environment)

    service_uuid = None
    if req.service_id:
        try:
            service_uuid = uuid.UUID(req.service_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid service_id UUID format")

    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_uuid))

        if service_uuid is None:
            row = await conn.fetchrow(
                "SELECT id FROM services WHERE org_id = $1 AND name = $2 LIMIT 1;",
                org_uuid,
                req.service_name
            )
            if row:
                service_uuid = row["id"]

        row = await conn.fetchrow(
            """
            INSERT INTO deployments (
                id, org_id, service_id, service_name, version, deployed_by, deployed_at, metadata, created_at
            ) VALUES (
                $1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9
            ) RETURNING id, org_id, service_id, service_name, version, deployed_by, deployed_at, metadata, created_at;
            """,
            dep_id,
            org_uuid,
            service_uuid,
            req.service_name,
            req.version,
            req.deployed_by,
            deployed_at,
            json.dumps(metadata),
            now_utc,
        )

    logger.info(
        f"Recorded deployment {dep_id} for service '{req.service_name}' ({req.version}) in org {tenant.org_id}"
    )

    return DeploymentEventResponse(
        id=str(row["id"]),
        org_id=str(row["org_id"]),
        service_id=str(row["service_id"]) if row["service_id"] else None,
        service_name=row["service_name"],
        version=row["version"],
        deployed_by=row["deployed_by"],
        deployed_at=row["deployed_at"],
        metadata=json.loads(row["metadata"]) if isinstance(row["metadata"], str) else (row["metadata"] or {}),
        created_at=row["created_at"],
    )


@router.get("/deployments", response_model=List[DeploymentEventResponse])
async def list_deployment_events(
    service_name: Optional[str] = Query(None, description="Filter by service name"),
    limit: int = Query(50, ge=1, le=200, description="Max items to return"),
    tenant: AuthenticatedTenant = Depends(authenticate_deployment_key)
):
    """Lists recent deployment events for the organization (strictly x-api-key authenticated)."""
    org_uuid = uuid.UUID(tenant.org_id)
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_uuid))
        if service_name:
            rows = await conn.fetch(
                """
                SELECT id, org_id, service_id, service_name, version, deployed_by, deployed_at, metadata, created_at
                FROM deployments
                WHERE org_id = $1 AND service_name = $2
                ORDER BY deployed_at DESC
                LIMIT $3;
                """,
                org_uuid,
                service_name,
                limit
            )
        else:
            rows = await conn.fetch(
                """
                SELECT id, org_id, service_id, service_name, version, deployed_by, deployed_at, metadata, created_at
                FROM deployments
                WHERE org_id = $1
                ORDER BY deployed_at DESC
                LIMIT $2;
                """,
                org_uuid,
                limit
            )

    return [
        DeploymentEventResponse(
            id=str(r["id"]),
            org_id=str(r["org_id"]),
            service_id=str(r["service_id"]) if r["service_id"] else None,
            service_name=r["service_name"],
            version=r["version"],
            deployed_by=r["deployed_by"],
            deployed_at=r["deployed_at"],
            metadata=json.loads(r["metadata"]) if isinstance(r["metadata"], str) else (r["metadata"] or {}),
            created_at=r["created_at"],
        )
        for r in rows
    ]
