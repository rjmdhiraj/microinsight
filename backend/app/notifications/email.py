import logging
from dataclasses import dataclass
from typing import List, Optional

logger = logging.getLogger("microinsight.notifications.email")


@dataclass
class EmailMessage:
    to_email: str
    subject: str
    body: str
    token: Optional[str] = None


class EmailService:
    """Mockable email service storing outbound emails in an in-memory outbox."""

    def __init__(self):
        self.mock_outbox: List[EmailMessage] = []

    async def send_verification_email(self, to_email: str, token: str) -> None:
        subject = "Verify your MicroInsight email address"
        body = f"Click here to verify your account: https://app.microinsight.io/verify?token={token}"
        msg = EmailMessage(to_email=to_email, subject=subject, body=body, token=token)
        self.mock_outbox.append(msg)
        print(f"[EMAIL OUTBOX] Verification email dispatched to {to_email} (token: {token})", flush=True)
        logger.info(f"Verification email dispatched to {to_email} (link: https://app.microinsight.io/verify?token={token})")

    async def send_password_reset_email(self, to_email: str, token: str) -> None:
        subject = "Reset your MicroInsight password"
        body = f"Click here to reset your password: https://app.microinsight.io/reset-password?token={token}"
        msg = EmailMessage(to_email=to_email, subject=subject, body=body, token=token)
        self.mock_outbox.append(msg)
        print(f"[EMAIL OUTBOX] Password reset email dispatched to {to_email} (token: {token})", flush=True)
        logger.info(f"Password reset email dispatched to {to_email} (link: https://app.microinsight.io/reset-password?token={token})")

    async def send_invitation_email(self, to_email: str, org_name: str, token: str) -> None:
        subject = f"You have been invited to join {org_name} on MicroInsight"
        body = f"Click here to accept the invitation: https://app.microinsight.io/accept-invite?token={token}"
        msg = EmailMessage(to_email=to_email, subject=subject, body=body, token=token)
        self.mock_outbox.append(msg)
        print(f"[EMAIL OUTBOX] Invitation email dispatched to {to_email} (token: {token})", flush=True)
        logger.info(f"Invitation email dispatched to {to_email} (link: https://app.microinsight.io/accept-invite?token={token})")

    def clear(self) -> None:
        self.mock_outbox.clear()


email_service = EmailService()
