# Project Status

**Current stage:** Stage 1 (MVP)
**Last updated:** 2026-11-20 (Task 3 Telemetry Ingest Gateway)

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
  - **OTLP Endpoints**: Implemented `POST /v1/traces`, `POST /v1/logs`, and `POST /v1/metrics` handling OTLP/HTTP Protobuf payloads with gzip / identity content encodings.
  - **Authentication & Server-Side Org Stamping**:
    - Authenticates requests via `x-microinsight-api-key` header with SHA-256 hash lookup through PostgreSQL `SECURITY DEFINER` function `lookup_api_key`.
    - 300s Redis cache (`apikey:{key_hash}`) with immediate purge helper upon key revocation.
    - Strict server-side `org_id` stamping: any client-supplied `org_id` in resource/span attributes is completely ignored and overwritten.
  - **Payload Protection & Redaction Engine**:
    - Enforced 5 MB compressed payload cap and 20 MB streaming decompressed cap (HTTP 413 against zip-bombs).
    - Sliding window per-key rate limiting (HTTP 429 with `Retry-After: 5`).
    - Sensitive data redaction executed strictly *before* truncation:
      - Issuer-prefixed Luhn PAN validation (Visa `^4`, Mastercard `^5[1-5]|^2[2-7]`, Amex `^3[47]`, Discover `^6(?:011|5)`) redacting only real credit cards.
      - Preserves 13-digit ms and 19-digit ns Unix timestamps without false-positive redaction.
      - Sensitive key-name scrubbing (tokens, auth, secrets, passwords).
      - URL query parameter scrubbing (preserving path, masking query values).
      - `db.statement` scrubbing (replacing string and number literals with `?`).
      - Attribute cap: maximum 32 entries, truncated to max 512 bytes per value.
  - **Bounded Ring Buffer & Ingestion Backpressure**:
    - Dual-limit in-memory buffer (5,000 items, 64 MB cap, 2s periodic background flush).
    - Bulk HTTP write to ClickHouse `microinsight_telemetry` tables authenticated as `microinsight_ingest`.
    - Explicit backpressure: rejects with HTTP 429 and `Retry-After: 5` when capacity is exhausted; never drops data silently.
  - **End-to-End Collector & Demo App Integration**:
    - Integrated `otel-collector` (`otel/opentelemetry-collector-contrib:0.165.0`) and OpenTelemetry Demo app (`ghcr.io/open-telemetry/demo:latest-productcatalogservice`).
    - Demo app streams live runtime telemetry through the collector to the gateway with `TEST_INGEST_API_KEY`, stamped and written to ClickHouse.
  - **Automated Test Suite**:
    - 18/18 tests passing in pinned Python 3.12.16 container (`make test`), covering: 401 unauthorized (missing/invalid key), cross-tenant stamping isolation, oversized payload rejection (413), zip-bomb rejection (413), per-key rate limit (429), buffer exhaustion backpressure (429), redaction & timestamp preservation, and end-to-end ClickHouse row arrival.

## In progress
- (none yet)

## Pending (MVP order)
1. Auth, organizations, invites, Owner/Member roles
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
