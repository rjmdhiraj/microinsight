import json
import logging
import uuid
import ipaddress
from datetime import datetime, timezone, timedelta
from typing import Optional
from fastapi import APIRouter, Request, Response, HTTPException, status, Depends, Cookie
import redis.asyncio as aioredis

from app.config import settings
from app.core.security import hash_password, verify_password, generate_token, hash_token
from app.core.auth import get_current_session, AuthenticatedSession
from app.ingest.auth import get_pg_pool, get_redis_client
from app.notifications.email import email_service
from app.schemas.auth import (
    RegisterRequest,
    RegisterResponse,
    VerifyEmailRequest,
    LoginRequest,
    LoginResponse,
    PasswordResetRequest,
    PasswordResetConfirmRequest,
    UserMeResponse,
    SessionItem,
    SessionListResponse,
)

logger = logging.getLogger("microinsight.api.auth")
router = APIRouter(prefix="/api/v1/auth", tags=["Authentication & Sessions"])


def is_trusted_proxy(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
        return ip.is_loopback or ip.is_private
    except ValueError:
        return False


def get_client_ip(request: Request) -> str:
    peer_ip = request.client.host if request.client else "127.0.0.1"
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded and is_trusted_proxy(peer_ip):
        return forwarded.split(",")[0].strip()
    return peer_ip


@router.post("/register", response_model=RegisterResponse)
async def register(req: RegisterRequest):
    """
    Registers a new user and provisions default organization.
    Anti-enumeration: Returns identical success response regardless of whether email exists.
    """
    normalized_email = req.email.lower().strip()
    pool = await get_pg_pool()

    async with pool.acquire() as conn:
        existing = await conn.fetchrow("SELECT id FROM users WHERE email = $1;", normalized_email)
        if existing:
            # Silent return to prevent user enumeration
            return RegisterResponse()

        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        org_name = f"{req.full_name or 'User'}'s Organization"
        org_slug = f"org-{uuid.uuid4().hex[:8]}"
        hashed_pwd = hash_password(req.password)

        async with conn.transaction():
            # 1. Create Organization
            await conn.execute(
                """
                INSERT INTO organizations (id, name, slug, is_active)
                VALUES ($1, $2, $3, true);
                """,
                org_id, org_name, org_slug
            )
            # 2. Create User (unverified)
            await conn.execute(
                """
                INSERT INTO users (id, email, hashed_password, full_name, is_active, is_verified)
                VALUES ($1, $2, $3, $4, true, false);
                """,
                user_id, normalized_email, hashed_pwd, req.full_name
            )
            # 3. Add to Organization as Owner under local tenant config
            await conn.execute("SELECT set_config('app.current_org_id', $1, true);", str(org_id))
            await conn.execute(
                """
                INSERT INTO organization_members (org_id, user_id, role)
                VALUES ($1, $2, 'Owner');
                """,
                org_id, user_id
            )
            # 4. Generate verification token
            token = generate_token(32)
            token_hash = hash_token(token)
            await conn.execute(
                """
                INSERT INTO tokens (id, user_id, token_type, token_hash, expires_at)
                VALUES (gen_random_uuid(), $1, 'email_verify', $2, now() + INTERVAL '24 hours');
                """,
                user_id, token_hash
            )

    # Dispatch verification email via mockable email service
    await email_service.send_verification_email(normalized_email, token)
    return RegisterResponse()


@router.post("/verify-email")
async def verify_email(req: VerifyEmailRequest):
    """Verifies email address using single-use verification token."""
    token_hash = hash_token(req.token)
    pool = await get_pg_pool()

    async with pool.acquire() as conn:
        async with conn.transaction():
            token_row = await conn.fetchrow(
                """
                SELECT id, user_id, expires_at
                FROM tokens
                WHERE token_hash = $1
                  AND token_type = 'email_verify'
                  AND used_at IS NULL
                  AND expires_at > now()
                FOR UPDATE;
                """,
                token_hash
            )
            if not token_row:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid, expired, or already used verification token"
                )

            # Mark token used
            await conn.execute("UPDATE tokens SET used_at = now() WHERE id = $1;", token_row["id"])
            # Set user verified
            await conn.execute("UPDATE users SET is_verified = true WHERE id = $1;", token_row["user_id"])

    return {"status": "ok", "message": "Email verified successfully. You can now log in."}


