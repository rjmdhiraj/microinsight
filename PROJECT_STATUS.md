# Project Status

**Current stage:** Stage 1 (MVP)
**Last updated:** 2026-11-18 (Architecture document completed)

## Completed (implemented AND tested)
- **Architecture Specification (`docs/ARCHITECTURE.md`)**:
  - Looked up verified current stable versions from official registries (pip, npm, Docker Hub); resolved all package versions into single unambiguous pins (Python 3.12, Node.js 22.14.0, Next.js 15.2.0, React 19.3.1, Tailwind 4.3.5, SQLAlchemy 2.0.38, ClickHouse 24.8 LTS, Redis 7.4.12-alpine).
  - Specified OTLP/HTTP ingest gateway with API key validation (300s Redis TTL), bounded in-memory ring buffer (5,000 items / 64MB / 2s flush with documented $\le 2\text{s}$ loss window), 20MB decompressed size cap (anti-zip-bomb), redact-before-truncate policy (Luhn PAN validation, `db.statement` query parameterization, secrets scrubbing), and server-side `org_id` stamping. MVP is HTTP only.
  - Specified ClickHouse isolation and roles (`microinsight_ingest`, `microinsight_app`, `microinsight_worker`, `microinsight_admin`), `service_metrics_1m` rollup table, and edge-level anomaly detection for inferred nodes.
  - Formulated PostgreSQL RLS with full ER diagram, explicit table classification (tenant-scoped vs. exempt), `FORCE ROW LEVEL SECURITY`, non-login function owner role (`microinsight_secdef_owner` with `BYPASSRLS`), `SECURITY DEFINER` functions with `search_path = public, pg_temp` (`lookup_api_key_org`, `enumerate_active_orgs`, `accept_invitation` with row lock and email match, `list_user_memberships`), unique constraints, and transaction-scoped `SELECT set_config('app.current_org_id', ..., true)`.
  - Redesigned dependency aggregation as an idempotent 1-minute scheduled windowed job into `ReplacingMergeTree(updated_at)`: joined spans on `org_id` and bounded both sides by time, inferred DB/cache/peer nodes using `multiIf` supporting legacy and current OTel semconv, used `SimpleAggregateFunction` for counts, and used correct `quantilesTDigest` state/merge syntax.
  - Standardized anomaly baseline: 1-minute discrete buckets, trailing 24h window (excluding current bucket and confirmed incidents), directional one-sided tests, per-metric epsilon ($\epsilon$), volume and magnitude gates loaded from `anomaly_settings`, corrected 180-bucket math (3 hours), cold-start heuristics, and OLS linear regression for memory leaks.
  - Formalized RCA v1: mathematically defined the affected set $\mathcal{S}_{\text{affected}}$, root cause as the deepest anomalous callee that became anomalous first ($t_{\text{onset}}$), stated confidence as an explainable heuristic score, renormalized weights when error logs are absent, and documented caller-to-callee failure propagation limitation with client 4xx/volume mitigations.
  - Retained full API endpoint catalog, repository tree, architectural assumptions, capacity targets, and risk mitigations.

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
