"""Tests for PostgreSQL role privilege boundaries.

Enforces that the application runtime role (microinsight_app) is strictly
non-superuser and does NOT possess BYPASSRLS permissions against live database.
"""
import os
import pytest
import asyncpg


def resolve_host(host: str) -> str:
    try:
        import socket
        socket.gethostbyname(host)
        return host
    except socket.gaierror:
        return "127.0.0.1"


@pytest.mark.asyncio
async def test_connecting_as_microinsight_app_is_not_rolsuper_and_not_rolbypassrls():
    """Connecting directly as microinsight_app: verify it has neither rolsuper nor rolbypassrls."""
    host = resolve_host(os.getenv("POSTGRES_HOST", "127.0.0.1"))
    port = int(os.getenv("POSTGRES_PORT", "5432"))
    user = "microinsight_app"
    password = os.getenv("POSTGRES_APP_PASSWORD", "app_secure_pass_dev_456")
    db = os.getenv("POSTGRES_DB", "microinsight")

    conn = await asyncpg.connect(
        host=host, port=port, user=user, password=password, database=db, timeout=5
    )
    try:
        current_user = await conn.fetchval("SELECT current_user;")
        assert current_user == "microinsight_app"

        row = await conn.fetchrow(
            "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user;"
        )
        assert row is not None, "Role 'microinsight_app' must exist in pg_roles"
        assert not row["rolsuper"], "Security violation: 'microinsight_app' MUST NOT have rolsuper"
        assert not row["rolbypassrls"], "Security violation: 'microinsight_app' MUST NOT have rolbypassrls"
    finally:
        await conn.close()
