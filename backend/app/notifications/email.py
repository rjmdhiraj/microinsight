import json
import logging
from dataclasses import dataclass
from typing import List, Optional
from app.config import settings
from app.ingest.auth import get_redis_client

logger = logging.getLogger("microinsight.notifications.email")


@dataclass
class EmailMessage:
    to_email: str
    subject: str
    body: str
    token: Optional[str] = None


class EmailService:
    """Mockable email service storing outbound emails in an in-memory outbox and Redis for test fixtures."""

    def __init__(self):
        self.mock_outbox: List[EmailMessage] = []

    async def _record_email_for_tests(self, msg: EmailMessage) -> None:
        if settings.ENVIRONMENT in ("development", "test"):
            self.mock_outbox.append(msg)
            try:
                redis = await get_redis_client()
                await redis.rpush(
                    "mock_email_outbox",
                    json.dumps({
                        "to_email": msg.to_email,
                        "subject": msg.subject,
                        "body": msg.body,
                        "token": msg.token,
                    })
                )
            except Exception as e:
                logger.warning(f"Could not persist email to Redis test outbox: {e}")

    async def send_verification_email(self, to_email: str, token: str) -> None:
        subject = "Verify your MicroInsight email address"
        body = f"Click here to verify your account: https://app.microinsight.io/verify?token={token}"
        msg = EmailMessage(to_email=to_email, subject=subject, body=body, token=token)
        await self._record_email_for_tests(msg)
        if settings.ENVIRONMENT in ("development", "test"):
            print(f"[EMAIL OUTBOX] Verification email dispatched to {to_email} (token: {token})", flush=True)
        logger.info(f"Verification email dispatched to {to_email} (link: https://app.microinsight.io/verify?token={token})")

    async def send_password_reset_email(self, to_email: str, token: str) -> None:
        subject = "Reset your MicroInsight password"
        body = f"Click here to reset your password: https://app.microinsight.io/reset-password?token={token}"
        msg = EmailMessage(to_email=to_email, subject=subject, body=body, token=token)
        await self._record_email_for_tests(msg)
        if settings.ENVIRONMENT in ("development", "test"):
            print(f"[EMAIL OUTBOX] Password reset email dispatched to {to_email} (token: {token})", flush=True)
        logger.info(f"Password reset email dispatched to {to_email} (link: https://app.microinsight.io/reset-password?token={token})")

    async def send_invitation_email(self, to_email: str, org_name: str, token: str) -> None:
        subject = f"You have been invited to join {org_name} on MicroInsight"
        body = f"Click here to accept the invitation: https://app.microinsight.io/accept-invite?token={token}"
        msg = EmailMessage(to_email=to_email, subject=subject, body=body, token=token)
        await self._record_email_for_tests(msg)
        if settings.ENVIRONMENT in ("development", "test"):
            print(f"[EMAIL OUTBOX] Invitation email dispatched to {to_email} (token: {token})", flush=True)
        logger.info(f"Invitation email dispatched to {to_email} (link: https://app.microinsight.io/accept-invite?token={token})")

    async def send_incident_alert_email(
        self,
        to_email: str,
        incident: dict,
        dispatch_kind: str = "initial"
    ) -> None:
        """
        Dispatches incident alert email.
        Strictly validates recipient and subject to prevent email header injection (CRLF).
        """
        if any(c in to_email for c in "\r\n,;"):
            raise ValueError(f"Prohibited control character in recipient email: {to_email}")

        sev = str(incident.get("severity", "medium")).upper()
        title = incident.get("title", "Incident Alert")
        root_svc = incident.get("root_cause_service", "unknown")
        conf = float(incident.get("confidence", 0.0))
        inc_id = str(incident.get("id", ""))
        deep_link = incident.get("url", f"https://app.microinsight.io/incidents/{inc_id}")

        prefix = "ALERT"
        if dispatch_kind == "escalation":
            prefix = "ESCALATION"
        elif dispatch_kind == "resolved":
            prefix = "RESOLVED"
        elif dispatch_kind == "test":
            prefix = "TEST"

        subject = f"[{prefix}] [{sev}] {title}"
        if any(c in subject for c in "\r\n"):
            raise ValueError("Prohibited newline character in email subject")

        body = (
            f"MicroInsight Telemetry Alert\n"
            f"Severity: {sev}\n"
            f"Title: {title}\n"
            f"Root Cause Service: {root_svc}\n"
            f"Confidence: {conf:.2f}\n"
            f"Status: {incident.get('status', 'open')}\n"
            f"View Incident: {deep_link}\n"
        )
        msg = EmailMessage(to_email=to_email, subject=subject, body=body)
        await self._record_email_for_tests(msg)
        if settings.ENVIRONMENT in ("development", "test"):
            print(f"[EMAIL OUTBOX] Incident alert email dispatched to {to_email}: {subject}", flush=True)
        logger.info(f"Incident alert email dispatched to {to_email} ({subject})")

    def clear(self) -> None:
        self.mock_outbox.clear()


email_service = EmailService()
