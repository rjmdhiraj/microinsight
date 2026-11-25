import asyncio
import hashlib
import json
import time
from typing import Optional
from dataclasses import dataclass
from fastapi import Request, HTTPException, status
import asyncpg
import redis.asyncio as aioredis
from app.config import settings, is_deployed_environment

_pg_pool: Optional[asyncpg.Pool] = None
_pg_pool_loop: Optional[asyncio.AbstractEventLoop] = None
_redis_client: Optional[aioredis.Redis] = None
_redis_client_loop: Optional[asyncio.AbstractEventLoop] = None


@dataclass
class AuthenticatedTenant:
    org_id: str
    key_id: str
    key_hash: str


async def get_redis_client() -> aioredis.Redis:
    global _redis_client, _redis_client_loop
    try:
        current_loop = asyncio.get_running_loop()
    except RuntimeError:
        current_loop = None

    if (
        _redis_client is None
        or _redis_client_loop is not current_loop
        or (_redis_client_loop is not None and _redis_client_loop.is_closed())
    ):
        _redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        _redis_client_loop = current_loop
    return _redis_client


async def get_pg_pool() -> asyncpg.Pool:
    global _pg_pool, _pg_pool_loop
    try:
        current_loop = asyncio.get_running_loop()
    except RuntimeError:
        current_loop = None

    if (
        _pg_pool is None
        or _pg_pool_loop is not current_loop
        or (_pg_pool_loop is not None and _pg_pool_loop.is_closed())
    ):
        _pg_pool = await asyncpg.create_pool(
            user=settings.POSTGRES_USER,
            password=settings.POSTGRES_PASSWORD,
            database=settings.POSTGRES_DB,
            host=settings.POSTGRES_HOST,
            port=settings.POSTGRES_PORT,
            min_size=2,
            max_size=10,
        )
        _pg_pool_loop = current_loop
    return _pg_pool


async def close_pg_pool() -> None:
    global _pg_pool, _pg_pool_loop
    if _pg_pool is not None:
        try:
            await _pg_pool.close()
        except Exception:
            pass
        _pg_pool = None
        _pg_pool_loop = None


async def close_redis_client() -> None:
    global _redis_client, _redis_client_loop
    if _redis_client is not None:
        try:
            await _redis_client.aclose()
        except Exception:
            pass
        _redis_client = None
        _redis_client_loop = None


def hash_api_key(raw_key: str) -> str:
    """Computes standard hex-encoded SHA-256 hash of API key."""
    return hashlib.sha256(raw_key.strip().encode("utf-8")).hexdigest()


async def purge_api_key_cache(key_hash: str) -> None:
    """Purges cached API key from Redis immediately upon revocation."""
    redis = await get_redis_client()
    await redis.delete(f"apikey:{key_hash}")


async def check_rate_limit(key_hash: str) -> None:
    """
    Enforces per-key ingestion rate limit via sliding Redis counter.
    Returns HTTP 429 with 'Retry-After: 5' header if rate limit is exceeded.
    """
    redis = await get_redis_client()
    current_sec = int(time.time())
    cache_key = f"ratelimit:{key_hash}:{current_sec}"

    pipe = redis.pipeline()
    pipe.incr(cache_key)
    pipe.expire(cache_key, 2)
    results = await pipe.execute()
    
    current_count = results[0]
    if current_count > settings.INGEST_RATE_LIMIT_RPS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Per-key ingestion rate limit exceeded",
            headers={"Retry-After": "5"}
        )


async def authenticate_ingest_request(request: Request) -> AuthenticatedTenant:
    """
    Authenticates incoming telemetry request:
    1. Extracts 'x-microinsight-api-key' header (401 if missing)
    2. Hashes key with SHA-256
    3. Checks Redis cache (300s TTL)
    4. On cache miss, queries SECURITY DEFINER function lookup_api_key
    5. Enforces per-key rate limit (429 with Retry-After if exceeded)
    6. Returns AuthenticatedTenant with server-stamped org_id
    """
    raw_key = request.headers.get("x-microinsight-api-key")
    if not raw_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing required x-microinsight-api-key header"
        )

    # Strictly prohibit test API keys from existing or functioning in deployed environments
    if is_deployed_environment() and (raw_key.startswith("pk_live_test_key") or "test" in raw_key.lower()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Test API keys are strictly prohibited in production and deployed environments"
        )

    key_hash = hash_api_key(raw_key)
    redis = await get_redis_client()
    cache_key = f"apikey:{key_hash}"

    # 1. Check Redis cache
    cached_val = await redis.get(cache_key)
    if cached_val:
        try:
            cached_data = json.loads(cached_val)
            if cached_data.get("is_active"):
                await check_rate_limit(key_hash)
                return AuthenticatedTenant(
                    org_id=str(cached_data["org_id"]),
                    key_id=str(cached_data["key_id"]),
                    key_hash=key_hash
                )
        except Exception:
            pass

    # 2. Cache miss -> Query SECURITY DEFINER function lookup_api_key
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT org_id, key_id, is_active FROM lookup_api_key($1);", key_hash)

    if not row or not row["is_active"]:
        if row and not row["is_active"]:
            try:
                await redis.set(f"ingest:wrong_key:{row['org_id']}", "revoked_or_inactive", ex=300)
            except Exception:
                pass
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid, inactive, or revoked API key"
        )

    org_id = str(row["org_id"])
    key_id = str(row["key_id"])

    # 3. Cache in Redis with 300s TTL
    await redis.set(
        cache_key,
        json.dumps({"org_id": org_id, "key_id": key_id, "is_active": True}),
        ex=300
    )

    # 4. Check rate limit
    await check_rate_limit(key_hash)

    return AuthenticatedTenant(
        org_id=org_id,
        key_id=key_id,
        key_hash=key_hash
    )
