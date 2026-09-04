# Project Status

**Current stage:** Stage 1 (MVP)
**Last updated:** 2026-11-18 (Architecture document completed)

## Completed (implemented AND tested)
- **Architecture Specification (`docs/ARCHITECTURE.md`)**:
  - Looked up verified current stable versions from official registries (pip, npm, Docker Hub); re-evaluated Tailwind v4 CSS-first `@theme` integration with current shadcn/ui.
  - Specified OTLP/HTTP ingest gateway with API key validation, buffered in-memory ring buffer (documented $\le 2\text{s}$ / 5,000-item loss window), 20MB decompressed size cap (anti-zip-bomb), sensitive data regex redaction, and server-side `org_id` stamping. MVP is HTTP only.
  - Specified ClickHouse tenant isolation with dedicated `TelemetryQueryService`, parameterized queries without raw SQL in handlers, role-based accounts (`microinsight_ingest`, `microinsight_app`), and automated cross-tenant tests.
  - Formulated PostgreSQL RLS with explicit table classification (tenant-scoped vs. exempt), `FORCE ROW LEVEL SECURITY`, non-owner runtime role (`microinsight_app`), `SECURITY DEFINER` functions (`lookup_api_key_org`, `accept_invitation`, `enumerate_active_orgs`), and transaction-scoped `SELECT set_config('app.current_org_id', ..., true)`.
  - Redesigned dependency aggregation as a 1-minute scheduled windowed job: derived caller/callee from `SERVER.parent_span_id = CLIENT.span_id` within traces, restored DB/cache node inference from `db.system` / peer attributes, used `SimpleAggregateFunction` for counts, added 2-minute late-span lookback, and used lightweight `quantileTDigest`.
  - Standardized anomaly baseline: 1-minute discrete evaluation buckets, trailing 24h window (excluding active incident periods), Median/MAD formulation, volume and magnitude gates, OLS linear regression trend rule for memory leaks, and cold-start fallback.
  - Articulated Caller/Callee terminology, defined root cause as the deepest anomalous callee that became anomalous first, set detection latency target (90–180s), and formulated confidence score with bucket-based temporal units ($C_{\text{temp}}$). Documented caller-to-callee failure propagation limitation and mitigation.
  - Defined server-side sessions (Redis fast path + PostgreSQL durable store), CSRF Double Submit Cookie, and login rate limiting (5 attempts / 15 min).
  - Added complete API endpoint catalog including `/overview/series`, alert policies CRUD, anomaly settings, manual service registration, and onboarding ingestion checks.
  - Documented complete repository layout, assumptions, risk mitigation matrix, and capacity targets. All unbenchmarked numbers labeled as expected.

## In progress
- (none yet)

## Pending (MVP order)
1. Repo scaffold + docker-compose + health checks
2. Auth, organizations, invites, Owner/Member roles
3. Tenant isolation (org scoping + Postgres RLS) with cross-tenant tests
4. OTel ingestion with per-org API keys, validation, rate limits, bounded buffers
5. Service dependency graph from traces
6. Anomaly detection (rolling baseline + z-score) with fault-injection evaluation
7. RCA v1 with documented confidence formula (docs/RCA.md)
8. Incidents + email/Slack alerts
9. UI foundation (tokens, app shell, Cmd+K)
10. Pages: Overview, Service Topology, Incident/RCA, Onboarding, Logs, Traces, Metrics

## Deferred (post-MVP)
Billing, Terraform/AWS, Kubernetes, admin dashboard, OAuth, audit logs UI, Isolation Forest, landing and pricing pages, advanced RBAC

## Known bugs
- (none yet)

## Technical debt
- (none yet)

## Evaluation results (real numbers only)
- Anomaly detection precision / recall / detection latency: not yet measured
- RCA top-1 accuracy on injected faults: not yet measured
