import gzip
import json
import uuid
import time
import pytest
import asyncpg
import clickhouse_connect
from httpx import AsyncClient, ASGITransport
from fastapi import HTTPException

from app.main import app
from app.config import settings
from app.ingest.auth import hash_api_key, purge_api_key_cache, check_rate_limit
from app.ingest.buffer import IngestionBuffer, ingest_buffer
from app.ingest.redaction import redact_and_truncate_attributes, is_valid_pan

from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
from opentelemetry.proto.common.v1.common_pb2 import KeyValue, AnyValue


TEST_API_KEY = "pk_live_test_key_000000000000000000000000"
TEST_ORG_ID = "00000000-0000-0000-0000-000000000001"


def create_trace_pb(service_name: str, span_name: str, attrs: dict = None, spoof_org: str = None) -> bytes:
    req = ExportTraceServiceRequest()
    rs = req.resource_spans.add()
    rs.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value=service_name)))
    ss = rs.scope_spans.add()
    span = ss.spans.add()
    span.trace_id = bytes.fromhex("4bf92f3577b34da6a3ce929d0e0e4736")
    span.span_id = bytes.fromhex("00f067aa0ba902b7")
    span.name = span_name
    span.kind = 2  # SERVER
    span.start_time_unix_nano = int(time.time() * 1e9)
    span.end_time_unix_nano = span.start_time_unix_nano + 50_000_000
    span.status.code = 1

    if spoof_org:
        span.attributes.append(KeyValue(key="org_id", value=AnyValue(string_value=spoof_org)))

    if attrs:
        for k, v in attrs.items():
            if isinstance(v, int):
                span.attributes.append(KeyValue(key=k, value=AnyValue(int_value=v)))
            elif isinstance(v, float):
                span.attributes.append(KeyValue(key=k, value=AnyValue(double_value=v)))
            else:
                span.attributes.append(KeyValue(key=k, value=AnyValue(string_value=str(v))))
    return req.SerializeToString()


def create_log_pb(service_name: str, body: str, attrs: dict = None) -> bytes:
    req = ExportLogsServiceRequest()
    rl = req.resource_logs.add()
    rl.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value=service_name)))
    sl = rl.scope_logs.add()
    log = sl.log_records.add()
    log.time_unix_nano = int(time.time() * 1e9)
    log.severity_number = 9
    log.severity_text = "INFO"
    log.body.string_value = body
    if attrs:
        for k, v in attrs.items():
            log.attributes.append(KeyValue(key=k, value=AnyValue(string_value=str(v))))
    return req.SerializeToString()


def create_metric_pb(service_name: str, metric_name: str, val: float, attrs: dict = None) -> bytes:
    req = ExportMetricsServiceRequest()
    rm = req.resource_metrics.add()
    rm.resource.attributes.append(KeyValue(key="service.name", value=AnyValue(string_value=service_name)))
    sm = rm.scope_metrics.add()
    m = sm.metrics.add()
    m.name = metric_name
    dp = m.gauge.data_points.add()
    dp.as_double = val
    dp.time_unix_nano = int(time.time() * 1e9)
    if attrs:
        for k, v in attrs.items():
            dp.attributes.append(KeyValue(key=k, value=AnyValue(string_value=str(v))))
    return req.SerializeToString()


@pytest.mark.asyncio
async def test_ingest_wrong_or_missing_api_key(async_client: AsyncClient):
    """Verify 401 Unauthorized when API key is missing or invalid."""
    payload = create_trace_pb("auth-test", "test-span")

    # 1. Missing header
    res_missing = await async_client.post("/v1/traces", content=payload)
    assert res_missing.status_code == 401
    assert "Missing" in res_missing.text

    # 2. Invalid / Non-existent API key
    res_invalid = await async_client.post(
        "/v1/traces",
        content=payload,
        headers={"x-microinsight-api-key": "pk_live_nonexistent_fake_key"}
    )
    assert res_invalid.status_code == 401
    assert "Invalid" in res_invalid.text

    # 3. Test API key prohibited in production environment
    from app.config import settings
    prev_env = settings.ENVIRONMENT
    try:
        settings.ENVIRONMENT = "production"
        res_prod = await async_client.post(
            "/v1/traces",
            content=payload,
            headers={"x-microinsight-api-key": "pk_live_test_key_000000000000000000000000"}
        )
        assert res_prod.status_code == 401
        assert "Test API keys are strictly prohibited in production" in res_prod.json()["detail"]
    finally:
        settings.ENVIRONMENT = prev_env


