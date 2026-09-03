# MicroInsight: Architecture & Technical Specification (MVP)

## 1. System Overview & Core Principles

MicroInsight is a multi-tenant observability and root-cause analysis (RCA) platform designed for small engineering teams (5–30 engineers) running 5–30 microservices without a dedicated SRE team.

### Core Promise
Reduce time-to-root-cause during incidents by ingesting standard OpenTelemetry data, constructing real-time service dependency graphs, detecting statistical anomalies, and synthesizing evidence-backed, explainable diagnoses.

### Key Architectural Principles
1. **Explainable RCA Over Black-Box AI**: Every hypothesis must be linked to concrete, retrievable telemetry (traces, error logs, metric deviations). Correlation is never presented as proven causation. When evidence is insufficient, state *"Further investigation required"*.
2. **Unified Telemetry Storage (ClickHouse)**: A single analytical engine stores logs, traces, and resource metrics, avoiding the operational complexity of managing separate engines (Loki, Tempo, Prometheus).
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
        KeyValidator["API Key Validator & Rate Limiter\n(Redis Token Bucket)"]
        OrgStamper["Server-Side org_id Stamper\n(Overwrites client org_id)"]
    end

    subgraph StorageTier["Storage Tier"]
        PG[("PostgreSQL 16.6\n(App Data, Orgs, Users, Sessions,\nIncidents, FORCE RLS Enabled)")]
        CH[("ClickHouse 24.8-LTS\n(Logs, Spans, Resource Metrics,\nDependency Rollups)")]
        RedisDB[("Redis 7.4.1\n(Rate Limits, Sessions, ARQ Queue)")]
    end

    subgraph BackendAPI["Backend Core API (FastAPI)"]
        AppAPI["Application REST API\n(Auth, Orgs, Services, Incidents)"]
        TelemetryQuery["TelemetryQueryService\n(Enforces org_id injection, read-only CH user)"]
        AlertDispatcher["Alert Dispatcher\n(Slack Webhook & Email Interface)"]
    end

    subgraph IntelligenceTier["Intelligence Tier (Python ARQ Workers)"]
        DepJob["Dependency Aggregation Job\n(Windowed Quantile State Rollup)"]
        AnomalyWorker["Anomaly Detector\n(Median/MAD Trailing Baseline)"]
        RCAWorker["RCA Synthesizer\n(Callee Traversal + Confidence Scoring)"]
    end

    subgraph FrontendApp["Frontend Tier"]
        WebUI["Next.js 15.1 App Router\n(TypeScript, Tailwind CSS, shadcn/ui)"]
    end

    ClientApplications -->|"OTLP/HTTP (Header: x-microinsight-api-key)"| IngestGW
    IngestGW --> KeyValidator
    KeyValidator <-->|"Lookup SHA-256 Key & Quota"| RedisDB
    KeyValidator --> OrgStamper
    OrgStamper -->|"Batched Bulk HTTP Writes (microinsight_ingest)"| CH

    DepJob <-->|"Merge Spans to Dependency Windows"| CH
    AnomalyWorker <-->|"Query Metric & Span Baselines via TelemetryQuery"| CH
    AnomalyWorker -->|"Persist Anomalies (Scoped RLS Session)"| PG
    AnomalyWorker -->|"Enqueue RCA Investigation Job"| RedisDB

    RedisDB --> RCAWorker
    RCAWorker <-->|"Walk Callee Topology & Pull Evidence"| CH
    RCAWorker -->|"Create/Update Incident & Evidence (Scoped RLS)"| PG
    RCAWorker --> AlertDispatcher
    AlertDispatcher -->|"Webhook / SMTP Alert"| ClientApplications

    WebUI <-->|"HTTP Cookie Session API"| AppAPI
    AppAPI <-->|"Scoped RLS Connection (SET LOCAL app.current_org_id)"| PG
    AppAPI --> TelemetryQuery
    TelemetryQuery <-->|"SELECT Only (microinsight_app)"| CH
