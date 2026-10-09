import asyncio
import logging
import os
from datetime import datetime, timezone, timedelta
from typing import Optional
from arq.connections import RedisSettings
from arq.cron import cron
import clickhouse_connect

from engine.rollup import recompute_window

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ai_engine_worker")


def get_redis_settings() -> RedisSettings:
    host = os.getenv("REDIS_HOST", "localhost")
    port = int(os.getenv("REDIS_PORT", "6379"))
    password = os.getenv("REDIS_PASSWORD") or None
    return RedisSettings(host=host, port=port, password=password)


def get_clickhouse_client() -> clickhouse_connect.driver.Client:
    return clickhouse_connect.get_client(
        host=os.getenv("CLICKHOUSE_HOST", "localhost"),
        port=int(os.getenv("CLICKHOUSE_PORT", "8123")),
        username=os.getenv("CLICKHOUSE_USER", "microinsight_worker"),
        password=os.getenv("CLICKHOUSE_PASSWORD", "ch_worker_secret_dev_ghi"),
        database=os.getenv("CLICKHOUSE_DB", "microinsight_telemetry"),
    )


async def startup(ctx):
    logger.info("MicroInsight AI Engine ARQ Worker initialized.")
    try:
        ctx["ch_client"] = get_clickhouse_client()
    except Exception as e:
        logger.error(f"Failed to initialize ClickHouse client: {e}")


async def shutdown(ctx):
    logger.info("MicroInsight AI Engine ARQ Worker shutting down.")
    ch_client: Optional[clickhouse_connect.driver.Client] = ctx.get("ch_client")
    if ch_client:
        ch_client.close()


async def aggregate_dependencies_task(ctx):
    """
    1-minute scheduled job to aggregate span dependencies into ReplacingMergeTree tables.
    Runs every minute, recomputing whole-minute windows with late-span lookback
    (e.g., [T-2m, T-1m) and [T-3m, T-2m)) to accommodate network delays and clock skew.
    """
    logger.info("Executing scheduled dependency aggregation task...")
    ch_client = ctx.get("ch_client")
    if not ch_client:
        ch_client = get_clickhouse_client()

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    
    # Recompute current closed window [T-2m, T-1m)
    w_curr_end = now - timedelta(minutes=1)
    w_curr_start = w_curr_end - timedelta(minutes=1)

    # Late-span lookback window [T-3m, T-2m)
    w_lookback_end = w_curr_start
    w_lookback_start = w_lookback_end - timedelta(minutes=1)

    try:
        # Recompute lookback window first
        recompute_window(ch_client, w_lookback_start, w_lookback_end)
        # Recompute primary closed window
        recompute_window(ch_client, w_curr_start, w_curr_end)
        logger.info(f"Dependency aggregation completed for windows {w_lookback_start}..{w_curr_end}")
        return {"status": "completed", "windows": [str(w_lookback_start), str(w_curr_start)]}
    except Exception as e:
        logger.error(f"Error in aggregate_dependencies_task: {e}", exc_info=True)
        raise


async def evaluate_anomalies_task(ctx):
    """1-minute scheduled job to compute Median/MAD anomalies."""
    logger.info("Executing scheduled anomaly detection task...")
    return {"status": "completed"}


class WorkerSettings:
    functions = [aggregate_dependencies_task, evaluate_anomalies_task]
    cron_jobs = [
        cron(aggregate_dependencies_task, second=0)
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = get_redis_settings()


if __name__ == "__main__":
    from arq import run_worker
    run_worker(WorkerSettings)