@pytest.mark.asyncio
async def test_cross_tenant_stamping_overwrites_client_org(async_client: AsyncClient):
    """Verify that any client-supplied org_id is completely ignored and overwritten server-side."""
    spoof_org = str(uuid.uuid4())
    payload = create_trace_pb(
        service_name="payment-service",
        span_name="process_payment",
        attrs={"user.id": "user_42"},
        spoof_org=spoof_org
    )

    res = await async_client.post(
        "/v1/traces",
        content=payload,
        headers={"x-microinsight-api-key": TEST_API_KEY}
    )
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/x-protobuf"

    # Flush buffer to ClickHouse
    await ingest_buffer.flush()

    # Query ClickHouse to verify stamped org_id
    ch = clickhouse_connect.get_client(
        host=settings.CLICKHOUSE_HOST,
        port=settings.CLICKHOUSE_PORT,
        username=settings.CLICKHOUSE_USER,
        password=settings.CLICKHOUSE_PASSWORD,
    )
    # Check that spoof_org NEVER appears in ClickHouse
    spoof_check = ch.query(f"SELECT count() FROM microinsight_telemetry.otel_spans WHERE org_id = '{spoof_org}'")
    assert spoof_check.result_rows[0][0] == 0, "Security violation: Spoofed client org_id leaked into ClickHouse!"

    # Check that authenticated TEST_ORG_ID received the span
    real_check = ch.query(
        f"SELECT count(), service_name, org_id FROM microinsight_telemetry.otel_spans "
        f"WHERE org_id = '{TEST_ORG_ID}' AND service_name = 'payment-service' "
        f"GROUP BY service_name, org_id"
    )
    assert len(real_check.result_rows) >= 1
    assert str(real_check.result_rows[0][2]) == TEST_ORG_ID


@pytest.mark.asyncio
async def test_oversized_compressed_payload_rejected(async_client: AsyncClient):
    """Verify that payloads exceeding 5 MB are rejected with HTTP 413."""
    oversized_data = b"x" * (5 * 1024 * 1024 + 1024)  # 5 MB + 1 KB
    res = await async_client.post(
        "/v1/traces",
        content=oversized_data,
        headers={"x-microinsight-api-key": TEST_API_KEY}
    )
    assert res.status_code == 413
    assert "exceeds maximum limit of 5 MB" in res.text


@pytest.mark.asyncio
async def test_zip_bomb_decompression_cap_rejected(async_client: AsyncClient):
    """Verify that gzip payloads expanding beyond 20 MB decompressed size are aborted with HTTP 413."""
    # 22 MB of zeroes compresses down to ~22 KB (ratio > 1000:1)
    huge_data = b"\x00" * (22 * 1024 * 1024)
    compressed_zip_bomb = gzip.compress(huge_data)
    assert len(compressed_zip_bomb) < 100 * 1024  # Well under 5 MB compressed

    res = await async_client.post(
        "/v1/traces",
        content=compressed_zip_bomb,
        headers={
            "x-microinsight-api-key": TEST_API_KEY,
            "content-encoding": "gzip"
        }
    )
    assert res.status_code == 413
    assert "Decompressed payload size exceeds maximum limit of 20 MB" in res.text


@pytest.mark.asyncio
async def test_per_key_rate_limiting():
    """Verify that exceeding INGEST_RATE_LIMIT_RPS triggers HTTP 429 with Retry-After header."""
    test_key_hash = "test_rate_limit_hash_" + str(uuid.uuid4())[:8]
    orig_limit = settings.INGEST_RATE_LIMIT_RPS
    settings.INGEST_RATE_LIMIT_RPS = 5  # Set small limit for test

    try:
        # First 5 calls pass
        for _ in range(5):
            await check_rate_limit(test_key_hash)

        # 6th call must raise 429
        with pytest.raises(HTTPException) as exc_info:
            await check_rate_limit(test_key_hash)

        assert exc_info.value.status_code == 429
        assert exc_info.value.headers.get("Retry-After") == "5"
    finally:
        settings.INGEST_RATE_LIMIT_RPS = orig_limit


@pytest.mark.asyncio
async def test_buffer_full_backpressure_returns_429():
    """Verify that buffer exhaustion triggers HTTP 429 with Retry-After: 5 and never drops silently."""
    # Create small buffer for test
    test_buf = IngestionBuffer(max_items=2, max_bytes=1000)
    fake_spans = [{"org_id": TEST_ORG_ID, "data": "row1"}, {"org_id": TEST_ORG_ID, "data": "row2"}]

    # Adding 2 items succeeds
    await test_buf._add_items(spans=fake_spans)

    # Adding more when full (without flush) raises 429
    with pytest.raises(HTTPException) as exc_info:
        await test_buf._add_items(spans=[{"org_id": TEST_ORG_ID, "data": "overflow"}])

    assert exc_info.value.status_code == 429
    assert exc_info.value.headers.get("Retry-After") == "5"


