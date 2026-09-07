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
