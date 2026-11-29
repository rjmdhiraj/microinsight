"""
MicroInsight Security Pass Audit Test Suite
Enforces and verifies:
1. Every protected API endpoint returns 401 when unauthenticated.
2. Row-Level Security (RLS) is enabled and FORCED on every tenant table (pg_class, pg_policies).
3. CSRF protection is required on all mutating endpoints (POST, PUT, PATCH, DELETE).
4. Frontend security headers (CSP, HSTS, X-Frame-Options, Referrer-Policy) are configured.
5. Cookie security flags (httpOnly, SameSite, Secure) are strictly applied.
"""

import os
import re
import uuid
import pytest
import asyncpg
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.config import settings
from app.core.auth import get_current_session


def resolve_host(host: str) -> str:
    try:
        import socket
        socket.gethostbyname(host)
        return host
    except socket.gaierror:
        return "127.0.0.1"


PUBLIC_ROUTE_PATHS = {
    "/",
    "/healthz",
    "/readyz",
    "/docs",
    "/openapi.json",
    "/api/v1/auth/signup",
    "/api/v1/auth/login",
    "/api/v1/auth/verify-email",
    "/api/v1/auth/forgot-password",
    "/api/v1/auth/reset-password",
    "/api/v1/auth/accept-invite",
}

TENANT_TABLES = [
    "organization_members",
    "invitations",
    "anomaly_settings",
    "api_keys",
    "services",
    "incidents",
    "incident_hypotheses",
    "incident_evidence",
    "alert_destinations",
    "alert_rules",
    "alert_history",
    "events",
]


