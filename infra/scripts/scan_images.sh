#!/usr/bin/env bash
set -euo pipefail

IMAGES=(
  "postgres:16.16-alpine"
  "clickhouse/clickhouse-server:26.8.39-alpine"
  "redis:7.4.12-alpine"
  "otel/opentelemetry-collector-contrib:0.165.0"
  "python:3.12.16-slim"
  "node:26.13.1-alpine"
)

echo "=== MicroInsight Container Image Security Scanner ==="

if command -v trivy >/dev/null 2>&1; then
  echo "Using Trivy scanner..."
  for img in "${IMAGES[@]}"; do
    echo "Scanning $img..."
    trivy image --severity HIGH,CRITICAL --quiet "$img"
  done
  echo "Container scan completed successfully."
elif command -v grype >/dev/null 2>&1; then
  echo "Using Grype scanner..."
  for img in "${IMAGES[@]}"; do
    echo "Scanning $img..."
    grype "$img"
  done
  echo "Container scan completed successfully."
else
  echo "[WARNING] No container security scanner (trivy, grype, docker scout) found in PATH."
  echo "Required tool: Install Trivy ('brew install trivy') or Grype ('brew install grype') to scan base images."
  echo "Base images to scan:"
  for img in "${IMAGES[@]}"; do
    echo "  - $img"
  done
fi
