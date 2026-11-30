# MicroInsight

> **Explainable Observability & Root-Cause Analysis for Microservices**

[![MicroInsight CI](https://github.com/rjmdhiraj/microinsight/actions/workflows/ci.yml/badge.svg)](https://github.com/rjmdhiraj/microinsight/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Next.js 16](https://img.shields.io/badge/Next.js-16-black.svg?logo=next.js&logoColor=white)](https://nextjs.org/)
[![ClickHouse 26.8 LTS](https://img.shields.io/badge/ClickHouse-26.8%20LTS-FCE444.svg?logo=clickhouse&logoColor=black)](https://clickhouse.com/)
[![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-Standard-blueviolet.svg?logo=opentelemetry&logoColor=white)](https://opentelemetry.io/)
[![Docker Compose](https://img.shields.io/badge/Docker%20Compose-Ready-2496ED.svg?logo=docker&logoColor=white)](docker-compose.yml)
[![CodeRabbit](https://img.shields.io/badge/CodeRabbit-Review-FF5C5C.svg)](.coderabbit.yaml)

MicroInsight is a multi-tenant observability and root-cause analysis (RCA) platform designed for engineering teams running microservices without a dedicated SRE team. It ingests standard OpenTelemetry traces, metrics, and logs into ClickHouse and PostgreSQL, constructs real-time service dependency graphs, detects statistical anomalies, and generates evidence-backed, explainable diagnoses.

![MicroInsight Incident RCA Overview](docs/screenshots/step3/incident-detail-dark.png)

---

## Key Highlights

- **Explainable Root Cause Analysis**: Walks service dependency graphs callee-first to isolate root cause origins and compute mathematical confidence scores based on cascading latency and error evidence.
- **High-Throughput Ingestion**: Bounded in-memory ring-buffer buffering OTLP spans and logs into ClickHouse with automated discrete 1-minute rollups.
- **Statistical Anomaly Detection**: Median/MAD adaptive baselines combined with Time-to-Exhaustion (TTE) linear regression for container memory leak detection.
- **Multi-Tenant Isolation**: Hardened PostgreSQL Row-Level Security (RLS) and ClickHouse credential isolation.
- **Self-Hosted Simplicity**: Fully operational with `docker compose` in under 10 minutes.

---

## Visual Tour

| Service Dependency Topology | Real-Time Telemetry Rollups |
| :---: | :---: |
| ![Service Topology](docs/screenshots/step4/topology-dark.png) | ![Overview Banner](docs/screenshots/step5/overview-banner-dark.png) |

| Telemetry Explorers (Logs & Spans) | Onboarding & Integration Wizard |
| :---: | :---: |
| ![Telemetry Logs](docs/screenshots/step5/logs-dark.png) | ![Onboarding Wizard](docs/screenshots/step6/onboarding-wizard-dark.png) |

---

## Quickstart (Setup in under 10 minutes)

### Prerequisites
- **Docker** & **Docker Compose** (Docker Desktop or Colima)
- **Node.js 20+** & **pnpm 12+** (for frontend development)
- **Python 3.12+** (for local backend development & testing)

### 1. Clone & Configure Environment
```bash
git clone https://github.com/rjmdhiraj/microinsight.git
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

## Contributing & Community
- Contributions are welcome! Please read our [Contributing Guidelines](CONTRIBUTING.md) before submitting pull requests.
- Code reviews are automatically assisted by [CodeRabbit](.coderabbit.yaml) with architectural verification rules.

---

## Research & Citation

If you use MicroInsight in academic research or technical studies, please cite it using the metadata in [CITATION.cff](CITATION.cff) or the following format:

```bibtex
@software{microinsight2026,
  author = {Malik, Rajat},
  title = {MicroInsight: Explainable Observability and Automated Root-Cause Analysis for Microservices},
  year = {2026},
  publisher = {GitHub},
  journal = {GitHub repository},
  howpublished = {\url{https://github.com/rjmdhiraj/microinsight}}
}
```

---

## License & Security
- Security Architecture & Controls: See [docs/SECURITY.md](docs/SECURITY.md)
- Backup & Disaster Recovery: See [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md)
- Production Deployment: See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
- License: Open source under the MIT License (see [CITATION.cff](CITATION.cff)).
