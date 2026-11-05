"""Alert destinations and notification policies API endpoints.

RBAC Rules:
- Only 'owner' and 'member' roles exist.
- Managing destinations & policies (POST, PUT, DELETE) is Owner-only. Members receive 403 Forbidden.
- POST /api/v1/alerts/test is Owner-only and rate-limited to 5 calls/minute per organization.
- Decrypted credentials and secrets are NEVER returned to API callers.
- SSRF protection is validated on creation and dispatch.
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
import asyncpg
import redis.asyncio as aioredis

from app.core.auth import get_current_session, AuthenticatedSession, tenant_transaction
from app.core.encryption import (
    encrypt_destination_config,
    decrypt_destination_config,
    mask_destination_config,
)
from app.core.ssrf import validate_destination_url, SSRFProtectionError
from app.ingest.auth import get_redis_client
from app.notifications.dispatcher import dispatch_test_alert
from app.schemas.alerts import (
    DestinationCreateRequest,
    DestinationUpdateRequest,
    DestinationResponse,
    PolicyCreateRequest,
    PolicyUpdateRequest,
    PolicyResponse,
    AlertTestRequest,
    AlertTestResponse,
    DestinationType,
)

logger = logging.getLogger("microinsight.api.alerts")
router = APIRouter(prefix="/api/v1/alerts", tags=["Alerts & Notifications"])


def require_owner(session: AuthenticatedSession = Depends(get_current_session)) -> AuthenticatedSession:
    """Enforces that only organization owners can mutate alert settings or dispatch tests."""
    if (session.role or "").lower() != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only organization owners can perform this action"
        )
    return session


async def validate_destination_config_by_type(
    conn: asyncpg.Connection,
    org_id: str,
    dest_type: DestinationType,
    config: dict
) -> dict:
    """Validates configuration payloads against SSRF rules, Slack limits, or email member checks."""
    if dest_type == DestinationType.slack:
        url = config.get("webhook_url")
        if not url:
            raise HTTPException(status_code=400, detail="Slack destination requires 'webhook_url'")
        try:
            validate_destination_url(url, destination_type="slack")
        except SSRFProtectionError as e:
            raise HTTPException(status_code=400, detail=f"SSRF validation error for Slack webhook: {e}")
        return {"webhook_url": url}

    elif dest_type == DestinationType.webhook:
        url = config.get("url")
        if not url:
            raise HTTPException(status_code=400, detail="Webhook destination requires 'url'")
        try:
            validate_destination_url(url, destination_type="webhook")
        except SSRFProtectionError as e:
            raise HTTPException(status_code=400, detail=f"SSRF validation error for webhook URL: {e}")

        signing_secret = config.get("signing_secret") or f"whsec_{uuid.uuid4().hex}"
        return {"url": url, "signing_secret": signing_secret}

    elif dest_type == DestinationType.email:
        recipients = config.get("recipients", [])
        if not recipients or not isinstance(recipients, list):
            raise HTTPException(status_code=400, detail="Email destination requires non-empty 'recipients' list")

        # Validate against header injection and verify active org membership
        validated_recipients = []
        for r in recipients:
            clean_email = str(r).lower().strip()
            if any(c in clean_email for c in "\r\n,;"):
                raise HTTPException(status_code=400, detail=f"Prohibited control character in recipient email: {clean_email}")

            is_verified_member = await conn.fetchval(
                """
                SELECT 1
                FROM organization_members om
                JOIN users u ON u.id = om.user_id
                WHERE om.org_id = $1 AND u.email = $2 AND u.is_verified = true;
                """,
                uuid.UUID(org_id),
                clean_email
            )
            if not is_verified_member:
                raise HTTPException(
                    status_code=400,
                    detail=f"Recipient '{clean_email}' is not a verified member of this organization"
                )
            validated_recipients.append(clean_email)

        return {"recipients": validated_recipients}

    raise HTTPException(status_code=400, detail=f"Unsupported destination type: {dest_type}")


@router.get("/destinations", response_model=List[DestinationResponse])
async def list_alert_destinations(
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Lists configured alert destinations with redacted secrets."""
    async with tenant_transaction(session.org_id) as conn:
        rows = await conn.fetch(
            """
            SELECT id, org_id, destination_type, name, config_encrypted, is_active, created_at, updated_at
            FROM alert_destinations
            WHERE org_id = $1
            ORDER BY created_at DESC;
            """,
            uuid.UUID(session.org_id)
        )

    items = []
    for r in rows:
        try:
            decrypted = decrypt_destination_config(r["config_encrypted"], session.org_id, str(r["id"]))
            masked = mask_destination_config(r["destination_type"], decrypted)
        except Exception as e:
            logger.warning(f"Could not decrypt destination {r['id']}: {e}")
            masked = {"error": "Config unavailable"}

        items.append(
            DestinationResponse(
                id=str(r["id"]),
                org_id=str(r["org_id"]),
                destination_type=DestinationType(r["destination_type"]),
                name=r["name"],
                config_masked=masked,
                is_active=r["is_active"],
                created_at=r["created_at"].isoformat() if r["created_at"] else "",
                updated_at=r["updated_at"].isoformat() if r["updated_at"] else "",
            )
        )
    return items


