import logging
import time
import uuid
from typing import Optional
from fastapi import APIRouter, HTTPException, status, Depends, Query, Response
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


@router.delete("/members/{user_id}")
async def remove_member(
    user_id: str,
    session: AuthenticatedSession = Depends(require_owner_session)
):
    """Removes a member from the organization (Owner-only). Prevents removing the last owner."""
    try:
        target_uuid = uuid.UUID(user_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")

    async with tenant_transaction(session.org_id) as conn:
        # Check target member existence & role
        target_member = await conn.fetchrow(
            "SELECT role FROM organization_members WHERE org_id = $1 AND user_id = $2;",
            uuid.UUID(session.org_id), target_uuid
        )
        if not target_member:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")

        if target_member["role"] == "Owner":
            owner_count = await conn.fetchval(
                "SELECT count(*) FROM organization_members WHERE org_id = $1 AND role = 'Owner';",
                uuid.UUID(session.org_id)
            )
            if owner_count <= 1:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot remove the last owner of an organization"
                )

        await conn.execute(
            "DELETE FROM organization_members WHERE org_id = $1 AND user_id = $2;",
            uuid.UUID(session.org_id), target_uuid
        )

    # Invalidate session cache for the removed user
    try:
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            s_rows = await conn.fetch(
                "SELECT session_token_hash FROM sessions WHERE user_id = $1 AND org_id = $2;",
                target_uuid, uuid.UUID(session.org_id)
            )
        redis = await get_redis_client()
        for s in s_rows:
            await redis.delete(f"session:{s['session_token_hash']}")
    except Exception as e:
        logger.warning(f"Could not purge sessions for removed member {target_uuid}: {e}")

    return {"status": "ok", "message": "Member removed successfully"}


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
        # Check if target email belongs to an existing member of this organization
        existing_member = await conn.fetchrow(
            """
            SELECT om.user_id FROM organization_members om
            JOIN users u ON om.user_id = u.id
            WHERE om.org_id = $1 AND lower(u.email) = $2;
            """,
            org_uuid, normalized_email
        )
        if existing_member:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User is already a member of this organization"
            )

        # Check if user already has an active pending invitation
        existing_invite = await conn.fetchrow(
            """
            SELECT id FROM invitations
            WHERE org_id = $1 AND lower(email) = $2 AND accepted_at IS NULL AND expires_at > now();
            """,
            org_uuid, normalized_email
        )
        if existing_invite:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="An active invitation has already been sent to this email address"
            )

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
        s_row = await conn.fetchrow(
            "UPDATE sessions SET org_id = $1 WHERE id = $2 RETURNING session_token_hash;",
            joined_org_id, uuid.UUID(session.session_id)
        )

    if s_row:
        redis = await get_redis_client()
        await redis.delete(f"session:{s_row['session_token_hash']}")

    return {
        "status": "ok",
        "message": "Invitation accepted successfully",
        "org_id": str(joined_org_id)
    }


