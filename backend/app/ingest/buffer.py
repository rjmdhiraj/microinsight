import asyncio
import json
import logging
from typing import List, Dict, Any, Optional
import httpx
from fastapi import HTTPException, status
from app.config import settings

logger = logging.getLogger("microinsight.ingest.buffer")


class IngestionBuffer:
    """
    In-memory dual-threshold ring buffer for high-throughput telemetry ingestion:
    - Item cap: 5,000 items
    - Byte cap: 64 MB (approximate payload memory)
    - Time flush: every 2.0 seconds
    - Writes to ClickHouse tables authenticated strictly as microinsight_ingest
    - Sheds load with HTTP 429 and 'Retry-After: 5' when buffer capacity is exhausted
    """

    def __init__(
        self,
        max_items: int = settings.RING_BUFFER_MAX_ITEMS,
        max_bytes: int = settings.RING_BUFFER_MAX_BYTES,
        flush_interval: float = settings.RING_BUFFER_FLUSH_INTERVAL_SECONDS,
    ):
        self.max_items = max_items
        self.max_bytes = max_bytes
        self.flush_interval = flush_interval

        self.spans: List[Dict[str, Any]] = []
        self.logs: List[Dict[str, Any]] = []
        self.metrics: List[Dict[str, Any]] = []

        self.current_items: int = 0
        self.current_bytes: int = 0

        self._lock: Optional[asyncio.Lock] = None
        self._lock_loop: Optional[asyncio.AbstractEventLoop] = None
        self._is_flushing: bool = False
        self.flush_task: Optional[asyncio.Task] = None
        self.is_running: bool = False

    @property
    def lock(self) -> asyncio.Lock:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if self._lock is None or self._lock_loop is not loop or (self._lock_loop is not None and self._lock_loop.is_closed()):
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    def start(self):
        """Starts periodic flush background loop."""
        if not self.is_running:
            self.is_running = True
            self.flush_task = asyncio.create_task(self._periodic_flush_loop())
            logger.info("Ingestion ring buffer background flush loop started.")

    async def stop(self):
        """Flushes remaining items and cancels periodic loop."""
        self.is_running = False
        if self.flush_task:
            self.flush_task.cancel()
            try:
                await self.flush_task
            except asyncio.CancelledError:
                pass
        await self.flush()
        logger.info("Ingestion ring buffer stopped and flushed.")

    async def _periodic_flush_loop(self):
        """Periodic timer trigger every flush_interval seconds."""
        while self.is_running:
            try:
                await asyncio.sleep(self.flush_interval)
                await self.flush()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in periodic buffer flush: {e}", exc_info=True)

    async def add_spans(self, span_rows: List[Dict[str, Any]]) -> None:
        await self._add_items(spans=span_rows)

    async def add_logs(self, log_rows: List[Dict[str, Any]]) -> None:
        await self._add_items(logs=log_rows)

    async def add_metrics(self, metric_rows: List[Dict[str, Any]]) -> None:
        await self._add_items(metrics=metric_rows)

    async def _add_items(
        self,
        spans: Optional[List[Dict[str, Any]]] = None,
        logs: Optional[List[Dict[str, Any]]] = None,
        metrics: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        new_spans = spans or []
        new_logs = logs or []
        new_metrics = metrics or []
        count = len(new_spans) + len(new_logs) + len(new_metrics)
        if count == 0:
            return

        # Rough byte estimation (each row JSON serialization)
        est_bytes = sum(len(json.dumps(r)) for r in new_spans + new_logs + new_metrics)

        async with self.lock:
            # Check capacity
            if (self.current_items + count > self.max_items) or (self.current_bytes + est_bytes > self.max_bytes):
                # Trigger background flush if possible to relieve backpressure for upcoming batches
                if not self._is_flushing:
                    try:
                        asyncio.create_task(self.flush())
                    except RuntimeError:
                        pass
                # Buffer saturated: shed load with HTTP 429 and Retry-After
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Ingestion ring buffer capacity reached. Backpressure active.",
                    headers={"Retry-After": "5"}
                )

            # Enqueue items
            self.spans.extend(new_spans)
            self.logs.extend(new_logs)
            self.metrics.extend(new_metrics)
            self.current_items += count
            self.current_bytes += est_bytes

            # If threshold reached, schedule flush
            if self.current_items >= self.max_items or self.current_bytes >= self.max_bytes:
                if not self._is_flushing:
                    try:
                        asyncio.create_task(self.flush())
                    except RuntimeError:
                        pass

    async def flush(self) -> None:
        """Explicit thread-safe flush call."""
        async with self.lock:
            if self._is_flushing or self.current_items == 0:
                return
            self._is_flushing = True
            try:
                await self._execute_flush_locked()
            finally:
                self._is_flushing = False

    async def _execute_flush_locked(self) -> None:
        """Internal flush execution under self.lock."""
        if self.current_items == 0:
            return

        spans_to_write = self.spans
        logs_to_write = self.logs
        metrics_to_write = self.metrics

        self.spans = []
        self.logs = []
        self.metrics = []
        self.current_items = 0
        self.current_bytes = 0

        # Perform writes to ClickHouse asynchronously
        try:
            await self._write_to_clickhouse("otel_spans", spans_to_write)
            await self._write_to_clickhouse("otel_logs", logs_to_write)
            await self._write_to_clickhouse("otel_metrics", metrics_to_write)
        except Exception as e:
            logger.error(f"ClickHouse ingestion bulk write failed: {e}", exc_info=True)
            # Re-queue failed items to avoid silent loss
            self.spans.extend(spans_to_write)
            self.logs.extend(logs_to_write)
            self.metrics.extend(metrics_to_write)
            self.current_items = len(self.spans) + len(self.logs) + len(self.metrics)
            raise

    async def _write_to_clickhouse(self, table_name: str, rows: List[Dict[str, Any]]) -> None:
        if not rows:
            return

        # Prepare JSONEachRow payload
        payload = "\n".join(json.dumps(row) for row in rows) + "\n"
        db_name = settings.CLICKHOUSE_DB if settings.CLICKHOUSE_DB != "default" else "microinsight_telemetry"
        url = f"http://{settings.CLICKHOUSE_HOST}:{settings.CLICKHOUSE_PORT}/?query=INSERT+INTO+{db_name}.{table_name}+FORMAT+JSONEachRow"

        auth = (settings.CLICKHOUSE_INGEST_USER, settings.CLICKHOUSE_INGEST_PASSWORD)
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, auth=auth, content=payload.encode("utf-8"))
            if resp.status_code != 200:
                raise RuntimeError(
                    f"ClickHouse HTTP insert into {table_name} returned status {resp.status_code}: {resp.text}"
                )


# Global singleton instance
ingest_buffer = IngestionBuffer()
