# MicroInsight: Product & Engineering Brief (MVP)

## 1. What we are building
MicroInsight is a multi-tenant SaaS observability platform whose differentiator is
**explainable, dependency-aware root cause analysis (RCA)**.

Tagline: "Understand what's breaking. Discover why. Fix it faster."

It ingests OpenTelemetry logs, metrics and traces, builds a service dependency graph,
detects anomalies, and explains the probable root cause with evidence.

**Target customer:** small engineering teams (5-30 engineers) running roughly 5-30
microservices, without a dedicated SRE team.

**Core promise:** reduce time-to-root-cause during incidents.

Everything other than RCA quality should stay as thin as possible. Prefer open-source
components over custom builds. Do not build "another dashboard."

## 2. MVP scope (build only this)
1. Auth: register, login, email verification, password reset, secure sessions, logout.
2. Organizations: create, invite members, roles Owner and Member.
3. Strict tenant isolation: org-scoped queries, authorization middleware, Postgres RLS.
4. Service registry: services discovered from telemetry, plus manual registration.
5. Telemetry ingestion via the standard OpenTelemetry Collector (OTLP). No custom agents.
   - Per-org API keys, payload validation, size limits, rate limits, retries.
   - Bounded buffers and backpressure. Memory must never grow unbounded during spikes.
   - Treat all telemetry as untrusted input. Limit label/attribute cardinality.
6. Storage: PostgreSQL for application data. For telemetry, choose ONE approach in
   ARCHITECTURE.md and justify it (ClickHouse, or Loki/Tempo/Prometheus). Do not mix more than needed.
7. Service dependency graph generated from traces (nodes, directed edges, request count,
   error rate, p95 latency).
8. Anomaly detection v1: rolling baselines and z-score on latency, error rate, request rate,
   CPU, memory. Rule-based fallback when history is insufficient. Configurable sensitivity.
9. RCA v1 (see section 4).
10. Incidents: auto-create from anomalies, dedup/grouping, timeline, acknowledge, resolve,
    reopen, assignment.
11. Notifications: email and Slack webhook, behind an interface so they can be mocked.
12. Small UI (see docs/DESIGN.md): Overview, Service Topology, Incident/RCA, Onboarding,
    Logs, Traces, Metrics.

## 3. Deferred (do NOT build yet)
Billing and payments, Terraform/AWS infra, Kubernetes, admin dashboard, OAuth,
audit-log UI, Isolation Forest and ML model versioning, landing/pricing pages,
advanced RBAC (Admin/Engineer/Viewer), multiple workspaces, long-term object storage exports.

Design the data model so these can be added later without rewrites (for example, a
`role` column that can grow, an `org_id` on every table).

## 4. RCA requirements (the key feature)
When an anomaly fires:
1. Identify the affected service and when the anomaly started.
2. Pull related metrics, logs and trace IDs from stored data for that time window.
3. Walk the dependency graph callee-first. Find the deepest anomalous callee that became anomalous first.
4. Identify downstream affected services.
5. Rank candidate root causes.
6. Produce a diagnosis containing:
   - Incident summary and affected service
   - **Observed facts** (directly from data)
   - **Correlated evidence** (time/service correlation)
   - **Inferred hypothesis** (clearly labeled as inference)
   - Supporting log lines, metric deviations and trace IDs (real, retrievable)
   - Affected downstream services
   - Confidence score with a documented formula in `docs/RCA.md`
   - Recommended investigation steps and suggested remediation
7. If evidence is weak, output "Further investigation required." Never invent evidence.
8. Never present correlation as proven causation.

## 5. Evaluation (no unmeasured claims)
- Build a fault-injection harness against the OpenTelemetry demo app (slow database,
  crashing service, latency injection, error-rate spike).
- Report real precision, recall, false-positive rate and detection latency for anomaly detection.
- Report RCA top-1 and top-3 accuracy on injected faults.
- Record results in `PROJECT_STATUS.md`. Never claim accuracy without these numbers.

## 6. Security requirements (MVP)
- Passwords hashed with argon2 or bcrypt. Secure, httpOnly session cookies or short-lived JWTs with rotation.
- Backend authorization on every endpoint. Resource IDs always checked against the caller's org.
- Postgres RLS as defense in depth.
- Input validation with Pydantic. Parameterized queries only.
- API rate limiting. CSRF protection where cookies are used. XSS-safe rendering of log content.
- Secrets only from environment. `.env.example` maintained. No secrets in git.
- Tests that attempt: auth bypass, cross-tenant reads/writes via ID tampering, injection,
  oversized payloads, rate-limit evasion.

## 7. Testing standards
- Unit tests for business logic. Integration tests for DB, API and ingestion.
- Mandatory cross-tenant access tests.
- Anomaly and RCA tests using known injected faults and normal-operation data.
- `make test` runs everything. CI (GitHub Actions) runs it on every push once the scaffold exists.

## 8. Definition of done for MVP
- A user can register, create an org, and connect the demo app via OTel.
- Traces, metrics and logs are stored and explorable.
- Service graph renders from real data.
- Injected faults produce anomalies and an incident.
- The incident shows an evidence-backed RCA with a documented confidence score.
- Email/Slack notifications work (or are mocked behind a documented interface).
- Tenant isolation is verified by automated tests.
- Measured evaluation numbers are recorded.
- README explains setup in under 10 minutes with `make up`.

## 9. Engineering rules
1. No fake production implementations. No silent error swallowing.
2. No hardcoded credentials. No bypassing backend authorization.
3. No fabricated metrics, logs or diagnoses.
4. No unnecessary dependencies. No premature infrastructure (modular monolith first).
5. Clean architecture, readable and testable code, small modules.
6. If a requirement is ambiguous, state the assumption before implementing.
7. If a credential or service is unavailable, build an interface, mock it, and document what is needed.
