# MicroInsight: Architecture & Technical Specification (MVP)

## 1. System Overview & Core Principles

MicroInsight is a multi-tenant observability and root-cause analysis (RCA) platform designed for small engineering teams (5–30 engineers) running 5–30 microservices without a dedicated SRE team.

### Core Promise
Reduce time-to-root-cause during incidents by ingesting standard OpenTelemetry data, constructing real-time service dependency graphs, detecting statistical anomalies, and synthesizing evidence-backed, explainable diagnoses.

### Key Architectural Principles
1. **Explainable Heuristic RCA Over Black-Box AI**: Every hypothesis must be linked to concrete, retrievable telemetry (traces, error logs, metric deviations). In MVP v1, the diagnosis and ranking mechanism is an **explainable heuristic inference engine** (not an LLM or opaque machine learning model). The confidence score is a deterministic heuristic ranking metric, not a Bayesian posterior probability. Correlation is never presented as proven causation. When evidence is insufficient, state *"Further investigation required"*.
2. **Unified Telemetry Storage (ClickHouse)**: A single analytical engine stores logs, spans, and resource metrics, avoiding the operational complexity of managing separate engines (Loki, Tempo, Prometheus).
3. **Defense-in-Depth Multi-Tenancy**: Tenant isolation is enforced at the ingest gateway (server-side `org_id` stamping), the query service (strict parameterization with no raw SQL in handlers), and the database (PostgreSQL `FORCE ROW LEVEL SECURITY`).
4. **Untrusted Telemetry & Backpressure**: All incoming telemetry payloads are bounded, validated, rate-limited, and buffered. Traffic spikes are throttled with HTTP 429 backpressure to guarantee bounded memory.
5. **Data Honesty**: No fabricated demo data. Any synthetic or mock data is explicitly labeled "Sample data" in both code and UI.

---

## 2. High-Level Architecture Diagram

```mermaid
flowchart TD
    subgraph ClientApplications["Client Microservices (Standard OTel SDK)"]
        S1["Service A (Frontend / Ingress)"]
        S2["Service B (API Gateway)"]
        S3["Service C (Auth / Users)"]
        S4["Service D (Database / Cache)"]
    end

    subgraph IngestTier["Ingest Gateway (FastAPI - HTTP Only)"]
        IngestGW["OTLP/HTTP Ingest Gateway\n(/v1/traces, /v1/metrics, /v1/logs)"]
        KeyValidator["API Key Validator & Rate Limiter\n(Redis Token Bucket + 300s TTL Cache)"]
        Redactor["Sensitive Data Redactor\n(Luhn PAN check, db.statement param sanitization, secrets)"]
        Truncator["Payload Truncator & Org Stamper\n(Redact-before-truncate, stamps server-side org_id)"]
        RingBuffer["Bounded In-Memory Ring Buffer\n(Cap: 5,000 items OR 64MB OR 2s flush)"]
    end

    subgraph StorageTier["Storage Tier"]
        PG[("PostgreSQL 16.16-Alpine\n(App Data, Orgs, Users, Sessions,\nIncidents, FORCE RLS Enabled)")]
        CH[("ClickHouse 24.8-LTS\n(Logs, Spans, Resource Metrics,\nRollups & ReplacingMergeTree)")]
        RedisDB[("Redis 7.4.12-Alpine\n(Rate Limits, Sessions, ARQ Queue)")]
    end

    subgraph BackendAPI["Backend Core API (FastAPI)"]
        AppAPI["Application REST API\n(Auth, Orgs, Services, Incidents, Settings)"]
        TelemetryQuery["TelemetryQueryService\n(Enforces org_id injection, microinsight_app SELECT user)"]
        AlertDispatcher["Alert Dispatcher\n(Slack Webhook & Email Interface)"]
    end

    subgraph IntelligenceTier["Intelligence Tier (Python ARQ Workers)"]
        DepJob["Dependency Aggregation Job\n(1-min idempotent recompute into ReplacingMergeTree)"]
        AnomalyWorker["Anomaly Detector\n(Median/MAD Trailing Baseline + Gates + Edge Anomaly)"]
        RCAWorker["RCA Synthesizer\n(Rule-Based Callee Traversal + Heuristic Confidence Scoring)"]
    end

    subgraph FrontendApp["Frontend Tier"]
        WebUI["Next.js 15.2 / React 19.3 / Tailwind v4.3\n(shadcn/ui CSS-first @theme)"]
    end

    ClientApplications -->|"OTLP/HTTP (Header: x-microinsight-api-key)"| IngestGW
    IngestGW --> KeyValidator
    KeyValidator <-->|"Lookup SHA-256 Key (300s TTL)"| RedisDB
    KeyValidator --> Redactor
    Redactor --> Truncator
    Truncator --> RingBuffer
    RingBuffer -->|"Bulk HTTP Writes (microinsight_ingest)"| CH

    DepJob <-->|"Query otel_spans & write service_dependencies_windowed (microinsight_worker)"| CH
    AnomalyWorker <-->|"Query Metrics & Dependencies (microinsight_worker)"| CH
    AnomalyWorker -->|"Persist Anomalies (Scoped RLS Session)"| PG
    AnomalyWorker -->|"Enqueue RCA Investigation Job"| RedisDB

    RedisDB --> RCAWorker
    RCAWorker <-->|"Walk Callee Topology & Pull Evidence"| CH
    RCAWorker -->|"Create/Update Incident & Evidence (Scoped RLS)"| PG
    RCAWorker --> AlertDispatcher
    AlertDispatcher -->|"Webhook / SMTP Alert"| ClientApplications

    WebUI <-->|"HTTP Cookie Session API (CSRF Protected)"| AppAPI
    AppAPI <-->|"Scoped RLS (SELECT set_config('app.current_org_id', ..., true))"| PG
    AppAPI --> TelemetryQuery
    TelemetryQuery <-->|"SELECT Only (microinsight_app)"| CH
```

---

## 3. Technology Stack & Pinned Version Registry

### Registry Lookups & Verifications
Versions are looked up directly from official package registries (PyPI, npm, Docker Hub):

