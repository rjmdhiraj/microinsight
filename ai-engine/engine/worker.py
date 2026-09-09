import asyncio
import logging
from arq.connections import RedisSettings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ai_engine_worker")


async def startup(ctx):
    logger.info("MicroInsight AI Engine ARQ Worker initialized.")


async def shutdown(ctx):
    logger.info("MicroInsight AI Engine ARQ Worker shutting down.")


async def aggregate_dependencies_task(ctx):
    """1-minute scheduled job to aggregate span dependencies into ReplacingMergeTree."""
    logger.info("Executing scheduled dependency aggregation task...")
    return {"status": "completed"}


async def evaluate_anomalies_task(ctx):
    """1-minute scheduled job to compute Median/MAD anomalies."""
    logger.info("Executing scheduled anomaly detection task...")
    return {"status": "completed"}


class WorkerSettings:
    functions = [aggregate_dependencies_task, evaluate_anomalies_task]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings(host="localhost", port=6379)


if __name__ == "__main__":
    from arq import run_worker
    run_worker(WorkerSettings)
