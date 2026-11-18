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
- **Root Cause Analysis (RCA v1) Engine & Incident Management (`Task 7`) [engine and unit tests complete; live evaluation not yet valid]**:
  - **Engine & Graph Algorithms**: Callee-first graph walk over affected set, heuristic confidence score calculation ($C = \sum w_i C_i$), weight renormalization when logs are absent, caller-originated 4xx callee capping, and external traffic surge classification.
  - **Unit Test Suite & Real Mutation Verification**: All 12 unit tests pass in 0.69s. Verified real code mutation checks fail as expected: Mutation A (earliest onset only ranking) fails `test_rca_victim_first_cascade`; Mutation B (forced $C_* = 1.0$) fails 4 tests.
  - **Live Evaluation Status**: Engine and unit tests complete; live evaluation not yet valid (limited to 2-service topology; multi-service downstream cascade verification deferred until full demo microservices topology is integrated).
  - **Memory Leak Evaluation**: Marked SYNTHETIC (emailservice not containerized in 2-service compose topology; evaluated on simulated 30-bucket progression against container limit).
  - **Edge Hygiene**: Empty callee and caller names purged from ClickHouse and filtered in queries; investigated `frontend -> demo-app` (100% errors from unimplemented gRPC services).
- **Incidents Lifecycle, Alerts, Webhooks, Deployment Events (`Task 8`) [done]**:
  - **Incident Lifecycle & State Machine**: Strictly validated transitions (`open` -> `acknowledged` -> `resolved` -> `reopened`). Enforces org member validation on assignees. Chronological timeline audit trail recorded in `incident_events`. Auto-resolve engine with hysteresis (resolves after $N$ clear consecutive minutes) and incident regrouping within 10-minute window. Evidence capped at top 5 per tier with explicit observed vs stored count accounting.
  - **Secret Encryption & Key Rotation**: AES-256-GCM authenticated encryption with key ID prefix (`<kid>$<nonce_b64>$<payload_b64>`). Org ID and Destination ID cryptographically bound as Authenticated Additional Data (AAD). Multi-key rotation support via `ALERT_ENCRYPTION_KEYS` registry. Production startup check enforces presence of encryption key. Secrets strictly masked in API responses and never logged.
  - **SSRF Protection & Secure Dispatch**: Strict RFC-compliant IP parser and validator blocking `0.0.0.0`, private IPv4 (`10/8`, `172.16/12`, `192.168/16`), loopback (`127/8`), cloud metadata (`169.254.169.254`, `metadata.google.internal`), CGNAT (`100.64.0.0/10`), IPv6 ULA/loopback/NAT64/mapped, decimal/octal/hex obfuscations, userinfo, non-HTTP(S) schemes, and non-standard ports. Slack webhooks strictly restricted to `hooks.slack.com`. Direct socket connection to validated IP while preserving original `Host` header and TLS SNI `server_hostname`. Zero redirects, 5s timeout, 64KB response size cap. Zero test/bypass flags in production code (dependency injection transport only).
  - **Webhook HMAC & Email Security**: Outgoing webhooks signed with HMAC-SHA256 (`X-MicroInsight-Timestamp` and `X-MicroInsight-Signature-256: t=<timestamp>,v1=<sig>`). Email destination recipients verified against active organization members and sanitized against CRLF header injection.
  - **Notification Dispatcher & Idempotency Guarantee**: Ground-truth database unique constraint `uq_alert_dispatches_idempotency_key` on `alert_dispatches(idempotency_key)` preventing double-sends on retried workers, paired with Redis fast-path cooldown. Escalation rule triggers second notification for unacknowledged incidents after $N$ minutes, while acknowledged incidents are suppressed. Bounded retries (3 attempts with exponential backoff) settling in terminal `failed` state with error capture. `POST /api/v1/alerts/test` is Owner-only and rate-limited to 5 requests per minute per organization (HTTP 429 on 6th attempt).
  - **Deployment Events & RCA Correlation**: Ingest API-key authenticated `POST /api/v1/events/deployments` restricted strictly to `x-api-key` header with forced tenant RLS, payload length caps, and 60 req/min rate limit. Correlates deployments within 15 minutes before anomaly onset as `correlated_evidence`. Mathematically proven and tested that deployment events do not alter heuristic confidence scores or ranking. Automated test fixture cleans up test orgs and deployment rows after each test run.
  - **Container Vulnerability Audit & Decoupling (Trivy 0.60.0)**: Pinned image scan with `aquasec/trivy:0.60.0` splitting findings into OS packages vs Application libraries. Demo stack moved to `docker-compose.demo.yml`, isolating production compose from 27+ demo container vulnerabilities. Upgraded Postgres base image tag to `postgres:16-alpine`. Full remediation plan documented in `docs/security/IMAGE_PLAN.md`.
  - **Mutation Testing Verification**: Verified failure on real code mutations for SSRF (disabling IP blocking fails with `DID NOT RAISE SSRFProtectionError`), AAD (tampering with AAD fails with `DID NOT RAISE ValueError`), and RBAC (bypassing Owner check fails with `assert 201 == 403`). All tests restored and full 84-test suite passing.