async def check_onboarding_rate_limit(
    session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    """
    Enforces per-user rate limit on onboarding ingestion check:
    30 requests per minute. Returns HTTP 429 when limit is exceeded.
    """
    redis = await get_redis_client()
    current_minute = int(time.time() // 60)
    limit = 30
    cache_key = f"ratelimit:onboarding:ingestion_check:{session.user_id}:{current_minute}"
    pipe = redis.pipeline()
    pipe.incr(cache_key)
    pipe.expire(cache_key, 65)
    results = await pipe.execute()
    if results[0] > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many ingestion check requests. Please slow down and try again shortly.",
            headers={"Retry-After": "60"},
        )
    return session


# Onboarding Ingestion Check
onboarding_router = APIRouter(prefix="/api/v1/onboarding", tags=["Onboarding"])


@onboarding_router.get("/ingestion-check", response_model=IngestionCheckResponse)
async def check_ingestion(
    key_id: Optional[str] = Query(None),
    session: AuthenticatedSession = Depends(check_onboarding_rate_limit)
):
    """
    Polls live ingestion status to detect incoming telemetry for the active organization.
    Queries ClickHouse bounded to a 24-hour lookback window.
    Returns distinct states:
    - wrong_key: Inactive, revoked, or mismatched API key used
    - no_data_yet: No spans, metrics, or logs received yet
    - data_without_service_name: Telemetry received without service.name ('unknown_service')
    - data_without_trace_links: Spans received without trace correlation (no parent span links)
    - success: Fully correlated telemetry with discovered service list
    """
    # 1. Check explicit key validation if key_id provided
    if key_id:
        try:
            k_uuid = uuid.UUID(key_id)
            async with tenant_transaction(session.org_id) as conn:
                k_row = await conn.fetchrow(
                    "SELECT is_active FROM api_keys WHERE id = $1 AND org_id = $2;",
                    k_uuid, uuid.UUID(session.org_id)
                )
            if not k_row or not k_row["is_active"]:
                return IngestionCheckResponse(
                    status="wrong_key",
                    message="Authentication failed: invalid, inactive, or revoked API key.",
                    services=[],
                    has_ingested_spans=False,
                    has_ingested_metrics=False,
                    has_ingested_logs=False,
                )
        except ValueError:
            return IngestionCheckResponse(
                status="wrong_key",
                message="Authentication failed: invalid API key format.",
                services=[],
                has_ingested_spans=False,
                has_ingested_metrics=False,
                has_ingested_logs=False,
            )

    # 2. Check Redis for recent failed ingestion attempt flag
    redis = await get_redis_client()
    wrong_key_flag = await redis.get(f"ingest:wrong_key:{session.org_id}")
    if wrong_key_flag:
        return IngestionCheckResponse(
            status="wrong_key",
            message="Authentication failed: invalid or mismatched API key detected during ingestion.",
            services=[],
            has_ingested_spans=False,
            has_ingested_metrics=False,
            has_ingested_logs=False,
        )

    # 3. Query ClickHouse telemetry status
    ch = clickhouse_connect.get_client(
        host=settings.CLICKHOUSE_HOST,
        port=settings.CLICKHOUSE_PORT,
        username=settings.CLICKHOUSE_USER,
        password=settings.CLICKHOUSE_PASSWORD,
        database=settings.CLICKHOUSE_DB if settings.CLICKHOUSE_DB != "default" else "microinsight_telemetry",
    )

    params = {"org_id": session.org_id}
    try:
        spans_res = ch.command(
            "SELECT count() FROM otel_spans WHERE org_id = %(org_id)s AND start_time >= now64() - INTERVAL 24 HOUR",
            parameters=params,
        )
        metrics_res = ch.command(
            "SELECT count() FROM otel_metrics WHERE org_id = %(org_id)s AND timestamp >= now64() - INTERVAL 24 HOUR",
            parameters=params,
        )
        logs_res = ch.command(
            "SELECT count() FROM otel_logs WHERE org_id = %(org_id)s AND timestamp >= now64() - INTERVAL 24 HOUR",
            parameters=params,
        )

        spans_count = int(spans_res) if isinstance(spans_res, (int, float)) else 0
        metrics_count = int(metrics_res) if isinstance(metrics_res, (int, float)) else 0
        logs_count = int(logs_res) if isinstance(logs_res, (int, float)) else 0

        has_spans = (spans_count > 0)
        has_metrics = (metrics_count > 0)
        has_logs = (logs_count > 0)

        if not (has_spans or has_metrics or has_logs):
            return IngestionCheckResponse(
                status="no_data_yet",
                message="Waiting for first data... Run the instrumentation snippet above to start sending telemetry.",
                services=[],
                has_ingested_spans=False,
                has_ingested_metrics=False,
                has_ingested_logs=False,
            )

        # Telemetry is present -> inspect service names within the 24h window
        svc_rows = ch.query(
            "SELECT groupUniqArray(service_name) FROM otel_spans WHERE org_id = %(org_id)s AND start_time >= now64() - INTERVAL 24 HOUR",
            parameters=params
        ).result_rows
        service_names = []
        if svc_rows and svc_rows[0] and svc_rows[0][0]:
            service_names = [s for s in svc_rows[0][0] if s]

        # Check if service names are missing or generic unknown
        unknown_services = {"unknown_service", "unknown-service", "unknown", ""}
        valid_services = [s for s in service_names if s not in unknown_services]

        if not valid_services and (service_names or has_spans):
            return IngestionCheckResponse(
                status="data_without_service_name",
                message="Data received but service.name is missing ('unknown_service'). Please set OTEL_SERVICE_NAME in your environment.",
                services=service_names,
                has_ingested_spans=has_spans,
                has_ingested_metrics=has_metrics,
                has_ingested_logs=has_logs,
            )

        # Check trace linking (parent spans) within the 24h window
        trace_link_res = ch.command(
            "SELECT countIf(parent_span_id != '') FROM otel_spans WHERE org_id = %(org_id)s AND start_time >= now64() - INTERVAL 24 HOUR",
            parameters=params
        )
        trace_link_count = int(trace_link_res) if isinstance(trace_link_res, (int, float)) else 0
        if spans_count > 1 and trace_link_count == 0:
            return IngestionCheckResponse(
                status="data_without_trace_links",
                message="Spans received without trace correlation (no parent span links). Ensure distributed tracing context propagation is enabled.",
                services=valid_services or service_names,
                has_ingested_spans=has_spans,
                has_ingested_metrics=has_metrics,
                has_ingested_logs=has_logs,
            )

        # Success with service list
        return IngestionCheckResponse(
            status="success",
            message="Telemetry ingested successfully!",
            services=sorted(list(set(valid_services or service_names))),
            has_ingested_spans=has_spans,
            has_ingested_metrics=has_metrics,
            has_ingested_logs=has_logs,
        )

    finally:
        ch.close()


def purge_clickhouse_org_telemetry(org_id: str) -> None:
    """Permanently purges all telemetry partition rows for an organization from ClickHouse."""
    import os
    client = clickhouse_connect.get_client(
        host=settings.CLICKHOUSE_HOST,
        port=settings.CLICKHOUSE_PORT,
        username=os.getenv("CLICKHOUSE_ADMIN_USER", "microinsight_admin"),
        password=os.getenv("CLICKHOUSE_ADMIN_PASSWORD", "ch_admin_secret_dev_789"),
        database=settings.CLICKHOUSE_DB,
    )
    try:
        tables = [
            "otel_spans",
            "otel_logs",
            "otel_metrics",
            "service_metrics_1m",
            "service_dependencies_windowed",
        ]
        params = {"org_id": uuid.UUID(org_id)}
        for tbl in tables:
            try:
                client.command(f"ALTER TABLE {tbl} DELETE WHERE org_id = %(org_id)s", parameters=params)
            except Exception as e:
                logger.warning(f"Could not purge table {tbl} for org {org_id}: {e}")
    finally:
        client.close()


@router.delete("/current")
async def delete_current_org(
    response: Response,
    session: AuthenticatedSession = Depends(require_owner_session)
):
    """
    Permanently deletes the active organization and all its data (Owner-only):
    1. Cascades deletion of all PostgreSQL tenant rows (members, invites, keys, incidents, rules).
    2. Executes ClickHouse mutations to permanently delete all raw and rolled-up telemetry.
    3. Purges active sessions and caches in Redis.
    4. Clears auth session cookies.
    """
    org_uuid = uuid.UUID(session.org_id)
    pool = await get_pg_pool()

    # 1. Purge ClickHouse telemetry
    try:
        purge_clickhouse_org_telemetry(session.org_id)
    except Exception as e:
        logger.error(f"Error purging ClickHouse telemetry for org {session.org_id}: {e}")

    # 2. Delete PostgreSQL organization record (cascading across foreign keys)
    async with pool.acquire() as conn:
        key_rows = await conn.fetch("SELECT key_hash FROM api_keys WHERE org_id = $1;", org_uuid)
        session_rows = await conn.fetch("SELECT session_token_hash FROM sessions WHERE org_id = $1;", org_uuid)

        # Delete org row which cascades to all tables
        await conn.execute("DELETE FROM organizations WHERE id = $1;", org_uuid)

    # 3. Purge Redis keys
    try:
        redis = await get_redis_client()
        for k in key_rows:
            await redis.delete(f"apikey:{k['key_hash']}")
        for s in session_rows:
            await redis.delete(f"session:{s['session_token_hash']}")
    except Exception as e:
        logger.warning(f"Error purging Redis keys for org {session.org_id}: {e}")

    # 4. Clear auth cookies
    response.delete_cookie("session_token", path="/")
    response.delete_cookie("csrf_token", path="/")

    return {
        "status": "ok",
        "message": f"Organization '{session.org_id}' and all associated telemetry permanently deleted."
    }

