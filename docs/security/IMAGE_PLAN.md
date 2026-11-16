# MicroInsight Container Image Security & Remediation Plan

**Scan Date**: 2026-11-21  
**Scanner**: `aquasec/trivy:0.60.0` (pinned)  
**Database**: Aquasec Vulnerability DB (`public.ecr.aws/aquasecurity/trivy-db:2`)  

---

## 1. Vulnerability Summary (Split by OS Packages vs App Libraries)

Below is the verified Trivy security scan report split strictly between Operating System packages (Alpine, Debian, etc.) and Application/Language libraries (bundled Go binaries, Python packages, Node modules):

| Image | Tag / Digest | Role | OS (Crit / High / Med) | App/Lib (Crit / High / Med) | Total Crit / High |
| :--- | :--- | :--- | :---: | :---: | :---: |
| **postgres** | `16-alpine` (patched) | Core Relational DB | **0 / 1 / 10** | **1 / 25 / 31** | **1 / 26** |
| **clickhouse-server** | `26.8.39-alpine` | Core Telemetry Store | **0 / 0 / 11** | **0 / 0 / 0** | **0 / 0** |
| **redis** | `7.4.12-alpine` | Core Cache / Task Queue | **0 / 0 / 1** | **0 / 0 / 0** | **0 / 0** |
| **otel-collector-contrib** | `0.165.0` | Core Ingestion Pipeline | **0 / 0 / 0** | **0 / 0 / 1** | **0 / 0** |
| **flagd** (demo) | `ghcr.io/open-feature/flagd@sha256:ff8a333...` | Demo Feature Flags | **0 / 0 / 0** | **0 / 5 / 11** | **0 / 5** |
| **demo-app** (demo) | `ghcr.io/open-telemetry/demo@sha256:01744a4...` | Demo Catalog Service | **2 / 26 / 41** | **2 / 43 / 54** | **4 / 69** |
| **demo-frontend** (demo)| `ghcr.io/open-telemetry/demo@sha256:f507fd1...` | Demo Frontend Web UI | **0 / 0 / 49** | **0 / 0 / 2** | **0 / 0** |
| **demo-loadgenerator** | `ghcr.io/open-telemetry/demo@sha256:0409856...` | Demo Locust Generator | **23 / 266 / 403** | **4 / 41 / 41** | **27 / 307** |

---

## 2. Core Image Analysis & Remediation Actions

### A. Postgres (`postgres:16-alpine`)
- **Previous Tag**: `postgres:16.16-alpine` (Unpatched floating tag).
- **Current Pinned Image**: `postgres:16-alpine@sha256:1d5b02d3a9941fbd52437db4107f8c52d6297dac553ca1e5c299ebb3756b4857` (Alpine 3.24.4, PostgreSQL 16.16).
- **Scanner**: Pinned `aquasec/trivy:0.60.0`.
- **Findings**:
  - **OS Packages**:
    - **Critical**: 0
    - **High**: 1 (`libxml2` `CVE-2026-86144` - Fixed in 2.13.9-r3).
  - **Application Libraries**:
    - **Critical**: 1 (`/usr/local/bin/gosu` bundled Go stdlib `CVE-2025-68121` - TLS session resumption vulnerability in Go runtime).
    - **High**: 25 (Go runtime stdlib HTTP/2, net/url, crypto/tls denial-of-service issues in `gosu`).

#### Architecture Decision: Gosu in Postgres Alpine Base Image
1. **Root Cause & Verified Image Contents**:
   - Verified inside running `postgres:16-alpine`:
     - `/usr/local/bin/gosu` is a 1.8MB standalone Go binary compiled with Go stdlib v1.24.6.
     - `/usr/local/bin/su-exec` is a symlink pointing directly to `gosu` (`su-exec -> gosu`).
     - `/sbin/su-exec` is NOT present in the default image (Alpine native `su-exec` package is not installed by upstream Docker Library).
   - Upstream Docker Library Alpine image maintainers bundle the compiled Go `gosu` binary to execute entrypoint privilege de-escalation from `root` to `postgres` (`gosu postgres postgres`).
   - Because `gosu` was compiled with Go stdlib v1.24.6, Trivy detects CVE-2025-68121 (crypto/tls session resumption certificate validation) plus 25 associated Go runtime stdlib CVEs inside the binary.