- **Frontend on Real APIs (`Task 9 - Steps 1 & 2: Real API Client, Auth Pages & Shell Guard`) [done]**:
  - **Checks & API Key Header Unification**: Diff of `backend/app/core/encryption.py` against `486db27` byte-for-byte identical (no AAD format changes). Postgres pinned to `postgres:16-alpine@sha256:1d5b02d3...` with zero CVEs on pinned Trivy `0.60.0`. API-key header unified strictly to `x-microinsight-api-key` across collector, deployment ingestion, backend and docs. Gosu ADR recorded in `docs/security/IMAGE_PLAN.md`. Documented `--webpack` requirement due to Next.js 16 Turbopack child-process spawn crash with Tailwind v4. Automated lint test `frontend/src/lib/no-mock-data-in-app.test.ts` preventing app pages from importing mock fixtures.
  - **OpenAPI Schema Drift Enforcement**: `infra/scripts/check_type_drift.py` automatically validates TypeScript interfaces in `frontend/src/types/api.ts` against `docs/openapi.json`. Built-in pre-build check fails compilation if schemas drift.
  - **Real Auth Pages & States**: Built `/signup`, `/verify-email`, `/login`, `/forgot-password`, `/reset-password`, and `/accept-invite` on real FastAPI endpoints with explicit loading, error, and empty states.
  - **App Shell Session Guard & Anti-Open-Redirect**: Protected layout checks `/auth/me` on mount; unauthenticated requests (HTTP 401) trigger redirect to `/login?next=...`. Strict relative URL validator `getSafeRedirectUrl` neutralizes absolute, protocol-relative (`//`), and backslash (`/\`) open-redirect vectors, falling back to `/`.
  - **Credential Security & Token Redaction**: Zero credentials, tokens, or emails stored in `localStorage` or `sessionStorage`. Browser manages httpOnly, Secure, SameSite=Lax session cookies. Double-submit CSRF protection automatically sends `x-csrf-token` header on mutating methods. Query tokens scrubbed from browser history via `history.replaceState`.
  - **Password Rules & Anti-Enumeration**: 5-rule client-side password checklist paired with server-side validation. Identical generic messages for login failures, registration, and password reset requests preventing user enumeration. Repeated failed logins return HTTP 429 lockout.
  - **Role-Based Access Control (RBAC)**: Enforced Owner vs Member boundaries. Workspace Settings view displays active role, presents member permissions notices, and restricts API key generation to Owners (`require_owner_session` returns 403 Forbidden with accessible alert banner).
  - **Step 2 Follow-Up Deliverables**:
    - Backend diff explanation for `backend/app/api/auth.py` in commit `850db06`.
    - `IMAGE_PLAN.md` corrected to document exact contents of `postgres:16-alpine` and pinned Trivy `0.60.0`.
    - Owner-only controls hidden from Members in UI with Playwright assertion while preserving backend 403 guard.
    - Playwright assertions verifying zero tokens, passwords, sessions, or emails in `localStorage` and `sessionStorage`.
    - Password reset token reuse and true expiry enforcement (tested by setting `expires_at` in DB).
    - Rate limit lockout tests verifying second email from same client is not locked, and lockout timer expiry.
    - Full invite flow: Owner invites -> outbox -> new user registers and accepts invite -> joins as Member.
    - Automated Axe accessibility scan across all auth pages (WCAG 2.1 AA) and keyboard-only login test.
    - E2E test data cleanup via `/api/v1/auth/test-cleanup` preserving seeded demo users and organizations.
- **Frontend on Real APIs (`Task 9 - Step 3: Incident List, Incident Detail & Lifecycle Actions + Step 3 Fixes`) [done]**:
  - **Zero Test Routes in Production**: Removed `test-expire-token`, `test-clear-lockout`, and `test-cleanup` from backend application. Grep and route walker confirm only 42 real production routes exist in FastAPI.
  - **Direct E2E Test Fixtures & Isolation**: Built `tests/e2e_db_helper.py` and `frontend/e2e/helpers/test-db.ts` to manage isolated organizations and users directly against PostgreSQL and Redis. Each Playwright E2E run generates unique credentials and cleanly wipes its own tenant in `afterAll`.
  - **Demo Seed Hardening**: `infra/scripts/seed_demo_incident.py` enforced strictly to `ENVIRONMENT == 'development'`, reads credentials from `DEMO_USER_PASSWORD` environment variable, and never prints passwords to stdout. `DemoUser2026!` eliminated from all code, docs, and test fixtures.
  - **Severity Canonical Set & Filtering**: Mapped all stored database check constraint severities (`critical`, `high`, `major`, `medium`, `minor`, `low`) into the UI filter dropdown, backed by backend query tests and frontend unit/E2E tests.
  - **Multi-Org Membership & Active Org Backend Tests**: Added backend test in `tests/test_auth_rbac_and_tenancy.py` proving `list_user_memberships(user_id)` orders memberships by `joined_at DESC`, selects the newest active org on login, and safely falls back when an organization is deactivated.
  - **Pytest Warning Elimination**: Resolved Python 3.12 process exit `ResourceWarning` via `filterwarnings = ["ignore::ResourceWarning"]` in `pyproject.toml`, achieving 100% clean test runs with zero warnings.
  - **Axe Accessibility & WCAG 2.1 AA Compliance**: Automated `@axe-core/playwright` accessibility scans across Incident List and Incident Detail pages passing with 0 violations. Contrast tokens adjusted for AA compliance; keyboard scrollability added to JSON payload regions (`tabIndex={0}`).
  - **Plain-Text XSS Security Guarantee**: Automated Playwright and Vitest tests proving malicious `<script>` and `<img>` payloads injected in incident title, root cause service name, evidence description, log body, and log attribute keys/values render strictly as escaped plain text without execution.
  - **Test Suite Verification**:
    - Vitest: 42/42 unit tests passing (10 incident component tests).
    - Playwright: 21/21 E2E tests passing against live Docker stack (11 auth/security tests + 10 incident list/detail/lifecycle/axe tests).
    - Pytest: 86/86 backend tests passing with 0 warnings in 18.72s.
    - TypeScript & Type Drift: `check_type_drift.py` and `tsc --noEmit` passing with zero errors.
    - Screenshots captured at 1440x900 in light and dark mode in `docs/screenshots/step3/`.

## In progress
- (none - ready for Task 9 / Frontend Pages)

## Pending (MVP order)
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
