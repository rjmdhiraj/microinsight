# MicroInsight

> **Explainable Observability & Root-Cause Analysis for Microservices**

MicroInsight is a multi-tenant observability and root-cause analysis (RCA) platform designed for engineering teams running microservices without a dedicated SRE team. It ingests standard OpenTelemetry traces, metrics, and logs, constructs real-time service dependency graphs, detects statistical anomalies, and generates evidence-backed, explainable diagnoses.

---

## Quickstart (Setup in under 10 minutes)

### Prerequisites
- **Docker** & **Docker Compose** (Docker Desktop or Colima)
- **Node.js 20+** & **pnpm 12+** (for frontend development)
- **Python 3.12+** (for local backend development & testing)

### 1. Clone & Configure Environment
```bash
git clone https://github.com/microinsight/microinsight.git
cd microinsight

# Copy example environment configuration
cp .env.example .env
```

### 2. Start the Stack
```bash
# Starts PostgreSQL, ClickHouse, Redis, Backend, Worker, Frontend, and OpenTelemetry Collector
# (plus local development tools Mailpit, alert receiver, and demo services)
make up
```
Docker Compose will build containers, wait for healthchecks, and run database migrations automatically.

### 3. Verify System Health
```bash
# Backend liveness probe
curl -s http://localhost:8000/healthz
# {"status":"ok","service":"microinsight-backend"}

# Backend readiness probe (checks PostgreSQL, ClickHouse, Redis)
curl -s http://localhost:8000/readyz
# {"status":"ready","checks":{"postgres":"ok","clickhouse":"ok","redis":"ok"}}
```

### 4. Access Web Interface
Open your browser to:
- **MicroInsight Web UI:** [http://localhost:3000](http://localhost:3000)
- **Backend API Docs:** [http://localhost:8000/docs](http://localhost:8000/docs)
- **Mailpit Webmail (Dev):** [http://localhost:8025](http://localhost:8025)

---

## Architecture Overview

```
                      +-----------------------------+
                      |   OTel SDK / Collector      |
                      +--------------+--------------+
                                     | OTLP/HTTP (x-microinsight-api-key)
                                     v
                      +-----------------------------+
                      |    Ingest Gateway (FastAPI) |
                      |    - Token Bucket Limiter   |
                      |    - Sensitive Data Redactor|
                      |    - Ring Buffer (64MB/2s)  |
                      +--------------+--------------+
                                     |
               +---------------------+---------------------+
               |                     |                     |
               v                     v                     v
       +---------------+     +---------------+     +---------------+
       |  PostgreSQL   |     |  ClickHouse   |     |     Redis     |
       |  - FORCE RLS  |     |  - Raw Spans  |     |  - Sessions   |
       |  - Tenancy    |     |  - Raw Logs   |     |  - Rate Limits|
       |  - Incidents  |     |  - 1m Rollups |     |  - ARQ Broker |
       +---------------+     +---------------+     +---------------+
               ^                     ^                     ^
               |                     |                     |
       +-------+---------------------+---------------------+-------+
       |                  AI Engine ARQ Worker                     |
       |  - Minute Rollup Recompute (1m idempotent windows)        |
       |  - Median/MAD Anomaly Detector (TTE memory, Latency, Err) |
       |  - RCA Synthesizer (Callee-First Graph Traversal)         |
       +-----------------------------+-----------------------------+
                                     |
                                     v
                      +-----------------------------+
                      |      Next.js Frontend       |
                      |   - App Shell & Dashboard   |
                      |   - Topology Graph          |
                      |   - Real-time Incidents     |
                      +-----------------------------+
```

---

## Testing & Verification

```bash
# Run full backend test suite inside container or locally
make test

# Run frontend unit tests (Vitest)
cd frontend && pnpm test

# Run Playwright end-to-end tests
cd frontend && pnpm exec playwright test

# Run security & dependency audit
make audit
```

---

## License & Security
- Security Architecture & Controls: See [docs/SECURITY.md](docs/SECURITY.md)
- Backup & Disaster Recovery: See [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md)
- Production Deployment: See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