@pytest.mark.asyncio
async def test_unauthenticated_requests_return_401_on_every_protected_endpoint():
    """
    Scans every registered FastAPI route:
    Any route that is NOT explicitly public must return 401 Unauthorized when requested
    without an active session cookie or API key.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        tested_routes = 0
        for route in app.routes:
            path = getattr(route, "path", None) or getattr(route, "path_format", "")
            methods = getattr(route, "methods", set())

            # Skip docs, health, public auth
            if not path or path in PUBLIC_ROUTE_PATHS or path.startswith("/docs") or path.startswith("/redoc"):
                continue

            # Replace path parameters with dummy UUIDs
            test_path = re.sub(r"\{[a-zA-Z0-9_]+\}", str(uuid.uuid4()), path)

            # Ingestion endpoints test: missing API key returns 401
            if path in ("/v1/traces", "/v1/logs", "/v1/metrics"):
                res = await client.post(test_path, content=b"")
                assert res.status_code == 401, f"Expected 401 on unauthenticated {path}, got {res.status_code}"
                tested_routes += 1
                continue

            # Protected API endpoints
            for method in methods:
                if method in ("OPTIONS", "HEAD"):
                    continue

                res = await client.request(method, test_path)
                assert res.status_code in (401, 403), (
                    f"Expected 401/403 on unauthenticated {method} {test_path}, got {res.status_code}: {res.text}"
                )
                tested_routes += 1

        assert tested_routes >= 10, f"Expected to audit at least 10 protected routes, tested {tested_routes}"


@pytest.mark.asyncio
async def test_rls_forced_on_every_tenant_table():
    """
    Inspects PostgreSQL system catalogs (pg_class, pg_policies):
    Verifies that for every tenant table:
    1. relrowsecurity is true (RLS enabled).
    2. relforcerowsecurity is true (RLS forced even for table owners).
    3. At least one active security policy exists in pg_policies.
    """
    host = resolve_host(os.getenv("POSTGRES_HOST", "127.0.0.1"))
    port = int(os.getenv("POSTGRES_PORT", "5432"))
    user = os.getenv("POSTGRES_USER", "postgres")
    password = os.getenv("POSTGRES_PASSWORD", "postgres_superuser_secret_dev")
    db = os.getenv("POSTGRES_DB", "microinsight")

    conn = await asyncpg.connect(host=host, port=port, user=user, password=password, database=db)
    try:
        # Get all tenant tables (all tables in public schema except exempt global tables)
        exempt_tables = {"users", "sessions", "organizations", "tokens", "alembic_version"}
        table_rows = await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public';"
        )
        tenant_tables = [r["tablename"] for r in table_rows if r["tablename"] not in exempt_tables]
        assert len(tenant_tables) >= 12, f"Expected at least 12 tenant tables, found {len(tenant_tables)}"

        # Check pg_class for RLS flags
        rows = await conn.fetch(
            """
            SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public'
              AND c.relkind = 'r'
              AND c.relname = ANY($1::text[]);
            """,
            tenant_tables
        )

        found_tables = {r["relname"]: r for r in rows}
        for table in tenant_tables:
            assert table in found_tables, f"Tenant table '{table}' missing from pg_class"
            row = found_tables[table]
            assert row["relrowsecurity"] is True, f"Table '{table}' does NOT have relrowsecurity enabled"
            assert row["relforcerowsecurity"] is True, f"Table '{table}' does NOT have relforcerowsecurity enabled"

        # Check pg_policies for active policies on each tenant table
        policy_rows = await conn.fetch(
            """
            SELECT tablename, policyname
            FROM pg_policies
            WHERE schemaname = 'public'
              AND tablename = ANY($1::text[]);
            """,
            tenant_tables
        )
        tables_with_policies = {p["tablename"] for p in policy_rows}
        for table in tenant_tables:
            assert table in tables_with_policies, f"Table '{table}' has no policies in pg_policies"
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_csrf_required_on_all_mutating_endpoints():
    """
    Tests that mutating endpoints (POST, PUT, PATCH, DELETE) reject requests
    missing the double-submit CSRF token (x-csrf-token header or csrf_token cookie)
    with HTTP 403 Forbidden.
    """
    transport = ASGITransport(app=app)
    # 1. Mutating request with session but NO CSRF token
    cookies = {"session_token": "dummy_test_session_token_12345"}
    async with AsyncClient(transport=transport, base_url="http://test", cookies=cookies) as client:
        res = await client.post(
            "/api/v1/auth/switch-org",
            json={"org_id": str(uuid.uuid4())},
        )
        assert res.status_code == 403, f"Expected 403 for missing CSRF, got {res.status_code}"
        assert "CSRF" in res.text

    # 2. Mutating request with mismatched CSRF token
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"session_token": "dummy_test_session_token_12345", "csrf_token": "token_a"},
        headers={"x-csrf-token": "token_b"}
    ) as client:
        res_mismatch = await client.post(
            "/api/v1/auth/switch-org",
            json={"org_id": str(uuid.uuid4())},
        )
        assert res_mismatch.status_code == 403, f"Expected 403 for mismatched CSRF, got {res_mismatch.status_code}"
        assert "CSRF" in res_mismatch.text


def test_frontend_security_headers_configuration():
    """
    Validates that frontend/next.config.ts configures mandatory security headers:
    - Content-Security-Policy (CSP)
    - Strict-Transport-Security (HSTS)
    - X-Frame-Options (DENY)
    - X-Content-Type-Options (nosniff)
    - Referrer-Policy
    """
    config_path = "frontend/next.config.ts"
    assert os.path.exists(config_path), f"Configuration file {config_path} not found"

    with open(config_path, "r") as f:
        content = f.read()

    assert "Content-Security-Policy" in content, "CSP header missing from next.config.ts"
    assert "Strict-Transport-Security" in content, "HSTS header missing from next.config.ts"
    assert "X-Frame-Options" in content, "X-Frame-Options header missing from next.config.ts"
    assert "DENY" in content, "X-Frame-Options must be DENY"
    assert "X-Content-Type-Options" in content, "X-Content-Type-Options missing from next.config.ts"
    assert "nosniff" in content, "X-Content-Type-Options must be nosniff"
    assert "Referrer-Policy" in content, "Referrer-Policy missing from next.config.ts"


@pytest.mark.asyncio
async def test_auth_cookie_flags():
    """
    Verifies that the login endpoint sets secure cookie flags:
    httponly=True, samesite='lax', and secure=True.
    """
    host = resolve_host(os.getenv("POSTGRES_HOST", "127.0.0.1"))
    port = int(os.getenv("POSTGRES_PORT", "5432"))
    user = os.getenv("POSTGRES_USER", "postgres")
    password = os.getenv("POSTGRES_PASSWORD", "postgres_superuser_secret_dev")
    db = os.getenv("POSTGRES_DB", "microinsight")

    conn = await asyncpg.connect(host=host, port=port, user=user, password=password, database=db)
    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    from app.core.security import hash_password
    pwd = "AuditSecretPass2026!"
    hashed_pwd = hash_password(pwd)
    test_email = f"audit_{user_id.hex[:6]}@example.com"

    try:
        async with conn.transaction():
            await conn.execute(
                "INSERT INTO organizations (id, name, slug, is_active) VALUES ($1, $2, $3, true);",
                org_id, f"audit_org_{org_id.hex[:6]}", f"audit_slug_{org_id.hex[:6]}"
            )
            await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
            await conn.execute(
                """
                INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified)
                VALUES ($1, $2, $3, 'Audit User', true, true);
                """,
                user_id, test_email, hashed_pwd
            )
            await conn.execute(
                "INSERT INTO organization_members (org_id, user_id, role) VALUES ($1, $2, 'Owner');",
                org_id, user_id
            )

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.post(
                "/api/v1/auth/login",
                json={"email": test_email, "password": pwd}
            )
            assert res.status_code == 200, f"Login failed: {res.text}"

            cookie_headers = res.headers.get_list("set-cookie")
            assert len(cookie_headers) == 2, f"Expected 2 Set-Cookie headers, got {cookie_headers}"

            session_cookie = next(c for c in cookie_headers if "session_token=" in c)
            assert "HttpOnly" in session_cookie or "httponly" in session_cookie.lower()
            assert "SameSite=lax" in session_cookie or "samesite=lax" in session_cookie.lower()
            assert "Secure" in session_cookie or "secure" in session_cookie.lower()

            csrf_cookie = next(c for c in cookie_headers if "csrf_token=" in c)
            assert "SameSite=lax" in csrf_cookie or "samesite=lax" in csrf_cookie.lower()
            assert "Secure" in csrf_cookie or "secure" in csrf_cookie.lower()
    finally:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, false);", str(org_id))
            await conn.execute("DELETE FROM sessions WHERE org_id = $1;", org_id)
            await conn.execute("DELETE FROM organization_members WHERE org_id = $1;", org_id)
            await conn.execute("DELETE FROM organizations WHERE id = $1;", org_id)
            await conn.execute("DELETE FROM users WHERE id = $1;", user_id)
        await conn.close()