@router.post("/login", response_model=LoginResponse)
async def login(req: LoginRequest, request: Request, response: Response):
    """
    Authenticates user with rate limiting (5 attempts per 15 minutes per IP + email).
    Issues fresh session_token (httpOnly, Secure, SameSite=Lax) and csrf_token.
    Prevents session fixation.
    """
    normalized_email = req.email.lower().strip()
    ip = get_client_ip(request)
    redis = await get_redis_client()
    rate_limit_ip_key = f"ratelimit:login:{ip}:{normalized_email}"
    rate_limit_email_key = f"ratelimit:login:email:{normalized_email}"

    # 1. Check rate limits (5 per (IP, email) and 10 per email across all IPs)
    current_ip_attempts = await redis.get(rate_limit_ip_key)
    if current_ip_attempts and int(current_ip_attempts) >= 5:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Account temporarily locked.",
            headers={"Retry-After": "900"}
        )

    current_email_attempts = await redis.get(rate_limit_email_key)
    if current_email_attempts and int(current_email_attempts) >= 10:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts for this email address. Account temporarily locked.",
            headers={"Retry-After": "900"}
        )

    # 2. Query user
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        user_row = await conn.fetchrow(
            """
            SELECT id, email, hashed_password, is_active, is_verified
            FROM users
            WHERE email = $1;
            """,
            normalized_email
        )

    if not user_row or not verify_password(req.password, user_row["hashed_password"]):
        # Increment failed login attempts on both (IP, email) and per-email keys
        pipe = redis.pipeline()
        pipe.incr(rate_limit_ip_key)
        pipe.expire(rate_limit_ip_key, 900)
        pipe.incr(rate_limit_email_key)
        pipe.expire(rate_limit_email_key, 900)
        await pipe.execute()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    if not user_row["is_verified"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email address must be verified before logging in"
        )

    if not user_row["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated"
        )

    user_id = user_row["id"]

    # 3. Fetch active organization and role via SECURITY DEFINER function list_user_memberships
    async with pool.acquire() as conn:
        membership = await conn.fetchrow(
            """
            SELECT org_id, role
            FROM list_user_memberships($1)
            LIMIT 1;
            """,
            user_id
        )

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to any active organization"
        )

    org_id = membership["org_id"]
    role = membership["role"]

    # 4. Clear rate limit counters on success
    pipe = redis.pipeline()
    pipe.delete(rate_limit_ip_key)
    pipe.delete(rate_limit_email_key)
    await pipe.execute()

    # 5. Prevent session fixation by generating a completely new session token
    raw_session_token = generate_token(32)
    session_hash = hash_token(raw_session_token)
    session_id = uuid.uuid4()
    user_agent = request.headers.get("user-agent", "")[:255]

    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO sessions (id, user_id, org_id, session_token_hash, ip_address, user_agent, expires_at)
            VALUES ($1, $2, $3, $4, $5, $6, now() + INTERVAL '24 hours');
            """,
            session_id, user_id, org_id, session_hash, ip, user_agent
        )

    # Cache session in Redis (300s TTL)
    await redis.set(
        f"session:{session_hash}",
        json.dumps({
            "session_id": str(session_id),
            "user_id": str(user_id),
            "org_id": str(org_id),
            "role": str(role),
            "email": normalized_email,
        }),
        ex=300
    )

    # 6. Generate CSRF token for double-submit cookie pattern
    csrf_token = generate_token(32)

    # Set httpOnly session cookie and readable CSRF cookie
    response.set_cookie(
        key="session_token",
        value=raw_session_token,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=86400,
        path="/",
    )
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,
        secure=True,
        samesite="lax",
        max_age=86400,
        path="/",
    )

    return LoginResponse(
        user_id=str(user_id),
        email=normalized_email,
        org_id=str(org_id),
        role=str(role),
        csrf_token=csrf_token,
    )


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Invalidates active session in Redis and PostgreSQL, and deletes cookies."""
    raw_token = request.cookies.get("session_token")
    if raw_token:
        token_hash = hash_token(raw_token)
        redis = await get_redis_client()
        await redis.delete(f"session:{token_hash}")

    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM sessions WHERE id = $1;", uuid.UUID(session.session_id))

    response.delete_cookie("session_token", path="/")
    response.delete_cookie("csrf_token", path="/")
    return {"status": "ok", "message": "Logged out successfully"}


