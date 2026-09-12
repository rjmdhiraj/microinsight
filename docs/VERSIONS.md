# Pinned Dependency Versions & Registry Lookups

All versions in MicroInsight are pinned strictly to outputs observed from real package registries (npm, PyPI, Docker Hub) and vendor security support tables.
Raw, unedited command outputs are captured via `tee` into the `docs/evidence/` directory:
- [docs/evidence/pip.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/pip.txt) (PyPI `pip index versions`)
- [docs/evidence/npm.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/npm.txt) (npm registry `npm view`)
- [docs/evidence/docker.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/docker.txt) (Docker Hub registry tag lookups)

---

## 1. Registry Evidence Summary

### ClickHouse LTS Support Verification
- **Support Table Source**: `https://raw.githubusercontent.com/ClickHouse/ClickHouse/master/SECURITY.md`
- **Source Line 19**:
  ```markdown
  | 26.8 | ✔️ |
  ```
  *(Note: ClickHouse 24.* and 25.* are marked `❌` as End-of-Life; 26.8 is the current active supported LTS release).*
- **Docker Hub Tag Lookup**: `26.8.39-alpine` (captured in `docs/evidence/docker.txt`).
- **Pinned Image**: `clickhouse/clickhouse-server:26.8.39-alpine`.

### Core Runtime LTS Pins
- **Node.js Active LTS**: `v26.13.1` (Lithium).
  - Pinned in [.nvmrc](file:///Users/rajatmalik/MicroInsight/.nvmrc): `26.13.1`
  - Pinned in [frontend/Dockerfile](file:///Users/rajatmalik/MicroInsight/frontend/Dockerfile): `node:26.13.1-alpine`
  - Pinned in [.github/workflows/ci.yml](file:///Users/rajatmalik/MicroInsight/.github/workflows/ci.yml): `26.13.1`
- **Python Bugfix/Maintenance Pin**: `3.12.16` (exact patch).
  - Pinned in [backend/Dockerfile](file:///Users/rajatmalik/MicroInsight/backend/Dockerfile): `python:3.12.16-slim`
  - Pinned in [ai-engine/Dockerfile](file:///Users/rajatmalik/MicroInsight/ai-engine/Dockerfile): `python:3.12.16-slim`
  - Pinned in [.github/workflows/ci.yml](file:///Users/rajatmalik/MicroInsight/.github/workflows/ci.yml): `3.12.16`
- **Package Manager**: `pnpm` `12.21.0` (pinned per AGENTS.md, lockfile at `frontend/pnpm-lock.yaml`).

---

## 2. Complete Pinned Version Manifest

### Backend (`backend/requirements.txt` & `backend/pyproject.toml`)
| Package | Version | Registry / Constraint Note |
| :--- | :--- | :--- |
| `fastapi` | `0.163.2` | Observed latest stable release on PyPI. |
| `pydantic` | `2.14.3` | Observed latest stable release on PyPI. |
| `pydantic-settings` | `2.16.3` | Environment variable config validation. |
| `sqlalchemy` | `2.0.58` | Pinned to latest 2.0.x patch on PyPI (2.1.9 is 2.1.x branch). |
| `alembic` | `1.20.1` | Relational database schema migrations. |
| `asyncpg` | `0.32.0` | Asynchronous binary PostgreSQL driver. |
| `clickhouse-connect` | `1.13.0` | HTTP client for parameterized ClickHouse queries. |
| `redis` | `5.3.1` | Pinned to satisfy ARQ's constraint (`redis<6 and >=4.2.0`). |
| `arq` | `0.28.0` | Async Redis queue for background jobs. |
| `uvicorn` | `0.54.0` | ASGI server runtime. |
| `httpx` | `0.28.1` | Async HTTP client. |
| `opentelemetry-proto` | `1.45.2` | OTLP Protobuf definitions. |
| `protobuf` | `7.36.2` | Binary Protobuf compiler and runtime. |
| `argon2-cffi` | `25.1.0` | Password hashing for authentication. |
| `ruff` | `0.17.5` | Fast Python linter and formatter (dev). |
| `mypy` | `2.4.1` | Static type checker (dev). |
| `testcontainers` | `4.15.0` | Containerized integration test fixtures (dev). |
| `pytest` | `9.2.0` | Test runner framework (dev). |
| `pytest-asyncio` | `1.5.0` | Async test fixtures for pytest (dev). |
| `pip-audit` | `2.10.1` | Security vulnerability auditor for Python dependencies. |

### AI Engine (`ai-engine/requirements.txt` & `ai-engine/pyproject.toml`)
| Package | Version | Purpose / Constraint Note |
| :--- | :--- | :--- |
| `arq` | `0.28.0` | Async job worker. |
| `redis` | `5.3.1` | Redis client meeting ARQ constraints. |
| `pydantic` | `2.14.3` | Model validation for worker payloads. |
| `clickhouse-connect` | `1.13.0` | ClickHouse query client for rollups and aggregation. |
| `asyncpg` | `0.32.0` | PostgreSQL client for tenant metadata and incident state. |
| `pandas` | `3.1.1` | Rolling window and series analysis. |
| `scikit-learn` | `1.9.1` | Machine learning and anomaly detection utilities. |
| `numpy` | `2.5.5` | Median/MAD and matrix calculations. |
| `ruff` | `0.17.5` | Linting & formatting (dev). |
| `mypy` | `2.4.1` | Type verification (dev). |
| `testcontainers` | `4.15.0` | Integration test containers (dev). |
| `pytest` | `9.2.0` | Test runner (dev). |
| `pytest-asyncio` | `1.5.0` | Async test fixtures (dev). |
| `pip-audit` | `2.10.1` | Vulnerability scanner (dev). |

### Frontend (`frontend/package.json` & `frontend/pnpm-lock.yaml`)
| Package | Version | Purpose / Constraint Note |
| :--- | :--- | :--- |
| `next` | `16.4.6` | App Router framework (clean of known security advisories). |
| `react` | `19.3.1` | UI rendering engine. |
| `react-dom` | `19.3.1` | DOM renderer for React 19. |
| `tailwindcss` | `4.3.5` | Tailwind v4 engine. |
| `@tailwindcss/postcss`| `4.3.5` | PostCSS plugin for Tailwind v4. |
| `postcss` | `8.5.33` | CSS processing pipeline. |
| `shadcn` | `4.23.0` | UI component generator CLI. |
| `@tanstack/react-query`| `5.108.0` | Async state management and caching. |
| `recharts` | `3.11.0` | Charting library. |
| `framer-motion` | `14.14.0` | UI transitions and layout animations. |
| `lucide-react` | `1.75.0` | Icon system. |
| `clsx` | `2.1.1` | Class name composition. |
| `tailwind-merge` | `3.7.0` | Conflict-free Tailwind class resolution. |
| `typescript` | `7.0.2` | Static typing. |
| `@types/node` | `26.6.6` | Node.js type definitions. |
| `@types/react` | `19.3.0` | React type definitions. |
| `@types/react-dom` | `19.3.0` | React DOM type definitions. |
| `eslint` | `10.15.0` | Code quality linter (dev). |
| `eslint-config-next` | `16.4.6` | Next.js linting rules (dev). |

### Infrastructure Base Images (`docker-compose.yml`, `infra/`)
| Image | Tag | Description |
| :--- | :--- | :--- |
| `clickhouse/clickhouse-server` | `26.8.39-alpine` | Official ClickHouse 26.8 LTS release image. |
| `postgres` | `16.16-alpine` | PostgreSQL 16 official image. |
| `redis` | `7.4.12-alpine` | Redis 7.4 official image. |
| `otel/opentelemetry-collector-contrib` | `0.165.0` | OpenTelemetry Collector Contrib image. |
| `node` | `26.13.1-alpine` | Node.js 26.13.1 LTS image used in `frontend/Dockerfile`. |
| `python` | `3.12.16-slim` | Python 3.12.16 image used in `backend/` and `ai-engine/` Dockerfiles. |

---

## 3. Dependency Security Audits

### Backend (`pip-audit`)
```
$ .venv/bin/pip-audit -r backend/requirements.txt
No known vulnerabilities found
```

### AI Engine (`pip-audit`)
```
$ .venv/bin/pip-audit -r ai-engine/requirements.txt
No known vulnerabilities found
```

### Frontend (`pnpm audit --prod`)
```
$ cd frontend && pnpm audit --prod
No known vulnerabilities found
```
*(Note: Full `pnpm audit` flags `picomatch <=4.0.7`, a transitive devDependency inside `micromatch`/`fast-glob` used by `shadcn` and `@next/eslint-plugin-next`, which currently has no patched release available upstream (`Patched versions: None`). `minimatch` was resolved cleanly via workspace override to `^11.0.9`).*

### Container Image Scanner
Configured via [infra/scripts/scan_images.sh](file:///Users/rajatmalik/MicroInsight/infra/scripts/scan_images.sh) and `make scan-images` (supports `trivy` and `grype`).
