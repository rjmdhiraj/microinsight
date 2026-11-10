"""Slack notification integration using incoming webhooks.

Security & compliance:
- Strictly restricted to https://hooks.slack.com
- Enforces SSRF safe dispatch directly to validated IP with SNI preservation.
- Formats rich Slack BlockKit payload summarizing root cause, confidence, and cascade impact.
"""

import json
import logging
from typing import Any, Dict, Optional
from app.core.ssrf import safe_dispatch_http

logger = logging.getLogger("microinsight.notifications.slack")


def format_slack_payload(incident: Dict[str, Any], dispatch_kind: str = "initial") -> Dict[str, Any]:
    """Formats incident telemetry into rich Slack BlockKit blocks."""
    sev = str(incident.get("severity", "medium")).upper()
    title = incident.get("title", "Telemetry Alert")
    root_svc = incident.get("root_cause_service", "unknown")
    conf = float(incident.get("confidence", 0.0))
    status_val = incident.get("status", "open").upper()
    inc_id = incident.get("id", "")
    deep_link = incident.get("url", f"https://app.microinsight.io/incidents/{inc_id}")
    aff_services = incident.get("affected_services", [root_svc])

    header_text = f"🚨 [{sev}] {title}"
    if dispatch_kind == "escalation":
        header_text = f"🔥 [ESCALATION] [{sev}] {title}"
    elif dispatch_kind == "resolved":
        header_text = f"✅ [RESOLVED] [{sev}] {title}"
    elif dispatch_kind == "test":
        header_text = f"🧪 [TEST ALERT] MicroInsight Slack Integration"

    blocks = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": header_text[:150], "emoji": True}
        },
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Root Cause:*\n`{root_svc}`"},
                {"type": "mrkdwn", "text": f"*Confidence:*\n{conf:.2f} ({'High' if conf >= 0.65 else 'Moderate'})"},
                {"type": "mrkdwn", "text": f"*Status:*\n`{status_val}`"},
                {"type": "mrkdwn", "text": f"*Impact:*\n{len(aff_services)} affected service(s)"},
            ]
        },
        {
            "type": "context",
            "elements": [
                {"type": "mrkdwn", "text": f"Incident ID: `{inc_id}` | Started: {incident.get('started_at', 'now')}"}
            ]
        },
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "View Incident Diagnosis", "emoji": True},
                    "url": deep_link,
                    "style": "danger" if sev in ("CRITICAL", "HIGH", "P1") else "primary"
                }
            ]
        }
    ]

    return {
        "text": header_text,
        "blocks": blocks,
    }


async def send_slack_notification(
    webhook_url: str,
    incident: Dict[str, Any],
    dispatch_kind: str = "initial",
    transport: Optional[Any] = None,
) -> int:
    """Dispatches Slack BlockKit alert through SSRF-safe HTTP engine."""
    payload = format_slack_payload(incident, dispatch_kind)
    body_bytes = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
    }
    status_code, resp_text = await safe_dispatch_http(
        url=webhook_url,
        method="POST",
        headers=headers,
        body=body_bytes,
        destination_type="slack",
        transport=transport,
    )
    if status_code not in (200, 204):
        logger.warning(f"Slack webhook returned non-200 status {status_code}: {resp_text[:200]}")
    return status_code
