import logging
import uuid
from typing import Optional
from fastapi import APIRouter, HTTPException, status, Depends
import clickhouse_connect

from app.config import settings
from app.core.security import generate_token, hash_token
from app.core.auth import get_current_session, require_owner_session, AuthenticatedSession, tenant_transaction
from app.ingest.auth import get_pg_pool, get_redis_client
from app.notifications.email import email_service
from app.schemas.orgs import (
    OrgDetailResponse,
    OrgUpdateRequest,
    OrgMemberItem,
    OrgMemberListResponse,
    CreateInviteRequest,
    InviteItem,
    InviteListResponse,
    IngestionCheckResponse,
)

logger = logging.getLogger("microinsight.api.orgs")
router = APIRouter(prefix="/api/v1/orgs", tags=["Organizations & Members"])


@router.get("/current", response_model=OrgDetailResponse)
async def get_current_org(session: AuthenticatedSession = Depends(get_current_session)):
    """Fetches details of the active organization."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, name, slug, is_active, created_at
            FROM organizations
            WHERE id = $1;
            """,
            uuid.UUID(session.org_id)
        )

    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")

    return OrgDetailResponse(
        id=str(row["id"]),
        name=row["name"],
        slug=row["slug"],
        is_active=row["is_active"],
        created_at=row["created_at"].isoformat(),
    )


