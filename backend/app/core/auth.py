import hashlib
import json
from dataclasses import dataclass
from typing import Optional
from fastapi import Request, HTTPException, status, Header, Cookie
import redis.asyncio as aioredis
from app.config import settings
from app.ingest.auth import get_pg_pool, get_redis_client


@dataclass
class AuthenticatedSession:
    session_id: str
    user_id: str
    org_id: str


def hash_session_token(token: str) -> str:
    """Computes hex-encoded SHA-256 hash of session token."""
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


async def get_current_session(
    request: Request,
    authorization: Optional[str] = Header(None, alias="Authorization"),
    x_session_token: Optional[str] = Header(None, alias="x-session-token"),
    session_token_cookie: Optional[str] = Cookie(None, alias="session_token"),
) -> AuthenticatedSession:
    """
    Validates user session for protected API endpoints:
    1. Extracts token from Authorization header, x-session-token header, or session_token cookie.
    2. Hashes token with SHA-256.
    3. Checks Redis cache (300s TTL).
    4. On cache miss, queries PostgreSQL sessions table.
    5. Returns AuthenticatedSession with user_id and org_id.
    """
    token: Optional[str] = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif x_session_token:
        token = x_session_token.strip()
    elif session_token_cookie:
        token = session_token_cookie.strip()
    elif "session_token" in request.cookies:
        token = request.cookies.get("session_token", "").strip()

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required: missing session token"
        )

    token_hash = hash_session_token(token)
    redis = await get_redis_client()
    cache_key = f"session:{token_hash}"

    # 1. Check Redis cache
    cached = await redis.get(cache_key)
    if cached:
        try:
            data = json.loads(cached)
            return AuthenticatedSession(
                session_id=str(data["session_id"]),
                user_id=str(data["user_id"]),
                org_id=str(data["org_id"]),
            )
        except Exception:
            pass

    # 2. Check PostgreSQL sessions table
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, user_id, org_id, expires_at
            FROM sessions
            WHERE session_token_hash = $1 AND expires_at > now();
            """,
            token_hash
        )

    if not row or not row["org_id"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required: invalid or expired session"
        )

    session_id = str(row["id"])
    user_id = str(row["user_id"])
    org_id = str(row["org_id"])

    # 3. Cache in Redis (300s TTL)
    await redis.set(
        cache_key,
        json.dumps({
            "session_id": session_id,
            "user_id": user_id,
            "org_id": org_id,
        }),
        ex=300
    )

    return AuthenticatedSession(
        session_id=session_id,
        user_id=user_id,
        org_id=org_id,
    )
