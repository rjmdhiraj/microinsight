#!/usr/bin/env bash
# MicroInsight ClickHouse Backup Utility
set -euo pipefail

TIMESTAMP=$(date -u +%Y%m%d_%H%M%SZ)
BACKUP_NAME="${1:-backup_${TIMESTAMP}}"

CH_HOST="${CLICKHOUSE_HOST:-127.0.0.1}"
CH_PORT="${CLICKHOUSE_PORT:-8123}"
CH_USER="${CLICKHOUSE_ADMIN_USER:-microinsight_admin}"
CH_PASS="${CLICKHOUSE_ADMIN_PASSWORD:-ch_admin_secret_dev_789}"
CH_DB="${CLICKHOUSE_DB:-microinsight_telemetry}"

echo "Starting ClickHouse backup of database '${CH_DB}' as '${BACKUP_NAME}'..."

if command -v docker >/dev/null 2>&1 && docker compose ps 2>/dev/null | grep -q microinsight-clickhouse; then
  docker compose exec clickhouse clickhouse-client \
    --user "$CH_USER" --password "$CH_PASS" \
    --query "BACKUP DATABASE ${CH_DB} TO Disk('default', 'backups/${BACKUP_NAME}');"
else
  clickhouse-client -h "$CH_HOST" --port 9000 \
    --user "$CH_USER" --password "$CH_PASS" \
    --query "BACKUP DATABASE ${CH_DB} TO Disk('default', 'backups/${BACKUP_NAME}');"
fi

echo "ClickHouse backup successfully created: Disk('default', 'backups/${BACKUP_NAME}')"
