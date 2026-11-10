"""Idempotent alert dispatcher for Slack, Generic Webhook, and Email destinations.

Security & compliance:
- Bounded retries with exponential backoff and permanent 'failed' state in alert_dispatches.
- Idempotency key per incident/policy/kind/window enforced in Redis.
- Config decryption with Authenticated Additional Data (AAD).
- Never leaks decrypted credentials in logs or payloads.
"""

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple

import asyncpg
import redis.asyncio as aioredis

from app.core.encryption import decrypt_destination_config
from app.notifications.email import email_service
from app.notifications.slack import send_slack_notification
from app.notifications.webhook import send_generic_webhook

logger = logging.getLogger("microinsight.notifications.dispatcher")

MAX_RETRIES = 3
INITIAL_BACKOFF_SECONDS = 0.5


async def dispatch_single_destination(
    destination_type: str,
    decrypted_config: Dict[str, Any],
    incident: Dict[str, Any],
    dispatch_kind: str = "initial",
    transport: Optional[Any] = None,
) -> Tuple[int, str]:
    """Sends notification to one destination based on type."""
    if destination_type == "slack":
        webhook_url = decrypted_config.get("webhook_url", "")
        if not webhook_url:
            raise ValueError("Slack destination config missing 'webhook_url'")
        code = await send_slack_notification(webhook_url, incident, dispatch_kind, transport=transport)
        return code, "Delivered to Slack"

    elif destination_type == "webhook":
        url = decrypted_config.get("url", "")
        secret = decrypted_config.get("signing_secret")
        if not url:
            raise ValueError("Webhook destination config missing 'url'")
        code, text = await send_generic_webhook(url, secret, incident, dispatch_kind, transport=transport)
        return code, text

    elif destination_type == "email":
        recipients = decrypted_config.get("recipients", [])
        if not recipients:
            raise ValueError("Email destination config missing 'recipients'")
        for email in recipients:
            await email_service.send_incident_alert_email(email, incident, dispatch_kind)
        return 200, f"Delivered to {len(recipients)} recipients"

    else:
        raise ValueError(f"Unsupported destination type '{destination_type}'")


async def execute_dispatch_with_retries(
    conn: asyncpg.Connection,
    org_id: str,
    destination_id: uuid.UUID,
    incident_id: Optional[uuid.UUID],
    destination_type: str,
    decrypted_config: Dict[str, Any],
    incident: Dict[str, Any],
    dispatch_type: str = "initial",
    idempotency_key: Optional[str] = None,
    transport: Optional[Any] = None,
) -> Tuple[bool, int, str]:
    """
    Executes dispatch with bounded retries and records audit in alert_dispatches.
    Terminal state: 'delivered' or 'failed'.
    Strictly prevents duplicate notifications via PostgreSQL unique constraint on idempotency_key.
    """
    org_uuid = uuid.UUID(org_id) if isinstance(org_id, str) else org_id
    dispatch_id = uuid.uuid4()
    now_utc = datetime.now(timezone.utc)

    # Set tenant context for RLS enforcement
    await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_uuid))

    # Insert pending dispatch record with DB unique constraint protection
    try:
        await conn.execute(
            """
            INSERT INTO alert_dispatches (
                id, org_id, destination_id, incident_id, dispatch_type, status,
                attempt_count, payload_preview, idempotency_key, dispatched_at, created_at
            ) VALUES (
                $1, $2, $3, $4, $5, 'pending', 1, $6::jsonb, $7, $8, $8
            );
            """,
            dispatch_id,
            org_uuid,
            destination_id,
            incident_id,
            dispatch_type,
            json.dumps({
                "title": incident.get("title", ""),
                "severity": incident.get("severity", ""),
                "destination_type": destination_type,
            }),
            idempotency_key,
            now_utc,
        )
    except asyncpg.exceptions.UniqueViolationError:
        logger.info(
            f"Alert dispatch already processed for idempotency key '{idempotency_key}'. Skipping duplicate notification."
        )
        return False, 409, "Duplicate dispatch suppressed by database unique constraint"

    last_error = ""
    status_code = 0

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            status_code, msg = await dispatch_single_destination(
                destination_type, decrypted_config, incident, dispatch_kind=dispatch_type, transport=transport
            )
            if status_code in (200, 201, 202, 204):
                # Success
                await conn.execute(
                    """
                    UPDATE alert_dispatches
                    SET status = 'delivered', attempt_count = $1, dispatched_at = now()
                    WHERE id = $2;
                    """,
                    attempt,
                    dispatch_id,
                )
                logger.info(f"Alert dispatch {dispatch_id} delivered successfully (attempt {attempt})")
                return True, status_code, msg
            else:
                last_error = f"HTTP {status_code}: {msg[:200]}"
        except Exception as e:
            last_error = str(e)
            logger.warning(f"Dispatch attempt {attempt}/{MAX_RETRIES} failed for {destination_id}: {last_error}")

        if attempt < MAX_RETRIES:
            await asyncio.sleep(INITIAL_BACKOFF_SECONDS * (2 ** (attempt - 1)))

    # Terminal failure
    await conn.execute(
        """
        UPDATE alert_dispatches
        SET status = 'failed', attempt_count = $1, error_message = $2, dispatched_at = now()
        WHERE id = $3;
        """,
        MAX_RETRIES,
        last_error,
        dispatch_id,
    )
    logger.error(f"Alert dispatch {dispatch_id} failed permanently after {MAX_RETRIES} attempts: {last_error}")
    return False, status_code or 500, last_error


