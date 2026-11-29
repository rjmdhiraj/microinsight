# Pinned Dependency Versions & Evidence Manifest

All versions across MicroInsight are pinned strictly from real package registry lookups (PyPI, npm, Docker Hub) and official security support tables.
Every pin is substantiated by unedited evidence files saved in [docs/evidence/](file:///Users/rajatmalik/MicroInsight/docs/evidence/):
- **PyPI Registry**: [docs/evidence/pip.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/pip.txt)
- **pip check Output**: [docs/evidence/pip_check.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/pip_check.txt)
- **pip-audit Backend**: [docs/evidence/pip_audit_backend.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/pip_audit_backend.txt)
- **pip-audit AI Engine**: [docs/evidence/pip_audit_ai_engine.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/pip_audit_ai_engine.txt)
- **npm Registry**: [docs/evidence/npm.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/npm.txt)
- **pnpm audit**: [docs/evidence/pnpm_audit.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/pnpm_audit.txt)
- **pnpm audit (prod)**: [docs/evidence/pnpm_audit_prod.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/pnpm_audit_prod.txt)
- **Docker Hub Tag Lookups**: [docs/evidence/docker_tags.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/docker_tags.txt)
- **ClickHouse Support Table Line**: [docs/evidence/clickhouse_support_table.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/clickhouse_support_table.txt)
- **ClickHouse 26.8.39-alpine Tag Lookup**: [docs/evidence/clickhouse_26_8_39_alpine_tag.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/clickhouse_26_8_39_alpine_tag.txt)
- **Container Image Scan**: [docs/evidence/container_image_scan.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/container_image_scan.txt)

---

## 1. Registry Evidence & Version Justifications

### ClickHouse LTS Support Verification
- **Support Table Source**: `https://raw.githubusercontent.com/ClickHouse/ClickHouse/master/SECURITY.md`
- **Evidence Line** ([docs/evidence/clickhouse_support_table.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/clickhouse_support_table.txt)):
  ```
  19:| 26.8 | ✔️ |
  ```
  *(ClickHouse 24.* and 25.* are marked `❌` End-of-Life; 26.8 is the active supported LTS release).*
- **Docker Hub Tag Lookup**: `26.8.39-alpine` (raw output in [docs/evidence/clickhouse_26_8_39_alpine_tag.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/clickhouse_26_8_39_alpine_tag.txt)):
  `{"creator":5785480,"id":1407284323,"name":"26.8.39-alpine","repository":9419231,"tag_status":"active",...}`
- **Pinned Image**: `clickhouse/clickhouse-server:26.8.39-alpine`.

### Core Runtime LTS Pins (Exact Patch)
- **Node.js Active LTS**: `26.13.1` (Lithium).
  - Used in [.nvmrc](file:///Users/rajatmalik/MicroInsight/.nvmrc): `26.13.1`
  - Used in [frontend/Dockerfile](file:///Users/rajatmalik/MicroInsight/frontend/Dockerfile): `node:26.13.1-alpine`
  - Used in [.github/workflows/ci.yml](file:///Users/rajatmalik/MicroInsight/.github/workflows/ci.yml): `26.13.1`
  - Associated Type Definitions: `@types/node: 26.6.6` (matching Node 26 LTS branch).
- **Python Bugfix/Maintenance Pin**: `3.12.16` (exact patch).
  - Used in [backend/Dockerfile](file:///Users/rajatmalik/MicroInsight/backend/Dockerfile): `python:3.12.16-slim`
  - Used in [ai-engine/Dockerfile](file:///Users/rajatmalik/MicroInsight/ai-engine/Dockerfile): `python:3.12.16-slim`
  - Used in [.github/workflows/ci.yml](file:///Users/rajatmalik/MicroInsight/.github/workflows/ci.yml): `3.12.16`
- **Package Manager**: `pnpm` `12.21.0` (with `frontend/pnpm-lock.yaml`).

### SQLAlchemy 2.0.58 vs 2.1.9 Justification
- `sqlalchemy==2.0.58` is the latest 2.0.x patch on PyPI ([docs/evidence/pip.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/pip.txt)).
- `2.1.9` is the 2.1 major branch which introduces breaking API deprecations. Staying on `2.0.58` ensures full compatibility with Alembic 1.20.1 and asyncpg 0.32.0.

### ARQ Redis Constraint & Tech Debt
- ARQ requires `redis[hiredis]<6,>=4.2.0` (proven via package metadata: `python -c "import importlib.metadata; print(importlib.metadata.requires('arq'))"` -> `['click>=8.0', 'redis[hiredis]<6,>=4.2.0']`).
- `redis==5.3.1` is pinned to satisfy this requirement.
- Logged as tech debt in `PROJECT_STATUS.md`.

### Protobuf Policy
- `protobuf` is **not** pinned separately in requirements.
- Handled transitively by `opentelemetry-proto==1.45.2`.
- Verification: clean `pip install -r` followed by `pip check` yields `No broken requirements found.` ([docs/evidence/pip_check.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/pip_check.txt)).

### TypeScript 6.0.3 Pin Justification
- TypeScript `7.0.2` triggers `TurbopackInternalError` during Next.js 16 build (`node process exited before we could connect to it with exit status: 0`).
- Pinning the newest 6.x release `typescript==6.0.3` ([docs/evidence/npm.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/npm.txt)) with webpack builder compiles cleanly in 2.0s without errors.

---

## 2. Complete Pinned Version Manifest

### Backend (`backend/requirements.txt` & `backend/pyproject.toml`)
| Package | Version | Evidence / Source |
| :--- | :--- | :--- |
| `fastapi` | `0.163.2` | `pip index versions fastapi` |
| `pydantic` | `2.14.3` | `pip index versions pydantic` |
| `pydantic-settings` | `2.16.3` | `pip index versions pydantic-settings` |
| `sqlalchemy` | `2.0.58` | `pip index versions sqlalchemy` (2.0.x latest patch) |
| `alembic` | `1.20.1` | `pip index versions alembic` |
| `asyncpg` | `0.32.0` | `pip index versions asyncpg` |
| `clickhouse-connect` | `1.13.0` | `pip index versions clickhouse-connect` |
| `redis` | `5.3.1` | `pip index versions redis` (ARQ `<6` constraint) |
| `arq` | `0.28.0` | `pip index versions arq` |
| `uvicorn` | `0.54.0` | `pip index versions uvicorn` |
| `httpx` | `0.28.1` | `pip index versions httpx` |
| `opentelemetry-proto` | `1.45.2` | `pip index versions opentelemetry-proto` |
| `argon2-cffi` | `25.1.0` | `pip index versions argon2-cffi` |
| `aiosmtplib` | `5.1.3` | `pip index versions aiosmtplib` (async SMTP client) |
| `networkx` | `3.7` | `pip index versions networkx` (graph traversal) |
| `ruff` | `0.17.5` | `pip index versions ruff` (dev) |
| `mypy` | `2.4.1` | `pip index versions mypy` (dev) |
| `testcontainers` | `4.15.0` | `pip index versions testcontainers` (dev) |
| `pytest` | `9.2.0` | `pip index versions pytest` (dev) |
| `pytest-asyncio` | `1.5.0` | `pip index versions pytest-asyncio` (dev) |
| `pip-audit` | `2.10.1` | `pip index versions pip-audit` (dev) |

### AI Engine (`ai-engine/requirements.txt` & `ai-engine/pyproject.toml`)
| Package | Version | Evidence / Source |
| :--- | :--- | :--- |
| `arq` | `0.28.0` | `pip index versions arq` |
| `redis` | `5.3.1` | `pip index versions redis` |
| `pydantic` | `2.14.3` | `pip index versions pydantic` |
| `clickhouse-connect` | `1.13.0` | `pip index versions clickhouse-connect` |
| `asyncpg` | `0.32.0` | `pip index versions asyncpg` |
| `pandas` | `3.1.1` | `pip index versions pandas` |
| `scikit-learn` | `1.9.1` | `pip index versions scikit-learn` |
| `numpy` | `2.5.5` | `pip index versions numpy` |
| `networkx` | `3.7` | `pip index versions networkx` |
| `ruff` | `0.17.5` | `pip index versions ruff` (dev) |
| `mypy` | `2.4.1` | `pip index versions mypy` (dev) |
| `testcontainers` | `4.15.0` | `pip index versions testcontainers` (dev) |
| `pytest` | `9.2.0` | `pip index versions pytest` (dev) |
| `pytest-asyncio` | `1.5.0` | `pip index versions pytest-asyncio` (dev) |
| `pip-audit` | `2.10.1` | `pip index versions pip-audit` (dev) |

### Frontend (`frontend/package.json` & `frontend/pnpm-lock.yaml`)
| Package | Version | Evidence / Source |
| :--- | :--- | :--- |
| `next` | `16.4.6` | `npm view next version` |
| `react` | `19.3.1` | `npm view react version` |
| `react-dom` | `19.3.1` | `npm view react-dom version` |
| `tailwindcss` | `4.3.5` | `npm view tailwindcss version` |
| `@tailwindcss/postcss` | `4.3.5` | `npm view @tailwindcss/postcss version` |
| `postcss` | `8.5.33` | `npm view postcss version` |
| `shadcn` | `4.23.0` | `npm view shadcn version` |
| `@tanstack/react-query`| `5.108.0` | `npm view @tanstack/react-query version` |
| `recharts` | `3.11.0` | `npm view recharts version` |
| `framer-motion` | `14.14.0` | `npm view framer-motion version` |
| `lucide-react` | `1.75.0` | `npm view lucide-react version` |
| `clsx` | `2.1.1` | `npm view clsx version` |
| `tailwind-merge` | `3.7.0` | `npm view tailwind-merge version` |
| `typescript` | `6.0.3` | `npm view typescript versions` (newest 6.x release) |
| `@types/node` | `26.6.6` | `npm view @types/node@26 version` (matches Node 26 LTS) |
| `@types/react` | `19.3.0` | `npm view @types/react version` |
| `@types/react-dom` | `19.3.0` | `npm view @types/react-dom version` |
| `eslint` | `10.15.0` | `npm view eslint version` (dev) |
| `eslint-config-next` | `16.4.6` | `npm view eslint-config-next version` (dev) |
| `vitest` | `5.1.1` | `npm view vitest version` (dev) |
| `@playwright/test` | `1.65.1` | `npm view @playwright/test version` (dev) |

### Infrastructure Images (`docker-compose.yml`, `infra/`)
| Image | Pinned Tag | Evidence / Source |
| :--- | :--- | :--- |
| `clickhouse/clickhouse-server` | `26.8.39-alpine` | `SECURITY.md` line 19 + `docker_tags.txt` |
| `postgres` | `16.16-alpine` | `docker_tags.txt` |
| `redis` | `7.4.12-alpine` | `docker_tags.txt` |
| `otel/opentelemetry-collector-contrib` | `0.165.0` | `docker_tags.txt` |
| `python` | `3.12.16-slim` | `docker_tags.txt` (exact patch) |
| `node` | `26.13.1-alpine` | `docker_tags.txt` (exact patch) |

---

## 3. Dependency Security Audits

- **Backend `pip-audit`**: `No known vulnerabilities found` ([docs/evidence/pip_audit_backend.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/pip_audit_backend.txt))
- **AI Engine `pip-audit`**: `No known vulnerabilities found` ([docs/evidence/pip_audit_ai_engine.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/pip_audit_ai_engine.txt))
- **Frontend `pnpm audit --prod`**: `No known vulnerabilities found` ([docs/evidence/pnpm_audit_prod.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/pnpm_audit_prod.txt))
- **Container Scanner**: Trivy `0.76.2` ([infra/scripts/scan_images.sh](file:///Users/rajatmalik/MicroInsight/infra/scripts/scan_images.sh)) with `.trivyignore` base image allowlist and application image zero-CVE gate ([docs/evidence/container_image_scan.txt](file:///Users/rajatmalik/MicroInsight/docs/evidence/container_image_scan.txt))
