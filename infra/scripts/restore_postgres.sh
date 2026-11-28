#!/usr/bin/env bash
# MicroInsight PostgreSQL Restore Utility
set -euo pipefail

if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <path_to_backup.sql.gz> [target_database]"
  exit 1
fi

BACKUP_FILE="$1"
TARGET_DB="${2:-${POSTGRES_DB:-microinsight}}"

if [ ! -f "$BACKUP_FILE" ]; then
  echo "Error: Backup file '$BACKUP_FILE' does not exist."
  exit 1
fi

POSTGRES_HOST="${POSTGRES_HOST:-127.0.0.1}"
POSTGRES_PORT="${POSTGRES_PORT:-5432}"
POSTGRES_USER="${POSTGRES_USER:-postgres}"
POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-postgres_superuser_secret_dev}"

echo "Starting PostgreSQL restore to database '${TARGET_DB}' from '${BACKUP_FILE}'..."

if command -v docker >/dev/null 2>&1 && docker compose ps 2>/dev/null | grep -q microinsight-postgres; then
  gunzip -c "$BACKUP_FILE" | docker compose exec -T -e PGPASSWORD="$POSTGRES_PASSWORD" postgres \
    psql -U "$POSTGRES_USER" -d "$TARGET_DB" -q
else
  gunzip -c "$BACKUP_FILE" | PGPASSWORD="$POSTGRES_PASSWORD" psql -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$TARGET_DB" -q
fi

echo "PostgreSQL restore completed successfully into database '${TARGET_DB}'."
