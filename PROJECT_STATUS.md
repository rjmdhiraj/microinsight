# Project Status

**Current stage:** Stage 1 (MVP)
**Last updated:** 2026-11-18 (Architecture document completed)

## Completed (implemented AND tested)
- **Architecture Specification (`docs/ARCHITECTURE.md`)**:
  - Defined system overview and non-negotiable core principles.
  - Formulated full end-to-end architecture with Mermaid diagrams.
  - Justified unified telemetry storage decision (ClickHouse over Loki/Tempo/Prometheus) with DDL schemas for logs, spans, metrics, and dependency aggregations.
  - Specified PostgreSQL multi-tenant schema with Row-Level Security (RLS) policies.
  - Documented ingestion backpressure, memory limiters, and rate limiting.
  - Defined service dependency graph derivation from traces.
  - Specified statistical anomaly detection (rolling baseline + Z-score) with rule-based fallback.
  - Detailed RCA v1 diagnostic framework, evidence tiers (Observed, Correlated, Inferred), and confidence formula.
  - Outlined mockable notification interface (Slack/Email) and fault-injection evaluation harness.
  - Configured project baseline with `.gitignore` and `.env.example`.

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
