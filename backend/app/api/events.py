"""Deployment events API endpoints.

Enforces:
- Ingestion API-key authentication (or authenticated session).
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

from app.ingest.auth import authenticate_ingest_request, AuthenticatedTenant, get_pg_pool
from app.schemas.events import DeploymentEventRequest, DeploymentEventResponse

logger = logging.getLogger("microinsight.api.events")
router = APIRouter(prefix="/api/v1/events", tags=["Events & Deployments"])


@router.post("/deployments", response_model=DeploymentEventResponse, status_code=status.HTTP_201_CREATED)
async def record_deployment_event(
    req: DeploymentEventRequest,
    tenant: AuthenticatedTenant = Depends(authenticate_ingest_request)
):
    """
    Records a deployment event for a service.
    Authenticated via Ingest API Key (x-api-key or x-microinsight-api-key).
    Enforces tenant isolation and forced RLS.
    """
    org_uuid = uuid.UUID(tenant.org_id)
    dep_id = uuid.uuid4()
    now_utc = datetime.now(timezone.utc)
    deployed_at = req.deployed_at or now_utc

    # Merge environment into metadata if specified
    metadata = dict(req.metadata or {})
    if req.environment:
        metadata.setdefault("environment", req.environment)

    # Resolve service_id if not supplied or validate provided service_id
    service_uuid = None
    if req.service_id:
        try:
            service_uuid = uuid.UUID(req.service_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid service_id UUID format")

    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        # Set tenant context to satisfy forced RLS
        await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_uuid))

        if service_uuid is None:
            # Attempt to resolve from services table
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
    tenant: AuthenticatedTenant = Depends(authenticate_ingest_request)
):
    """Lists recent deployment events for the organization (API key authenticated)."""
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
