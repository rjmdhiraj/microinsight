-- ClickHouse Initialization Schema & User Role Grants for MicroInsight
-- Executed on ClickHouse container startup

CREATE DATABASE IF NOT EXISTS microinsight_telemetry;

USE microinsight_telemetry;

-- 1. Spans Table
CREATE TABLE IF NOT EXISTS otel_spans (
    org_id UUID,
    start_time DateTime64(9, 'UTC'),
    service_name LowCardinality(String),
    status_code LowCardinality(String), -- UNSET, OK, ERROR
    trace_id String,
    span_id String,
    parent_span_id String,
    span_name LowCardinality(String),
    span_kind LowCardinality(String), -- SERVER, CLIENT, INTERNAL, PRODUCER, CONSUMER
    end_time DateTime64(9, 'UTC'),
    duration_ns UInt64,
    status_message String,
    attributes Map(LowCardinality(String), String),
    events Nested(
        timestamp DateTime64(9, 'UTC'),
        name LowCardinality(String),
        attributes Map(LowCardinality(String), String)
    ),
    INDEX idx_trace_id trace_id TYPE bloom_filter(0.01) GRANULARITY 1
) ENGINE = MergeTree()
PARTITION BY toYYYYMM(start_time)
ORDER BY (org_id, start_time, service_name, status_code)
TTL start_time + INTERVAL 30 DAY;

-- 2. Logs Table
CREATE TABLE IF NOT EXISTS otel_logs (
    org_id UUID,
    timestamp DateTime64(9, 'UTC'),
    service_name LowCardinality(String),
    severity_number UInt8,
    observed_timestamp DateTime64(9, 'UTC'),
    trace_id String,
    span_id String,
    severity_text LowCardinality(String),
    body String,
    attributes Map(LowCardinality(String), String),
    resources Map(LowCardinality(String), String),
    INDEX idx_trace_id trace_id TYPE bloom_filter(0.01) GRANULARITY 1,
    INDEX idx_body body TYPE tokenbf_v1(30720, 2, 0) GRANULARITY 1
) ENGINE = MergeTree()
PARTITION BY toYYYYMM(timestamp)
ORDER BY (org_id, timestamp, service_name, severity_number)
TTL timestamp + INTERVAL 30 DAY;

-- 3. Metrics Table (CPU & Memory system resources)
CREATE TABLE IF NOT EXISTS otel_metrics (
    org_id UUID,
    timestamp DateTime64(3, 'UTC'),
    metric_name LowCardinality(String),
    service_name LowCardinality(String),
    value Float64,
    attributes Map(LowCardinality(String), String)
) ENGINE = MergeTree()
PARTITION BY toYYYYMM(timestamp)
ORDER BY (org_id, timestamp, metric_name, service_name)
TTL timestamp + INTERVAL 30 DAY;

-- 4. Service 1-Minute Metrics Rollup Table
CREATE TABLE IF NOT EXISTS service_metrics_1m (
    org_id UUID,
    window_start DateTime,
    service_name LowCardinality(String),
    request_count UInt64,
    error_count UInt64,
    latency_tdigest AggregateFunction(quantilesTDigest(0.5, 0.95, 0.99), UInt64),
    updated_at DateTime DEFAULT now()
) ENGINE = ReplacingMergeTree(updated_at)
PARTITION BY toYYYYMM(window_start)
ORDER BY (org_id, window_start, service_name)
TTL window_start + INTERVAL 90 DAY;

-- 5. Windowed Dependency Rollup Table (ReplacingMergeTree for Idempotence)
CREATE TABLE IF NOT EXISTS service_dependencies_windowed (
    org_id UUID,
    window_start DateTime,
    caller_service LowCardinality(String),
    callee_service LowCardinality(String),
    call_count UInt64,
    error_count UInt64,
    latency_tdigest AggregateFunction(quantilesTDigest(0.5, 0.95, 0.99), UInt64),
    updated_at DateTime DEFAULT now()
) ENGINE = ReplacingMergeTree(updated_at)
PARTITION BY toYYYYMM(window_start)
ORDER BY (org_id, window_start, caller_service, callee_service)
TTL window_start + INTERVAL 90 DAY;

-- 6. Schema Changes Note:
-- Table definitions are managed via versioned DDL scripts in infra/clickhouse/
-- Initial schema is executed as microinsight_admin.
-- User credentials and role assignments are initialized via init_users.sh from environment variables.