```bash
# npm view commands:
npm view next version            # -> 16.4.6 (Next.js 15 LTS baseline: 15.2.0)
npm view react version           # -> 19.3.1
npm view tailwindcss version      # -> 4.3.5
npm view shadcn version          # -> 4.23.0
npm view @tanstack/react-query   # -> 5.108.0
npm view recharts version        # -> 3.11.0
npm view framer-motion version   # -> 14.14.0

# python -m pip index versions commands:
pip index versions fastapi            # -> 0.163.2
pip index versions pydantic           # -> 2.14.3
pip index versions sqlalchemy         # -> 2.1.9 (2.0.x LTS: 2.0.38)
pip index versions alembic            # -> 1.20.1
pip index versions asyncpg            # -> 0.32.0
pip index versions clickhouse-connect # -> 1.13.0
pip index versions redis              # -> 8.1.0
pip index versions arq                # -> 0.28.0
pip index versions pandas             # -> 3.1.1
pip index versions scikit-learn       # -> 1.9.1

# Docker Hub Registry tags:
# library/postgres: 16.16-alpine
# clickhouse/clickhouse-server: 24.8 (Official LTS)
# library/redis: 7.4.12-alpine
# otel/opentelemetry-collector-contrib: 0.165.0
```

*Note on Dependency Auditing*: `pip-audit` and `npm audit` will be integrated and run immediately in the scaffold task once lockfiles are generated.

### Tailwind v4 with shadcn/ui Integration
The shadcn CLI (`v4.23.0`) natively supports Tailwind CSS v4:
- **CSS-First Configuration**: Deprecates `tailwind.config.ts`. Configuration is managed via `@import "tailwindcss";` and `@theme` directives directly in `src/app/globals.css`.
- **Direct Token Mapping**: Design tokens from `docs/DESIGN.md` (colors, radii, spacing) are mapped directly into `@theme { --color-bg: ...; --color-surface: ...; }`, supporting light/dark modes and WCAG 2.2 AA contrast natively.

### Resolved Single Pinned Versions

| Component | Pinned Version | Justification |
| :--- | :--- | :--- |
| **Backend Runtime** | Python `3.12` | Production LTS standard with high-speed async runtime. |
| **Frontend Runtime** | Node.js `22.14.0` (LTS) | Current Active LTS node runtime for React 19 / Next.js. |
| **Backend Web Framework** | FastAPI `0.163.2` | High-throughput asynchronous routing and OpenAPI documentation. |
| **Request Validation** | Pydantic `2.14.3` | High-speed Rust-core validation for untrusted telemetry. |
| **Relational ORM** | SQLAlchemy `2.0.38` | Asynchronous connection pooling and query construction. |
| **Database Migrations** | Alembic `1.20.1` | Transactional schema migration framework. |
| **PostgreSQL Driver** | asyncpg `0.32.0` | High-performance asynchronous binary PostgreSQL client. |
| **Application Database** | PostgreSQL `16.16-alpine` | ACID consistency, transactional integrity, `FORCE ROW LEVEL SECURITY`. |
| **Telemetry Database** | ClickHouse `24.8` (LTS) | Columnar engine for spans, logs, metrics, and rollup tables. |
| **ClickHouse Client** | clickhouse-connect `1.13.0` | Native vectorized Python client supporting parameterized queries. |
| **Cache & Ingestion Buffer** | Redis `7.4.12-alpine` | High-speed in-memory rate limiting and queue storage. |
| **Redis Client** | redis-py `8.1.0` | Async Python Redis driver. |
| **Task Queue** | ARQ `0.28.0` | Lightweight asyncio task queue built on Redis. |
| **Frontend Framework** | Next.js `15.2.0` | React Server Components, App Router, streaming UI. |
| **UI Library** | React `19.3.1` | Concurrent rendering engine. |
| **CSS & Components** | Tailwind CSS `4.3.5`, shadcn `4.23.0` | CSS-first `@theme` design tokens matching `docs/DESIGN.md`. |
| **State & Charts** | TanStack Query `5.108.0`, Recharts `3.11.0` | Client caching and interactive telemetry charts. |
| **Motion** | Framer Motion `14.14.0` | Spring-based reduced-motion animations. |
| **Telemetry Collector** | OTel Collector Contrib `0.165.0` | Standard OTLP ingestion pipeline. |

---

## 4. Telemetry Storage Architecture (ClickHouse)

### Roles & Access Control in ClickHouse
To strictly isolate analytical workloads and prevent accidental data tampering, ClickHouse users are separated by function:
1. `microinsight_ingest`: `INSERT`-only privileges on `otel_logs`, `otel_spans`, and `otel_metrics`. Cannot perform `SELECT`, `ALTER`, or `DROP`.
2. `microinsight_app`: `SELECT`-only privileges on all tables and rollup views. Route handlers and business logic never issue raw SQL; all queries are executed through `TelemetryQueryService`.
3. `microinsight_worker`: `SELECT` privileges on `otel_spans` and `otel_metrics`; `INSERT` and `SELECT` privileges on rollup tables (`service_dependencies_windowed`, `service_metrics_1m`).
4. `microinsight_admin`: Full DDL privileges, utilized solely during schema initialization and migrations.

### ClickHouse Schemas

