# Project Status

**Current stage:** Stage 1 (MVP)
**Last updated:** 2026-11-20 (Task 4 Service Rollups, Dependency Graph & Read APIs)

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
  - Live Stack Execution & DDL Verification from clean volume with one-shot `migrate` service.
  - Runtime user `microinsight_app` connects directly with strictly `rolsuper=False` and `rolbypassrls=False`.
  - Tenant isolation verified across all 13 tenant tables with RLS and pre-auth SECURITY DEFINER lookup functions.
  - ClickHouse role and credential hardening: `microinsight_ingest` cannot SELECT, `microinsight_app` cannot INSERT, `microinsight_worker` cannot write `otel_spans`.
- **Telemetry Ingest Gateway (`Task 3`) [done]**:
  - OTLP/HTTP endpoints for traces, logs, and metrics with gzip support.
  - API key authentication via SHA-256 hash lookup in `lookup_api_key`, Redis caching, and server-side `org_id` stamping.
  - 5 MB compressed / 20 MB decompressed limits (413), rate limiting (429), Luhn PAN redaction before truncation, Unix timestamps preserved.
  - Bounded ring buffer with ClickHouse bulk write as `microinsight_ingest`, HTTP 429 backpressure.
  - OTel demo app (`productcatalogservice`) and collector streaming telemetry to ClickHouse.
- **Service Rollups, Dependency Graph & Read APIs (`Task 4`) [done]**:
  - **ARQ Worker Rollup**: Scheduled every minute, recomputes whole-minute discrete windows with late-span lookback into `service_metrics_1m` and `service_dependencies_windowed` `ReplacingMergeTree(updated_at)`. Verified completely idempotent (recomputing does not change counts).
  - **Dependency Join**: Matches SERVER span `parent_span_id` to CLIENT `span_id` on matching `org_id` and `trace_id` with bounded time constraints. Proven that tenants with colliding trace and span IDs never see each other's callers.
  - **Inferred Nodes**: Inferred uninstrumented dependencies (databases, caches, external APIs) from CLIENT spans using `multiIf` (supporting both legacy `db.system` and modern `db.system.name` semantic conventions). Verified `LEFT ANTI JOIN` prevents instrumented cross-service calls from generating redundant hostname edges.
  - **TelemetryQueryService & Reading Rules**: Reading rule documented and implemented: `FINAL` is used for narrow-window dashboard and topology queries (< 24h) for exact on-the-fly deduplication across parts; `argMax(..., updated_at)` is used for broad multi-day aggregations (>= 24h) to avoid part-merge overhead.
  - **Live Read APIs**: `GET /api/v1/services/topology` (declared before `/services/{id}`), `GET /api/v1/services`, `GET /api/v1/services/{id}`, and `GET /api/v1/overview/series`. All protected by session auth and strictly org-scoped.
  - **Test Suite**: 23/23 tests passing via `make test` inside pinned Python 3.12.16 container.
  - **Real OTel Demo Edges**: Computed live edge `frontend -> productcatalogservice` (2 calls, 0 errors, 6.34 ms p95) in ClickHouse.

## In progress
- (none yet)

## Pending (MVP order)
1. Auth, organizations, invites, Owner/Member roles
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
