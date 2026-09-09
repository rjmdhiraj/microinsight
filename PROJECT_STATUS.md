# Project Status

**Current stage:** Stage 1 (MVP)
**Last updated:** 2026-11-18 (Architecture document completed)

## Completed (implemented AND tested)
- **Architecture Specification (`docs/ARCHITECTURE.md` & `docs/BRIEF.md`)**:
  - Outlined target baseline stack (Python 3.12, Node.js 22 LTS, Next.js 15, React 19, Tailwind v4 CSS-first `@theme`, FastAPI, SQLAlchemy 2, ClickHouse 24.8 LTS, Redis 7.4); stated versions will be formally pinned in Task 2 and recorded in `docs/VERSIONS.md`.
  - Updated `docs/BRIEF.md` section 4 to the callee-first RCA definition: walking dependency graph callee-first to find the deepest anomalous callee that became anomalous first.
  - Formulated $C_{\text{temp}}$ with minimum onset over $\mathcal{S}_{\text{affected}} \setminus \{\text{candidate}\}$, defined the empty-set case ($C_{\text{temp}} = 1.0$ when candidate is sole anomalous service), and formalized sink definition with respect to the affected subgraph $\mathcal{G}[\mathcal{S}_{\text{affected}}]$ vs full graph $\mathcal{G}$.
  - Recomputed ClickHouse primary sort keys to lead with `start_time` / `timestamp` for fast granule pruning; added time-hint requirement for trace lookups.
  - Replaced `SimpleAggregateFunction` with standard `UInt64` in `service_metrics_1m` and `service_dependencies_windowed`; documented `FINAL` vs `argMax` reading rules, added population query for `service_metrics_1m`, and set 90-day TTLs.
  - Excluded client spans with downstream server spans in inferred-node query via `LEFT ANTI JOIN`.
  - Hardened ingestion redaction: restricted Luhn checking to MII issuer-prefixed PANs, added sensitive key-name scrubbing and URL query parameter scrubbing, marked `db.statement` scrubbing best-effort, and specified buffer-full rejection with HTTP 429 and `Retry-After: 5`.
  - Fixed API route declaration order (static routes precede parameterized path matches) and updated ER diagram relationships for `ALERT_POLICIES` and `ALERT_DESTINATIONS`.
- **Repo Scaffold, Docker Compose & Health Checks (`Task 2`)**:
  - **Version Resolution (`docs/VERSIONS.md`)**: Real registry lookups recorded from PyPI, npm, and Docker Hub. Pinned Next.js `16.4.6` (past all advisories, 0 vulnerabilities), React `19.3.1`, Tailwind `4.3.5`, ClickHouse `24.8.14-alpine` (LTS), Postgres `16.16-alpine`, Redis `7.4.12-alpine` (with Python client `redis==5.3.1` for ARQ compatibility), FastAPI `0.163.2`, Pydantic `2.14.3`, SQLAlchemy `2.0.38`.
  - **Security Audits**: Executed `pip-audit` (0 vulnerabilities found) and `npm audit` (0 vulnerabilities found).
  - **Monorepo Layout**: Created `backend/`, `frontend/`, `ai-engine/`, `infra/` (Postgres and ClickHouse DDLs, OTel collector config), and `tests/`.
  - **Infrastructure DDLs**: Defined `infra/postgres/init_rls.sql` (all 16 tables, `FORCE ROW LEVEL SECURITY`, `microinsight_secdef_owner`, `SECURITY DEFINER` functions) and `infra/clickhouse/init_db.sql` (time-leading sort keys, `ReplacingMergeTree`, 90-day TTLs, roles `microinsight_ingest`, `microinsight_app`, `microinsight_worker`).
  - **Health Endpoints & Tests**: Implemented `/healthz` and `/readyz` in FastAPI. Verified structural syntax and endpoint responses with pytest suite (`5 passed in 0.02s`). Verified Next.js Turbopack build (`Compiled successfully in 2.2s`).
  - **Container Setup & Makefile**: Defined `docker-compose.yml` and `Makefile` (`make up`, `make down`, `make test`, `make audit`). Documented Docker Desktop requirement for live container orchestration on macOS.

## In progress
- (none yet)

## Pending (MVP order)
1. Auth, organizations, invites, Owner/Member roles
2. Tenant isolation (org scoping + Postgres RLS) with cross-tenant tests
3. OTel ingestion with per-org API keys, validation, rate limits, bounded buffers
4. Service dependency graph from traces
5. Anomaly detection (rolling baseline + z-score) with fault-injection evaluation
6. RCA v1 with documented confidence formula (docs/RCA.md)
7. Incidents + email/Slack alerts
8. UI foundation (tokens, app shell, Cmd+K)
9. Pages: Overview, Service Topology, Incident/RCA, Onboarding, Logs, Traces, Metrics

## Deferred (post-MVP)
Billing, Terraform/AWS, Kubernetes, admin dashboard, OAuth, audit logs UI, Isolation Forest, landing and pricing pages, advanced RBAC

## Known bugs
- (none yet)

## Technical debt
- (none yet)

## Evaluation results (real numbers only)
- Anomaly detection precision / recall / detection latency: not yet measured
- RCA top-1 accuracy on injected faults: not yet measured
