import asyncio
import logging
import os
from datetime import datetime, timezone, timedelta
from typing import Optional
from arq.connections import RedisSettings
from arq.cron import cron
import clickhouse_connect
import asyncpg

from engine.rollup import recompute_window
from engine.anomaly import MedianMADAnomalyDetector
from engine.rca import RCAEngine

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


async def get_pg_pool() -> asyncpg.Pool:
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        host = os.getenv("POSTGRES_HOST", "localhost")
        port = int(os.getenv("POSTGRES_PORT", "5432"))
        user = os.getenv("POSTGRES_USER", "microinsight_app")
        password = os.getenv("POSTGRES_PASSWORD", "pg_app_secret_dev_def")
        db = os.getenv("POSTGRES_DB", "microinsight")
        dsn = f"postgresql://{user}:{password}@{host}:{port}/{db}"
    elif dsn.startswith("postgresql+asyncpg://"):
        dsn = dsn.replace("postgresql+asyncpg://", "postgresql://", 1)
    return await asyncpg.create_pool(dsn, min_size=2, max_size=10)


async def startup(ctx):
    logger.info("MicroInsight AI Engine ARQ Worker initialized.")
    try:
        ctx["ch_client"] = get_clickhouse_client()
    except Exception as e:
        logger.error(f"Failed to initialize ClickHouse client: {e}")
    try:
        ctx["pg_pool"] = await get_pg_pool()
    except Exception as e:
        logger.error(f"Failed to initialize PostgreSQL pool: {e}")


async def shutdown(ctx):
    logger.info("MicroInsight AI Engine ARQ Worker shutting down.")
    ch_client: Optional[clickhouse_connect.driver.Client] = ctx.get("ch_client")
    if ch_client:
        ch_client.close()
    pg_pool: Optional[asyncpg.Pool] = ctx.get("pg_pool")
    if pg_pool:
        await pg_pool.close()


