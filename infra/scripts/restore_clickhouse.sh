#!/usr/bin/env bash
# MicroInsight ClickHouse Restore Utility
set -euo pipefail

if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <backup_name> [target_database]"
  exit 1
fi

BACKUP_NAME="$1"
CH_DB="${CLICKHOUSE_DB:-microinsight_telemetry}"
TARGET_DB="${2:-${CH_DB}}"

CH_HOST="${CLICKHOUSE_HOST:-127.0.0.1}"
CH_USER="${CLICKHOUSE_ADMIN_USER:-microinsight_admin}"
CH_PASS="${CLICKHOUSE_ADMIN_PASSWORD:-ch_admin_secret_dev_789}"

echo "Starting ClickHouse restore from backup '${BACKUP_NAME}' into database '${TARGET_DB}'..."

if command -v docker >/dev/null 2>&1 && docker compose ps 2>/dev/null | grep -q microinsight-clickhouse; then
  docker compose exec clickhouse clickhouse-client \
    --user "$CH_USER" --password "$CH_PASS" \
    --query "RESTORE DATABASE ${CH_DB} AS ${TARGET_DB} FROM Disk('default', 'backups/${BACKUP_NAME}');"
else
  clickhouse-client -h "$CH_HOST" --port 9000 \
    --user "$CH_USER" --password "$CH_PASS" \
    --query "RESTORE DATABASE ${CH_DB} AS ${TARGET_DB} FROM Disk('default', 'backups/${BACKUP_NAME}');"
fi

echo "ClickHouse restore completed successfully into database '${TARGET_DB}'."