@router.post("/destinations", response_model=DestinationResponse, status_code=status.HTTP_201_CREATED)
async def create_alert_destination(
    req: DestinationCreateRequest,
    session: AuthenticatedSession = Depends(require_owner)
):
    """Creates an encrypted alert destination (Owner-only)."""
    dest_id = uuid.uuid4()
    now_utc = datetime.now(timezone.utc)

    async with tenant_transaction(session.org_id) as conn:
        clean_config = await validate_destination_config_by_type(
            conn, session.org_id, req.destination_type, req.config
        )
        encrypted_str = encrypt_destination_config(
            clean_config, session.org_id, str(dest_id)
        )

        row = await conn.fetchrow(
            """
            INSERT INTO alert_destinations (
                id, org_id, destination_type, name, config_encrypted, is_active, created_at, updated_at
            ) VALUES (
                $1, $2, $3, $4, $5, true, $6, $6
            ) RETURNING id, org_id, destination_type, name, is_active, created_at, updated_at;
            """,
            dest_id,
            uuid.UUID(session.org_id),
            req.destination_type.value,
            req.name,
            encrypted_str,
            now_utc,
        )

    masked = mask_destination_config(req.destination_type.value, clean_config)
    return DestinationResponse(
        id=str(row["id"]),
        org_id=str(row["org_id"]),
        destination_type=DestinationType(row["destination_type"]),
        name=row["name"],
        config_masked=masked,
        is_active=row["is_active"],
        created_at=row["created_at"].isoformat() if row["created_at"] else "",
        updated_at=row["updated_at"].isoformat() if row["updated_at"] else "",
    )


