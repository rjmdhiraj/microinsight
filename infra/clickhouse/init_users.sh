#!/usr/bin/env bash
set -e

clickhouse-client --password "${CLICKHOUSE_DEFAULT_PASSWORD:-${CLICKHOUSE_PASSWORD:-}}" -n <<-EOSQL
    CREATE USER IF NOT EXISTS microinsight_admin IDENTIFIED WITH sha256_password BY '${CLICKHOUSE_ADMIN_PASSWORD}';
    GRANT ALL ON microinsight_telemetry.* TO microinsight_admin WITH GRANT OPTION;
    GRANT CREATE USER, ALTER USER, DROP USER, ROLE ADMIN, SHOW USERS, CREATE DATABASE, DROP DATABASE, CREATE TABLE, DROP TABLE, INSERT, SELECT, ALTER ON *.* TO microinsight_admin WITH GRANT OPTION;
    GRANT BACKUP ON microinsight_telemetry.* TO microinsight_admin;
    GRANT WRITE ON DISK, READ ON DISK, WRITE ON FILE, READ ON FILE TO microinsight_admin;
    GRANT SELECT ON system.users, SELECT ON system.grants TO microinsight_admin;

    CREATE USER IF NOT EXISTS microinsight_ingest IDENTIFIED WITH sha256_password BY '${CLICKHOUSE_INGEST_PASSWORD}';
    GRANT INSERT ON microinsight_telemetry.otel_spans TO microinsight_ingest;
    GRANT INSERT ON microinsight_telemetry.otel_logs TO microinsight_ingest;
    GRANT INSERT ON microinsight_telemetry.otel_metrics TO microinsight_ingest;

    CREATE USER IF NOT EXISTS microinsight_app IDENTIFIED WITH sha256_password BY '${CLICKHOUSE_APP_PASSWORD}'
        SETTINGS readonly = 1, max_execution_time = 5, max_memory_usage = 100000000, max_rows_to_read = 1000000, max_concurrent_queries_for_user = 10;
    ALTER USER microinsight_app
        SETTINGS readonly = 1, max_execution_time = 5, max_memory_usage = 100000000, max_rows_to_read = 1000000, max_concurrent_queries_for_user = 10;
    GRANT SELECT ON microinsight_telemetry.* TO microinsight_app;
    GRANT SELECT ON system.mutations TO microinsight_app;

    CREATE USER IF NOT EXISTS microinsight_worker IDENTIFIED WITH sha256_password BY '${CLICKHOUSE_WORKER_PASSWORD}';
    GRANT SELECT ON microinsight_telemetry.otel_spans TO microinsight_worker;
    GRANT SELECT ON microinsight_telemetry.otel_logs TO microinsight_worker;
    GRANT SELECT ON microinsight_telemetry.otel_metrics TO microinsight_worker;
    GRANT SELECT, INSERT ON microinsight_telemetry.service_metrics_1m TO microinsight_worker;
    GRANT SELECT, INSERT ON microinsight_telemetry.service_dependencies_windowed TO microinsight_worker;
EOSQL
