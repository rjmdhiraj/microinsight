# Project Status

**Current stage:** Stage 1 (MVP)
**Last updated:** 2026-11-20 (Task 7 Root Cause Analysis v1)

## Completed (implemented AND tested)
- **UI Prototype Track [prototype, mock data] (`docs/DESIGN.md` Steps 1-2)**:
  - Tokens, Light/Dark theme switching, App Shell with Cmd+K Command Palette.
  - Incident / RCA prototype with 5-service topology graph, multi-tiered evidence markers, cascading timeline, telemetry log view, and confidence score popover.
  - Hydrated with typed mock telemetry fixtures labeled with visible "Sample data" badges.
- **Architecture Specification (`docs/ARCHITECTURE.md`, `docs/BRIEF.md`, `docs/RCA.md`)**:
  - Outlined target baseline stack (Python 3.12.16, Node.js 26.13.1 Active LTS, Next.js 16.4.6, React 19.3.1, Tailwind v4.3.5, FastAPI 0.163.2, SQLAlchemy 2.0.58, ClickHouse 26.8 LTS, Redis 7.4.12, pnpm 12.21.0).
  - Documented schema evolution policy: PostgreSQL migrations executed by one-shot `migrate` service connecting as `microinsight_migrator`; ClickHouse DDLs executed as `microinsight_admin`.
  - Formal mathematical specification of RCA v1 in `docs/RCA.md` including callee-first graph walk over affected set $\mathcal{S}_{\text{affected}}$, heuristic confidence formula, log-weight renormalization, evidence tiers, and caller-originated failure limitation.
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
  - Production guard in `backend/app/ingest/auth.py` strictly rejecting test API keys in production (`ENVIRONMENT == 'production'`).
- **Service Rollups, Dependency Graph & Read APIs (`Task 4 - Rollups & Graph`) [done]**:
  - **ARQ Worker Rollup**: Scheduled every minute, recomputes whole-minute discrete windows with late-span lookback into `service_metrics_1m` and `service_dependencies_windowed` `ReplacingMergeTree(updated_at)`. Verified completely idempotent (recomputing does not change counts).
  - **Dependency Join**: Matches SERVER span `parent_span_id` to CLIENT `span_id` on matching `org_id` and `trace_id` with bounded time constraints. Proven that tenants with colliding trace and span IDs never see each other's callers.
  - **Inferred Nodes**: Inferred uninstrumented dependencies (databases, caches, external APIs) from CLIENT spans using `multiIf` (supporting both legacy `db.system` and modern `db.system.name` semantic conventions). Verified `LEFT ANTI JOIN` prevents instrumented cross-service calls from generating redundant hostname edges.
  - **TelemetryQueryService & Reading Rules**: Reading rule documented and implemented: `FINAL` is used for narrow-window dashboard and topology queries (< 24h) for exact on-the-fly deduplication across parts; `argMax(..., updated_at)` is used for broad multi-day aggregations (>= 24h) to avoid part-merge overhead.
  - **Live Read APIs**: `GET /api/v1/services/topology` (declared before `/services/{id}`), `GET /api/v1/services`, `GET /api/v1/services/{id}`, and `GET /api/v1/overview/series`. All protected by session auth and strictly org-scoped.
  - **Real OTel Demo Edges**: Computed live edge `frontend -> productcatalogservice` (602,042 calls, 0 errors, 23.00 ms p95) in ClickHouse.
  - **Missing Client Span Trace**: Validated traces containing SERVER spans with orphan/missing CLIENT spans cleanly aggregate into service metrics with no phantom edges or crashes.
- **Authentication, Organizations, RBAC & Ingestion Keys (`Task 4 - Auth & RBAC`) [done]**:
  - **Argon2id & Secure Sessions**: Argon2id password hashing (`argon2-cffi`), server-side sessions stored in Redis fast-path cache (300s TTL) and PostgreSQL `sessions` table (token hashes only). httpOnly, Secure, SameSite=Lax session cookies.
  - **CSRF & Rate Limiting**: Double-submit CSRF token validation on all mutating requests. Login rate limit of 5 attempts per 15 minutes per (IP, email) returning HTTP 429 with `Retry-After: 900`, plus global per-email limiter. Trusted reverse proxy X-Forwarded-For resolution. Anti-enumeration guarantees on registration and password reset.
  - **Multi-Tenant RLS & RBAC**: Automated transaction-local `set_config('app.current_org_id', :id, true)` on all authenticated requests. Strict backend RBAC enforcing Owner-only permissions for org updates, invitations, and API keys. Pre-auth memberships resolved via `list_user_memberships` SECURITY DEFINER function.
  - **Endpoints**: Auth, Organizations, Members, Invites, API Keys, Onboarding endpoints.
