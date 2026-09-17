#!/usr/bin/env python3
"""Health check script for MicroInsight AI Engine / ARQ Worker.

Verifies connectivity to Redis, PostgreSQL, and ClickHouse.
Exits with 0 on success, 1 on failure.
"""
import os
import sys

def check_redis() -> bool:
    try:
        import redis
        host = os.getenv("REDIS_HOST", "redis")
        port = int(os.getenv("REDIS_PORT", "6379"))
        password = os.getenv("REDIS_PASSWORD") or None
        r = redis.Redis(host=host, port=port, password=password, socket_connect_timeout=3)
        return bool(r.ping())
    except Exception as exc:
        sys.stderr.write(f"[healthcheck] Redis check failed: {exc}\n")
        return False

def check_postgres() -> bool:
    try:
        import asyncio
        import asyncpg
        host = os.getenv("POSTGRES_HOST", "postgres")
        port = int(os.getenv("POSTGRES_PORT", "5432"))
        user = os.getenv("POSTGRES_USER", "microinsight_app")
        password = os.getenv("POSTGRES_PASSWORD", "")
        db = os.getenv("POSTGRES_DB", "microinsight")

        async def _ping():
            conn = await asyncpg.connect(
                host=host, port=port, user=user, password=password, database=db, timeout=3
            )
            val = await conn.fetchval("SELECT 1")
            await conn.close()
            return val == 1

        return asyncio.run(_ping())
    except Exception as exc:
        sys.stderr.write(f"[healthcheck] Postgres check failed: {exc}\n")
        return False

def check_clickhouse() -> bool:
    try:
        import clickhouse_connect
        host = os.getenv("CLICKHOUSE_HOST", "clickhouse")
        port = int(os.getenv("CLICKHOUSE_PORT", "8123"))
        user = os.getenv("CLICKHOUSE_USER", "microinsight_worker")
        password = os.getenv("CLICKHOUSE_PASSWORD", "")
        client = clickhouse_connect.get_client(
            host=host, port=port, username=user, password=password, connect_timeout=3
        )
        res = client.command("SELECT 1")
        return res == 1
    except Exception as exc:
        sys.stderr.write(f"[healthcheck] ClickHouse check failed: {exc}\n")
        return False

def main() -> int:
    redis_ok = check_redis()
    # At minimum, worker requires active Redis broker to receive task assignments
    if not redis_ok:
        return 1
    # Check Postgres and ClickHouse if configured
    if os.getenv("POSTGRES_PASSWORD") and not check_postgres():
        return 1
    if os.getenv("CLICKHOUSE_PASSWORD") and not check_clickhouse():
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
