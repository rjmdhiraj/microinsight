import os
import uuid
import pytest
import httpx
from app.notifications.email import SMTPEmailProvider, EmailService


def get_mailpit_hosts():
    """Detects whether running inside Docker network or on host machine."""
    smtp_host = os.getenv("SMTP_HOST", "mailpit")
    api_host = "mailpit" if smtp_host == "mailpit" else "127.0.0.1"
    return smtp_host, api_host


@pytest.mark.asyncio
async def test_mailpit_smtp_and_api_delivery():
    """
    Validates end-to-end SMTP delivery to Mailpit:
    1. Sends account verification email via real SMTPEmailProvider over port 1025.
    2. Sends organization invite email via real SMTPEmailProvider over port 1025.
    3. Queries Mailpit REST API (port 8025) to verify receipt, headers, and body content.
    """
    smtp_host, api_host = get_mailpit_hosts()
    smtp_port = int(os.getenv("SMTP_PORT", "1025"))
    api_port = 8025

    # Check if Mailpit API is reachable (if not running in environment, skip gracefully)
    api_base_urls = [f"http://{api_host}:{api_port}", f"http://127.0.0.1:{api_port}"]
    active_api_url = None

    async with httpx.AsyncClient(timeout=3.0) as http_client:
        for url in api_base_urls:
            try:
                res = await http_client.get(f"{url}/api/v1/messages")
                if res.status_code == 200:
                    active_api_url = url
                    break
            except Exception:
                continue

    if not active_api_url:
        pytest.skip("Mailpit container is not reachable; start Mailpit via docker compose up -d mailpit")

    active_smtp_host = "mailpit" if "mailpit" in active_api_url else "127.0.0.1"

    # Configure real SMTPEmailProvider pointing to Mailpit
    provider = SMTPEmailProvider(
        host=active_smtp_host,
        port=smtp_port,
        use_tls=False,
        from_email="alerts@microinsight.io"
    )
    email_svc = EmailService(provider=provider)

    test_id = uuid.uuid4().hex[:8]
    verify_email_addr = f"verify_{test_id}@example.com"
    invite_email_addr = f"invite_{test_id}@example.com"
    verify_token = f"tok_verify_{test_id}"
    invite_token = f"tok_invite_{test_id}"

    # 1. Dispatch Verification Email
    await email_svc.send_verification_email(to_email=verify_email_addr, token=verify_token)

    # 2. Dispatch Invitation Email
    await email_svc.send_invitation_email(to_email=invite_email_addr, org_name="Acme Corp", token=invite_token)

    # 3. Query Mailpit API to verify messages were received
    async with httpx.AsyncClient(timeout=5.0) as http_client:
        res = await http_client.get(f"{active_api_url}/api/v1/messages")
        assert res.status_code == 200
        data = res.json()
        messages = data.get("messages", [])

        # Verify verification email
        matching_verify = [m for m in messages if any(verify_email_addr in to_obj.get("Address", "") for to_obj in m.get("To", []))]
        assert len(matching_verify) >= 1, f"Verification email for {verify_email_addr} not found in Mailpit"
        v_msg = matching_verify[0]
        assert "Verify your MicroInsight email address" in v_msg["Subject"]
        assert "alerts@microinsight.io" in v_msg["From"]["Address"]

        # Fetch detail of verification email
        v_detail_res = await http_client.get(f"{active_api_url}/api/v1/message/{v_msg['ID']}")
        assert v_detail_res.status_code == 200
        v_detail = v_detail_res.json()
        assert verify_token in v_detail.get("Text", "")

        # Verify invitation email
        matching_invite = [m for m in messages if any(invite_email_addr in to_obj.get("Address", "") for to_obj in m.get("To", []))]
        assert len(matching_invite) >= 1, f"Invitation email for {invite_email_addr} not found in Mailpit"
        i_msg = matching_invite[0]
        assert "You have been invited to join Acme Corp" in i_msg["Subject"]

        # Fetch detail of invitation email
        i_detail_res = await http_client.get(f"{active_api_url}/api/v1/message/{i_msg['ID']}")
        assert i_detail_res.status_code == 200
        i_detail = i_detail_res.json()
        assert invite_token in i_detail.get("Text", "")