- **Anomaly Detection & Fault-Injection Evaluation (`Task 6 Follow-Up`) [done]**:
  - **Schema Evolution (Migration 0003)**: Added `onset_bucket` (TIMESTAMP WITH TIME ZONE NOT NULL with NO default, ensuring intentional onset timestamps), `confirmed_at` (nullable), status check constraint `('pending', 'confirmed', 'active', 'resolved')`, and composite query indexes on `anomalies`.
  - **Time-to-Exhaustion (TTE) Memory Rule**: Replaced arbitrary $> 25\%$ cumulative growth with OLS linear regression against container limit ($L = 512\text{ MB}$, $\text{TTE} = \Delta / m \le 360\text{ min}$, $R^2 \ge 0.80$, $m \ge 0.5\text{ MB/min}$).
  - **Multi-Seed Synthetic Evaluation Harness (`tests/evaluation/eval_anomaly_harness.py` & `docs/evaluation/anomaly_results.md`)**:
    - Evaluated across 5 random seeds (`[42, 101, 777, 1337, 2026]`).
    - Explicit Gaussian noise model $\mathcal{N}(\mu, \sigma^2)$ on latency, error counts, and memory.
    - 180-bucket warm baseline plus **560 fault-free buckets** per seed for rigorous False Positive Rate measurement.
    - Detection latency measured from fault onset to confirmed alert, strictly accounting for **1.0 min discrete rollup lag + 1.0 min confirmation window = 2.0 min total latency**.
    - Measured metrics: Precision 100.0% (±0.0%), FPR 0.00% across all 2,800 negative buckets, Recall 90.0% for DB lock contention and cascading latency, 87.5% for crashing service.
  - **Live End-to-End Benchmark (`tests/evaluation/eval_live_demo.py` & `docs/evaluation/live_demo_results.md`)**:
    - Real containerized OpenTelemetry Demo service (`productcatalogservice`) running with **> 120 minutes continuous live warm uptime** (exceeding $\ge 60$ min requirement).
    - Added `flagd` service (`ghcr.io/open-feature/flagd:latest`) mounting `infra/flagd/demo.flagd.json` with verified flag specifications (`productCatalogFailure`, `productCatalogLockContention`).
    - Chaos fault injected live via flagd: `productCatalogFailure` toggled to `on`, resulting in 100% gRPC failure (`Code: Internal`, message `Error: ProductCatalogService Fail Feature Flag Enabled`) and live ClickHouse error spans.
    - Fault-free recovery gap demonstrated instant recovery (0% error rate).
    - ClickHouse discrete 1-minute rollups captured error rate spikes of 22.2% and 10.0% in `service_metrics_1m`.
  - **Test Suite Warning Elimination**: Refactored httpx cookie arguments to standard RFC 6265 `Cookie` headers in `tests/test_auth_rbac_and_tenancy.py` and `tests/test_service_rollups_and_topology.py`, completely eliminating all 34 deprecation warnings.
