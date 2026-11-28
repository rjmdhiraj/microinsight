import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from email.message import EmailMessage as PyEmailMessage
from typing import Any, Dict, List, Optional, cast
import aiosmtplib

from app.config import settings, is_deployed_environment
from app.ingest.auth import get_redis_client

logger = logging.getLogger("microinsight.notifications.email")


@dataclass
class EmailMessage:
    to_email: str
    subject: str
    body: str
    token: Optional[str] = None


class BaseEmailProvider(ABC):
    """Abstract interface for transactional and alert email dispatch."""

    @abstractmethod
    async def send_email(self, msg: EmailMessage) -> bool:
        """Dispatches an email message asynchronously."""
        pass


class SMTPEmailProvider(BaseEmailProvider):
    """Real SMTP email provider configured via environment variables."""

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        user: Optional[str] = None,
        password: Optional[str] = None,
        from_email: Optional[str] = None,
        use_tls: Optional[bool] = None,
    ):
        self.host = host or settings.SMTP_HOST
        self.port = port or settings.SMTP_PORT
        self.user = user or settings.SMTP_USER
        self.password = password or settings.SMTP_PASSWORD
        self.from_email = from_email or settings.SMTP_FROM
        self.use_tls = use_tls if use_tls is not None else settings.SMTP_USE_TLS
        self.mock_outbox: List[EmailMessage] = []

    def clear(self) -> None:
        self.mock_outbox.clear()

    async def send_email(self, msg: EmailMessage) -> bool:
        if not self.host:
            err_msg = "SMTP_HOST is not configured; cannot dispatch live email."
            if is_deployed_environment():
                logger.error(err_msg)
                raise RuntimeError(err_msg)
            logger.warning(f"{err_msg} Skipping live delivery.")
            return False

        message = PyEmailMessage()
        message["From"] = self.from_email
        message["To"] = msg.to_email
        message["Subject"] = msg.subject
        message.set_content(msg.body)

        try:
            send_kwargs: Dict[str, Any] = {
                "hostname": self.host,
                "port": self.port,
                "start_tls": self.use_tls,
                "timeout": 10,
            }
            if self.user and self.password:
                send_kwargs["username"] = self.user
                send_kwargs["password"] = self.password

            await aiosmtplib.send(message, **send_kwargs)  # type: ignore[arg-type]
            logger.info(f"Live SMTP email dispatched to {msg.to_email} via {self.host}:{self.port}")

            # In non-deployed environments, record in mock_outbox & Redis for test assertion visibility
            if not is_deployed_environment():
                self.mock_outbox.append(msg)
                try:
                    redis = await get_redis_client()
                    await cast(Any, redis.rpush(
                        "mock_email_outbox",
                        json.dumps({
                            "to_email": msg.to_email,
                            "subject": msg.subject,
                            "body": msg.body,
                            "token": msg.token,
                        })
                    ))
                except Exception:
                    pass

            return True
        except Exception as e:
            logger.error(f"Failed to send email to {msg.to_email} via SMTP: {e}", exc_info=True)
            if is_deployed_environment():
                raise
            return False


class MockOutboxEmailProvider(BaseEmailProvider):
    """Mock provider recording outbound emails in memory and Redis for dev/test verification."""

    def __init__(self):
        self.mock_outbox: List[EmailMessage] = []

    async def send_email(self, msg: EmailMessage) -> bool:
        if not is_deployed_environment():
            self.mock_outbox.append(msg)
            try:
                redis = await get_redis_client()
                await cast(Any, redis.rpush(
                    "mock_email_outbox",
                    json.dumps({
                        "to_email": msg.to_email,
                        "subject": msg.subject,
                        "body": msg.body,
                        "token": msg.token,
                    })
                ))
            except Exception as e:
                logger.warning(f"Could not persist email to Redis test outbox: {e}")
            print(f"[EMAIL OUTBOX] Email recorded for {msg.to_email}: {msg.subject} (token: {msg.token})", flush=True)
        return True

    def clear(self) -> None:
        self.mock_outbox.clear()


class EmailService:
    """Unified email service delegating to the active provider (SMTP or Mock Outbox)."""

    def __init__(self, provider: Optional[BaseEmailProvider] = None):
        if provider:
            self.provider = provider
        elif settings.SMTP_HOST:
            self.provider = SMTPEmailProvider()
        else:
            self.provider = MockOutboxEmailProvider()

    def set_provider(self, provider: BaseEmailProvider) -> None:
        """Allows injecting custom provider for testing or runtime environment switches."""
        self.provider = provider

    @property
    def mock_outbox(self) -> List[EmailMessage]:
        if hasattr(self.provider, "mock_outbox"):
            return self.provider.mock_outbox
        return []

    def clear(self) -> None:
        if hasattr(self.provider, "clear"):
            self.provider.clear()

    async def send_verification_email(self, to_email: str, token: str) -> None:
        subject = "Verify your MicroInsight email address"
        body = f"Click here to verify your account: https://app.microinsight.io/verify?token={token}"
        msg = EmailMessage(to_email=to_email, subject=subject, body=body, token=token)
        await self.provider.send_email(msg)
        logger.info(f"Verification email dispatched to {to_email} (link: https://app.microinsight.io/verify?token={token})")

    async def send_password_reset_email(self, to_email: str, token: str) -> None:
        subject = "Reset your MicroInsight password"
        body = f"Click here to reset your password: https://app.microinsight.io/reset-password?token={token}"
        msg = EmailMessage(to_email=to_email, subject=subject, body=body, token=token)
        await self.provider.send_email(msg)
        logger.info(f"Password reset email dispatched to {to_email} (link: https://app.microinsight.io/reset-password?token={token})")

    async def send_invitation_email(self, to_email: str, org_name: str, token: str) -> None:
        subject = f"You have been invited to join {org_name} on MicroInsight"
        body = f"Click here to accept the invitation: https://app.microinsight.io/accept-invite?token={token}"
        msg = EmailMessage(to_email=to_email, subject=subject, body=body, token=token)
        await self.provider.send_email(msg)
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
        await self.provider.send_email(msg)
        logger.info(f"Incident alert email dispatched to {to_email} ({subject})")


email_service = EmailService()
