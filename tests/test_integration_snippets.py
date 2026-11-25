import asyncio
import time
import uuid
import pytest
from httpx import AsyncClient, ASGITransport
import clickhouse_connect
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
from opentelemetry.proto.common.v1.common_pb2 import KeyValue, AnyValue

from app.main import app
from app.config import settings
from app.ingest.buffer import ingest_buffer
from tests.test_ingest_gateway import TEST_API_KEY, TEST_ORG_ID


def create_trace_pb(service_name: str, span_name: str, parent_span_id: str = "") -> bytes:
    req = ExportTraceServiceRequest()
    rs = req.resource_spans.add()
    rs.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value=service_name)))
    ss = rs.scope_spans.add()
    span = ss.spans.add()
    span.trace_id = bytes.fromhex("11112222333344445555666677778888")
    span.span_id = bytes.fromhex("0011223344556677")
    if parent_span_id:
        span.parent_span_id = bytes.fromhex(parent_span_id)
    span.name = span_name
    span.kind = 2  # SERVER
    span.start_time_unix_nano = int(time.time() * 1e9)
    span.end_time_unix_nano = span.start_time_unix_nano + 40_000_000
    span.status.code = 1
    return req.SerializeToString()


def create_log_pb(service_name: str, body: str) -> bytes:
    req = ExportLogsServiceRequest()
    rl = req.resource_logs.add()
    rl.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value=service_name)))
    sl = rl.scope_logs.add()
    log = sl.log_records.add()
    log.time_unix_nano = int(time.time() * 1e9)
    log.severity_number = 9
    log.severity_text = "INFO"
    log.body.string_value = body
    return req.SerializeToString()


def create_metric_pb(service_name: str, metric_name: str, value: float) -> bytes:
    req = ExportMetricsServiceRequest()
    rm = req.resource_metrics.add()
    rm.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value=service_name)))
    sm = rm.scope_metrics.add()
    metric = sm.metrics.add()
    metric.name = metric_name
    gauge = metric.gauge
    point = gauge.data_points.add()
    point.time_unix_nano = int(time.time() * 1e9)
    point.as_double = value
    return req.SerializeToString()


@pytest.mark.asyncio
async def test_integration_snippets_land_in_clickhouse():
    """
    Validates that telemetry generated from the documentation integration snippets
    using standard OTLP/HTTP protobuf format lands in ClickHouse stamped with the tenant's org_id.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Dispatch OTLP Traces
        trace_payload = create_trace_pb("integration-test-service", "test-process")
        res_trace = await client.post(
            "/v1/traces",
            content=trace_payload,
            headers={
                "x-microinsight-api-key": TEST_API_KEY,
                "content-type": "application/x-protobuf",
            },
        )
        assert res_trace.status_code == 200

        # 2. Dispatch OTLP Logs
        log_payload = create_log_pb("integration-test-service", "Integration test log entry")
        res_log = await client.post(
            "/v1/logs",
            content=log_payload,
            headers={
                "x-microinsight-api-key": TEST_API_KEY,
                "content-type": "application/x-protobuf",
            },
        )
        assert res_log.status_code == 200

        # 3. Dispatch OTLP Metrics
        metric_payload = create_metric_pb("integration-test-service", "system.cpu.utilization", 0.45)
        res_metric = await client.post(
            "/v1/metrics",
            content=metric_payload,
            headers={
                "x-microinsight-api-key": TEST_API_KEY,
                "content-type": "application/x-protobuf",
            },
        )
        assert res_metric.status_code == 200

    # Flush buffer to ClickHouse
    await ingest_buffer.flush()

    # Query ClickHouse to verify persistence
    ch = clickhouse_connect.get_client(
        host=settings.CLICKHOUSE_HOST,
        port=settings.CLICKHOUSE_PORT,
        username=settings.CLICKHOUSE_USER,
        password=settings.CLICKHOUSE_PASSWORD,
        database=settings.CLICKHOUSE_DB if settings.CLICKHOUSE_DB != "default" else "microinsight_telemetry",
    )
    try:
        # Verify span in otel_spans stamped with TEST_ORG_ID
        span_row = ch.query(
            "SELECT count() FROM otel_spans WHERE org_id = %(org_id)s AND service_name = %(svc)s",
            parameters={"org_id": TEST_ORG_ID, "svc": "integration-test-service"}
        ).result_rows[0][0]
        assert span_row > 0, "Span failed to land in ClickHouse otel_spans"

        # Verify log in otel_logs stamped with TEST_ORG_ID
        log_row = ch.query(
            "SELECT count() FROM otel_logs WHERE org_id = %(org_id)s AND service_name = %(svc)s",
            parameters={"org_id": TEST_ORG_ID, "svc": "integration-test-service"}
        ).result_rows[0][0]
        assert log_row > 0, "Log failed to land in ClickHouse otel_logs"

        # Verify metric in otel_metrics stamped with TEST_ORG_ID
        metric_row = ch.query(
            "SELECT count() FROM otel_metrics WHERE org_id = %(org_id)s AND service_name = %(svc)s",
            parameters={"org_id": TEST_ORG_ID, "svc": "integration-test-service"}
        ).result_rows[0][0]
        assert metric_row > 0, "Metric failed to land in ClickHouse otel_metrics"
    finally:
        ch.close()