## In progress
- **Root Cause Analysis (RCA v1) Engine & Incident Management (`Task 7`) [partially complete, evaluation verified, alerts pending]**:
  - **Data Hygiene & Tenant Isolation**: Dedicated synthetic tenant (`ffffffff-ffff-ffff-ffff-ffffffffffff`); dev org (`00000000-0000-0000-0000-000000000001`) strictly purged of synthetic test fixtures across PostgreSQL and ClickHouse.
  - **Container Hardening & Vulnerability Scan**: All images pinned to immutable digest tags (zero `:latest`). Full `make audit` passing with pinned `aquasec/trivy:0.60.0` container scanning raw output saved to `docs/security/image_scan_results.txt`.
  - **Feature Flag Provenance**: Verified against upstream OpenTelemetry Demo (`src/flagd/demo.flagd.json`). Flag names verified: `productCatalogFailure`, `productCatalogLockContention`, `loadGeneratorFloodHomepage`, `emailMemoryLeak`.
  - **ClickHouse Demo Logs Pipeline**: Filelog parser stem fallback resolves `productcatalogservice.log` to `productcatalogservice`. Verified real records in `otel_logs` (148,000+ for `loadgenerator`, 6 for `productcatalogservice`).
  - **Live Steady-State False Positive Rate**: 0.00 anomalies/hr and 0.00 incidents/hr across 2+ hours with active background load generator and 0 faults.
  - **Reconciled Heuristic Confidence**: Stored inputs $(C_{\text{topo}}=1.0, C_{\text{temp}}=1.0, C_{\text{dev}}=0.7692)$ for $M_i=8.5$ with renormalized weights $(0.4667, 0.3333, 0.2000)$ reproduce exact final score $C = 0.9538$.
  - **External Traffic Surge Rule**: Top candidate with in-degree 0 and throughput surge is labeled `"external traffic surge"` and confidence capped $< 0.65$. Unit test in `tests/test_rca_engine.py`.
  - **Live Cascade Fault Injection Benchmark (9 Runs across 3 Faults)**:
    - MicroInsight Top-1 Accuracy: **100.0% (9/9)**; Top-3 Accuracy: **100.0% (9/9)**.
    - Baseline 1 (Highest Errors): 33.3% (3/9).
    - Baseline 2 (Earliest Onset): 77.8% (7/9).
    - **Victim-First Cascades (Runs 2 & 5)**: Earliest-onset fails 100% of the time (0/2), falsely blaming upstream victim gateway (`frontend`). MicroInsight callee-first topology wins 100% (2/2).
  - **Live Memory Leak Evaluation (TTE OLS Rule)**: Evaluated against container limit ($512\text{ MB}$) with $R^2 = 0.9986$ and slope 1.2544 MB/min, alerting at TTE = 283.2 min ($\le 360$ min threshold).
  - **Unit Test Suite & Mutations**: 12/12 tests in `tests/test_rca_engine.py` pass in 0.93s with 0 warnings. Verified explicit mutation failures (earliest onset only mutation fails; $C_*=1.0$ mutation fails).
  - Pending: Task 7 incident notification destinations (email/Slack alert dispatch).

## Pending (MVP order)
7. Incidents + email/Slack alerts
8. Pages: Overview, Service Topology, Incident/RCA, Onboarding, Logs, Traces, Metrics

## Deferred (post-MVP)
Billing, Terraform/AWS, Kubernetes, admin dashboard, OAuth, audit logs UI, Isolation Forest, landing and pricing pages, advanced RBAC

## Known bugs
- (none yet)

## Technical debt
- **ARQ Redis Dependency Constraint**: `arq==0.28.0` requires `redis[hiredis]<6,>=4.2.0` (proven via package metadata requirements). Python `redis` is pinned to `5.3.1` until ARQ adds support for redis-py 8.x/6.x.

## Evaluation results (real numbers only)
- Anomaly detection precision / recall / detection latency:
  - Overall Precision: 100.0%
  - Overall Recall: 69.1%
  - Overall False Positive Rate (FPR): 0.0%
  - Detection Latency: 1.0 min (instantaneous faults: lock contention, crashing service, cascading latency), 17.0 min (gradual monotonic memory leak)
- RCA accuracy on synthetic scenarios (5 Scenarios, dedicated synthetic tenant):
  - Top-1 Accuracy: 100.0% (4/4 conclusive)
  - Top-3 Accuracy: 100.0% (4/4 conclusive)
  - Abstention Precision: 100.0% (1/1 on ambiguous topology)
  - Baseline 1 (Highest Errors): 25.0% (1/4)
  - Baseline 2 (Earliest Onset): 50.0% (2/4)
- RCA accuracy on live injected cascades (9 Runs across 3 Faults against live containers):
  - Top-1 Accuracy: 100.0% (9/9)
  - Top-3 Accuracy: 100.0% (9/9)
  - Baseline 1 (Highest Errors): 33.3% (3/9)
  - Baseline 2 (Earliest Onset): 77.8% (7/9)
  - Victim-First Cascade Accuracy: MicroInsight 100.0% (2/2) vs. Earliest-Onset 0.0% (0/2)
- Live steady-state false positive rate (2+ hours, active load generator, 0 faults):
  - Anomalies Opened: 0.00 / hour
  - Incidents Opened: 0.00 / hour