```

---

## 3. Technology Stack & Component Version Pinning

All runtime and framework versions are verified and pinned to current stable releases:

| Component | Pinned Version | Rationale |
| :--- | :--- | :--- |
| **Language Runtime (Backend)** | Python `3.12+` (tested on `3.15.2`) | Fast async execution, robust typing, ecosystem support. |
| **Language Runtime (Frontend)**| Node.js `20+` / `22+` (tested on `v26.13.1`) | Active LTS baseline for Next.js 15 server runtimes. |
| **Web Framework (Backend)** | FastAPI `0.115.6`, Pydantic `2.10.4` | High-throughput async routing, strict request validation. |
| **ORM & Migrations** | SQLAlchemy `2.0.36`, Alembic `1.14.0`, asyncpg `0.30.0` | Asynchronous connection pooling and schema migrations. |
| **Application Database** | PostgreSQL `16.6` | Relational consistency, transactional integrity, `FORCE ROW LEVEL SECURITY`. |
| **Telemetry Storage** | ClickHouse `24.8.5-lts` | Columnar engine for logs, spans, and resource metrics with quantile states. |
| **Cache & Task Queue** | Redis `7.4.1`, redis-py `5.2.1`, ARQ `0.26.1` | Selected queue: **ARQ** for native asyncio job dispatching with zero heavy workers. |
| **ClickHouse Client** | clickhouse-connect `0.8.9` | High-speed vectorized Python client with parameterized query support. |
| **Telemetry Collector** | OpenTelemetry Collector Contrib `0.115.0` | Ingestion pipeline for batching and export formatting. |
| **Frontend Framework** | Next.js `15.1.0` (App Router), React `19.0.0` | React Server Components, streaming UI, route handlers. |
| **Styling & Components** | Tailwind CSS `3.4.17`, shadcn/ui, Lucide Icons | Design tokens matching `docs/DESIGN.md`. |
| **State & Charts** | TanStack Query v5, Recharts `2.15.0`, Framer Motion `11.15.0` | Robust client caching, data visualizations, and accessible motion. |

---

## 4. Telemetry Storage Architecture (ClickHouse)

### Telemetry Storage Decision
We evaluated ClickHouse vs. a separated Grafana stack (Loki + Tempo + Prometheus):
* **Why ClickHouse**: Single operational daemon, uniform SQL syntax, sub-second analytical queries over billions of rows, and cross-signal joins (correlating error logs with span latency in the identical incident time window).
* **Storage Efficiency**: Columnar storage and ZSTD compression achieve high density *(expected 5x–10x compression; unverified until benchmarked)*.

### ClickHouse Tenant Isolation Model
Tenant isolation in ClickHouse is strictly enforced through architecture, not user trust:
1. **No Raw SQL in Handlers**: Route handlers and business logic never construct or execute raw SQL strings against ClickHouse.
2. **Dedicated `TelemetryQueryService`**: All queries are mediated by `TelemetryQueryService` methods (e.g., `query_spans`, `query_logs`, `get_service_topology`). Every query method enforces `org_id: UUID` as an immutable, non-optional parameter passed to parameterized placeholders (`WHERE org_id = {org_id:UUID}`).
3. **Role-Based ClickHouse Accounts**:
   - `microinsight_ingest`: `INSERT`-only privileges on `otel_logs`, `otel_spans`, and `otel_metrics`. Cannot execute `SELECT` or `DROP`.
   - `microinsight_app`: `SELECT`-only privileges on all tables and rollup views. Cannot execute `INSERT`, `UPDATE`, `ALTER`, or `DROP`.
   - `microinsight_admin`: Full privileges, utilized solely during schema initialization and migrations.
4. **Automated Cross-Tenant Test Suite**: Verified in `tests/test_clickhouse_tenancy.py`. Ingests telemetry for Tenant A and Tenant B, executes queries with tampered filters, and asserts Tenant A can never retrieve or observe Tenant B data.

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

-- 4. Windowed Dependency Aggregation Table (Scheduled Quantile State Rollup)
CREATE TABLE IF NOT EXISTS service_dependencies_windowed (
    org_id UUID,
    caller_service LowCardinality(String),
    callee_service LowCardinality(String),
    window_start DateTime,
    call_count UInt64,
    error_count UInt64,
    latency_state AggregateFunction(quantilesExactWeighted(0.5, 0.95, 0.99), UInt64, UInt8)
) ENGINE = AggregatingMergeTree()
PARTITION BY toYYYYMM(window_start)
ORDER BY (org_id, window_start, caller_service, callee_service);
```

