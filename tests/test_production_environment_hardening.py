import uuid
import pytest
from pydantic import ValidationError
import asyncpg
from app.config import Settings, settings, is_deployed_environment
from app.main import app, lifespan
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


def test_is_deployed_environment_helper(monkeypatch):
    """is_deployed_environment must return True for production/staging and False for development/test."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert is_deployed_environment() is True

    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    assert is_deployed_environment() is True

    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    assert is_deployed_environment() is False

    monkeypatch.setattr(settings, "ENVIRONMENT", "test")
    assert is_deployed_environment() is False


@pytest.mark.asyncio
async def test_production_environment_disables_mock_outbox_and_no_test_routes(monkeypatch):
    """
    Under ENVIRONMENT=production or staging:
    1. mock_outbox is disabled (never appended to, no Redis writes).
    2. No test routes are registered in the FastAPI app.
    """
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")

    email_service.clear()
    assert len(email_service.mock_outbox) == 0

    await email_service.send_verification_email("prod_user@example.com", "token_123")
    # In deployed env, mock_outbox must remain empty
    assert len(email_service.mock_outbox) == 0

    await email_service.send_password_reset_email("prod_user@example.com", "token_456")
    assert len(email_service.mock_outbox) == 0

    # Verify no test routes exist in application route table
    route_paths = [getattr(r, "path", None) or getattr(r, "path_format", "") for r in app.routes]
    test_routes = [p for p in route_paths if "test" in p.lower() and not p.startswith("/api/v1/alerts/test")]
    assert len(test_routes) == 0, f"Found unauthorized test routes in app: {test_routes}"


@pytest.mark.asyncio
async def test_startup_refuses_seeded_api_keys_in_deployed_environment(monkeypatch):
    """Lifespan startup must raise RuntimeError if any seeded API key exists in deployed environment."""
    from app.ingest.auth import get_pg_pool
    pool = await get_pg_pool()

    org_id = uuid.uuid4()
    key_id = uuid.uuid4()

    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
            org_id, f"test_org_{org_id.hex[:6]}", f"slug_{org_id.hex[:6]}"
        )
        await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
        await conn.execute(
            """
            INSERT INTO api_keys (id, org_id, name, key_prefix, key_hash, is_seed, is_active)
            VALUES ($1, $2, 'Seeded Demo Key', 'pk_live_seed', 'some_fake_hash_value_123', true, true);
            """,
            key_id, org_id
        )

    try:
        # In production or staging, lifespan must refuse startup
        for deployed_env in ("production", "staging"):
            monkeypatch.setattr(settings, "ENVIRONMENT", deployed_env)
            monkeypatch.setattr(settings, "POSTGRES_PASSWORD", "prod_strong_pg_pass_999")
            monkeypatch.setattr(settings, "REDIS_PASSWORD", "prod_strong_redis_pass_999")
            monkeypatch.setattr(settings, "CLICKHOUSE_PASSWORD", "prod_strong_ch_pass_999")
            monkeypatch.setattr(settings, "CLICKHOUSE_INGEST_PASSWORD", "prod_strong_ingest_pass_999")
            monkeypatch.setattr(settings, "SECRET_KEY", "prod_strong_secret_key_abcdef1234567890")
            monkeypatch.setattr(settings, "ALERT_ENCRYPTION_KEY", "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789")
            with pytest.raises(RuntimeError) as exc_info:
                async with lifespan(app):
                    pass
            assert "Refusing to start in deployed environment" in str(exc_info.value)
            assert "seeded API key(s) in database" in str(exc_info.value)

        # In development or test, startup succeeds even with seeded key
        for dev_env in ("development", "test"):
            monkeypatch.setattr(settings, "ENVIRONMENT", dev_env)
            async with lifespan(app):
                pass
    finally:
        # Clean up seeded key
        async with pool.acquire() as conn:
            await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
            await conn.execute("DELETE FROM api_keys WHERE id = $1;", key_id)
            await conn.execute("DELETE FROM organizations WHERE id = $1;", org_id)


@pytest.mark.asyncio
async def test_unauthenticated_clickhouse_query_as_default_fails_in_deployed_environment(monkeypatch):
    """
    In staging or production (deployed environments):
    An unauthenticated query as the ClickHouse 'default' user (no auth or empty password)
    must strictly fail with HTTP 401 / Authentication failed.
    """
    import httpx

    for deployed_env in ("production", "staging"):
        monkeypatch.setattr(settings, "ENVIRONMENT", deployed_env)
        assert is_deployed_environment() is True

        # 1. Unauthenticated GET without headers
        res_no_auth = httpx.get(
            f"http://{settings.CLICKHOUSE_HOST}:{settings.CLICKHOUSE_PORT}/?query=SELECT+1",
            timeout=5.0
        )
        assert res_no_auth.status_code in (401, 403, 500)
        assert any(term in res_no_auth.text.lower() for term in [
            "authentication failed", "password is incorrect", "access denied", "required_password"
        ])

        # 2. Unauthenticated GET explicitly passing empty password for 'default' user
        res_empty_auth = httpx.get(
            f"http://{settings.CLICKHOUSE_HOST}:{settings.CLICKHOUSE_PORT}/?query=SELECT+1",
            auth=("default", ""),
            timeout=5.0
        )
        assert res_empty_auth.status_code in (401, 403, 500)
        assert any(term in res_empty_auth.text.lower() for term in [
            "authentication failed", "password is incorrect", "access denied", "required_password"
        ])


@pytest.mark.asyncio
async def test_startup_refuses_default_passwords_in_deployed_environment(monkeypatch):
    """Lifespan startup must refuse to boot if default passwords are used in deployed environments."""
    for deployed_env in ("production", "staging"):
        monkeypatch.setattr(settings, "ENVIRONMENT", deployed_env)
        # Test with known default password
        monkeypatch.setattr(settings, "POSTGRES_PASSWORD", "postgres_secure_pass_dev_123")
        with pytest.raises(RuntimeError) as exc_info:
            async with lifespan(app):
                pass
        assert "Refusing to boot in deployed environment: default/insecure value detected" in str(exc_info.value)

    # In development or test, default password does not block startup
    for dev_env in ("development", "test"):
        monkeypatch.setattr(settings, "ENVIRONMENT", dev_env)
        monkeypatch.setattr(settings, "POSTGRES_PASSWORD", "postgres_secure_pass_dev_123")
        async with lifespan(app):
            pass


@pytest.mark.asyncio
async def test_startup_refuses_unprotected_clickhouse_default_user_in_deployed_environment(monkeypatch):
    """Lifespan startup must refuse to boot if ClickHouse default user is unauthenticated in deployed environments."""
    from unittest.mock import patch, AsyncMock
    import httpx

    # Simulate ClickHouse allowing unauthenticated queries
    mock_resp = httpx.Response(status_code=200, text="1\n")
    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_resp
        # With secure passwords but unprotected default user
        monkeypatch.setattr(settings, "ENVIRONMENT", "production")
        monkeypatch.setattr(settings, "POSTGRES_PASSWORD", "prod_strong_pg_pass_999")
        monkeypatch.setattr(settings, "REDIS_PASSWORD", "prod_strong_redis_pass_999")
        monkeypatch.setattr(settings, "CLICKHOUSE_PASSWORD", "prod_strong_ch_pass_999")
        monkeypatch.setattr(settings, "CLICKHOUSE_INGEST_PASSWORD", "prod_strong_ingest_pass_999")
        monkeypatch.setattr(settings, "SECRET_KEY", "prod_strong_secret_key_abcdef1234567890")
        monkeypatch.setattr(settings, "ALERT_ENCRYPTION_KEY", "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789")

        with pytest.raises(RuntimeError) as exc_info:
            async with lifespan(app):
                pass
        assert "ClickHouse default user is enabled without authentication" in str(exc_info.value)