@router.put("/destinations/{destination_id}", response_model=DestinationResponse)
async def update_alert_destination(
    destination_id: str,
    req: DestinationUpdateRequest,
    session: AuthenticatedSession = Depends(require_owner)
):
    """Updates an alert destination config or status (Owner-only)."""
    try:
        dest_uuid = uuid.UUID(destination_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid destination UUID")

    now_utc = datetime.now(timezone.utc)

    async with tenant_transaction(session.org_id) as conn:
        existing = await conn.fetchrow(
            """
            SELECT id, destination_type, name, is_active, config_encrypted, created_at, updated_at
            FROM alert_destinations
            WHERE id = $1 AND org_id = $2;
            """,
            dest_uuid,
            uuid.UUID(session.org_id)
        )
        if not existing:
            raise HTTPException(status_code=404, detail="Alert destination not found")

        dest_type = DestinationType(existing["destination_type"])
        new_name = req.name if req.name is not None else existing["name"]
        new_active = req.is_active if req.is_active is not None else existing["is_active"]
        new_encrypted = existing["config_encrypted"]

        if req.config is not None:
            clean_config = await validate_destination_config_by_type(
                conn, session.org_id, dest_type, req.config
            )
            new_encrypted = encrypt_destination_config(
                clean_config, session.org_id, str(dest_uuid)
            )
        else:
            clean_config = decrypt_destination_config(
                existing["config_encrypted"], session.org_id, str(dest_uuid)
            )

        updated_row = await conn.fetchrow(
            """
            UPDATE alert_destinations
            SET name = $1, is_active = $2, config_encrypted = $3, updated_at = $4
            WHERE id = $5 AND org_id = $6
            RETURNING id, org_id, destination_type, name, is_active, created_at, updated_at;
            """,
            new_name,
            new_active,
            new_encrypted,
            now_utc,
            dest_uuid,
            uuid.UUID(session.org_id),
        )

    masked = mask_destination_config(dest_type.value, clean_config)
    return DestinationResponse(
        id=str(updated_row["id"]),
        org_id=str(updated_row["org_id"]),
        destination_type=dest_type,
        name=updated_row["name"],
        config_masked=masked,
        is_active=updated_row["is_active"],
        created_at=updated_row["created_at"].isoformat() if updated_row["created_at"] else "",
        updated_at=updated_row["updated_at"].isoformat() if updated_row["updated_at"] else "",
    )


@router.delete("/destinations/{destination_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_alert_destination(
    destination_id: str,
    session: AuthenticatedSession = Depends(require_owner)
):
    """Deletes an alert destination and cascaded policies (Owner-only)."""
    try:
        dest_uuid = uuid.UUID(destination_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid destination UUID")

    async with tenant_transaction(session.org_id) as conn:
        res = await conn.execute(
            "DELETE FROM alert_destinations WHERE id = $1 AND org_id = $2;",
            dest_uuid,
            uuid.UUID(session.org_id)
        )
        if res == "DELETE 0":
            raise HTTPException(status_code=404, detail="Alert destination not found")
    return None


@router.get("/policies", response_model=List[PolicyResponse])
async def list_alert_policies(
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Lists alert policies for the organization."""
    async with tenant_transaction(session.org_id) as conn:
        rows = await conn.fetch(
            """
            SELECT ap.id, ap.org_id, ap.destination_id, ap.name, ap.severity_threshold,
                   ap.cooldown_minutes, ap.escalation_minutes, ap.is_enabled,
                   ap.created_at, ap.updated_at, ad.name AS destination_name
            FROM alert_policies ap
            LEFT JOIN alert_destinations ad ON ad.id = ap.destination_id
            WHERE ap.org_id = $1
            ORDER BY ap.created_at DESC;
            """,
            uuid.UUID(session.org_id)
        )

    return [
        PolicyResponse(
            id=str(r["id"]),
            org_id=str(r["org_id"]),
            destination_id=str(r["destination_id"]),
            destination_name=r["destination_name"],
            name=r["name"],
            severity_threshold=r["severity_threshold"],
            cooldown_minutes=r["cooldown_minutes"],
            escalation_minutes=r["escalation_minutes"] or 0,
            is_enabled=r["is_enabled"],
            created_at=r["created_at"].isoformat() if r["created_at"] else "",
            updated_at=r["updated_at"].isoformat() if r["updated_at"] else "",
        )
        for r in rows
    ]


@router.post("/policies", response_model=PolicyResponse, status_code=status.HTTP_201_CREATED)
async def create_alert_policy(
    req: PolicyCreateRequest,
    session: AuthenticatedSession = Depends(require_owner)
):
    """Creates an alert routing policy (Owner-only)."""
    try:
        dest_uuid = uuid.UUID(req.destination_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid destination_id UUID")

    now_utc = datetime.now(timezone.utc)
    policy_id = uuid.uuid4()

    async with tenant_transaction(session.org_id) as conn:
        dest = await conn.fetchrow(
            "SELECT id, name FROM alert_destinations WHERE id = $1 AND org_id = $2;",
            dest_uuid,
            uuid.UUID(session.org_id)
        )
        if not dest:
            raise HTTPException(status_code=400, detail="Destination does not exist in this organization")

        row = await conn.fetchrow(
            """
            INSERT INTO alert_policies (
                id, org_id, destination_id, name, severity_threshold, cooldown_minutes,
                escalation_minutes, is_enabled, created_at, updated_at
            ) VALUES (
                $1, $2, $3, $4, $5, $6, $7, $8, $9, $9
            ) RETURNING id, org_id, destination_id, name, severity_threshold, cooldown_minutes,
                        escalation_minutes, is_enabled, created_at, updated_at;
            """,
            policy_id,
            uuid.UUID(session.org_id),
            dest_uuid,
            req.name,
            req.severity_threshold,
            req.cooldown_minutes,
            req.escalation_minutes,
            req.is_enabled,
            now_utc,
        )

    return PolicyResponse(
        id=str(row["id"]),
        org_id=str(row["org_id"]),
        destination_id=str(row["destination_id"]),
        destination_name=dest["name"],
        name=row["name"],
        severity_threshold=row["severity_threshold"],
        cooldown_minutes=row["cooldown_minutes"],
        escalation_minutes=row["escalation_minutes"] or 0,
        is_enabled=row["is_enabled"],
        created_at=row["created_at"].isoformat() if row["created_at"] else "",
        updated_at=row["updated_at"].isoformat() if row["updated_at"] else "",
    )


@router.delete("/policies/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_alert_policy(
    policy_id: str,
    session: AuthenticatedSession = Depends(require_owner)
):
    """Deletes an alert policy (Owner-only)."""
    try:
        pol_uuid = uuid.UUID(policy_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid policy UUID")

    async with tenant_transaction(session.org_id) as conn:
        res = await conn.execute(
            "DELETE FROM alert_policies WHERE id = $1 AND org_id = $2;",
            pol_uuid,
            uuid.UUID(session.org_id)
        )
        if res == "DELETE 0":
            raise HTTPException(status_code=404, detail="Alert policy not found")
    return None


@router.post("/test", response_model=AlertTestResponse)
async def trigger_test_alert(
    req: AlertTestRequest,
    session: AuthenticatedSession = Depends(require_owner)
):
    """
    Sends a test notification to an alert destination.
    Owner-only and rate-limited to 5 requests per minute per organization.
    """
    try:
        dest_uuid = uuid.UUID(req.destination_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid destination_id UUID")

    # Rate Limiting: 5 requests per minute via Redis
    redis = await get_redis_client()
    rate_key = f"rate_limit:alerts_test:{session.org_id}"
    req_count = await redis.incr(rate_key)
    if req_count == 1:
        await redis.expire(rate_key, 60)

    if req_count > 5:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Test alert rate limit exceeded (maximum 5 tests per minute)"
        )

    async with tenant_transaction(session.org_id) as conn:
        try:
            success, code, msg = await dispatch_test_alert(conn, dest_uuid, session.org_id)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            logger.error(f"Test alert failed: {e}")
            return AlertTestResponse(
                success=False,
                status_code=500,
                message=f"Delivery failed: {e}",
                dispatched_at=datetime.now(timezone.utc).isoformat(),
            )

    return AlertTestResponse(
        success=success,
        status_code=code,
        message=msg,
        dispatched_at=datetime.now(timezone.utc).isoformat(),
    )