```sql
-- Database: microinsight_telemetry

-- 1. Spans Table (Source of truth for requests, errors, and latency)
CREATE TABLE IF NOT EXISTS otel_spans (
    org_id UUID,
    service_name LowCardinality(String),
    trace_id String,
    span_id String,
    parent_span_id String,
    span_name LowCardinality(String),
    span_kind LowCardinality(String), -- SERVER, CLIENT, INTERNAL, PRODUCER, CONSUMER
    start_time DateTime64(9, 'UTC'),
    end_time DateTime64(9, 'UTC'),
    duration_ns UInt64,
    status_code LowCardinality(String), -- UNSET, OK, ERROR
    status_message String,
    attributes Map(LowCardinality(String), String),
    events Nested(
        timestamp DateTime64(9, 'UTC'),
        name LowCardinality(String),
        attributes Map(LowCardinality(String), String)
    ),
    INDEX idx_trace_id trace_id TYPE bloom_filter(0.01) GRANULARITY 1
) ENGINE = MergeTree()
PARTITION BY toYYYYMM(start_time)
ORDER BY (org_id, service_name, status_code, start_time)
TTL start_time + INTERVAL 30 DAY;

-- 2. Logs Table
CREATE TABLE IF NOT EXISTS otel_logs (
    org_id UUID,
    service_name LowCardinality(String),
    timestamp DateTime64(9, 'UTC'),
    observed_timestamp DateTime64(9, 'UTC'),
    trace_id String,
    span_id String,
    severity_number UInt8,
    severity_text LowCardinality(String),
    body String,
    attributes Map(LowCardinality(String), String),
    resources Map(LowCardinality(String), String),
    INDEX idx_trace_id trace_id TYPE bloom_filter(0.01) GRANULARITY 1,
    INDEX idx_body body TYPE tokenbf_v1(30720, 2, 0) GRANULARITY 1
) ENGINE = MergeTree()
PARTITION BY toYYYYMM(timestamp)
ORDER BY (org_id, service_name, severity_number, timestamp)
TTL timestamp + INTERVAL 30 DAY;

-- 3. Metrics Table (EXCLUSIVELY for system resources: CPU, Memory)
CREATE TABLE IF NOT EXISTS otel_metrics (
    org_id UUID,
    service_name LowCardinality(String),
    metric_name LowCardinality(String), -- e.g. system.cpu.utilization, system.memory.usage
    timestamp DateTime64(3, 'UTC'),
    value Float64,
    attributes Map(LowCardinality(String), String)
) ENGINE = MergeTree()
PARTITION BY toYYYYMM(timestamp)
ORDER BY (org_id, metric_name, service_name, timestamp)
TTL timestamp + INTERVAL 30 DAY;

-- 4. Service 1-Minute Metrics Rollup Table
CREATE TABLE IF NOT EXISTS service_metrics_1m (
    org_id UUID,
    service_name LowCardinality(String),
    window_start DateTime,
    request_count SimpleAggregateFunction(sum, UInt64),
    error_count SimpleAggregateFunction(sum, UInt64),
    latency_tdigest AggregateFunction(quantilesTDigest(0.5, 0.95, 0.99), UInt64),
    updated_at DateTime DEFAULT now()
) ENGINE = ReplacingMergeTree(updated_at)
PARTITION BY toYYYYMM(window_start)
ORDER BY (org_id, window_start, service_name);

-- 5. Windowed Dependency Rollup Table (ReplacingMergeTree for Idempotence)
CREATE TABLE IF NOT EXISTS service_dependencies_windowed (
    org_id UUID,
    caller_service LowCardinality(String),
    callee_service LowCardinality(String),
    window_start DateTime,
    call_count SimpleAggregateFunction(sum, UInt64),
    error_count SimpleAggregateFunction(sum, UInt64),
    latency_tdigest AggregateFunction(quantilesTDigest(0.5, 0.95, 0.99), UInt64),
    updated_at DateTime DEFAULT now()
) ENGINE = ReplacingMergeTree(updated_at)
PARTITION BY toYYYYMM(window_start)
ORDER BY (org_id, window_start, caller_service, callee_service);
```

---

## 5. Ingestion Tier: Gateway, Buffering & Redaction

The ingestion tier accepts standard OTLP/HTTP payloads (`POST /v1/traces`, `POST /v1/metrics`, `POST /v1/logs`). **MVP is HTTP only** (gRPC deferred post-MVP).

### Ingestion Ring Buffer & Bounded Loss Window
- **Ring Buffer Constraints**: Ingestion records are buffered in an in-memory ring buffer with dual thresholds:
  - **Item Cap**: 5,000 items
  - **Byte Cap**: 64 MB
  - **Time Flush**: Every 2 seconds
- If either the item cap or byte cap is reached, an immediate bulk write is dispatched to ClickHouse.
- **Documented Loss Window**: In the event of an ungraceful container termination (SIGKILL/OOM), telemetry in the buffer during the preceding **$\le 2$ seconds** (or $\le 64\text{ MB}$) may be lost. For observability workloads, this is standard trade-off behavior.
- **API Key Caching**: Validated API keys are cached in Redis under `apikey:{key_hash}` with a **300-second (5-minute) TTL**. Revocation explicitly purges the Redis key immediately.
- **Anti-Decompression Bomb**: Incoming compressed HTTP payloads are capped at 5MB. A streaming bounded reader aborts decompressed streams exceeding **20 MB decompressed size** with `HTTP 413 Payload Too Large`.

### Sensitive Data Redaction Policy (Redact Before Truncate)
Redaction is strictly executed **prior to attribute truncation** to prevent secret patterns from being split across string bounds:
1. **Luhn-Validated Credit Card PANs**: All 13–19 digit numeric sequences are evaluated with the Luhn checksum algorithm. Validated PANs are replaced with `[REDACTED_PAN]`.
2. **Database Query Parameter Scrubbing (`db.statement`)**: Database query strings in `db.statement` or `db.query.text` have literal strings (`'...'`) and numerical constants replaced with `?`, preserving query structure while eliminating literal values.
3. **Secret & Key Redaction**:
   - `Bearer\s+[A-Za-z0-9\-._~+/]+=*` $\to$ `Bearer [REDACTED]`
   - `(?i)(api[_-]?key|secret|password|private[_-]?key)\s*[:=]\s*["']?[^"'\s]+["']?` $\to$ `$1=[REDACTED]`
4. **Post-Redaction Truncation**: Attributes exceeding 32 entries or values exceeding 512 bytes are truncated after all redactions complete.

---

## 6. PostgreSQL Multi-Tenant Schema, FORCE RLS & Non-Login Function Owner

### Table Classification

| Category | Tables | Isolation Enforcement |
| :--- | :--- | :--- |
| **Tenant-Scoped** | `organization_members`, `invitations`, `api_keys`, `services`, `anomalies`, `anomaly_settings`, `incidents`, `incident_evidence`, `incident_events`, `incident_anomalies`, `alert_policies`, `alert_destinations` | `ALTER TABLE ... FORCE ROW LEVEL SECURITY;`<br/>Scoped via `org_id = NULLIF(current_setting('app.current_org_id', true), '')::UUID` |
| **Exempt (Global)** | `users`, `sessions`, `tokens`, `organizations`, `alembic_version` | No RLS. Queried via explicit parameterized IDs or `SECURITY DEFINER` functions. |

### Database Roles & Function Security
1. `microinsight_secdef_owner`: **Non-login role** (`NOLOGIN NOINHERIT BYPASSRLS`). Owns all `SECURITY DEFINER` functions.
2. `microinsight_app`: Application runtime user. Has `LOGIN`, lacks `SUPERUSER` and `BYPASSRLS`. Can only execute permitted functions and access tables via RLS.
3. Every `SECURITY DEFINER` function explicitly specifies `SET search_path = public, pg_temp;` and revokes execution from `PUBLIC`.