@router.post("/password-reset-request")
async def password_reset_request(req: PasswordResetRequest):
    """
    Requests a password reset token.
    Anti-enumeration: Returns identical success message regardless of whether email exists.
    """
    normalized_email = req.email.lower().strip()
    pool = await get_pg_pool()

    async with pool.acquire() as conn:
        user_row = await conn.fetchrow("SELECT id FROM users WHERE email = $1 AND is_active = true;", normalized_email)
        if user_row:
            token = generate_token(32)
            token_hash = hash_token(token)
            await conn.execute(
                """
                INSERT INTO tokens (id, user_id, token_type, token_hash, expires_at)
                VALUES (gen_random_uuid(), $1, 'password_reset', $2, now() + INTERVAL '1 hour');
                """,
                user_row["id"], token_hash
            )
            await email_service.send_password_reset_email(normalized_email, token)

    return {"status": "ok", "message": "If an account exists with this email, a password reset link has been sent."}


@router.post("/password-reset-confirm")
async def password_reset_confirm(req: PasswordResetConfirmRequest):
    """Resets user password with single-use token and invalidates all existing user sessions."""
    token_hash = hash_token(req.token)
    new_hashed_pwd = hash_password(req.new_password)
    pool = await get_pg_pool()
    redis = await get_redis_client()

    async with pool.acquire() as conn:
        async with conn.transaction():
            token_row = await conn.fetchrow(
                """
                SELECT id, user_id, expires_at
                FROM tokens
                WHERE token_hash = $1
                  AND token_type = 'password_reset'
                  AND used_at IS NULL
                  AND expires_at > now()
                FOR UPDATE;
                """,
                token_hash
            )
            if not token_row:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid, expired, or already used password reset token"
                )

            user_id = token_row["user_id"]
            # Mark token single-use
            await conn.execute("UPDATE tokens SET used_at = now() WHERE id = $1;", token_row["id"])
            # Update password
            await conn.execute("UPDATE users SET hashed_password = $1 WHERE id = $2;", new_hashed_pwd, user_id)

            # Fetch all user sessions to purge from Redis
            session_rows = await conn.fetch("SELECT session_token_hash FROM sessions WHERE user_id = $1;", user_id)
            for s in session_rows:
                await redis.delete(f"session:{s['session_token_hash']}")

            # Invalidate all user sessions in DB
            await conn.execute("DELETE FROM sessions WHERE user_id = $1;", user_id)

    return {"status": "ok", "message": "Password reset successfully. Please log in with your new password."}


@router.get("/me", response_model=UserMeResponse)
async def get_me(session: AuthenticatedSession = Depends(get_current_session)):
    """Fetches details of the currently authenticated user and active organization."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        user_row = await conn.fetchrow(
            """
            SELECT u.id, u.email, u.full_name, u.is_active, u.is_verified,
                   o.name AS org_name
            FROM users u
            JOIN organizations o ON o.id = $2
            WHERE u.id = $1;
            """,
            uuid.UUID(session.user_id), uuid.UUID(session.org_id)
        )

    if not user_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    return UserMeResponse(
        id=str(user_row["id"]),
        email=user_row["email"],
        full_name=user_row["full_name"],
        is_active=user_row["is_active"],
        is_verified=user_row["is_verified"],
        org_id=session.org_id,
        org_name=user_row["org_name"],
        role=session.role,
    )


@router.get("/sessions", response_model=SessionListResponse)
async def list_sessions(session: AuthenticatedSession = Depends(get_current_session)):
    """Lists all active sessions for the current user."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, ip_address, user_agent, created_at, last_activity_at
            FROM sessions
            WHERE user_id = $1 AND expires_at > now()
            ORDER BY last_activity_at DESC;
            """,
            uuid.UUID(session.user_id)
        )

    items = []
    for r in rows:
        items.append(SessionItem(
            id=str(r["id"]),
            ip_address=r["ip_address"],
            user_agent=r["user_agent"],
            created_at=r["created_at"].isoformat(),
            last_activity_at=r["last_activity_at"].isoformat(),
            is_current=(str(r["id"]) == session.session_id),
        ))
    return SessionListResponse(sessions=items)


@router.delete("/sessions/{session_id}")
async def revoke_session(
    session_id: str,
    session: AuthenticatedSession = Depends(get_current_session)
):
    """Revokes a specific session belonging to the user."""
    pool = await get_pg_pool()
    redis = await get_redis_client()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, session_token_hash
            FROM sessions
            WHERE id = $1 AND user_id = $2;
            """,
            uuid.UUID(session_id), uuid.UUID(session.user_id)
        )
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

        # Purge Redis and delete from DB
        await redis.delete(f"session:{row['session_token_hash']}")
        await conn.execute("DELETE FROM sessions WHERE id = $1;", row["id"])

    return {"status": "ok", "message": "Session revoked successfully"}


