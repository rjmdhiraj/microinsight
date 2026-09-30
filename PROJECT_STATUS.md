# Project Status

**Current stage:** Stage 1 (MVP)
**Last updated:** 2026-11-18 (Docker Compose Hardening & Multi-Tenant Role Isolation)

## Completed (implemented AND tested)
- **Incident / RCA View (`docs/DESIGN.md` Step 2)**:
  - **5-Service Dependency Topology with Inferred Nodes & Propagation**:
    - Built responsive SVG dependency topology component with nodes for `api-gateway`, `order-service`, `payment-service`, `auth-service`, and `notification-service`, plus inferred dependencies `checkout-db` (PostgreSQL) and `redis-session` (Redis).
    - Rendered directed edges with call volumes, throughput (RPS), p95 latency, and error rate percentages.
    - Highlighted cascading failure propagation path (`checkout-db` $\to$ `payment-service` $\to$ `order-service` $\to$ `api-gateway`) with red animated pulse markers and root cause candidate halo on `payment-service` (deepest anomalous callee).
    - Interactive node inspector card revealing live health status and throughput.
  - **Multi-Tiered Evidence Hierarchy**:
    - Implemented segregated visual treatments per `docs/DESIGN.md`:
      - **Observed fact**: Solid neutral marker (#1 Earliest Latency Onset Spike at 12:21:00Z, #2 Graph Sink Traversal).
      - **Correlated evidence**: Accent outline marker (#3 asyncpg Connection Pool Timeout Errors).
      - **Rule-based inference**: Dashed outline marker + "Rule-Based Inference" tag (#4 Connection Pool Starvation Inference).
      - **Suggested remediation**: Subtle green-tinted marker (#5 Increase `max_connections` or restart idle pool instances).
    - Added structured telemetry payload reference boxes for raw trace/metric/log attributes.
  - **Explainable Confidence Score & Calculation Popover**:
    - Rendered interactive confidence score badge ($94\%$ High Confidence) with click-to-inspect popover modal.
    - Detailed the deterministic ranking formula: $\text{Confidence} = 0.35 C_{\text{topo}} + 0.25 C_{\text{temp}} + 0.25 C_{\text{logs}} + 0.15 C_{\text{dev}}$.
    - Displayed weighted progress bars and rule justifications for Topological Isolation ($95\%$), Temporal Precedence ($98\%$), Error Log Correlation ($92\%$), and Severity Magnitude ($91\%$).
    - Displayed decision threshold legend ($\ge 0.65$ High, $0.40 - 0.65$ Moderate, $< 0.40$ Further Investigation Required).
  - **Cascading Progression Timeline & Supporting Telemetry**:
    - Vertical chronological timeline mapping the failure minute by minute from 12:21:00 UTC through database connection exhaustion to gateway circuit degradation.
    - Structured telemetry log viewer with severity badges (`ERROR`), timestamps, service tags, copyable trace IDs, and exception highlighting.
    - Correlated trace spans bar with 1-click clipboard copy buttons.
  - **Fixture Switcher & Routing**:
    - Added switcher supporting High ($94\%$), Moderate ($68\%$), and Further Investigation Required ($<40\%$) fixtures.
    - Integrated with AppShell navigation and dedicated route at `/incidents/[id]`.
  - **Visual Verification & Screenshots**:
    - Captured 1440x900 screenshots in `docs/screenshots/`:
      - `incident-rca-dark.png` (Dark theme top view with topology)
      - `incident-rca-dark-evidence.png` (Dark theme evidence tiers)
      - `incident-rca-dark-timeline-logs.png` (Dark theme progression timeline & logs)
      - `incident-confidence-popover.png` (Open confidence formula modal)
      - `incident-rca-light.png` (Light theme top view with topology)
      - `incident-rca-light-evidence.png` (Light theme evidence tiers)
      - `incident-rca-light-timeline-logs.png` (Light theme timeline & logs)
- **UI Foundation: Tokens, App Shell, Cmd+K & Mock API Layer (`docs/DESIGN.md` Steps 1-2)**:
  - **OpenAPI & TypeScript Contracts**:
    - Exported OpenAPI 3.1.0 specification (`backend/openapi.json` & `docs/openapi.json`) from FastAPI Pydantic models covering `services`, `topology`, `anomalies`, `incidents` (with evidence tiers and confidence scores), and `overview` time-series metrics.
    - Generated end-to-end typed TypeScript interfaces in `frontend/src/types/api.ts` from the OpenAPI spec.
  - **Data Honesty & Typed Mock API Layer**:
    - Built typed mock client in `frontend/src/lib/mock-api.ts` and fixtures in `frontend/src/lib/mock-data.ts`.
    - Included realistic incidents covering all confidence tiers:
      - High confidence ($C = 0.94$, Green badge): `Checkout failure: PostgreSQL connection pool exhaustion on payment-db` with direct callee link, query timeouts, and pool exhaustion log evidence.
      - Moderate confidence ($C = 0.68$, Amber badge): `Auth token verification latency correlated with Redis memory pressure` with telemetry metric correlation.
      - Low confidence ($C = 0.38$, Gray badge): `Intermittent 503 gateway drops with sparse trace evidence` labeled "Further investigation required".
    - Included 5-service dependency topology (`api-gateway`, `order-service`, `payment-service`, `auth-service`, `notification-service`) plus inferred database (`checkout-db` PostgreSQL) and cache (`redis-session` Redis) nodes.
    - Implemented visible, prominent `SampleDataBadge` (pill and banner variants) displayed across mock-backed screens.
  - **Design System Tokens (`frontend/src/app/globals.css`)**:
    - Implemented full design token scale per `docs/DESIGN.md` for both Light and Dark modes: surfaces, text, borders, accent palette, status tokens (`status-healthy`, `status-degraded`, `status-critical`), evidence confidence tokens (`evidence-high`, `evidence-medium`, `evidence-low`), typography, and frosted glass panels (`glass-panel`).
    - Configured `ThemeProvider` with localStorage persistence and system color preference fallback.
  - **App Shell Components & Navigation**:
    - Collapsible sidebar (`Sidebar`) with workspace switcher, grouped navigation sections (WORKSPACE, OBSERVABILITY, INTELLIGENCE, OPERATIONS, MANAGEMENT), counter badges, and active state indicators.
    - Top bar (`TopBar`) with breadcrumb path, environment selector dropdown (`production`, `staging`, `development`), time range selector (`Last 15m`, `Last 1h`, `Last 6h`, `Last 24h`, `Last 7d`), unread notifications indicator, quick search input, and Light/Dark toggle.
    - Global Command Palette (`CommandPalette`) invoked via `Cmd+K` / `Ctrl+K` or quick search button, with keyboard navigation (`↑`/`↓`/`Enter`/`Esc`), categorized actions (Navigation, Actions, Preferences), and search filtering.
    - Responsive layout shell (`AppShell`) previewing system health hero, overview KPI cards, active incidents list, and 5-service topology nodes.
  - **Build & Visual Verification**:
    - Built cleanly in Next.js 16 (`pnpm run build` in 1.08s with 0 errors).
    - Verified live in browser and captured Playwright screenshots into `docs/screenshots/`:
      - `docs/screenshots/app-shell-dark.png` (Dark theme app shell)
      - `docs/screenshots/app-shell-light.png` (Light theme app shell)
      - `docs/screenshots/command-palette.png` (Active Cmd+K search modal)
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
- **Repo Scaffold, Docker Compose & Health Checks (`Task 2`) [infrastructure running, tenant tests pending]**:
  - **Docker Compose Hardening (`docker-compose.yml`)**:
    - Bound all published service ports to `127.0.0.1` (`5432`, `8123`, `9000`, `6379`, `8000`, `3000`).
    - Enforced mandatory password inputs using `${VAR:?}` for PostgreSQL, ClickHouse, and Redis.
    - Added one-shot `migrate` service (`alembic upgrade head`) connecting as `microinsight_migrator`.
    - Configured `backend` and `worker` to connect as `microinsight_app` (`NOSUPERUSER NOBYPASSRLS`).
    - Fixed backend healthcheck to use standard library `python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"` (guaranteed to work inside slim image without relying on curl or IPv6 localhost resolution).
    - Added full DB, ClickHouse, and Redis credentials to `worker`, along with healthcheck script (`ai-engine/healthcheck.py`).
    - Configured frontend with same-origin Next.js rewrites in `frontend/next.config.ts`, proxied server-side via `API_INTERNAL_URL=http://backend:8000`, removing `NEXT_PUBLIC_API_URL`.
  - **PostgreSQL Role & RLS Separation**:
    - Kept role creation ONLY in `infra/postgres/init_rls.sql` (`microinsight_secdef_owner`, `microinsight_migrator`, `microinsight_app`) and `infra/postgres/init_roles.sh` with env-provided passwords.
    - Moved all tables, `FORCE ROW LEVEL SECURITY`, tenant isolation policies, `SECURITY DEFINER` pre-auth lookup functions, and runtime grants into Alembic migration `backend/alembic/versions/0001_initial_rls_schema.py`.
    - Added automated test (`tests/test_postgres_roles.py`) that strictly asserts runtime role has `rolsuper=False` and `rolbypassrls=False`.
  - **ClickHouse Role & Credential Separation**:
    - Initialized distinct user credentials via `infra/clickhouse/init_users.sh` from env vars: `microinsight_admin`, `microinsight_ingest`, `microinsight_app`, and `microinsight_worker`.
    - Documented schema evolution policy in `docs/ARCHITECTURE.md`.
  - **Version Resolution & Evidence Files (`docs/VERSIONS.md` & `docs/evidence/`)**:
    - All pins backed by raw evidence files: `pip.txt`, `npm.txt`, `docker_tags.txt`, `clickhouse_support_table.txt`, `clickhouse_26_8_39_alpine_tag.txt`, `pip_check.txt`, `pip_audit_backend.txt`, `pip_audit_ai_engine.txt`, `pnpm_audit.txt`, `pnpm_audit_prod.txt`, and `container_image_scan.txt`.
    - Pinned ClickHouse `26.8.39-alpine` (LTS 26.8 from `SECURITY.md` line 19).
    - Pinned Node.js `26.13.1` (Active LTS) and Python `3.12.16` (exact patch).
    - Pinned `typescript: 6.0.3` (newest 6.x release, resolving Next.js 16 build stability).
  - **Live Stack Execution & DDL Verification against Real Containers**:
    - Ran `make up` with Docker Desktop daemon active: all 6 containers (`microinsight-postgres`, `microinsight-clickhouse`, `microinsight-redis`, `microinsight-migrate`, `microinsight-backend`, `microinsight-worker`, `microinsight-frontend`) running and healthy.
    - Verified one-shot `microinsight-migrate` container ran `alembic upgrade head` to completion as `microinsight_migrator` with multi-tenant RLS schema, policies, and security definer functions.
    - Verified PostgreSQL relations: 16 application tables + `alembic_version` created and verified via `\dt`.
    - Verified PostgreSQL role boundaries on live container: `microinsight_app` has `rolsuper=False` and `rolbypassrls=False`.
    - Verified ClickHouse schema and credentials on live container: all 5 telemetry tables created in `microinsight_telemetry`; users `microinsight_admin`, `microinsight_ingest`, `microinsight_app`, and `microinsight_worker` active with isolated privileges.
    - Verified frontend same-origin proxy: `curl -s http://127.0.0.1:3000/healthz` and `http://127.0.0.1:3000/readyz` proxy to backend returning `{"status":"ok"}` and `{"status":"ready"}`.
  - **Test Suite**: 8/8 tests passing against real live containers (`pytest tests/ -v` in 0.07s).
  - **Security Audits**: Executed `pip-audit -r backend/requirements.txt` (0 vulnerabilities), `pip-audit -r ai-engine/requirements.txt` (0 vulnerabilities).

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
