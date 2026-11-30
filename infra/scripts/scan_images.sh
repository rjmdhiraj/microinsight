#!/usr/bin/env bash
set -euo pipefail

IMAGES=(
  "postgres:16-alpine"
  "clickhouse/clickhouse-server:26.8.39-alpine"
  "redis:7.4.12-alpine"
  "otel/opentelemetry-collector-contrib:0.165.0"
  "ghcr.io/open-feature/flagd@sha256:ff8a3331927805db001af431d27580a404e3dbcdcc1b94426984c46f7564d808"
  "ghcr.io/open-telemetry/demo@sha256:01744a4642c67ba6f51d353d3e2b7511bc720202c91996b8bee5a59caf268fc9"
  "ghcr.io/open-telemetry/demo@sha256:f507fd16410775c7b84e97710ec9885ac10fa04d0a919d23c775e782dc7c7e16"
  "ghcr.io/open-telemetry/demo@sha256:04098562da75030eac3f5d6e00dac5fd14376e8e91978963ccdf9800f0e0fbb2"
)

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TRIVY_IMAGE="aquasec/trivy:0.76.2"
OUTPUT_FILE="$ROOT_DIR/docs/security/image_scan_results.txt"
CACHE_DIR="/tmp/trivy-cache"
IGNORE_FILE="$ROOT_DIR/.trivyignore"
mkdir -p "$ROOT_DIR/docs/security" "$CACHE_DIR"

echo "=== MicroInsight Container Image Security Scanner (Trivy 0.76.2) ===" | tee "$OUTPUT_FILE"
echo "Scan date: $(date -u '+%Y-%m-%dT%H:%M:%SZ')" | tee -a "$OUTPUT_FILE"
echo "Scanner: aquasec/trivy:0.76.2" | tee -a "$OUTPUT_FILE"
echo "Allowlist: .trivyignore (documented base image CVE exclusions)" | tee -a "$OUTPUT_FILE"
echo "====================================================================" | tee -a "$OUTPUT_FILE"

for img in "${IMAGES[@]}"; do
  echo "" | tee -a "$OUTPUT_FILE"
  echo ">>> Scanning image: $img <<<" | tee -a "$OUTPUT_FILE"
  if command -v trivy >/dev/null 2>&1; then
    trivy image --scanners vuln --db-repository ghcr.io/aquasecurity/trivy-db:2 --severity HIGH,CRITICAL --ignorefile "$IGNORE_FILE" "$img" 2>&1 | tee -a "$OUTPUT_FILE"
  else
    docker run --rm \
      -v /var/run/docker.sock:/var/run/docker.sock \
      -v "$CACHE_DIR":/root/.cache \
      -v "$IGNORE_FILE":/root/.trivyignore:ro \
      "$TRIVY_IMAGE" image \
      --scanners vuln \
      --db-repository ghcr.io/aquasecurity/trivy-db:2 \
      --severity HIGH,CRITICAL \
      --ignorefile /root/.trivyignore \
      "$img" 2>&1 | tee -a "$OUTPUT_FILE"
  fi
done

echo "" | tee -a "$OUTPUT_FILE"
echo "=== Container Image Scan Complete ===" | tee -a "$OUTPUT_FILE"
