import os
import sys
import socket
from pathlib import Path
from dotenv import load_dotenv
import docker
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

# Load .env first so all tests inherit configured credentials
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)

root_dir = Path(__file__).resolve().parent.parent
for candidate in [root_dir / "backend", root_dir / "ai-engine", root_dir]:
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from app.config import settings
from app.main import app


def resolve_host(host: str) -> str:
    """If host cannot be resolved (e.g.

    'postgres' running outside Docker container), fallback to '127.0.0.1'.
    """
    try:
        socket.gethostbyname(host)
        return host
    except socket.gaierror:
        return "127.0.0.1"


# Normalize hosts for local test runs
settings.POSTGRES_HOST = resolve_host(settings.POSTGRES_HOST)
settings.CLICKHOUSE_HOST = resolve_host(settings.CLICKHOUSE_HOST)
settings.REDIS_HOST = resolve_host(settings.REDIS_HOST)


@pytest.fixture(scope="session", autouse=True)
def require_docker():
    """Enforce that Docker is present and running; fail immediately if Docker is absent."""
    if os.path.exists("/.dockerenv"):
        return
    try:
        import docker
        client = docker.from_env()
        try:
            assert client.ping() is True
        finally:
            client.close()
    except Exception as e:
        pytest.fail(f"Docker is absent or daemon is not running: {e}")


@pytest_asyncio.fixture(autouse=True)
async def cleanup_pools_and_clients():
    """Ensure all global connection pools and clients are cleanly closed between tests."""
    yield
    from app.ingest.auth import close_pg_pool, close_redis_client
    await close_pg_pool()
    await close_redis_client()


@pytest_asyncio.fixture
async def async_client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