---

## 5. Ingestion Tier: OTLP/HTTP Ingest Gateway

The ingestion tier accepts standard OTLP/HTTP payloads (`POST /v1/traces`, `POST /v1/metrics`, `POST /v1/logs`). **MVP is HTTP only** (gRPC deferred to post-MVP).

```mermaid
sequenceDiagram
    autonumber
    participant App as Monitored Service (OTel SDK)
    participant GW as OTLP/HTTP Ingest Gateway
    participant Redis as Redis (Token Bucket & Key Cache)
    participant PG as PostgreSQL (api_keys table)
    participant CH as ClickHouse (microinsight_ingest)

    App->>GW: POST /v1/traces (Header: x-microinsight-api-key)
    GW->>Redis: Check SHA-256(API Key) & Rate Limit
    alt Key Missing or Invalid
        Redis-->>GW: Key Not Found
        GW->>PG: Fallback Query api_keys
        alt Inactive or Bad Key
            PG-->>GW: Unauthorized
            GW-->>App: HTTP 401 Unauthorized
        else Valid Key
            PG-->>Redis: Cache org_id & Quota
        end
    end
    alt Rate Limit Exceeded
        Redis-->>GW: Quota Saturated
        GW-->>App: HTTP 429 Too Many Requests (Retry-After: 10)
    else Key Authorized & Within Quota
        GW->>GW: 1. Validate Payload Size (<= 5MB)<br/>2. Strip Client org_id Attributes<br/>3. Stamp Authenticated org_id Server-Side
        GW->>CH: Bulk INSERT as microinsight_ingest
        CH-->>GW: 200 OK
        GW-->>App: HTTP 200 OK (partialSuccess: null)
    end
```

### Ingestion Rules:
1. **Server-Side `org_id` Stamping**: The gateway parses the incoming OTLP payload, removes any client-supplied `org_id` in resource or span attributes, and injects the authenticated `org_id` into every row.
2. **Cardinality & Payload Caps**:
   - Maximum batch payload size: `5 MB`.
   - Maximum attributes per span/log: `32`. Attribute values exceeding 512 bytes are truncated.
3. **Bounded Buffers & Backpressure**: The ingest gateway enforces bounded internal queues *(expected max memory 512MB)*. If ClickHouse write latencies spike, the gateway sheds load by returning `HTTP 429 Too Many Requests`, prompting standard OTel SDK exponential backoff.

---

## 6. PostgreSQL Multi-Tenant Schema & FORCE Row-Level Security

PostgreSQL 16.6 stores all relational business data. Defense-in-depth is enforced via `FORCE ROW LEVEL SECURITY`.

### Database Roles
1. `microinsight_migrator`: Table owner used only during Alembic schema migrations.
2. `microinsight_app`: Application runtime user. It is a non-superuser, non-owner, and does not have the `BYPASSRLS` privilege.

### Setting Tenant Context
- **Authenticated Web Requests**: The FastAPI authentication dependency reads the session cookie, resolves `org_id`, and executes `SET LOCAL app.current_org_id = :org_id;` on the active connection before invoking route handlers.
- **Pre-Auth Lookups**: Endpoints that run prior to user authentication (`/auth/login`, `/auth/register`, `/auth/verify-email`, `/auth/accept-invite`) query global tables (`users`, `tokens`, `sessions`) that do not possess RLS, or execute dedicated service methods with explicit parameterized filters.
- **Background Workers**: Workers (ARQ) iterate over active organizations (`SELECT id FROM organizations WHERE is_active = true`), and for each tenant create a dedicated session executing `SET LOCAL app.current_org_id = :org_id;`.