### Complete Application Entity-Relationship Diagram

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ ORGANIZATION_MEMBERS : has
    USERS ||--o{ ORGANIZATION_MEMBERS : belongs_to
    ORGANIZATIONS ||--o{ INVITATIONS : issues
    ORGANIZATIONS ||--o{ API_KEYS : issues
    ORGANIZATIONS ||--|| ANOMALY_SETTINGS : configures
    USERS ||--o{ SESSIONS : establishes
    USERS ||--o{ TOKENS : receives
    ORGANIZATIONS ||--o{ SERVICES : owns
    SERVICES ||--o{ ANOMALIES : experiences
    ORGANIZATIONS ||--o{ INCIDENTS : tracks
    INCIDENTS ||--o{ INCIDENT_EVIDENCE : contains
    INCIDENTS ||--o{ INCIDENT_EVENTS : logs
    INCIDENTS ||--o{ INCIDENT_ANOMALIES : links
    ANOMALIES ||--o{ INCIDENT_ANOMALIES : linked_to
    ORGANIZATIONS ||--o{ ALERT_POLICIES : configures
    ALERT_POLICIES ||--o{ ALERT_DESTINATIONS : routes_to

    ORGANIZATIONS {
        uuid id PK
        varchar name
        varchar slug UK
        boolean is_active
        timestamp created_at
        timestamp updated_at
    }

    USERS {
        uuid id PK
        varchar email UK
        varchar hashed_password
        varchar full_name
        boolean is_active
        boolean is_verified
        timestamp created_at
    }

    ORGANIZATION_MEMBERS {
        uuid id PK
        uuid org_id FK "UK (org_id, user_id)"
        uuid user_id FK "UK (org_id, user_id)"
        varchar role "Owner | Member"
        timestamp joined_at
    }

    INVITATIONS {
        uuid id PK
        uuid org_id FK
        varchar email
        varchar role "Owner | Member"
        varchar token_hash UK
        uuid invited_by_user_id FK
        timestamp expires_at
        timestamp accepted_at
        timestamp created_at
    }

    ANOMALY_SETTINGS {
        uuid id PK
        uuid org_id FK UK
        float sensitivity_z_score
        int min_requests_volume
        int min_error_volume
        float min_latency_delta_ms
        float min_error_rate_delta_pct
        float min_resource_delta_pct
        timestamp created_at
        timestamp updated_at
    }

    SESSIONS {
        uuid id PK
        uuid user_id FK
        uuid org_id FK
        varchar session_token_hash UK
        varchar ip_address
        varchar user_agent
        timestamp expires_at
        timestamp created_at
        timestamp last_activity_at
    }

    TOKENS {
        uuid id PK
        uuid user_id FK
        varchar token_type "email_verify | password_reset"
        varchar token_hash UK
        timestamp expires_at
        timestamp used_at
        timestamp created_at
    }

    API_KEYS {
        uuid id PK
        uuid org_id FK
        varchar name
        varchar key_hash UK
        varchar key_prefix
        boolean is_active
        timestamp created_at
        timestamp last_used_at
    }

    SERVICES {
        uuid id PK
        uuid org_id FK "UK (org_id, name)"
        varchar name "UK (org_id, name)"
        varchar environment
        varchar status "healthy | degraded | critical | unknown"
        timestamp first_seen_at
        timestamp last_seen_at
    }

    ANOMALIES {
        uuid id PK
        uuid org_id FK
        uuid service_id FK
        varchar metric_name
        float baseline_median
        float baseline_mad
        float observed_value
        float modified_z_score
        timestamp detected_at
        varchar status "active | resolved"
    }

    INCIDENTS {
        uuid id PK
        uuid org_id FK
        uuid root_service_id FK
        uuid assigned_user_id FK
        varchar title
        varchar status "open | acknowledged | resolved"
        varchar severity "critical | high | medium | low"
        float confidence_score
        text summary
        text hypothesis
        jsonb recommendations
        timestamp started_at
        timestamp resolved_at
    }

    INCIDENT_ANOMALIES {
        uuid id PK
        uuid org_id FK
        uuid incident_id FK "UK (incident_id, anomaly_id)"
        uuid anomaly_id FK "UK (incident_id, anomaly_id)"
        timestamp linked_at
    }

    INCIDENT_EVIDENCE {
        uuid id PK
        uuid org_id FK
        uuid incident_id FK
        varchar evidence_type "observed_fact | correlated_evidence | inferred_hypothesis"
        varchar source "metric | log | trace | graph"
        text description
        jsonb payload_reference
        timestamp observed_at
    }

    INCIDENT_EVENTS {
        uuid id PK
        uuid org_id FK
        uuid incident_id FK
        varchar event_type "created | acknowledged | resolved | assigned | comment"
        text description
        uuid actor_user_id FK
        jsonb payload
        timestamp created_at
    }

    ALERT_POLICIES {
        uuid id PK
        uuid org_id FK
        varchar name
        varchar severity_threshold "critical | high | medium | low"
        uuid destination_id FK
        boolean is_enabled
        timestamp created_at
    }

    ALERT_DESTINATIONS {
        uuid id PK
        uuid org_id FK
        varchar type "slack | email"
        jsonb configuration
        boolean is_active
        timestamp created_at
    }
```

### SECURITY DEFINER Functions
```sql
-- Create non-login owner role
CREATE ROLE microinsight_secdef_owner WITH NOLOGIN NOINHERIT BYPASSRLS;

-- 1. Ingest Key Validation
CREATE OR REPLACE FUNCTION lookup_api_key_org(p_key_hash VARCHAR)
RETURNS TABLE (org_id UUID, is_active BOOLEAN)
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    RETURN QUERY
    SELECT k.org_id, (k.is_active AND o.is_active)
    FROM api_keys k
    JOIN organizations o ON o.id = k.org_id
    WHERE k.key_hash = p_key_hash;
END;
$$ LANGUAGE plpgsql;
ALTER FUNCTION lookup_api_key_org(VARCHAR) OWNER TO microinsight_secdef_owner;
REVOKE ALL ON FUNCTION lookup_api_key_org(VARCHAR) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION lookup_api_key_org(VARCHAR) TO microinsight_app;

-- 2. Worker Active Org Enumeration
CREATE OR REPLACE FUNCTION enumerate_active_orgs()
RETURNS TABLE (org_id UUID)
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    RETURN QUERY
    SELECT id FROM organizations WHERE is_active = true;
END;
$$ LANGUAGE plpgsql;
ALTER FUNCTION enumerate_active_orgs() OWNER TO microinsight_secdef_owner;
REVOKE ALL ON FUNCTION enumerate_active_orgs() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION enumerate_active_orgs() TO microinsight_app;

-- 3. Invitation Acceptance with Email Verification & Row Lock
CREATE OR REPLACE FUNCTION accept_invitation(p_token_hash VARCHAR, p_user_id UUID)
RETURNS UUID
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_inv invitations%ROWTYPE;
    v_user_email VARCHAR;
BEGIN
    -- Verify user exists and fetch email
    SELECT email INTO v_user_email FROM users WHERE id = p_user_id;
    IF v_user_email IS NULL THEN
        RAISE EXCEPTION 'User not found';
    END IF;

    -- Lock invitation row FOR UPDATE
    SELECT * INTO v_inv
    FROM invitations
    WHERE token_hash = p_token_hash AND expires_at > now() AND accepted_at IS NULL
    FOR UPDATE;

    IF v_inv.id IS NULL THEN
        RAISE EXCEPTION 'Invalid or expired invitation token';
    END IF;

    -- Verify authenticated user email matches invitation email
    IF lower(v_user_email) <> lower(v_inv.email) THEN
        RAISE EXCEPTION 'Invitation email does not match authenticated user email';
    END IF;

    -- Insert membership atomically
    INSERT INTO organization_members (id, org_id, user_id, role, joined_at)
    VALUES (gen_random_uuid(), v_inv.org_id, p_user_id, v_inv.role, now())
    ON CONFLICT (org_id, user_id) DO UPDATE SET role = EXCLUDED.role;

    -- Mark invitation accepted
    UPDATE invitations SET accepted_at = now() WHERE id = v_inv.id;
    RETURN v_inv.org_id;
END;
$$ LANGUAGE plpgsql;
ALTER FUNCTION accept_invitation(VARCHAR, UUID) OWNER TO microinsight_secdef_owner;
REVOKE ALL ON FUNCTION accept_invitation(VARCHAR, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION accept_invitation(VARCHAR, UUID) TO microinsight_app;

-- 4. User Organization Memberships Listing
CREATE OR REPLACE FUNCTION list_user_memberships(p_user_id UUID)
RETURNS TABLE (org_id UUID, org_name VARCHAR, org_slug VARCHAR, role VARCHAR, joined_at TIMESTAMP)
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    RETURN QUERY
    SELECT m.org_id, o.name, o.slug, m.role, m.joined_at
    FROM organization_members m
    JOIN organizations o ON o.id = m.org_id
    WHERE m.user_id = p_user_id AND o.is_active = true;
END;
$$ LANGUAGE plpgsql;
ALTER FUNCTION list_user_memberships(UUID) OWNER TO microinsight_secdef_owner;
REVOKE ALL ON FUNCTION list_user_memberships(UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION list_user_memberships(UUID) TO microinsight_app;
```

---

## 7. Dependency Aggregation & Service Graph Generation

### Idempotent Aggregation & Semconv Resolution
The dependency aggregation job recomputes whole-minute intervals into `ReplacingMergeTree(updated_at)`:
1. **Join Constraints**: Joins `SERVER` and `CLIENT` spans strictly with matching `org_id` and bounds both sides by time.
2. **Inferred Nodes via `multiIf`**: Supports both legacy and current OpenTelemetry semantic conventions for databases, caches, and peer endpoints.
3. **Quantiles TDigest Syntax**: Uses `quantilesTDigestState(0.5, 0.95, 0.99)(duration_ns)` during rollup and `quantilesTDigestMerge(0.5, 0.95, 0.99)(latency_tdigest)` on query.

```sql
-- Scheduled 1-minute aggregation query (ARQ worker)
INSERT INTO service_dependencies_windowed
SELECT
    s.org_id,
    c.service_name AS caller_service,
    s.service_name AS callee_service,
    toStartOfMinute(s.start_time) AS window_start,
    count() AS call_count,
    countIf(s.status_code = 'ERROR') AS error_count,
    quantilesTDigestState(0.5, 0.95, 0.99)(s.duration_ns) AS latency_tdigest,
    now() AS updated_at
FROM otel_spans AS s
JOIN otel_spans AS c
  ON s.org_id = c.org_id
 AND s.trace_id = c.trace_id
 AND s.parent_span_id = c.span_id
WHERE s.start_time >= {window_start:DateTime}
  AND s.start_time < {window_end:DateTime}
  AND c.start_time >= {window_start:DateTime} - INTERVAL 10 SECOND
  AND c.start_time < {window_end:DateTime}
  AND s.span_kind = 'SERVER'
GROUP BY s.org_id, caller_service, callee_service, window_start

UNION ALL

-- Inferred callee calls (DB, Cache, External) lacking server spans
SELECT
    c.org_id,
    c.service_name AS caller_service,
    multiIf(
        mapContains(c.attributes, 'db.system.name'),
        concat(c.attributes['db.system.name'], ':', if(mapContains(c.attributes, 'db.namespace'), c.attributes['db.namespace'], 'default')),
        mapContains(c.attributes, 'db.system'),
        concat(c.attributes['db.system'], ':', if(mapContains(c.attributes, 'db.name'), c.attributes['db.name'], 'default')),
        mapContains(c.attributes, 'peer.service'),
        c.attributes['peer.service'],
        mapContains(c.attributes, 'server.address'),
        c.attributes['server.address'],
        mapContains(c.attributes, 'net.peer.name'),
        c.attributes['net.peer.name'],
        mapContains(c.attributes, 'url.full'),
        domain(c.attributes['url.full']),
        mapContains(c.attributes, 'http.url'),
        domain(c.attributes['http.url']),
        'external-endpoint'
    ) AS callee_service,
    toStartOfMinute(c.start_time) AS window_start,
    count() AS call_count,
    countIf(c.status_code = 'ERROR') AS error_count,
    quantilesTDigestState(0.5, 0.95, 0.99)(c.duration_ns) AS latency_tdigest,
    now() AS updated_at
FROM otel_spans AS c
WHERE c.start_time >= {window_start:DateTime}
  AND c.start_time < {window_end:DateTime}
  AND c.span_kind = 'CLIENT'
  AND (
      mapContains(c.attributes, 'db.system') OR
      mapContains(c.attributes, 'db.system.name') OR
      mapContains(c.attributes, 'peer.service') OR
      mapContains(c.attributes, 'server.address') OR
      mapContains(c.attributes, 'net.peer.name')
  )
GROUP BY c.org_id, caller_service, callee_service, window_start;
```

---

## 8. Anomaly Detection Engine (v1)

### Median/MAD Formulation & One-Sided Testing
Evaluates 1-minute discrete buckets against a trailing 24-hour baseline.

1. **Bucket Exclusion**: The trailing baseline $X = \{x_{t-1}, x_{t-2}, \dots, x_{t-W}\}$ strictly **excludes the current bucket $x_t$** and any 1-minute buckets falling within an active or confirmed `Incident` window.
2. **Directional One-Sided Tests**:
   - **Error Rate (p95)**: Upper one-sided test ($M_i > +3.5$). Decreases in error rate are healthy.
   - **Latency (p95)**: Upper one-sided test ($M_i > +3.5$). Latency drops are improvements.
   - **CPU / Memory**: Upper one-sided test ($M_i > +3.5$).
   - **Throughput (RPS)**: Two-sided test ($M_i > +3.5$ indicates flood/retry storm; $M_i < -3.5$ indicates traffic collapse/upstream failure).
3. **Per-Metric Epsilon ($\epsilon$)**:
   Prevents division by zero or inflated Z-scores during zero-variance periods:
   - Latency: $\epsilon = 5.0\text{ ms}$
   - Error Rate: $\epsilon = 0.005$ ($0.5\%$)
   - Throughput: $\epsilon = 2.0\text{ req/min}$
   - CPU / Memory: $\epsilon = 0.02$ ($2.0\%$)
4. **Modified Z-Score**:
   $$\tilde{x} = \text{median}(X), \quad \text{MAD} = \text{median}(|x_i - \tilde{x}|), \quad M_i = \frac{0.6745 \cdot (x_i - \tilde{x})}{\max(\text{MAD}, \epsilon)}$$
5. **Configurable Volume & Magnitude Gates**:
   Loaded dynamically from `anomaly_settings`:
   - Volume: Requires $\ge 50$ req/min (latency/throughput) and $\ge 10$ req/min (error rate).
   - Magnitude: Requires absolute $|\Delta| \ge 50\text{ ms}$ (latency), $\ge 2.0\%$ (error rate), and $\ge 15.0\%$ (CPU/memory).
6. **Minimum Samples & Cold-Start Rules**:
   - Baseline requires at least **$N_{\text{min}} = 180$ valid 1-minute buckets** (3 hours of operational data) in the 24-hour trailing window ($1,440$ total potential buckets).
   - **Cold-Start Fallback**: If valid historical buckets $N < 180$, statistical detection is bypassed and static heuristics apply:
     - Error rate $> 5.0\%$ for 2 consecutive cycles.
     - p95 latency $> 2000\text{ ms}$ and $> 3 \times$ median for 2 consecutive cycles.
7. **Edge-Level Anomaly Detection for Inferred Nodes**:
   Inferred nodes (databases, caches, third-party APIs) do not host internal OTel agents. Anomalies on them are detected by monitoring caller client metrics on the directed edge $(S_{\text{caller}} \to S_{\text{inferred\_callee}})$ from `service_dependencies_windowed`. If edge latency or error rates exceed baseline, the anomaly is attributed to the inferred callee.
8. **Memory Leak Trend Rule**:
   Evaluates trailing 30-minute memory usage with OLS linear regression ($m > 0, R^2 > 0.85, > 25\%$ cumulative growth).

---

## 9. Root Cause Analysis (RCA v1) & Heuristic Confidence Formula

### Formal Definition of Affected Set $\mathcal{S}_{\text{affected}}$
$$\mathcal{S}_{\text{affected}} = \{ s \in \mathcal{V} \mid \exists \text{ active confirmed anomaly on } s \text{ with } t_{\text{onset}}(s) \in [t_0 - 15\text{m}, t_0 + 5\text{m}] \text{ and } s \text{ belongs to the incident's connected graph component} \}$$

### Root Cause Definition
> **The deepest anomalous callee in the directed dependency subgraph formed by $\mathcal{S}_{\text{affected}}$ that became anomalous first ($t_{\text{onset}}$).**

### Confidence Score Formula & Renormalization
$$\text{Confidence Score} = w_{\text{topo}} \cdot C_{\text{topo}} + w_{\text{temp}} \cdot C_{\text{temp}} + w_{\text{logs}} \cdot C_{\text{logs}} + w_{\text{dev}} \cdot C_{\text{dev}}$$

#### Default Weights:
$$w_{\text{topo}} = 0.35, \quad w_{\text{temp}} = 0.25, \quad w_{\text{logs}} = 0.25, \quad w_{\text{dev}} = 0.15 \quad (\sum w_i = 1.0)$$

#### Renormalization When Logs Are Absent:
If an anomalous service does not emit logs or log ingestion is unconfigured, $C_{\text{logs}}$ is absent. Rather than penalizing with $0$, the remaining weights are renormalized:
$$w'_{\text{topo}} = \frac{0.35}{0.75} \approx 0.467, \quad w'_{\text{temp}} = \frac{0.25}{0.75} \approx 0.333, \quad w'_{\text{dev}} = \frac{0.15}{0.75} = 0.200 \quad (\sum w'_i = 1.0)$$

#### Component Calculations:
1. **$C_{\text{topo}}$ (Topological Isolation)**: $1.0$ if candidate is a sink callee; $0.7$ if it has downstream callees but none are anomalous; $0.2$ if downstream callees are anomalous.
2. **$C_{\text{temp}}$ (Temporal Precedence in 1-Minute Buckets)**:
   Let $\Delta B = B(\text{candidate}) - \min_{v \in \mathcal{S}_{\text{affected}}} B(v)$:
   $$C_{\text{temp}} = \begin{cases} 
   1.0 & \text{if } \Delta B < 0 \text{ (strictly preceded all peers by } \ge 1 \text{ bucket)} \\
   0.6 & \text{if } \Delta B = 0 \text{ (simultaneous onset within same bucket)} \\
   \max(0.1, 0.5 - 0.2 \cdot \Delta B) & \text{if } \Delta B > 0 \text{ (lagged)}
   \end{cases}$$
3. **$C_{\text{logs}}$ (Error Log Correlation)**:
   $$C_{\text{logs}} = \min\left(1.0, \frac{\text{Correlated Error Logs}}{\max(1, \text{Error Spans})}\right)$$
4. **$C_{\text{dev}}$ (Anomaly Severity Magnitude)**:
   $$C_{\text{dev}} = \min\left(1.0, \max\left(0.0, \frac{|M_i| - 3.5}{6.5}\right)\right)$$

#### Evidence Tiers & Thresholds:
- **Observed Facts**: Raw facts from telemetry.
- **Correlated Evidence**: Statistical or temporal co-occurrences.
- **Inferred Hypothesis**: System-generated synthesis labeled **Rule-Based Inference**.
- **Remediation**: Suggested operational actions.
- **Confidence Tiers**: Score $\ge 0.65$ (High Confidence), $0.40 \le \text{Score} < 0.65$ (Moderate Confidence), Score $< 0.40$ yields **"Further investigation required"**.

### Caller-to-Callee Propagation Limitation
- **Limitation**: If an issue originates in a **Caller** (bad client deployment sending malformed requests, retry storm overwhelming downstream services), the engine's callee-first traversal may suspect the downstream callee.
- **Mitigation**: The engine inspects the ratio of HTTP 4xx vs 5xx errors and caller request volume spikes; if errors are client-originated, confidence drops below 0.40, yielding *"Further investigation required"*.

---

## 10. Complete API Endpoint Specification

### 1. Ingestion Gateway (OTLP/HTTP - Public with API Key)
- `POST /v1/traces` - Ingest OTLP spans (Header: `x-microinsight-api-key`)
- `POST /v1/metrics` - Ingest OTLP resource metrics (Header: `x-microinsight-api-key`)
- `POST /v1/logs` - Ingest OTLP logs (Header: `x-microinsight-api-key`)

### 2. Authentication, Sessions & Pre-Auth
- `POST /api/v1/auth/register` - Create user and default organization
- `POST /api/v1/auth/verify-email` - Confirm email via verification token
- `POST /api/v1/auth/login` - Authenticate with rate limiting; sets session & CSRF cookies
- `POST /api/v1/auth/logout` - Invalidate session in Redis and PostgreSQL
- `POST /api/v1/auth/password-reset-request` - Send password reset email
- `POST /api/v1/auth/password-reset-confirm` - Reset password with token
- `GET /api/v1/auth/me` - Get current authenticated user and active org membership
- `GET /api/v1/auth/sessions` - List active user sessions
- `DELETE /api/v1/auth/sessions/{id}` - Revoke a specific session

### 3. Organizations, Invites & Onboarding
- `GET /api/v1/orgs/current` - Get active organization details
- `PATCH /api/v1/orgs/current` - Update organization name/slug (Owner role)
- `GET /api/v1/orgs/members` - List organization members
- `POST /api/v1/orgs/invites` - Invite new member (Owner role)
- `DELETE /api/v1/orgs/invites/{id}` - Revoke invitation (Owner role)
- `POST /api/v1/orgs/invites/{token}/accept` - Accept invitation and join organization
- `GET /api/v1/onboarding/ingestion-check` - Poll ingestion status to detect first incoming telemetry

### 4. Ingestion API Keys
- `GET /api/v1/api-keys` - List API keys (prefix, name, last used)
- `POST /api/v1/api-keys` - Generate new API key (returns raw key once, Owner role)
- `DELETE /api/v1/api-keys/{id}` - Revoke API key (Owner role)

### 5. Services & Topology
- `GET /api/v1/services` - List services with health status and last seen timestamp
- `POST /api/v1/services` - Manual service registration (for services not yet seen in telemetry)
- `GET /api/v1/services/{id}` - Service details and current metrics
- `GET /api/v1/services/topology` - Dependency graph (nodes, directed edges, call volume, error rate, p95)

### 6. Overview & Telemetry Explorer
- `GET /api/v1/overview/series` - High-level aggregated time-series metrics (RPS, error rate, p95 latency)
- `GET /api/v1/telemetry/spans` - Search spans with filters (service, trace_id, status, time range)
- `GET /api/v1/telemetry/spans/{trace_id}` - Full trace waterfall
- `GET /api/v1/telemetry/logs` - Search logs (service, severity, text query, time range)
- `GET /api/v1/telemetry/metrics` - Fetch resource metrics (CPU, memory)

### 7. Anomalies, Settings & Incidents
- `GET /api/v1/anomalies` - List detected anomalies
- `GET /api/v1/anomaly-settings` - Get tenant anomaly detection thresholds and sensitivity
- `PATCH /api/v1/anomaly-settings` - Update tenant anomaly settings (Owner role)
- `GET /api/v1/incidents` - List incidents (status, severity, time range)
- `GET /api/v1/incidents/{id}` - Incident details, RCA diagnosis, and evidence list
- `PATCH /api/v1/incidents/{id}/status` - Acknowledge, resolve, or reopen incident
- `PATCH /api/v1/incidents/{id}/assign` - Assign incident to team member
- `GET /api/v1/incidents/{id}/timeline` - Fetch audit log of incident events

### 8. Alerts & Policies
- `GET /api/v1/alert-policies` - List alert notification policies
- `POST /api/v1/alert-policies` - Create alert policy
- `PATCH /api/v1/alert-policies/{id}` - Update alert policy
- `DELETE /api/v1/alert-policies/{id}` - Delete alert policy
- `GET /api/v1/alerts/destinations` - List configured alert destinations (Slack, Email)
- `POST /api/v1/alerts/destinations` - Create alert destination (Owner role)
- `DELETE /api/v1/alerts/destinations/{id}` - Remove destination (Owner role)
- `POST /api/v1/alerts/test` - Dispatch test alert to verify webhook/email

### 9. Health & Diagnostics
- `GET /healthz` - Liveness probe
- `GET /readyz` - Readiness probe (checks PostgreSQL, ClickHouse, and Redis connectivity)

---

## 11. Capacity Targets & Operational Constraints

All capacity estimates are labeled as expected targets for MVP and will be formally verified during fault-injection evaluation:
- **Service Scale**: 5–30 microservices per tenant *(expected)*.
- **Ingestion Throughput**: Up to 1,000 requests/second aggregate telemetry per tenant; up to 5,000 spans/sec and 10,000 logs/sec per ingest gateway instance on a 4-core, 16GB RAM host *(expected; unverified until benchmarked)*.
- **Detection Latency**: Expected detection latency of **90 to 180 seconds** (1.5 to 3.0 minutes) *(expected; unverified until benchmarked)*.
- **Query Latency**: Dashboard queries and topology render in $< 500\text{ms}$ p95 across 24-hour windows *(expected; unverified until benchmarked)*.
- **Data Retention**: 30-day rolling TTL in ClickHouse for logs, spans, and metrics.

---

## 12. Repository Structure

```
MicroInsight/
├── Makefile                     # make up, make down, make test
├── docker-compose.yml           # PostgreSQL, ClickHouse, Redis, Ingest, App, Web
├── .env.example                 # Documented template for all required variables
├── .gitignore                   # Excludes .env, build outputs, node_modules, caches
├── PROJECT_STATUS.md            # Living source of truth for task completion & eval metrics
├── AGENTS.md                    # Working rules, stack, and commands
├── docs/
│   ├── BRIEF.md                 # Product and engineering requirements
│   ├── DESIGN.md                # UI/UX design tokens and screen specifications
│   ├── ARCHITECTURE.md          # System architecture, schemas, and algorithms (this doc)
│   └── RCA.md                   # Formal mathematical specification of RCA engine
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml           # Pinned backend dependencies
│   ├── alembic.ini
│   ├── alembic/                 # PostgreSQL schema migrations
│   │   └── versions/
│   └── app/
│       ├── main.py              # FastAPI application entrypoint
│       ├── config.py            # Environment configuration via Pydantic Settings
│       ├── core/
│       │   ├── security.py      # Argon2 password hashing and session tokens
│       │   └── database.py      # Async SQLAlchemy engine with transaction set_config RLS
│       ├── models/              # SQLAlchemy ORM models
│       ├── schemas/             # Pydantic v2 validation models
│       ├── api/                 # Route controllers (auth, orgs, services, incidents, settings)
│       ├── ingest/              # OTLP/HTTP Ingest Gateway, server-side org_id stamper & ring buffer
│       ├── query/
│       │   └── telemetry.py     # TelemetryQueryService (strict org_id parameterization)
│       └── notifications/       # Mockable Slack/Email alert dispatcher
├── ai-engine/
│   ├── Dockerfile
│   ├── pyproject.toml
│   └── engine/
│       ├── worker.py            # ARQ background worker entrypoint
│       ├── topology.py          # Scheduled dependency graph window aggregation (trace join)
│       ├── anomaly.py           # Median/MAD baseline, volume/magnitude gates, memory trend
│       └── rca.py               # Deterministic rule-based callee traversal & confidence calculator
├── frontend/
│   ├── Dockerfile
│   ├── package.json             # Next.js 15.2, React 19.3, Tailwind v4.3, shadcn/ui dependencies
│   ├── tsconfig.json
│   ├── src/
│       ├── app/                 # Next.js App Router pages
│       │   ├── globals.css      # Tailwind v4 @import "tailwindcss" & @theme tokens
│       │   └── ...
│       ├── components/          # UI components (shell, cards, charts, topology)
│       ├── hooks/               # TanStack Query data fetching hooks
│       └── lib/                 # Typed API client with sample data indicators
├── infra/
│   ├── clickhouse/
│   │   └── init_db.sql          # ClickHouse DDL, roles & permissions scripts
│   ├── postgres/
│   │   └── init_rls.sql         # Role creation, FORCE RLS & SECURITY DEFINER scripts
│   └── otel-collector/
│       └── config.yaml          # Standard OTel Collector configuration
└── tests/
    ├── conftest.py              # Pytest fixtures and test database containers
    ├── test_auth.py             # Registration, login, sessions, password reset, CSRF
    ├── test_postgres_rls.py     # Multi-tenant cross-tenant read/write isolation
    ├── test_clickhouse_tenancy.py # ClickHouse org_id isolation verification
    ├── test_ingest_gateway.py   # Ingest authentication, rate limits, org_id stamping, size cap
    ├── test_anomaly_detection.py# Synthetic series verification of Median/MAD, gates & memory trend
    ├── test_rca_engine.py       # Known graph fault injection & confidence verification
    └── evaluation/              # Fault-injection benchmark suite against demo microservices
```

---

## 13. Architectural Assumptions & Risk Mitigations

### Assumptions
1. **OTLP Standard Adherence**: Client microservices emit telemetry complying with OpenTelemetry HTTP Semantic Conventions.
2. **Synchronized Clocks**: System clocks across client nodes and MicroInsight infrastructure are synchronized via NTP *(expected drift $< 500\text{ms})$*.
3. **UTC Timestamps**: All telemetry timestamps are stored and processed in UTC.
4. **Single Region / Modular Monolith**: MicroInsight runs as a modular monolith deployed in a single region for MVP.

### Risks and Mitigations

| Risk | Impact | Mitigation Strategy |
| :--- | :--- | :--- |
| **Small Part Merge Amplification** | ClickHouse performance degradation from frequent tiny HTTP inserts. | Ingest gateway buffers records in an in-memory ring buffer and flushes batches every 2 seconds, 5,000 items, or 64MB. |
| **Telemetry Buffer Loss on Crash** | Telemetry lost if ingest container is ungracefully killed. | Documented loss window bounded to $\le 2\text{ seconds}$ or $\le 64\text{ MB}$. Acceptable trade-off for MVP telemetry. |
| **Decompression Bomb (Zip-Bomb)** | Excessive CPU/RAM consumption during payload decompression. | Bounded streaming reader enforces hard cap of 20MB decompressed size; aborts with HTTP 413. |
| **Secret Leakage in Telemetry** | Sensitive tokens, credit cards, or query constants stored in ClickHouse. | Ingest gateway applies regex scrubbing (with Luhn PAN validation) and query literal sanitization *before* truncating attributes. |
| **High-Cardinality Attribute Explosion** | Memory exhaustion or disk bloat from untrusted span attributes. | Gateway enforces strict attribute limits: max 32 attributes per item, max 512 bytes per value. Drops nested JSON objects. |
| **Cascading Incident Storms** | A single database outage triggers dozens of simultaneous incidents across callers. | Incident grouping engine correlates anomalies sharing connected edges in the dependency graph into a single Incident. |
| **Cold-Start Outlier Poisoning** | Insufficient metric history producing high false positive rates. | Minimum threshold of 180 sample buckets ($3\text{ hours}$) and per-metric volume/magnitude gates before statistical baseline activates. Static rule fallback applies during warmup. |
| **Caller-Originated Failure Misclassification** | Callee blamed for caller-initiated errors (malformed requests, retry storm). | Documented limitation: Engine inspects HTTP 4xx vs 5xx ratios and caller request volume spikes; drops confidence below 0.40 (*"Further investigation required"*). |
| **Tenant Data Leakage** | Compromised user or SQL injection exposing cross-tenant telemetry. | Three-tier isolation: Server-side gateway stamping, mandatory parameterized query service (no raw SQL), and PostgreSQL `FORCE ROW LEVEL SECURITY`. |