@router.patch("/current", response_model=OrgDetailResponse)
async def update_current_org(
    req: OrgUpdateRequest,
    session: AuthenticatedSession = Depends(require_owner_session)
):
    """Updates organization name or slug (Owner-only)."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT id, name, slug, is_active, created_at FROM organizations WHERE id = $1;", uuid.UUID(session.org_id))
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")

        new_name = req.name if req.name is not None else row["name"]
        new_slug = req.slug if req.slug is not None else row["slug"]

        updated = await conn.fetchrow(
            """
            UPDATE organizations
            SET name = $1, slug = $2, updated_at = now()
            WHERE id = $3
            RETURNING id, name, slug, is_active, created_at;
            """,
            new_name, new_slug, row["id"]
        )

    return OrgDetailResponse(
        id=str(updated["id"]),
        name=updated["name"],
        slug=updated["slug"],
        is_active=updated["is_active"],
        created_at=updated["created_at"].isoformat(),
    )


@router.get("/members", response_model=OrgMemberListResponse)
async def list_members(session: AuthenticatedSession = Depends(get_current_session)):
    """Lists organization members under RLS transaction."""
    async with tenant_transaction(session.org_id) as conn:
        rows = await conn.fetch(
            """
            SELECT om.user_id, u.email, u.full_name, om.role, om.joined_at
            FROM organization_members om
            JOIN users u ON om.user_id = u.id
            WHERE om.org_id = $1
            ORDER BY om.joined_at ASC;
            """,
            uuid.UUID(session.org_id)
        )

    items = []
    for r in rows:
        items.append(OrgMemberItem(
            user_id=str(r["user_id"]),
            email=r["email"],
            full_name=r["full_name"],
            role=r["role"],
            joined_at=r["joined_at"].isoformat(),
        ))
    return OrgMemberListResponse(members=items)


@router.get("/invites", response_model=InviteListResponse)
async def list_invites(session: AuthenticatedSession = Depends(get_current_session)):
    """Lists pending invitations for the current organization under RLS transaction."""
    async with tenant_transaction(session.org_id) as conn:
        rows = await conn.fetch(
            """
            SELECT id, email, role, expires_at, created_at
            FROM invitations
            WHERE org_id = $1 AND accepted_at IS NULL AND expires_at > now()
            ORDER BY created_at DESC;
            """,
            uuid.UUID(session.org_id)
        )

    items = [
        InviteItem(
            id=str(r["id"]),
            email=r["email"],
            role=r["role"],
            expires_at=r["expires_at"].isoformat(),
            created_at=r["created_at"].isoformat(),
        )
        for r in rows
    ]
    return InviteListResponse(invites=items)


@router.post("/invites", response_model=InviteItem)
async def create_invite(
    req: CreateInviteRequest,
    session: AuthenticatedSession = Depends(require_owner_session)
):
    """Creates a new member invitation under RLS transaction (Owner-only)."""
    normalized_email = req.email.lower().strip()
    token = generate_token(32)
    token_hash = hash_token(token)
    org_uuid = uuid.UUID(session.org_id)
    user_uuid = uuid.UUID(session.user_id)

    async with tenant_transaction(session.org_id) as conn:
        # Fetch org name
        org_row = await conn.fetchrow("SELECT name FROM organizations WHERE id = $1;", org_uuid)
        org_name = org_row["name"] if org_row else "MicroInsight"

        row = await conn.fetchrow(
            """
            INSERT INTO invitations (id, org_id, email, role, token_hash, invited_by_user_id, expires_at)
            VALUES (gen_random_uuid(), $1, $2, $3, $4, $5, now() + INTERVAL '7 days')
            RETURNING id, email, role, expires_at, created_at;
            """,
            org_uuid, normalized_email, req.role, token_hash, user_uuid
        )

    # Send invitation email via mockable email service
    await email_service.send_invitation_email(normalized_email, org_name, token)

    return InviteItem(
        id=str(row["id"]),
        email=row["email"],
        role=row["role"],
        expires_at=row["expires_at"].isoformat(),
        created_at=row["created_at"].isoformat(),
    )


@router.delete("/invites/{invite_id}")
async def revoke_invite(
    invite_id: str,
    session: AuthenticatedSession = Depends(require_owner_session)
):
    """Revokes a pending invitation under RLS transaction (Owner-only)."""
    try:
        inv_uuid = uuid.UUID(invite_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found")

    async with tenant_transaction(session.org_id) as conn:
        deleted = await conn.execute(
            """
            DELETE FROM invitations
            WHERE id = $1 AND org_id = $2;
            """,
            inv_uuid, uuid.UUID(session.org_id)
        )

    if deleted == "DELETE 0":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found")

    return {"status": "ok", "message": "Invitation revoked successfully"}


@router.post("/invites/{token}/accept")
async def accept_invite(
    token: str,
    session: AuthenticatedSession = Depends(get_current_session)
):
    """
    Accepts invitation and adds user to organization.
    Executes PostgreSQL SECURITY DEFINER function accept_invitation.
    Strictly verifies token expiry, single-use, user verification, and email matching.
    """
    token_hash = hash_token(token)
    pool = await get_pg_pool()

    try:
        async with pool.acquire() as conn:
            joined_org_id = await conn.fetchval(
                "SELECT accept_invitation($1, $2, $3);",
                token_hash, uuid.UUID(session.user_id), session.email
            )
    except Exception as e:
        err_msg = str(e)
        logger.warning(f"accept_invitation rejected: {err_msg}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unable to accept invitation: {err_msg}"
        )

    # Update active session org_id in DB and purge Redis cache
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE sessions SET org_id = $1 WHERE id = $2;",
            joined_org_id, uuid.UUID(session.session_id)
        )

    redis = await get_redis_client()
    raw_token = session.session_id  # Purge all cached sessions for user
    # Update current session cache
    token_hash_current = hash_token(session.session_id)
    await redis.delete(f"session:{token_hash_current}")

    return {
        "status": "ok",
        "message": "Invitation accepted successfully",
        "org_id": str(joined_org_id)
    }


# Onboarding Ingestion Check
onboarding_router = APIRouter(prefix="/api/v1/onboarding", tags=["Onboarding"])


@onboarding_router.get("/ingestion-check", response_model=IngestionCheckResponse)
async def check_ingestion(session: AuthenticatedSession = Depends(get_current_session)):
    """Polls ingestion status to detect incoming telemetry for the active organization."""
    ch = clickhouse_connect.get_client(
        host=settings.CLICKHOUSE_HOST,
        port=settings.CLICKHOUSE_PORT,
        username=settings.CLICKHOUSE_USER,
        password=settings.CLICKHOUSE_PASSWORD,
        database=settings.CLICKHOUSE_DB if settings.CLICKHOUSE_DB != "default" else "microinsight_telemetry",
    )

    params = {"org_id": session.org_id}
    try:
        spans_res = ch.command("SELECT count() FROM otel_spans WHERE org_id = %(org_id)s", parameters=params)
        metrics_res = ch.command("SELECT count() FROM otel_metrics WHERE org_id = %(org_id)s", parameters=params)
        logs_res = ch.command("SELECT count() FROM otel_logs WHERE org_id = %(org_id)s", parameters=params)
    finally:
        ch.close()

    return IngestionCheckResponse(
        has_ingested_spans=(spans_res > 0),
        has_ingested_metrics=(metrics_res > 0),
        has_ingested_logs=(logs_res > 0),
    )