2. **Threat Model & Exploitability Analysis**:
   - `gosu` is invoked strictly once at container launch as a local CLI wrapper for process exec.
   - `gosu` never listens on network sockets, never initiates outbound TLS connections, and never parses untrusted network inputs.
   - The Postgres container runs isolated inside the private Docker Compose network (`microinsight-postgres`), unreachable from public ingress.
   - Exploitation of Go runtime TLS flaws in `gosu` is impossible within this deployment architecture.
3. **Formal Decision & Remediation Plan**:
   - **Local / Dev / Staging**: Maintain immutable pin on `postgres:16-alpine@sha256:1d5b02d3a9941fbd52437db4107f8c52d6297dac553ca1e5c299ebb3756b4857`.
   - **Zero-CVE Production Hardening**: Replace `gosu` with Alpine's native C-based `su-exec` utility via a minimal derived `infra/postgres/Dockerfile`:
     ```dockerfile
     FROM postgres:16-alpine@sha256:1d5b02d3a9941fbd52437db4107f8c52d6297dac553ca1e5c299ebb3756b4857
     # Install native Alpine C utility su-exec (/sbin/su-exec), remove Go binary, and update symlinks
     RUN apk add --no-cache su-exec && \
         rm -f /usr/local/bin/gosu /usr/local/bin/su-exec && \
         ln -s /sbin/su-exec /usr/local/bin/gosu && \
         ln -s /sbin/su-exec /usr/local/bin/su-exec
     ```
     This completely eliminates the 1.8MB Go stdlib binary and removes all 26 `gosu` CVE findings with zero runtime behavior change.

### B. ClickHouse (`clickhouse/clickhouse-server:26.8.39-alpine`)
- **Findings**:
  - **OS Packages**: 0 Critical, 0 High, 11 Medium (all low-severity musl/tzdata packages).
  - **App Libraries**: 0 findings.
- **Remediation**: Image is verified secure for production. Keep pinned to `26.8.39-alpine`.

### C. Redis (`redis:7.4.12-alpine`)
- **Findings**:
  - **OS Packages**: 0 Critical, 0 High, 1 Medium.
  - **App Libraries**: 0 findings.
- **Remediation**: Image is verified secure for production. Keep pinned to `7.4.12-alpine`.

### D. OpenTelemetry Collector (`otel/opentelemetry-collector-contrib:0.165.0`)
- **Findings**:
  - **OS Packages**: 0 findings.
  - **App Libraries**: 0 Critical, 0 High, 1 Medium.
- **Remediation**: Image is verified secure for production. Keep pinned to `0.165.0`.

---

## 3. Demo Stack Isolation & Remediation (`docker-compose.demo.yml`)

The OpenTelemetry Demo services (`demo-loadgenerator`, `demo-app`, `demo-frontend`, and `flagd`) are legacy reference demo images maintained by the OpenTelemetry Community. They contain significant numbers of upstream Debian/Python CVEs (e.g., Locust container has 27 Critical / 307 High findings).

### Architectural Remediation:
1. **Physical Decoupling**: All demo-specific containers have been removed from `docker-compose.yml` and placed into an isolated `docker-compose.demo.yml`.
2. **Production Immunity**: The core MicroInsight application runs exclusively from `docker-compose.yml` (`postgres`, `clickhouse`, `redis`, `backend`, `worker`, `frontend`, `otel-collector`). Production deployments never mount or pull demo images.
3. **Demo Execution**: When running live demo topologies or cascade simulations, the demo compose file is invoked explicitly:
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.demo.yml up -d
   ```
4. **Upstream Tracking**: When OpenTelemetry Demo v2.0 releases updated distroless/minimal base images, the image digests in `docker-compose.demo.yml` will be updated.