async def aggregate_dependencies_task(ctx, window_start: Optional[str] = None, window_end: Optional[str] = None):
    """
    1-minute scheduled job to aggregate span dependencies into ReplacingMergeTree tables.
    Runs every minute, recomputing whole-minute windows with late-span lookback
    (e.g., [T-2m, T-1m) and [T-3m, T-2m)) to accommodate network delays and clock skew.
    Optionally accepts explicit window_start and window_end (ISO 8601 strings) for targeted rollups.
    """
    logger.info("Executing dependency aggregation task...")
    ch_client = ctx.get("ch_client")
    if not ch_client:
        ch_client = get_clickhouse_client()

    try:
        if window_start and window_end:
            w_start = datetime.fromisoformat(window_start)
            w_end = datetime.fromisoformat(window_end)
            recompute_window(ch_client, w_start, w_end)
            logger.info(f"Dependency aggregation completed for explicit window {w_start}..{w_end}")
            return {"status": "completed", "windows": [str(w_start), str(w_end)]}

        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        
        # Recompute current closed window [T-2m, T-1m)
        w_curr_end = now - timedelta(minutes=1)
        w_curr_start = w_curr_end - timedelta(minutes=1)

        # Late-span lookback window [T-3m, T-2m)
        w_lookback_end = w_curr_start
        w_lookback_start = w_lookback_end - timedelta(minutes=1)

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
    """
    1-minute scheduled job to compute Median/MAD anomalies across all active organizations.
    Uses list_active_org_ids() SECURITY DEFINER function to discover active tenants,
    then executes per-org evaluations inside transaction-local set_config('app.current_org_id', :id, true)
    to strictly enforce multi-tenant isolation.
    """
    logger.info("Executing scheduled anomaly detection task...")
    pg_pool = ctx.get("pg_pool")
    if not pg_pool:
        pg_pool = await get_pg_pool()
        ctx["pg_pool"] = pg_pool

    ch_client = ctx.get("ch_client")
    if not ch_client:
        ch_client = get_clickhouse_client()
        ctx["ch_client"] = ch_client

    detector = MedianMADAnomalyDetector(ch_client)
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    # Target closed 1-minute bucket [T-2m, T-1m)
    target_bucket = now - timedelta(minutes=2)

    try:
        async with pg_pool.acquire() as conn:
            org_rows = await conn.fetch("SELECT org_id FROM list_active_org_ids();")

        active_org_ids = [str(r["org_id"]) for r in org_rows]
        total_confirmed = 0

        for org_id in active_org_ids:
            try:
                async with pg_pool.acquire() as conn:
                    async with conn.transaction():
                        await conn.execute("SELECT set_config('app.current_org_id', $1, true);", org_id)
                        confirmed = await detector.evaluate_org(conn, org_id, target_bucket)
                        total_confirmed += len(confirmed)
                        if confirmed:
                            rca_engine = RCAEngine(ch_client)
                            diagnosis = await rca_engine.analyze_anomalies(
                                conn, ch_client, org_id, confirmed, target_bucket
                            )
                            if diagnosis:
                                logger.info(
                                    f"RCA completed for org {org_id}: Root cause '{diagnosis.root_cause_service}' "
                                    f"(confidence {diagnosis.confidence:.2f}, {diagnosis.confidence_label})"
                                )
                                if getattr(diagnosis, "incident_id", None):
                                    try:
                                        await dispatch_incident_alerts_task(ctx, diagnosis.incident_id, org_id)
                                    except Exception as d_err:
                                        logger.warning(f"Could not dispatch alerts for incident {diagnosis.incident_id}: {d_err}")
            except Exception as e:
                logger.error(f"Failed anomaly evaluation for org {org_id}: {e}", exc_info=True)

        logger.info(
            f"Anomaly evaluation completed for {len(active_org_ids)} orgs at bucket {target_bucket}: {total_confirmed} confirmed anomalies."
        )
        return {
            "status": "completed",
            "target_bucket": str(target_bucket),
            "org_count": len(active_org_ids),
            "confirmed_count": total_confirmed
        }
    except Exception as e:
        logger.error(f"Error in evaluate_anomalies_task: {e}", exc_info=True)
        raise


async def dispatch_incident_alerts_task(ctx, incident_id: str, org_id: str):
    """
    ARQ background worker task to dispatch alerts for a confirmed incident.
    """
    logger.info(f"Worker dispatching alerts for incident {incident_id} (org {org_id})...")
    pg_pool = ctx.get("pg_pool")
    if not pg_pool:
        pg_pool = await get_pg_pool()
        ctx["pg_pool"] = pg_pool

    import redis.asyncio as aioredis
    import uuid
    redis_settings = get_redis_settings()
    redis_client = aioredis.Redis(
        host=redis_settings.host,
        port=redis_settings.port,
        password=redis_settings.password,
        decode_responses=True,
    )

    try:
        from app.notifications.dispatcher import dispatch_incident_alerts
        async with pg_pool.acquire() as conn:
            results = await dispatch_incident_alerts(
                conn=conn,
                redis=redis_client,
                incident_id=uuid.UUID(incident_id),
                org_id=org_id,
                dispatch_kind="initial"
            )
            logger.info(f"Alert dispatch completed for incident {incident_id}: {results}")
            return {"status": "completed", "results": results}
    except Exception as e:
        logger.error(f"Error in dispatch_incident_alerts_task: {e}", exc_info=True)
        raise
    finally:
        await redis_client.aclose()


class WorkerSettings:
    functions = [aggregate_dependencies_task, evaluate_anomalies_task, dispatch_incident_alerts_task]
    cron_jobs = [
        cron(aggregate_dependencies_task, second=0),
        cron(evaluate_anomalies_task, second=5),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = get_redis_settings()


if __name__ == "__main__":
    from arq import run_worker
    run_worker(WorkerSettings)
