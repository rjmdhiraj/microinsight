import pytest
from pydantic import ValidationError
from app.config import Settings
from app.main import app
from app.notifications.email import email_service


def test_unknown_environment_startup_fails():
    """Startup must fail with ValidationError when ENVIRONMENT is not in allowed list."""
    with pytest.raises(ValidationError) as exc:
        Settings(ENVIRONMENT="invalid_env_name")
    assert "Allowed environments are" in str(exc.value)

    # Valid environments must succeed
    for valid_env in ("production", "staging", "development", "test"):
        s = Settings(ENVIRONMENT=valid_env)
        assert s.ENVIRONMENT == valid_env


@pytest.mark.asyncio
async def test_production_environment_disables_mock_outbox_and_no_test_routes(monkeypatch):
    """
    Under ENVIRONMENT=production:
    1. mock_outbox is disabled (never appended to, no Redis writes).
    2. No test routes are registered in the FastAPI app.
    """
    from app.config import settings
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")

    email_service.clear()
    assert len(email_service.mock_outbox) == 0

    await email_service.send_verification_email("prod_user@example.com", "token_123")
    # In production, mock_outbox must remain empty
    assert len(email_service.mock_outbox) == 0

    await email_service.send_password_reset_email("prod_user@example.com", "token_456")
    assert len(email_service.mock_outbox) == 0

    # Verify no test routes exist in application route table
    route_paths = [getattr(r, "path", None) or getattr(r, "path_format", "") for r in app.routes]
    test_routes = [p for p in route_paths if "test" in p.lower() and not p.startswith("/api/v1/alerts/test")]
    assert len(test_routes) == 0, f"Found unauthorized test routes in app: {test_routes}"
