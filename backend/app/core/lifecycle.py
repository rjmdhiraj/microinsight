"""Incident lifecycle management: auto-resolve with hysteresis and audit logging."""
import logging
import uuid
from datetime import datetime, timezone, timedelta
from typing import List, Optional

logger = logging.getLogger("microinsight.lifecycle")


async def auto_resolve_cleared_incidents(
    conn,
    org_id: str,
    quiet_minutes: int = 15,
) -> List[uuid.UUID]:
    """
    Auto-resolves open or acknowledged incidents if all connected services have had
    zero active/confirmed anomalies for at least `quiet_minutes` (hysteresis window).
    Records an 'auto_resolved' audit event in incident_events.
    """
    now_utc = datetime.now(timezone.utc)
    threshold_time = now_utc - timedelta(minutes=quiet_minutes)
    org_uuid = uuid.UUID(org_id) if isinstance(org_id, str) else org_id

    # 1. Fetch active incidents (open or acknowledged)
    inc_rows = await conn.fetch(
        """
        SELECT i.id, i.started_at, i.root_service_id, i.service_id,
               array_agg(DISTINCT ia.service_id) FILTER (WHERE ia.service_id IS NOT NULL) AS affected_sids
        FROM incidents i
        LEFT JOIN incident_anomalies ia ON ia.incident_id = i.id
        WHERE i.org_id = $1
          AND i.status IN ('open', 'acknowledged')
        GROUP BY i.id, i.started_at, i.root_service_id, i.service_id;
        """,
        org_uuid
    )

    resolved_ids: List[uuid.UUID] = []

    for row in inc_rows:
        inc_id = row["id"]
        # If incident just started within quiet_minutes, it has not met hysteresis
        if (now_utc - row["started_at"]).total_seconds() < quiet_minutes * 60:
            continue

        # Collect all service IDs linked to this incident
        linked_sids = set(row["affected_sids"] or [])
        if row["root_service_id"]:
            linked_sids.add(row["root_service_id"])
        if row["service_id"]:
            linked_sids.add(row["service_id"])
        linked_sids.discard(None)

        # Check if any linked service has recent anomalies in the last quiet_minutes
        recent_anomalies = 0
        if linked_sids:
            recent_anomalies = await conn.fetchval(
                """
                SELECT count(*)
                FROM anomalies
                WHERE org_id = $1
                  AND service_id = ANY($2::uuid[])
                  AND status IN ('active', 'confirmed', 'pending')
                  AND onset_bucket >= $3;
                """,
                org_uuid,
                list(linked_sids),
                threshold_time
            )

        if recent_anomalies == 0:
            # Auto-resolve
            await conn.execute(
                """
                UPDATE incidents
                SET status = 'resolved',
                    resolved_at = $1,
                    updated_at = $1
                WHERE id = $2 AND org_id = $3;
                """,
                now_utc,
                inc_id,
                org_uuid
            )

            # Record event in incident_events
            await conn.execute(
                """
                INSERT INTO incident_events (
                    id, org_id, incident_id, event_type, actor_user_id, description, payload, created_at
                ) VALUES (
                    gen_random_uuid(), $1, $2, 'auto_resolved', NULL,
                    $3, $4::jsonb, $5
                );
                """,
                org_uuid,
                inc_id,
                f"Incident auto-resolved after anomalies stayed clear for {quiet_minutes} minutes",
                f'{{"quiet_minutes": {quiet_minutes}, "resolved_at": "{now_utc.isoformat()}"}}',
                now_utc
            )
            resolved_ids.append(inc_id)
            logger.info(f"Auto-resolved incident {inc_id} (quiet for {quiet_minutes}m)")

    return resolved_ids