### Complete Application Schema Definition

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ ORGANIZATION_MEMBERS : has
    USERS ||--o{ ORGANIZATION_MEMBERS : belongs_to
    ORGANIZATIONS ||--o{ INVITATIONS : issues
    ORGANIZATIONS ||--o{ API_KEYS : issues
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
        uuid org_id FK
        uuid user_id FK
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
        uuid org_id FK
        varchar name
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
        uuid incident_id FK
        uuid anomaly_id FK
        timestamp linked_at
    }

    INCIDENT_EVIDENCE {
        uuid id PK
        uuid org_id FK
        uuid incident_id FK
        varchar evidence_type "observed_fact | correlated_evidence | ai_hypothesis"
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

### Enforcing Row-Level Security
RLS is applied and forced on all tenant tables:
```sql
-- Example applied to all tenant-scoped tables:
ALTER TABLE services ENABLE ROW LEVEL SECURITY;
ALTER TABLE services FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_services ON services
    FOR ALL
    USING (org_id = NULLIF(current_setting('app.current_org_id', true), '')::UUID)
    WITH CHECK (org_id = NULLIF(current_setting('app.current_org_id', true), '')::UUID);
```

---

## 7. Dependency Aggregation & Service Graph Generation

### Caller vs. Callee Terminology
To avoid ambiguity, service interactions are strictly defined:
- **Caller (Upstream Client)**: The service that initiates the network call (`span_kind = CLIENT`). Example: `api-gateway` calling `orders-service`.
- **Callee (Downstream Server)**: The service that receives and processes the request (`span_kind = SERVER`). Example: `orders-service`.
- In the dependency graph, directed edges represent call flow: $\text{Caller} \to \text{Callee}$.

### Scheduled Windowed Aggregation Job
Rather than relying on continuous materialized views, an ARQ background job runs every **1 minute** to compute rollup metrics over 1-minute and 5-minute sliding windows:
1. **Signal Derivation**: Request count, error count, and latency percentiles (p50, p95, p99) are derived exclusively from `otel_spans`. `otel_metrics` is used only for host/runtime metrics (CPU and memory).
2. **Quantile State Rollup**: Latency distribution is computed via `quantilesExactWeightedState(0.5, 0.95, 0.99)(duration_ns, 1)`.
3. **Querying Topology**: When rendering the graph in the UI, `TelemetryQueryService` merges the quantile states using `quantilesExactWeightedMerge(0.95)`.

```sql
-- Scheduled 1-minute job aggregation query
INSERT INTO service_dependencies_windowed
SELECT
    org_id,
    attributes['caller.service'] AS caller_service,
    service_name AS callee_service,
    toStartOfMinute(start_time) AS window_start,
    count() AS call_count,
    countIf(status_code = 'ERROR') AS error_count,
    quantilesExactWeightedState(0.5, 0.95, 0.99)(duration_ns, 1) AS latency_state
FROM otel_spans
WHERE start_time >= now() - INTERVAL 2 MINUTE
  AND start_time < now() - INTERVAL 1 MINUTE
  AND span_kind = 'SERVER'
  AND has(attributes, 'caller.service')
GROUP BY org_id, caller_service, callee_service, window_start;
```

---

## 8. Anomaly Detection Engine (v1)

### Baseline Strategy: Median and MAD
To ensure robustness against extreme outliers during incidents, the anomaly detection engine employs non-parametric median and Median Absolute Deviation (MAD) rather than Gaussian mean/standard deviation.

1. **Evaluation Interval**: Runs every **1 minute** over the most recent completed 5-minute bucket.
2. **Trailing Window**: Rolling **24-hour trailing window** divided into 5-minute buckets.
3. **Seasonality**: Diurnal and weekly seasonality modeling (SARIMA, Prophet) is **deferred post-MVP**.
4. **Minimum Samples**: Requires at least $N_{\text{min}} = 36$ buckets (3 hours of operational data).
5. **Modified Z-Score Formulation**:
   For observations $X = \{x_1, x_2, \dots, x_N\}$ in the trailing window:
   $$\tilde{x} = \text{median}(X)$$
   $$\text{MAD} = \text{median}(|x_i - \tilde{x}|)$$
   $$M_i = \frac{0.6745 \cdot (x_i - \tilde{x})}{\max(\text{MAD}, \epsilon)}$$
   where $\epsilon = 10^{-4}$ prevents division by zero in zero-variance conditions.
6. **Consecutive-Cycle Confirmation**: An anomaly is triggered only when $|M_i| > 3.5$ for **$K = 2$ consecutive evaluation intervals**.
7. **Cold-Start Fallback**: If $N < N_{\text{min}}$, static heuristic rules apply:
   - Span error rate $> 5.0\%$ for 2 consecutive cycles.
   - p95 latency $> 2000\text{ ms}$ and $> 3 \times$ median for 2 consecutive cycles.

---

## 9. Root Cause Analysis (RCA v1) & Confidence Formula

### Root Cause Definition
The root cause is defined as:
> **The deepest anomalous callee in the directed dependency graph that became anomalous first (earliest anomaly onset timestamp $t_{\text{onset}}$).**

```mermaid
flowchart TD
    Client["Client Traffic"] --> Gateway["api-gateway (Caller)\n[Onset: 14:02:15 UTC | Error: 12%]"]
    Gateway --> OrderSvc["order-service (Caller & Callee)\n[Onset: 14:01:45 UTC | Error: 28%]"]
    OrderSvc --> PaymentSvc["payment-service (Callee)\n[Onset: 14:00:10 UTC | Error: 95%]"]
    OrderSvc --> InventorySvc["inventory-service (Callee)\n[Healthy | Error: 0%]"]

    classDef anomalous fill:#ff453a22,stroke:#ff453a,stroke-width:2px;
    classDef rootCause fill:#ff453a44,stroke:#ff453a,stroke-width:3px;
    classDef healthy fill:#30d15822,stroke:#30d158,stroke-width:2px;

    class Gateway anomalous;
    class OrderSvc anomalous;
    class PaymentSvc rootCause;
    class InventorySvc healthy;
```

### RCA Confidence Score Formula
When synthesizing an incident diagnosis, the engine computes a composite confidence score $C \in [0.0, 1.0]$:

$$\text{Confidence Score} = w_{\text{topo}} \cdot C_{\text{topo}} + w_{\text{temp}} \cdot C_{\text{temp}} + w_{\text{logs}} \cdot C_{\text{logs}} + w_{\text{dev}} \cdot C_{\text{dev}}$$

Weights:
$$w_{\text{topo}} = 0.35, \quad w_{\text{temp}} = 0.25, \quad w_{\text{logs}} = 0.25, \quad w_{\text{dev}} = 0.15 \quad (\sum w_i = 1.0)$$

#### Inputs Defined:
1. **$C_{\text{topo}}$ (Topological Depth & Isolation)**:
   - $1.0$: Candidate is a terminal callee (sink node) with no downstream callees exhibiting anomalies.
   - $0.7$: Candidate has downstream callees, but none are anomalous.
   - $0.2$: Downstream callees of the candidate are also anomalous.
2. **$C_{\text{temp}}$ (Temporal Precedence)**:
   - Evaluates anomaly onset timestamps $t_{\text{onset}}$:
     $$C_{\text{temp}} = \begin{cases} 
     1.0 & \text{if } t_{\text{onset}}(\text{candidate}) \le \min_{v \in \text{affected}} t_{\text{onset}}(v) - 30\text{s} \\
     0.6 & \text{if candidate onset is within 30s of other services} \\
     0.1 & \text{if another affected service was anomalous prior to candidate}
     \end{cases}$$
3. **$C_{\text{logs}}$ (Error Log Correlation)**:
   - Fraction of error spans with trace-correlated `ERROR`/`FATAL` logs matching known failure patterns (e.g. `ConnectionRefused`, `Timeout`, `OOMKilled`, `Deadlock`, HTTP 5xx):
     $$C_{\text{logs}} = \min\left(1.0, \frac{\text{Correlated Error Logs}}{\max(1, \text{Error Spans})}\right)$$
4. **$C_{\text{dev}}$ (Anomaly Severity Magnitude)**:
   - Normalized modified Z-score of the primary metric anomaly:
     $$C_{\text{dev}} = \min\left(1.0, \max\left(0.0, \frac{|M_i| - 3.5}{6.5}\right)\right)$$

#### Diagnostic Thresholds:
- **$\text{Confidence Score} \ge 0.65$**: High-confidence diagnosis. Output Probable Root Cause.
- **$0.40 \le \text{Confidence Score} < 0.65$**: Moderate-confidence hypothesis. Tagged as Inferred Hypothesis.
- **$\text{Confidence Score} < 0.40$**: Insufficient evidence. Output **"Further investigation required"** and list observed facts without speculating.

---

## 10. Complete API Endpoint Specification

All endpoints except pre-auth and OTLP ingestion require an authenticated session cookie (`microinsight_session`).

### 1. Ingestion Gateway (OTLP/HTTP - Public with API Key)
- `POST /v1/traces` - Ingest OTLP spans (Header: `x-microinsight-api-key`)
- `POST /v1/metrics` - Ingest OTLP resource metrics (Header: `x-microinsight-api-key`)
- `POST /v1/logs` - Ingest OTLP logs (Header: `x-microinsight-api-key`)

### 2. Authentication & Sessions (Pre-Auth / User Context)
- `POST /api/v1/auth/register` - Create user and default organization
- `POST /api/v1/auth/verify-email` - Confirm email via verification token
- `POST /api/v1/auth/login` - Authenticate with email/password; returns httpOnly session cookie
- `POST /api/v1/auth/logout` - Invalidate session in Redis and PostgreSQL
- `POST /api/v1/auth/password-reset-request` - Send password reset email
- `POST /api/v1/auth/password-reset-confirm` - Reset password with token
- `GET /api/v1/auth/me` - Get current authenticated user and active org membership
- `GET /api/v1/auth/sessions` - List active user sessions
- `DELETE /api/v1/auth/sessions/{id}` - Revoke a specific session

### 3. Organizations & Membership (Tenant Context)
- `GET /api/v1/orgs/current` - Get active organization details
- `PATCH /api/v1/orgs/current` - Update organization name/slug (Owner role)
- `GET /api/v1/orgs/members` - List organization members
- `POST /api/v1/orgs/invites` - Invite new member (Owner role)
- `DELETE /api/v1/orgs/invites/{id}` - Revoke invitation (Owner role)
- `POST /api/v1/orgs/invites/{token}/accept` - Accept invitation and join organization

### 4. Ingestion API Keys
- `GET /api/v1/api-keys` - List API keys (prefix, name, last used)
- `POST /api/v1/api-keys` - Generate new API key (returns raw key once, Owner role)
- `DELETE /api/v1/api-keys/{id}` - Revoke API key (Owner role)

### 5. Services & Topology
- `GET /api/v1/services` - List services with health status and last seen timestamp
- `GET /api/v1/services/{id}` - Service details and current metrics
- `GET /api/v1/services/topology` - Dependency graph (nodes, directed edges, call volume, error rate, p95)

### 6. Telemetry Explorer (Mediated by TelemetryQueryService)
- `GET /api/v1/telemetry/spans` - Search spans with filters (service, trace_id, status, time range)
- `GET /api/v1/telemetry/spans/{trace_id}` - Full trace waterfall
- `GET /api/v1/telemetry/logs` - Search logs (service, severity, text query, time range)
- `GET /api/v1/telemetry/metrics` - Fetch resource metrics (CPU, memory)

### 7. Anomalies & Incidents
- `GET /api/v1/anomalies` - List detected anomalies
- `GET /api/v1/incidents` - List incidents (status, severity, time range)
- `GET /api/v1/incidents/{id}` - Incident details, RCA diagnosis, and evidence list
- `PATCH /api/v1/incidents/{id}/status` - Acknowledge, resolve, or reopen incident
- `PATCH /api/v1/incidents/{id}/assign` - Assign incident to team member
- `GET /api/v1/incidents/{id}/timeline` - Fetch audit log of incident events

### 8. Alerts & Notifications
- `GET /api/v1/alerts/destinations` - List configured alert destinations (Slack, Email)
- `POST /api/v1/alerts/destinations` - Create alert destination (Owner role)
- `DELETE /api/v1/alerts/destinations/{id}` - Remove destination (Owner role)
- `POST /api/v1/alerts/test` - Dispatch test alert to verify webhook/email

### 9. Health & Diagnostics
- `GET /healthz` - Liveness probe
- `GET /readyz` - Readiness probe (checks PostgreSQL, ClickHouse, and Redis connectivity)

---

## 11. Repository Structure

```
MicroInsight/
├── Makefile                     # make up, make down, make test
├── docker-compose.yml           # PostgreSQL, ClickHouse, Redis, Ingest, App, Web
├── .env.example                 # Documented template for all required variables
├── .gitignore                   # Excludes .env, build outputs, node_modules, caches
├── PROJECT_STATUS.md            # Living source of truth for task completion & eval metrics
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
│       │   └── database.py      # Async SQLAlchemy engine with RLS session manager
│       ├── models/              # SQLAlchemy ORM models
│       ├── schemas/             # Pydantic v2 validation models
│       ├── api/                 # Route controllers (auth, orgs, services, incidents)
│       ├── ingest/              # OTLP/HTTP Ingest Gateway & server-side org_id stamper
│       ├── query/
│       │   └── telemetry.py     # TelemetryQueryService (strict org_id parameterization)
│       └── notifications/       # Mockable Slack/Email alert dispatcher
├── ai-engine/
│   ├── Dockerfile
│   ├── pyproject.toml
│   └── engine/
│       ├── worker.py            # ARQ background worker entrypoint
│       ├── topology.py          # Scheduled dependency graph window aggregation
│       ├── anomaly.py           # Median/MAD baseline and modified Z-score detection
│       └── rca.py               # Dependency graph traversal and confidence calculator
├── frontend/
│   ├── Dockerfile
│   ├── package.json             # Next.js 15, Tailwind, shadcn/ui dependencies
│   ├── tsconfig.json
│   ├── tailwind.config.ts       # Central design tokens from docs/DESIGN.md
│   └── src/
│       ├── app/                 # Next.js App Router pages
│       ├── components/          # UI components (shell, cards, charts, topology)
│       ├── hooks/               # TanStack Query data fetching hooks
│       └── lib/                 # Typed API client with sample data indicators
├── infra/
│   ├── clickhouse/
│   │   └── init_db.sql          # ClickHouse DDL & user permission scripts
│   ├── postgres/
│   │   └── init_rls.sql         # Role creation & RLS initialization scripts
│   └── otel-collector/
│       └── config.yaml          # Standard OTel Collector configuration
└── tests/
    ├── conftest.py              # Pytest fixtures and test database containers
    ├── test_auth.py             # Registration, login, sessions, password reset
    ├── test_postgres_rls.py     # Multi-tenant cross-tenant read/write isolation
    ├── test_clickhouse_tenancy.py # ClickHouse org_id isolation verification
    ├── test_ingest_gateway.py   # Ingest authentication, rate limits, org_id stamping
    ├── test_anomaly_detection.py# Synthetic series verification of Median/MAD
    ├── test_rca_engine.py       # Known graph fault injection & confidence verification
    └── evaluation/              # Fault-injection benchmark suite against demo microservices
```

---

## 12. Architectural Assumptions & Risk Mitigations

### Assumptions
1. **OTLP Standard Adherence**: Client microservices emit telemetry complying with OpenTelemetry HTTP Semantic Conventions.
2. **Synchronized Clocks**: System clocks across client nodes and MicroInsight infrastructure are synchronized via NTP *(expected drift $< 500\text{ms})$*.
3. **UTC Timestamps**: All telemetry timestamps are stored and processed in UTC.
4. **Single Region / Modular Monolith**: MicroInsight runs as a modular monolith deployed in a single region for MVP.

### Risks and Mitigations

| Risk | Impact | Mitigation Strategy |
| :--- | :--- | :--- |
| **ClickHouse Small Batch Amplification** | Degradation of ClickHouse merge tree performance if clients send frequent tiny payloads. | Ingest gateway buffers incoming spans in memory and flushes in batches of $\ge 5,000$ rows or every 2 seconds. |
| **High-Cardinality Attribute Explosion** | Memory exhaustion or disk bloat from untrusted span attributes. | Gateway enforces strict attribute limits: max 32 attributes per item, max 512 bytes per value. Drops nested JSON objects. |
| **Cascading Incident Storms** | A single database outage triggers dozens of simultaneous incidents across callers. | Incident grouping engine correlates anomalies sharing connected edges in the dependency graph into a single Incident. |
| **Cold-Start Outlier Poisoning** | Insufficient metric history producing high false positive rates. | Minimum threshold of 36 sample buckets ($3\text{ hours}$) required before statistical baseline activates. Static rule fallback applies during warmup. |
| **Tenant Data Leakage** | Compromised user or SQL injection exposing cross-tenant telemetry. | Three-tier isolation: Server-side gateway stamping, mandatory parameterized query service (no raw SQL), and PostgreSQL `FORCE ROW LEVEL SECURITY`. |
