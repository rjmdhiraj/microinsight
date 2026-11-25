import pytest
from unittest.mock import AsyncMock, patch
from app.notifications.email import (
    EmailMessage,
    BaseEmailProvider,
    SMTPEmailProvider,
    MockOutboxEmailProvider,
    EmailService,
)


@pytest.mark.asyncio
async def test_mock_outbox_email_provider():
    """Validates that MockOutboxEmailProvider records messages in memory and outbox."""
    provider = MockOutboxEmailProvider()
    msg = EmailMessage(
        to_email="engineer@example.com",
        subject="Welcome to MicroInsight",
        body="Verify your account.",
        token="token_abc_123"
    )
    success = await provider.send_email(msg)
    assert success is True
    assert len(provider.mock_outbox) == 1
    assert provider.mock_outbox[0].to_email == "engineer@example.com"
    assert provider.mock_outbox[0].token == "token_abc_123"

    provider.clear()
    assert len(provider.mock_outbox) == 0


@pytest.mark.asyncio
async def test_smtp_email_provider_dispatch():
    """Validates that SMTPEmailProvider constructs and dispatches messages via aiosmtplib."""
    provider = SMTPEmailProvider(
        host="smtp.example.com",
        port=587,
        user="smtp_user",
        password="smtp_password",
        from_email="no-reply@microinsight.io",
        use_tls=True,
    )

    msg = EmailMessage(
        to_email="sre@example.com",
        subject="[ALERT] High Error Rate",
        body="Latency spiked above threshold.",
    )

    with patch("aiosmtplib.send", new_callable=AsyncMock) as mock_send:
        mock_send.return_value = (None, "OK")
        success = await provider.send_email(msg)
        assert success is True
        assert mock_send.call_count == 1

        call_kwargs = mock_send.call_args.kwargs
        assert call_kwargs["hostname"] == "smtp.example.com"
        assert call_kwargs["port"] == 587
        assert call_kwargs["username"] == "smtp_user"
        assert call_kwargs["password"] == "smtp_password"
        assert call_kwargs["start_tls"] is True

        # Inspect email message headers
        sent_message = mock_send.call_args.args[0]
        assert sent_message["From"] == "no-reply@microinsight.io"
        assert sent_message["To"] == "sre@example.com"
        assert sent_message["Subject"] == "[ALERT] High Error Rate"


@pytest.mark.asyncio
async def test_email_service_provider_delegation():
    """Validates that EmailService delegates to the configured provider."""
    mock_provider = MockOutboxEmailProvider()
    service = EmailService(provider=mock_provider)

    await service.send_verification_email("newuser@example.com", "verify_tok_99")
    assert len(service.mock_outbox) == 1
    assert service.mock_outbox[0].to_email == "newuser@example.com"
    assert service.mock_outbox[0].token == "verify_tok_99"

    await service.send_password_reset_email("forgot@example.com", "reset_tok_77")
    assert len(service.mock_outbox) == 2

    await service.send_invitation_email("invitee@example.com", "Acme Corp", "invite_tok_55")
    assert len(service.mock_outbox) == 3

    service.clear()
    assert len(service.mock_outbox) == 0
