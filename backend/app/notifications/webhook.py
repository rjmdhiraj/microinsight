"""Generic outgoing webhook integration with HMAC-SHA256 signature headers.

Security & compliance:
- Signs timestamp and body with HMAC-SHA256: X-MicroInsight-Signature-256: t=<timestamp>,v1=<signature>
- Anti-replay timestamp header: X-MicroInsight-Timestamp: <timestamp>
- SSRF protection: resolves destination IP, checks blacklist, connects directly with Host/SNI.
"""

import hashlib
import hmac
import json
import logging
import time
import uuid
from typing import Any, Dict, Optional, Tuple
from app.core.ssrf import safe_dispatch_http

logger = logging.getLogger("microinsight.notifications.webhook")


def compute_webhook_signature(secret: str, timestamp: str, body_str: str) -> str:
    """Computes HMAC-SHA256 signature over timestamp and body."""
    payload_to_sign = f"{timestamp}.{body_str}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload_to_sign, hashlib.sha256).hexdigest()


def verify_webhook_signature(secret: str, signature_header: str, body_str: str, tolerance_seconds: int = 300) -> bool:
    """Helper to verify webhook signatures for receiver tests."""
    if not signature_header or "t=" not in signature_header or "v1=" not in signature_header:
        return False
    try:
        parts = dict(item.split("=", 1) for item in signature_header.split(","))
        t_str = parts.get("t")
        expected_sig = parts.get("v1")
        if not t_str or not expected_sig:
            return False

        # Check timestamp freshness if tolerance is set
        if tolerance_seconds > 0:
            ts = int(t_str)
            now = int(time.time())
            if abs(now - ts) > tolerance_seconds:
                return False

        computed = compute_webhook_signature(secret, t_str, body_str)
        return hmac.compare_digest(computed, expected_sig)
    except Exception:
        return False


async def send_generic_webhook(
    url: str,
    signing_secret: Optional[str],
    incident: Dict[str, Any],
    dispatch_kind: str = "initial",
    transport: Optional[Any] = None,
) -> Tuple[int, str]:
    """Dispatches webhook payload signed with HMAC header via SSRF-safe engine."""
    now_ts = str(int(time.time()))
    payload = {
        "event_id": str(uuid.uuid4()),
        "event_type": f"incident.{dispatch_kind}",
        "timestamp": int(now_ts),
        "incident": incident,
    }
    body_str = json.dumps(payload, separators=(",", ":"))
    body_bytes = body_str.encode("utf-8")

    headers = {
        "Content-Type": "application/json",
        "X-MicroInsight-Timestamp": now_ts,
    }

    if signing_secret:
        sig = compute_webhook_signature(signing_secret, now_ts, body_str)
        headers["X-MicroInsight-Signature-256"] = f"t={now_ts},v1={sig}"

    status_code, resp_text = await safe_dispatch_http(
        url=url,
        method="POST",
        headers=headers,
        body=body_bytes,
        destination_type="webhook",
        transport=transport,
    )
    return status_code, resp_text
