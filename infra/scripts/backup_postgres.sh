#!/usr/bin/env bash
# MicroInsight PostgreSQL Backup Utility
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-backups/postgres}"
TIMESTAMP=$(date -u +%Y%m%d_%H%M%SZ)
OUTPUT_FILE="${BACKUP_DIR}/postgres_backup_${TIMESTAMP}.sql.gz"

mkdir -p "$BACKUP_DIR"

POSTGRES_HOST="${POSTGRES_HOST:-127.0.0.1}"
POSTGRES_PORT="${POSTGRES_PORT:-5432}"
POSTGRES_USER="${POSTGRES_USER:-postgres}"
POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-postgres_superuser_secret_dev}"
POSTGRES_DB="${POSTGRES_DB:-microinsight}"

echo "Starting PostgreSQL backup for database '${POSTGRES_DB}' at $(date -u)..."

if command -v docker >/dev/null 2>&1 && docker compose ps 2>/dev/null | grep -q microinsight-postgres; then
  docker compose exec -e PGPASSWORD="$POSTGRES_PASSWORD" postgres \
    pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-privileges | gzip > "$OUTPUT_FILE"
else
  PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    --clean --if-exists --no-owner --no-privileges | gzip > "$OUTPUT_FILE"
fi

BACKUP_SIZE=$(ls -lh "$OUTPUT_FILE" | awk '{print $5}')
echo "PostgreSQL backup successfully completed: ${OUTPUT_FILE} (${BACKUP_SIZE})"
