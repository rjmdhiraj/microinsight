# Project Status

**Current stage:** Stage 1 (MVP)
**Last updated:** 2026-11-18 (Architecture document completed)

## Completed (implemented AND tested)
- **Architecture Specification (`docs/ARCHITECTURE.md`)**:
  - Defined system overview and non-negotiable core principles.
  - Specified OTLP/HTTP ingest gateway with API key validation (Redis token bucket) and server-side `org_id` stamping (overwriting client attributes). MVP is HTTP only.
  - Specified ClickHouse tenant isolation with dedicated `TelemetryQueryService`, parameterization without raw SQL in handlers, read-only query user, and cross-tenant tests.
  - Fixed PostgreSQL RLS with `FORCE ROW LEVEL SECURITY`, `org_id` on all tenant tables (including `incident_evidence`), non-owner runtime role (`microinsight_app`), and explicit session context handling for pre-auth lookups and background workers.
  - Redesigned dependency aggregation as a scheduled windowed job using quantile states (`quantilesExactWeightedState`), deriving request volume/errors/latency from spans, and reserving metrics exclusively for system resources (CPU, memory).
  - Standardized anomaly baseline on trailing 24h window, Median/MAD formulation, minimum samples ($N_{\text{min}}=36$), consecutive-cycle confirmation ($K=2$), 1-minute evaluation interval, with seasonality deferred post-MVP.
  - Formulated Caller/Callee terminology, defined root cause as the deepest anomalous callee that became anomalous first, and provided complete mathematical confidence score formula with explicit inputs.
  - Documented server-side sessions, complete API endpoint catalog, full repository structure, architectural assumptions, and risk mitigations.
  - Added missing database tables: `invitations`, `tokens`, `sessions`, `incident_events`, `incident_anomalies`, `alert_policies`, and assigned user references.
  - Selected and pinned ARQ as the async task queue, pinned verified stable versions, and marked unbenchmarked figures as `(expected; unverified until benchmarked)`.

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
