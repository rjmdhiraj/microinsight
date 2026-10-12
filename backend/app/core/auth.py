import json
import logging
from dataclasses import dataclass
from typing import Optional, AsyncGenerator
from contextlib import asynccontextmanager
from fastapi import Request, HTTPException, status, Cookie, Depends
import asyncpg
import redis.asyncio as aioredis
from app.config import settings
from app.core.security import hash_token
from app.ingest.auth import get_pg_pool, get_redis_client

logger = logging.getLogger("microinsight.core.auth")


@dataclass
class AuthenticatedSession:
    session_id: str
    user_id: str
    org_id: str
    role: str
    email: str


@asynccontextmanager
async def tenant_transaction(org_id: str) -> AsyncGenerator[asyncpg.Connection, None]:
    """
    Acquires a PostgreSQL connection from the pool and opens a transaction that sets
    'app.current_org_id' locally via set_config('app.current_org_id', :id, true)
    to strictly satisfy Row Level Security (RLS) on all tenant-scoped tables.
    """
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", str(org_id))
            yield conn


def validate_csrf_token(request: Request) -> None:
    """
    Validates CSRF double-submit token on mutating HTTP methods (POST, PUT, PATCH, DELETE).
    Requires 'csrf_token' cookie to match 'x-csrf-token' header.
    """
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return

    csrf_cookie = request.cookies.get("csrf_token")
    csrf_header = request.headers.get("x-csrf-token")

    if not csrf_cookie or not csrf_header or csrf_cookie != csrf_header:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token missing or mismatch"
        )


async def get_current_session(
    request: Request,
    session_token: Optional[str] = Cookie(None, alias="session_token"),
) -> AuthenticatedSession:
    """
    Validates user session strictly from the httpOnly 'session_token' cookie:
    1. Reads cookie 'session_token' (no header shortcuts).
    2. Hashes token with SHA-256.
    3. Checks Redis fast-path cache ('session:{token_hash}', 300s TTL).
    4. On cache miss, queries PostgreSQL sessions table and verifies expiry.
    5. Resolves user membership role for the session's active organization.
    6. For mutating requests, validates double-submit CSRF token.
    7. Returns AuthenticatedSession with user_id, org_id, role, and email.
    """
    # Mutating requests require valid CSRF double-submit tokens
    validate_csrf_token(request)

    if not session_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required: missing session cookie"
        )

    token_hash = hash_token(session_token)
    redis = await get_redis_client()
    cache_key = f"session:{token_hash}"

    # 1. Check Redis fast path
    cached = await redis.get(cache_key)
    if cached:
        try:
            data = json.loads(cached)
            return AuthenticatedSession(
                session_id=str(data["session_id"]),
                user_id=str(data["user_id"]),
                org_id=str(data["org_id"]),
                role=str(data["role"]),
                email=str(data["email"]),
            )
        except Exception:
            pass

    # 2. Check PostgreSQL sessions table joined with users and organization_members
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT s.id AS session_id, s.user_id, s.org_id, u.email, u.is_active,
                   COALESCE(om.role, 'Member') AS role, s.expires_at
            FROM sessions s
            JOIN users u ON s.user_id = u.id
            LEFT JOIN list_user_memberships(s.user_id) om ON om.org_id = s.org_id
            WHERE s.session_token_hash = $1
              AND s.expires_at > now()
              AND u.is_active = true;
            """,
            token_hash
        )

    if not row or not row["org_id"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required: invalid or expired session"
        )

    session_data = AuthenticatedSession(
        session_id=str(row["session_id"]),
        user_id=str(row["user_id"]),
        org_id=str(row["org_id"]),
        role=str(row["role"]),
        email=str(row["email"]),
    )

    # 3. Cache in Redis (300s TTL)
    await redis.set(
        cache_key,
        json.dumps({
            "session_id": session_data.session_id,
            "user_id": session_data.user_id,
            "org_id": session_data.org_id,
            "role": session_data.role,
            "email": session_data.email,
        }),
        ex=300
    )

    return session_data


async def require_owner_session(
    session: AuthenticatedSession = Depends(get_current_session)
) -> AuthenticatedSession:
    """Enforces that the authenticated user possesses the 'Owner' role in the active org."""
    if session.role != "Owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: Owner role required for this action"
        )
    return session