async def dispatch_incident_alerts(
    conn: asyncpg.Connection,
    redis: aioredis.Redis,
    incident_id: uuid.UUID,
    org_id: str,
    dispatch_kind: str = "initial",
    transport: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """
    Evaluates enabled alert policies for an incident, checks Redis idempotency cooldown,
    and dispatches notifications to matching destinations.
    """
    org_uuid = uuid.UUID(org_id) if isinstance(org_id, str) else org_id
    await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_uuid))

    # 1. Fetch incident telemetry
    inc = await conn.fetchrow(
        """
        SELECT i.id, i.title, i.status, i.severity, i.confidence_score, i.started_at,
               s.name AS root_service_name
        FROM incidents i
        LEFT JOIN services s ON s.id = i.root_service_id
        WHERE i.id = $1 AND i.org_id = $2;
        """,
        incident_id,
        org_uuid
    )
    if not inc:
        logger.warning(f"Incident {incident_id} not found for alert dispatch")
        return []

    incident_payload = {
        "id": str(inc["id"]),
        "title": inc["title"],
        "severity": inc["severity"],
        "status": inc["status"],
        "root_cause_service": inc["root_service_name"] or "unknown",
        "confidence": float(inc["confidence_score"] or 0.0),
        "started_at": inc["started_at"].isoformat() if inc["started_at"] else "",
        "url": f"https://app.microinsight.io/incidents/{inc['id']}",
    }

    # 2. Fetch matching active policies
    policies = await conn.fetch(
        """
        SELECT ap.id, ap.name, ap.severity_threshold, ap.cooldown_minutes, ap.escalation_minutes,
               ad.id AS dest_id, ad.destination_type, ad.config_encrypted, ad.name AS dest_name
        FROM alert_policies ap
        JOIN alert_destinations ad ON ad.id = ap.destination_id
        WHERE ap.org_id = $1 AND ap.is_enabled = true AND ad.is_active = true;
        """,
        org_uuid
    )

    sev_order = {"critical": 3, "high": 3, "major": 2, "medium": 2, "minor": 1, "low": 1}
    inc_sev_level = sev_order.get(str(inc["severity"]).lower(), 2)

    results = []

    for pol in policies:
        pol_thresh_level = sev_order.get(str(pol["severity_threshold"]).lower(), 2)
        if inc_sev_level < pol_thresh_level:
            continue  # Below severity threshold

        cooldown_mins = max(pol["cooldown_minutes"], 1)
        cooldown_secs = cooldown_mins * 60
        bucket_window = int(time.time() // cooldown_secs)

        # Idempotency key: {incident_id}:{policy_id}:{dispatch_kind}:{bucket_window}
        idempotency_key = f"alert_dispatch:{incident_id}:{pol['id']}:{dispatch_kind}:{bucket_window}"
        acquired = await redis.set(idempotency_key, "1", nx=True, ex=cooldown_secs)
        if not acquired:
            logger.info(f"Skipping duplicate alert dispatch for policy {pol['id']} (cooldown window active)")
            results.append({"policy_id": str(pol["id"]), "status": "cooldown_skipped"})
            continue

        # Decrypt destination config with AAD
        try:
            decrypted = decrypt_destination_config(
                pol["config_encrypted"], str(org_uuid), str(pol["dest_id"])
            )
        except Exception as e:
            logger.error(f"Failed to decrypt destination {pol['dest_id']}: {e}")
            results.append({"policy_id": str(pol["id"]), "status": "decryption_failed", "error": str(e)})
            continue

        success, code, msg = await execute_dispatch_with_retries(
            conn=conn,
            org_id=str(org_uuid),
            destination_id=pol["dest_id"],
            incident_id=incident_id,
            destination_type=pol["destination_type"],
            decrypted_config=decrypted,
            incident=incident_payload,
            dispatch_type=dispatch_kind,
            idempotency_key=idempotency_key,
            transport=transport,
        )
        results.append({
            "policy_id": str(pol["id"]),
            "destination_id": str(pol["dest_id"]),
            "status": "delivered" if success else "failed",
            "status_code": code,
            "message": msg,
        })

    return results


async def check_and_dispatch_escalations(
    conn: asyncpg.Connection,
    redis: aioredis.Redis,
    now: Optional[datetime] = None,
    transport: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """
    Checks active unacknowledged incidents and triggers escalation notifications
    if unacknowledged after policy.escalation_minutes. Acknowledged or resolved
    incidents strictly DO NOT trigger escalations.
    """
    now_utc = now or datetime.now(timezone.utc)
    results = []
    sev_order = {"critical": 3, "high": 3, "major": 2, "medium": 2, "minor": 1, "low": 1}

    # Discover active tenants via SECURITY DEFINER function to respect RLS
    org_rows = await conn.fetch("SELECT org_id FROM list_active_org_ids();")

    for org_row in org_rows:
        org_uuid = org_row["org_id"]
        org_id = str(org_uuid)
        await conn.execute("SELECT set_config('app.current_org_id', $1, false);", org_id)

        # Find active policies with escalation enabled (>0 minutes) for this tenant
        policies = await conn.fetch(
            """
            SELECT ap.id, ap.org_id, ap.name, ap.severity_threshold, ap.escalation_minutes,
                   ad.id AS dest_id, ad.destination_type, ad.config_encrypted, ad.name AS dest_name
            FROM alert_policies ap
            JOIN alert_destinations ad ON ad.id = ap.destination_id
            WHERE ap.org_id = $1 AND ap.is_enabled = true AND ad.is_active = true AND ap.escalation_minutes > 0;
            """,
            org_uuid
        )

        for pol in policies:
            esc_mins = pol["escalation_minutes"]
            pol_thresh = sev_order.get(str(pol["severity_threshold"]).lower(), 2)
            cutoff_time = now_utc - timedelta(minutes=esc_mins)

            # STRICT REQUIREMENT: Only unacknowledged incidents (status = 'open')
            incidents = await conn.fetch(
                """
                SELECT i.id, i.title, i.status, i.severity, i.confidence_score, i.started_at,
                       s.name AS root_service_name
                FROM incidents i
                LEFT JOIN services s ON s.id = i.root_service_id
                WHERE i.org_id = $1
                  AND i.status = 'open'
                  AND i.started_at <= $2;
                """,
                org_uuid,
                cutoff_time
            )

            for inc in incidents:
                inc_sev = sev_order.get(str(inc["severity"]).lower(), 2)
                if inc_sev < pol_thresh:
                    continue

                # Check if escalation was already dispatched for this incident + policy
                already_escalated = await conn.fetchval(
                    """
                    SELECT 1 FROM alert_dispatches
                    WHERE incident_id = $1 AND destination_id = $2 AND dispatch_type = 'escalation'
                    LIMIT 1;
                    """,
                    inc["id"],
                    pol["dest_id"]
                )
                if already_escalated:
                    continue

                # Decrypt config with AAD
                try:
                    decrypted = decrypt_destination_config(
                        pol["config_encrypted"], str(org_uuid), str(pol["dest_id"])
                    )
                except Exception as e:
                    logger.error(f"Failed to decrypt config during escalation: {e}")
                    continue

                incident_payload = {
                    "id": str(inc["id"]),
                    "title": inc["title"],
                    "severity": inc["severity"],
                    "status": inc["status"],
                    "root_cause_service": inc["root_service_name"] or "unknown",
                    "confidence": float(inc["confidence_score"] or 0.0),
                    "started_at": inc["started_at"].isoformat() if inc["started_at"] else "",
                    "url": f"https://app.microinsight.io/incidents/{inc['id']}",
                }

                esc_key = f"alert_dispatch:{inc['id']}:{pol['id']}:escalation"
                success, code, msg = await execute_dispatch_with_retries(
                    conn=conn,
                    org_id=org_id,
                    destination_id=pol["dest_id"],
                    incident_id=inc["id"],
                    destination_type=pol["destination_type"],
                    decrypted_config=decrypted,
                    incident=incident_payload,
                    dispatch_type="escalation",
                    idempotency_key=esc_key,
                    transport=transport,
                )
                results.append({
                    "policy_id": str(pol["id"]),
                    "incident_id": str(inc["id"]),
                    "status": "delivered" if success else "failed",
                    "status_code": code,
                    "message": msg,
                })

    return results


async def dispatch_test_alert(
    conn: asyncpg.Connection,
    destination_id: uuid.UUID,
    org_id: str
) -> Tuple[bool, int, str]:
    """Dispatches a test notification to an alert destination."""
    org_uuid = uuid.UUID(org_id) if isinstance(org_id, str) else org_id
    dest = await conn.fetchrow(
        """
        SELECT id, destination_type, config_encrypted, name
        FROM alert_destinations
        WHERE id = $1 AND org_id = $2;
        """,
        destination_id,
        org_uuid
    )
    if not dest:
        raise ValueError("Alert destination not found")

    decrypted = decrypt_destination_config(
        dest["config_encrypted"], str(org_uuid), str(dest["id"])
    )

    test_incident = {
        "id": str(uuid.uuid4()),
        "title": "MicroInsight Test Alert Delivery",
        "severity": "critical",
        "status": "open",
        "root_cause_service": "test-service",
        "confidence": 0.95,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "url": "https://app.microinsight.io/alerts/test",
        "affected_services": ["test-service"],
    }

    return await execute_dispatch_with_retries(
        conn=conn,
        org_id=str(org_uuid),
        destination_id=destination_id,
        incident_id=None,
        destination_type=dest["destination_type"],
        decrypted_config=decrypted,
        incident=test_incident,
        dispatch_type="test",
    )
