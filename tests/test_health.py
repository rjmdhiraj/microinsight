import pytest
from httpx import AsyncClient
from app.config import settings


@pytest.mark.asyncio
async def test_healthz_liveness(async_client: AsyncClient):
    """Test that /healthz returns 200 OK with expected payload."""
    response = await async_client.get("/healthz")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "microinsight-backend"


@pytest.mark.asyncio
async def test_readyz_readiness_live(async_client: AsyncClient, monkeypatch):
    """Test that /readyz returns 200 when live external infrastructure is healthy."""
    monkeypatch.setattr(settings, "MOCK_INFRA_IN_TEST", False)
    response = await async_client.get("/readyz")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert "postgres" in data["checks"]
    assert "clickhouse" in data["checks"]
    assert "redis" in data["checks"]
    assert data["checks"]["postgres"] == "ok"
    assert data["checks"]["clickhouse"] == "ok"
    assert data["checks"]["redis"] == "ok"


@pytest.mark.asyncio
async def test_readyz_readiness_failure(async_client: AsyncClient, monkeypatch):
    """Test that /readyz returns 503 when external infrastructure is unreachable."""
    monkeypatch.setattr(settings, "MOCK_INFRA_IN_TEST", False)
    # Set to unreachable host
    monkeypatch.setattr(settings, "POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "POSTGRES_PORT", 59999)
    response = await async_client.get("/readyz")
    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "not_ready"
    assert "error" in data["checks"]["postgres"]