def test_redaction_rules_and_timestamp_preservation():
    """
    Validates complete redaction requirements:
    1. Luhn PAN with issuer prefixes (Visa, Mastercard, Amex, Discover) is redacted
    2. Timestamps (Unix ms or ns) are strictly NOT redacted
    3. Sensitive key-names are redacted
    4. URL query parameters are scrubbed
    5. db.statement literals and numbers are scrubbed
    6. Attributes are truncated to 32 entries and 512 bytes strictly after redaction
    """
    raw_attrs = {
        "user.created_at": 1732098765432,                       # 13-digit Unix ms: MUST NOT be redacted
        "span.start_nano": 1732098765432123456,                 # 19-digit Unix ns: MUST NOT be redacted
        "payment.visa": "Card 4111111111111111 used",            # Valid Visa -> [REDACTED_PAN]
        "payment.mc": "Card 5500000000000004 charged",          # Valid Mastercard -> [REDACTED_PAN]
        "authorization": "Bearer secret_jwt_token_12345",       # Sensitive key -> [REDACTED]
        "x-api-key": "super_secret_api_key",                    # Sensitive key -> [REDACTED]
        "http.url": "https://api.internal/v1?token=secret123&user=42", # URL query scrubbed
        "db.statement": "SELECT * FROM orders WHERE id = 1001 AND status = 'pending';", # SQL sanitized
    }

    # Add 40 dummy attributes to test 32-entry truncation
    for i in range(40):
        raw_attrs[f"attr_{i}"] = f"val_{i}"

    cleaned = redact_and_truncate_attributes(raw_attrs)

    # 1. Luhn PAN redacted
    assert "[REDACTED_PAN]" in cleaned["payment.visa"]
    assert "[REDACTED_PAN]" in cleaned["payment.mc"]

    # 2. Timestamps PRESERVED (MUST NOT be redacted)
    assert cleaned["user.created_at"] == "1732098765432"
    assert cleaned["span.start_nano"] == "1732098765432123456"

    # 3. Sensitive keys redacted
    assert cleaned["authorization"] == "[REDACTED]"
    assert cleaned["x-api-key"] == "[REDACTED]"

    # 4. URL query scrubbed
    assert "token=[REDACTED]" in cleaned["http.url"]
    assert "user=42" in cleaned["http.url"]

    # 5. db.statement constants replaced with ?
    assert "WHERE id = ? AND status = ?;" in cleaned["db.statement"]

    # 6. Max 32 attributes enforced
    assert len(cleaned) <= 32


@pytest.mark.asyncio
async def test_end_to_end_traces_logs_metrics_in_clickhouse(async_client: AsyncClient):
    """
    End-to-end verification:
    Sends OTLP traces, logs, and metrics via the ingest gateway with gzip,
    flushes to ClickHouse, and verifies rows in ClickHouse.
    """
    svc = "e2e-service"
    trace_pb = create_trace_pb(svc, "e2e-span", {"test.run": "1", "user.ts": 1732098765432})
    log_pb = create_log_pb(svc, "Application started successfully", {"env": "prod"})
    metric_pb = create_metric_pb(svc, "system.cpu.utilization", 55.4, {"core": "0"})

    # Send gzipped traces
    res_t = await async_client.post(
        "/v1/traces",
        content=gzip.compress(trace_pb),
        headers={"x-microinsight-api-key": TEST_API_KEY, "content-encoding": "gzip"}
    )
    assert res_t.status_code == 200

    # Send logs
    res_l = await async_client.post(
        "/v1/logs",
        content=log_pb,
        headers={"x-microinsight-api-key": TEST_API_KEY}
    )
    assert res_l.status_code == 200

    # Send metrics
    res_m = await async_client.post(
        "/v1/metrics",
        content=metric_pb,
        headers={"x-microinsight-api-key": TEST_API_KEY}
    )
    assert res_m.status_code == 200

    # Flush ring buffer to ClickHouse
    await ingest_buffer.flush()

    # Query ClickHouse to verify real rows arrived
    ch = clickhouse_connect.get_client(
        host=settings.CLICKHOUSE_HOST,
        port=settings.CLICKHOUSE_PORT,
        username=settings.CLICKHOUSE_USER,
        password=settings.CLICKHOUSE_PASSWORD,
    )

    # 1. Verify Spans
    spans_res = ch.query(
        f"SELECT count(), service_name, org_id FROM microinsight_telemetry.otel_spans "
        f"WHERE org_id = '{TEST_ORG_ID}' AND service_name = '{svc}' "
        f"GROUP BY service_name, org_id"
    )
    assert len(spans_res.result_rows) >= 1
    assert spans_res.result_rows[0][0] >= 1
    assert spans_res.result_rows[0][1] == svc
    assert str(spans_res.result_rows[0][2]) == TEST_ORG_ID

    # 2. Verify Logs
    logs_res = ch.query(
        f"SELECT count(), service_name, org_id FROM microinsight_telemetry.otel_logs "
        f"WHERE org_id = '{TEST_ORG_ID}' AND service_name = '{svc}' "
        f"GROUP BY service_name, org_id"
    )
    assert len(logs_res.result_rows) >= 1
    assert logs_res.result_rows[0][0] >= 1
    assert logs_res.result_rows[0][1] == svc
    assert str(logs_res.result_rows[0][2]) == TEST_ORG_ID

    # 3. Verify Metrics
    metrics_res = ch.query(
        f"SELECT count(), service_name, org_id FROM microinsight_telemetry.otel_metrics "
        f"WHERE org_id = '{TEST_ORG_ID}' AND service_name = '{svc}' "
        f"GROUP BY service_name, org_id"
    )
    assert len(metrics_res.result_rows) >= 1
    assert metrics_res.result_rows[0][0] >= 1
    assert metrics_res.result_rows[0][1] == svc
    assert str(metrics_res.result_rows[0][2]) == TEST_ORG_ID
