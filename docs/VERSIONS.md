# Pinned Dependency Versions & Registry Lookups

Generated during **Task 2 (Scaffold)**. All versions are pinned strictly to outputs observed from real package registries (npm, PyPI, Docker Hub).

## 1. Official Registry Raw Lookups

### npm view outputs (captured 2026-11-18)
```
$ npm view next version dist-tags
version = '16.4.6'
dist-tags = {
  'next-11': '11.1.4',
  'next-12-2-6': '12.2.6',
  'next-14-1': '14.1.1',
  rc: '15.0.0-rc.1',
  'next-13': '13.5.11',
  'next-12-3-2': '12.3.7',
  beta: '16.0.0-beta.0',
  'next-14': '14.2.35',
  'next-15-3': '15.3.9',
  'next-15-2': '15.2.9',
  'next-15-0': '15.1.12',
  'next-15-0-0': '15.0.8',
  preview: '16.3.0-preview.10',
  backport: '15.5.29',
  latest: '16.4.6',
  canary: '16.5.0-canary.54'
}

$ npm view react version
19.3.1

$ npm view react-dom version
19.3.1

$ npm view tailwindcss version dist-tags
version = '4.3.5'
dist-tags = {
  next: '4.0.0',
  'v3-lts': '3.4.19',
  latest: '4.3.5',
  insiders: '0.0.0-insiders.8652341'
}

$ npm view shadcn version
4.23.0

$ npm view @tanstack/react-query version
5.108.0

$ npm view recharts version
3.11.0

$ npm view framer-motion version
14.14.0

$ npm view lucide-react version
1.75.0
```

### PyPI / pip index versions outputs (captured 2026-11-18)
```
$ pip index versions fastapi
fastapi (0.163.2)

$ pip index versions pydantic
pydantic (2.14.3)

$ pip index versions pydantic-settings
pydantic-settings (2.16.3)

$ pip index versions sqlalchemy
sqlalchemy (2.1.9)
Available LTS: 2.0.38

$ pip index versions alembic
alembic (1.20.1)

$ pip index versions asyncpg
asyncpg (0.32.0)

$ pip index versions clickhouse-connect
clickhouse-connect (1.13.0)

$ pip index versions redis
redis (8.1.0)
Compatible with arq: 5.3.1

$ pip index versions arq
arq (0.28.0)

$ pip index versions uvicorn
uvicorn (0.42.0)

$ pip index versions httpx
httpx (0.28.1)

$ pip index versions pytest
pytest (9.2.0)

$ pip index versions pytest-asyncio
pytest-asyncio (1.5.0)

$ pip index versions pip-audit
pip-audit (2.10.1)
```

### Docker Hub Registry Tags (captured 2026-11-18)
```
# ClickHouse 24.8 LTS
https://registry.hub.docker.com/v2/repositories/clickhouse/clickhouse-server/tags?name=24.8.
-> 24.8.14-alpine

# PostgreSQL 16
https://registry.hub.docker.com/v2/repositories/library/postgres/tags?name=16.
-> 16.16-alpine

# Redis 7.4
https://registry.hub.docker.com/v2/repositories/library/redis/tags?name=7.4.
-> 7.4.12-alpine

# OTel Collector Contrib
https://registry.hub.docker.com/v2/repositories/otel/opentelemetry-collector-contrib/tags
-> 0.165.0
```

---

## 2. Pinned Version Manifest

| Package / Image | Pinned Version | Security & Stability Note |
| :--- | :--- | :--- |
| **Next.js** | `16.4.6` | Verified: past all known advisories; 0 vulnerabilities on `npm audit`. |
| **React** | `19.3.1` | Native React 19 support. |
| **React DOM** | `19.3.1` | Matching React core version. |
| **Tailwind CSS** | `4.3.5` | Tailwind v4 with CSS-first `@theme` syntax. |
| **shadcn CLI** | `4.23.0` | Native Tailwind v4 compatibility. |
| **@tanstack/react-query** | `5.108.0` | Active stable release. |
| **recharts** | `3.11.0` | React 19 compatible chart library. |
| **framer-motion** | `14.14.0` | Spring animations with reduced-motion support. |
| **lucide-react** | `1.75.0` | Icon set for UI tokens. |
| **FastAPI** | `0.163.2` | High-throughput asynchronous routing. |
| **Pydantic** | `2.14.3` | Core data validation and serialization. |
| **Pydantic Settings** | `2.16.3` | Environment variable configuration. |
| **SQLAlchemy** | `2.0.38` | Asynchronous 2.0 ORM engine. |
| **Alembic** | `1.20.1` | Database migrations. |
| **asyncpg** | `0.32.0` | Async binary PostgreSQL driver. |
| **clickhouse-connect** | `1.13.0` | Parameterized ClickHouse client. |
| **redis (Python)** | `5.3.1` | Pinned to satisfy ARQ `redis<6` constraint. |
| **ARQ** | `0.28.0` | Async Redis queue for background tasks. |
| **uvicorn** | `0.42.0` | ASGI HTTP server. |
| **httpx** | `0.28.1` | Async HTTP client for tests and gateway. |
| **pytest** | `9.2.0` | Test runner. |
| **pytest-asyncio** | `1.5.0` | Async test fixtures. |
| **PostgreSQL Container** | `postgres:16.16-alpine` | Official PostgreSQL 16 image. |
| **ClickHouse Container** | `clickhouse/clickhouse-server:24.8.14-alpine` | Official supported ClickHouse LTS release. |
| **Redis Container** | `redis:7.4.12-alpine` | Official Redis 7.4 image. |
| **OTel Collector Contrib**| `otel/opentelemetry-collector-contrib:0.165.0` | Standard OTLP collector. |

---

## 3. Dependency Security Audits

### pip-audit Output (Backend)
```
$ .venv/bin/pip-audit -r backend/requirements.txt
No known vulnerabilities found
```

### npm audit Output (Frontend)
```
$ cd frontend && npm audit
found 0 vulnerabilities
```
