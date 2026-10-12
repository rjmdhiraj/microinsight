import logging
import secrets
import uuid
from typing import Optional
from fastapi import APIRouter, HTTPException, status, Depends

from app.core.auth import get_current_session, require_owner_session, AuthenticatedSession, tenant_transaction
from app.ingest.auth import hash_api_key, purge_api_key_cache
from app.schemas.apikeys import (
    ApiKeyItem,
    ApiKeyListResponse,
    CreateApiKeyRequest,
    CreateApiKeyResponse,
)

logger = logging.getLogger("microinsight.api.apikeys")
router = APIRouter(prefix="/api/v1/api-keys", tags=["Ingestion API Keys"])


@router.get("", response_model=ApiKeyListResponse)
async def list_api_keys(session: AuthenticatedSession = Depends(get_current_session)):
    """Lists ingestion API keys for the active organization under RLS transaction."""
    async with tenant_transaction(session.org_id) as conn:
        rows = await conn.fetch(
            """
            SELECT id, name, key_prefix, is_active, created_at, last_used_at
            FROM api_keys
            WHERE org_id = $1
            ORDER BY created_at DESC;
            """,
            uuid.UUID(session.org_id)
        )

    items = [
        ApiKeyItem(
            id=str(r["id"]),
            name=r["name"],
            key_prefix=r["key_prefix"],
            is_active=r["is_active"],
            created_at=r["created_at"].isoformat(),
            last_used_at=r["last_used_at"].isoformat() if r["last_used_at"] else None,
        )
        for r in rows
    ]
    return ApiKeyListResponse(api_keys=items)


@router.post("", response_model=CreateApiKeyResponse)
async def create_api_key(
    req: CreateApiKeyRequest,
    session: AuthenticatedSession = Depends(require_owner_session)
):
    """Generates a new ingestion API key (Owner-only). Returns raw live key once."""
    raw_key = f"pk_live_{secrets.token_hex(24)}"
    key_prefix = raw_key[:12]
    key_hash = hash_api_key(raw_key)
    org_uuid = uuid.UUID(session.org_id)

    async with tenant_transaction(session.org_id) as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO api_keys (id, org_id, name, key_hash, key_prefix, is_active)
            VALUES (gen_random_uuid(), $1, $2, $3, $4, true)
            RETURNING id, name, key_prefix, created_at;
            """,
            org_uuid, req.name, key_hash, key_prefix
        )

    return CreateApiKeyResponse(
        id=str(row["id"]),
        name=row["name"],
        key_prefix=row["key_prefix"],
        api_key=raw_key,
        created_at=row["created_at"].isoformat(),
    )


@router.delete("/{key_id}")
async def revoke_api_key(
    key_id: str,
    session: AuthenticatedSession = Depends(require_owner_session)
):
    """Revokes an API key and immediately purges it from the Redis cache (Owner-only)."""
    try:
        k_uuid = uuid.UUID(key_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")

    async with tenant_transaction(session.org_id) as conn:
        row = await conn.fetchrow(
            """
            SELECT id, key_hash
            FROM api_keys
            WHERE id = $1 AND org_id = $2;
            """,
            k_uuid, uuid.UUID(session.org_id)
        )
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")

        key_hash = row["key_hash"]
        await conn.execute("UPDATE api_keys SET is_active = false WHERE id = $1;", k_uuid)

    # Immediately purge from Redis cache
    await purge_api_key_cache(key_hash)
    return {"status": "ok", "message": "API key revoked and cache purged successfully"}
