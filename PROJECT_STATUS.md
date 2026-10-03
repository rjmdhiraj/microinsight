# Project Status

**Current stage:** Stage 1 (MVP)
**Last updated:** 2026-11-20 (Task 2 Tenant Isolation & ClickHouse Role Hardening)

## Completed (implemented AND tested)
- **UI Prototype Track [prototype, mock data] (`docs/DESIGN.md` Steps 1-2)**:
  - Tokens, Light/Dark theme switching, App Shell with Cmd+K Command Palette.
  - Incident / RCA prototype with 5-service topology graph, multi-tiered evidence markers, cascading timeline, telemetry log view, and confidence score popover.
  - Hydrated with typed mock telemetry fixtures labeled with visible "Sample data" badges.
- **Architecture Specification (`docs/ARCHITECTURE.md` & `docs/BRIEF.md`)**:
  - Outlined target baseline stack (Python 3.12.16, Node.js 26.13.1 Active LTS, Next.js 16.4.6, React 19.3.1, Tailwind v4.3.5, FastAPI 0.163.2, SQLAlchemy 2.0.58, ClickHouse 26.8 LTS, Redis 7.4.12, pnpm 12.21.0).
  - Documented schema evolution policy: PostgreSQL migrations executed by one-shot `migrate` service connecting as `microinsight_migrator`; ClickHouse DDLs executed as `microinsight_admin`.
  - Updated `docs/BRIEF.md` section 4 to the callee-first RCA definition: walking dependency graph callee-first to find the deepest anomalous callee that became anomalous first.
  - Formulated $C_{\text{temp}}$ with minimum onset over $\mathcal{S}_{\text{affected}} \setminus \{\text{candidate}\}$, defined the empty-set case ($C_{\text{temp}} = 1.0$ when candidate is sole anomalous service), and formalized sink definition with respect to the affected subgraph $\mathcal{G}[\mathcal{S}_{\text{affected}}]$ vs full graph $\mathcal{G}$.
  - Recomputed ClickHouse primary sort keys to lead with `start_time` / `timestamp` for fast granule pruning; added time-hint requirement for trace lookups.
  - Replaced `SimpleAggregateFunction` with standard `UInt64` in `service_metrics_1m` and `service_dependencies_windowed`; documented `FINAL` vs `argMax` reading rules, added population query for `service_metrics_1m`, and set 90-day TTLs.
  - Excluded client spans with downstream server spans in inferred-node query via `LEFT ANTI JOIN`.
  - Hardened ingestion redaction: restricted Luhn checking to MII issuer-prefixed PANs, added sensitive key-name scrubbing and URL query parameter scrubbing, marked `db.statement` scrubbing best-effort, and specified buffer-full rejection with HTTP 429 and `Retry-After: 5`.
  - Fixed API route declaration order (static routes precede parameterized path matches) and updated ER diagram relationships for `ALERT_POLICIES` and `ALERT_DESTINATIONS`.
- **Scaffold, Multi-Tenant Database, Container Stack & Tenant Isolation Tests (`Task 2`) [done]**:
  - **Live Stack Execution & DDL Verification from Clean Volume**:
    - Ran `docker compose down -v && make up` with clean volumes: `microinsight-migrate` ran Alembic head migration to completion with exit code `Exited (0)`.
    - All 6 containers (`microinsight-postgres`, `microinsight-clickhouse`, `microinsight-redis`, `microinsight-backend`, `microinsight-worker`, `microinsight-frontend`) running and healthy on `127.0.0.1`.
  - **PostgreSQL Role & RLS Multi-Tenant Isolation**:
    - Runtime user `microinsight_app` connects directly with strictly `rolsuper=False` and `rolbypassrls=False`.
    - Tenant isolation verified across all 13 tenant tables: Org A cannot read Org B rows, Org A cannot update Org B rows, cross-org inserts are rejected by `WITH CHECK`, and queries with no org context return zero rows.
    - Security definer pre-auth lookup functions (`lookup_api_key`, `list_active_org_ids`, `list_user_memberships`, `accept_invitation`) verified callable by `microinsight_app`.
    - `accept_invitation` strictly rejects email mismatches and unverified users (`is_verified = false`).
    - Explicit protection on `alembic_version`: `microinsight_app` cannot insert, update, delete, or truncate `alembic_version`.
  - **ClickHouse Role & Credential Hardening**:
    - `microinsight_ingest` cannot SELECT from telemetry tables.
    - `microinsight_app` cannot INSERT into telemetry tables.
    - `microinsight_worker` has SELECT on `otel_logs`, `otel_spans`, and `otel_metrics`; can INSERT only to rollup tables; cannot write `otel_spans`. All unneeded ALTER grants removed.
    - `default` user is restricted from telemetry tables.
    - Multi-tenant query isolation verified: queries for Org A never leak Org B rows.
  - **Schema Reconciliation**:
    - Added `anomalies` table with CHECK constraint `status IN ('active', 'resolved')`, `org_id` indexes, query indexes, and foreign keys.
    - Reconciled with `docs/ARCHITECTURE.md` and added CHECK constraints for status, severity, role, evidence_type, and destination_type.
  - **Test Suite**:
    - 10/10 tests passing inside pinned Python 3.12.16 via `make test` (and against host test runner with testcontainers enforcement).
  - **Security Audits**:
    - `make audit` passing: pip-audit on backend (0 vulnerabilities), pip-audit on ai-engine (0 vulnerabilities), pnpm audit on frontend (0 vulnerabilities).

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
8. Pages: Overview, Service Topology, Incident/RCA, Onboarding, Logs, Traces, Metrics

## Deferred (post-MVP)
Billing, Terraform/AWS, Kubernetes, admin dashboard, OAuth, audit logs UI, Isolation Forest, landing and pricing pages, advanced RBAC

## Known bugs
- (none yet)

## Technical debt
- **ARQ Redis Dependency Constraint**: `arq==0.28.0` requires `redis[hiredis]<6,>=4.2.0` (proven via package metadata requirements). Python `redis` is pinned to `5.3.1` until ARQ adds support for redis-py 8.x/6.x.

## Evaluation results (real numbers only)
- Anomaly detection precision / recall / detection latency: not yet measured
- RCA top-1 accuracy on injected faults: not yet measured