if settings.ENVIRONMENT != "production":
    @router.get("/test-outbox", include_in_schema=False)
    async def get_test_outbox():
        """Returns mock outbox contents for E2E and integration verification in non-production environments."""
        return [
            {
                "to_email": m.to_email,
                "subject": m.subject,
                "token": m.token,
            }
            for m in email_service.mock_outbox
        ]

    @router.post("/test-outbox/clear", include_in_schema=False)
    async def clear_test_outbox():
        """Clears mock outbox between tests."""
        email_service.mock_outbox.clear()
        return {"status": "ok"}

    @router.post("/test-expire-token", include_in_schema=False)
    async def test_expire_token(body: dict):
        """Forces token expiry in DB for testing true expiration handling."""
        token = body.get("token")
        if not token:
            raise HTTPException(status_code=400, detail="Missing token")
        token_hash_val = hash_token(token)
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE tokens SET expires_at = now() - INTERVAL '1 hour' WHERE token_hash = $1;",
                token_hash_val
            )
        return {"status": "ok", "message": "Token expired in database"}

    @router.post("/test-clear-lockout", include_in_schema=False)
    async def test_clear_lockout(body: dict):
        """Clears rate limit keys in Redis to simulate lockout timer expiry."""
        email_val = body.get("email", "").lower().strip()
        redis = await get_redis_client()
        # Find and delete matching rate limit keys
        keys = await redis.keys(f"ratelimit:login:*:{email_val}")
        keys.append(f"ratelimit:login:email:{email_val}")
        for k in keys:
            await redis.delete(k)
        return {"status": "ok", "message": "Lockout cleared"}

    @router.post("/test-cleanup", include_in_schema=False)
    async def test_cleanup():
        """Cleans up test organizations, users, and credentials created during E2E runs."""
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            # Delete memberships, sessions, and tokens for test users
            await conn.execute("""
                DELETE FROM organization_members WHERE user_id IN (SELECT id FROM users WHERE (email LIKE '%@example.com' OR email LIKE '%@domain.com') AND email NOT IN ('demo.user@example.com', 'member.user@example.com'));
                DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE (email LIKE '%@example.com' OR email LIKE '%@domain.com') AND email NOT IN ('demo.user@example.com', 'member.user@example.com'));
                DELETE FROM tokens WHERE user_id IN (SELECT id FROM users WHERE (email LIKE '%@example.com' OR email LIKE '%@domain.com') AND email NOT IN ('demo.user@example.com', 'member.user@example.com'));
                DELETE FROM invitations WHERE (email LIKE '%@example.com' OR email LIKE '%@domain.com') AND email NOT IN ('demo.user@example.com', 'member.user@example.com');
                DELETE FROM api_keys WHERE org_id IN (SELECT id FROM organizations WHERE name LIKE 'Acme%' OR name LIKE '%Platform%' OR name LIKE 'Test%' OR name LIKE '%E2E%');
                DELETE FROM deployments WHERE org_id IN (SELECT id FROM organizations WHERE name LIKE 'Acme%' OR name LIKE '%Platform%' OR name LIKE 'Test%' OR name LIKE '%E2E%');
                DELETE FROM alert_destinations WHERE org_id IN (SELECT id FROM organizations WHERE name LIKE 'Acme%' OR name LIKE '%Platform%' OR name LIKE 'Test%' OR name LIKE '%E2E%');
                DELETE FROM alert_policies WHERE org_id IN (SELECT id FROM organizations WHERE name LIKE 'Acme%' OR name LIKE '%Platform%' OR name LIKE 'Test%' OR name LIKE '%E2E%');
                DELETE FROM organizations WHERE name LIKE 'Acme%' OR name LIKE '%Platform%' OR name LIKE 'Test%' OR name LIKE '%E2E%';
                DELETE FROM users WHERE (email LIKE '%@example.com' OR email LIKE '%@domain.com') AND email NOT IN ('demo.user@example.com', 'member.user@example.com');
            """)
        return {"status": "ok", "message": "E2E test data cleaned"}

