# MicroInsight: Architecture & Technical Specification (MVP)

## 1. System Overview & Core Principles

MicroInsight is a multi-tenant observability and root-cause analysis (RCA) platform built for small engineering teams (5–30 engineers) running 5–30 microservices without dedicated SRE support. 

### Core Promise
Reduce time-to-root-cause during incidents by ingesting standard OpenTelemetry data, constructing real-time service dependency graphs, detecting statistical anomalies, and synthesizing evidence-backed, explainable diagnoses.

### Key Architectural Principles
1. **Explainable RCA Over Black-Box AI**: Every hypothesis must link to concrete, retrievable telemetry (traces, error logs, metric deviations). Correlation is never presented as proven causation. When evidence is insufficient, state "Further investigation required."
2. **Unified Telemetry Storage**: Use a single, high-performance analytical engine (ClickHouse) for logs, traces, and metrics to eliminate the operational complexity of managing separate engines (Loki, Tempo, Prometheus).
3. **Defense-in-Depth Multi-Tenancy**: Tenant isolation is enforced at the network ingress, application authorization layer, and database layer (PostgreSQL Row-Level Security).
4. **Untrusted Telemetry & Backpressure**: All incoming telemetry payloads are bounded, validated, rate-limited, and buffered. High traffic or spam will not cause out-of-memory (OOM) failures or noisy neighbor impact.
5. **Data Honesty**: No fabricated demo data. Any synthetic or mock data is explicitly labeled "Sample data".

---

## 2. High-Level Architecture Diagram

```mermaid
flowchart TD
    subgraph ClientApplications["Client Microservices (OTel SDK)"]
        S1["Service A (Frontend)"]
        S2["Service B (API Gateway)"]
        S3["Service C (Auth / Users)"]
        S4["Service D (Payments / DB)"]
    end

    subgraph Ingestion["Ingestion Tier"]
        Collector["OpenTelemetry Collector\n(OTLP Receiver gRPC:4317 / HTTP:4318)"]
        AuthProcessor["Custom OTel Auth Extension / Reverse Proxy\n(Validates x-microinsight-api-key)"]
    end

    subgraph Storage["Storage Tier"]
        PG[("PostgreSQL 16\n(App Data, Orgs, Users,\nIncidents, RLS Enabled)")]
        CH[("ClickHouse 24.x\n(Logs, Spans, Metrics,\nDependency Materialized Views)")]
        Redis[("Redis 7.x\n(Rate Limiting, Ingestion Buffers,\nTask Queues / PubSub)")]
    end

    subgraph BackendServices["MicroInsight Monolith Backend (FastAPI)"]
        IngestAPI["Ingestion & Key Validator"]
        AppAPI["Application REST API\n(Auth, Tenancy, Orgs, Services)"]
        GraphEngine["Topology & Graph Builder\n(Trace Aggregator)"]
        AlertEngine["Alert Dispatcher\n(Slack, Email Interface)"]
    end

    subgraph AIEngine["Intelligence Tier (Python Engine)"]
        AnomalyWorker["Anomaly Detector\n(Rolling Baseline + Z-Score)"]
        RCAWorker["RCA Synthesizer\n(Upstream Traversal + Ranking)"]
    end

    subgraph FrontendApp["Frontend Tier"]
        WebUI["Next.js 15 App Router\n(TypeScript, Tailwind, shadcn/ui)"]
    end

    ClientApplications -->|"OTLP Traces / Metrics / Logs"| Collector
    Collector --> AuthProcessor
    AuthProcessor -->|"Validate Key & Quota"| IngestAPI
    Collector -->|"Batched Columnar Write"| CH

    AnomalyWorker <-->|"Query Metric/Trace Baselines"| CH
    AnomalyWorker -->|"Record Detected Anomalies"| PG
    AnomalyWorker -->|"Trigger Incident Evaluation"| RCAWorker

    RCAWorker <-->|"Walk Dependencies & Fetch Evidence"| CH
    RCAWorker -->|"Create/Update Incident with Diagnosis"| PG
    RCAWorker -->|"Notify On Incident"| AlertEngine

    AppAPI <-->|"Tenant Scoped Queries (RLS)"| PG
    AppAPI <-->|"Explore Logs, Traces, Metrics"| CH
    WebUI <-->|"HTTP / SSE Session API"| AppAPI
```

---

## 3. Technology Stack & Component Justification

| Component | Technology | Rationale |
| :--- | :--- | :--- |
| **Frontend** | Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS, shadcn/ui | Premium developer experience, server components for fast initial load, strict type safety, responsive tokens matching docs/DESIGN.md. |
| **Core API & Ingestion** | FastAPI, Pydantic v2, SQLAlchemy 2 (Async), Alembic | High-throughput asynchronous Python framework, native OpenAPI schemas, robust validation for untrusted payloads. |
| **Telemetry Storage** | ClickHouse 24.x | **Unified telemetry store**. Massive write throughput, columnar compression (5x–10x), sub-second analytical queries over billions of spans/logs, eliminates 3 separate storage clusters. |
| **Application Database**| PostgreSQL 16 | Relational consistency for organizational hierarchies, user identities, API keys, and incident state with native Row Level Security (RLS). |
| **Cache & Ingestion Buffer**| Redis 7.x | Sliding-window rate limiting, token bucket per API key, temporary session tokens, and celery/arq background tasks. |
| **Telemetry Collector** | OpenTelemetry Collector Contrib | Standard OTLP protocol support (HTTP/gRPC), memory limiter, batch processor, retry queues. No proprietary agent required. |
| **Intelligence Engine**| Python (pandas, numpy, networkx, scikit-learn) | Vectorized time-series analysis for rolling baselines, graph traversal algorithms for service topology, and explainable statistical RCA. |

---

## 4. Telemetry Storage Architecture (Why ClickHouse)

### Telemetry Storage Decision
We evaluated two primary approaches for telemetry storage:
1. **Separated Grafana Stack**: Loki (logs) + Tempo (traces) + Prometheus/Mimir (metrics).
2. **Unified Analytical Store**: ClickHouse for all three signals.

**Decision: ClickHouse as the single telemetry engine.**

### Justification:
* **Operational Simplicity for Small Teams**: Running Loki, Tempo, and Prometheus requires 3 distinct daemons, 3 storage backends (often S3 or local volumes with disparate retention formats), and 3 query languages (LogQL, TraceQL, PromQL). For an engineering team of 5–30 engineers, this is an immense maintenance burden. ClickHouse runs as a single lightweight container in Docker Compose and handles all three signals via standard ANSI SQL.
* **Correlated Root Cause Analysis (Cross-Signal Joins)**: RCA requires pulling error logs, trace spans, and metric anomalies across the exact same 15-minute incident window for an anomalous service. In ClickHouse, this can be executed via a single SQL query joining `otel_logs` and `otel_traces` on `trace_id` and filtering by `service_name` and `timestamp`. In a separated stack, the application must orchestrate 3 distinct network queries and join them in memory.
* **Storage Efficiency & Performance**: ClickHouse columnar storage and ZSTD/DoubleDelta compression yield 80%+ disk savings compared to row-oriented or JSON stores.

### ClickHouse Schemas

```sql
-- Database: microinsight_telemetry

-- 1. Logs Table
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

-- 2. Traces / Spans Table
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

-- 3. Metrics Table
CREATE TABLE IF NOT EXISTS otel_metrics (
    org_id UUID,
    service_name LowCardinality(String),
    metric_name LowCardinality(String),
    timestamp DateTime64(3, 'UTC'),
    value Float64,
    attributes Map(LowCardinality(String), String)
) ENGINE = MergeTree()
PARTITION BY toYYYYMM(timestamp)
ORDER BY (org_id, metric_name, service_name, timestamp)
TTL timestamp + INTERVAL 30 DAY;

-- 4. Materialized Dependency Graph Edges (Aggregated from Traces)
CREATE TABLE IF NOT EXISTS service_dependencies_mv (
    org_id UUID,
    source_service LowCardinality(String),
    target_service LowCardinality(String),
    window_start DateTime,
    call_count SimpleAggregateFunction(sum, UInt64),
    error_count SimpleAggregateFunction(sum, UInt64),
    duration_ns_sum SimpleAggregateFunction(sum, UInt64)
) ENGINE = AggregatingMergeTree()
PARTITION BY toYYYYMM(window_start)
ORDER BY (org_id, window_start, source_service, target_service);
```

---

## 5. PostgreSQL Application Schema & Tenant Isolation

All application tables reside in PostgreSQL 16. Tenant isolation is enforced through two mandatory mechanisms:
1. **Application-Level Scoping**: Every query generated by SQLAlchemy includes an explicit `WHERE org_id = :current_org_id` filter via an audited multi-tenant repository layer.
2. **PostgreSQL Row-Level Security (RLS)**: Enforced as defense-in-depth on all tenant-specific tables.

```sql
-- Tenant Context Setup in Session
-- Executed upon acquiring a connection from the pool:
-- SET LOCAL app.current_org_id = '<uuid>';
```

### Core Schema Definition

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ ORGANIZATION_MEMBERS : has
    USERS ||--o{ ORGANIZATION_MEMBERS : belongs_to
    ORGANIZATIONS ||--o{ API_KEYS : issues
    ORGANIZATIONS ||--o{ SERVICES : owns
    SERVICES ||--o{ ANOMALIES : experiences
    ORGANIZATIONS ||--o{ INCIDENTS : tracks
    INCIDENTS ||--o{ INCIDENT_EVIDENCE : contains
    ORGANIZATIONS ||--o{ ALERT_DESTINATIONS : configures

    ORGANIZATIONS {
        uuid id PK
        varchar name
        varchar slug UK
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
        float baseline_mean
        float baseline_std
        float observed_value
        float z_score
        timestamp detected_at
        varchar status "active | resolved"
    }

    INCIDENTS {
        uuid id PK
        uuid org_id FK
        uuid root_service_id FK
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

    INCIDENT_EVIDENCE {
        uuid id PK
        uuid incident_id FK
        varchar evidence_type "observed_fact | correlated_evidence | ai_hypothesis"
        varchar source "metric | log | trace | graph"
        text description
        jsonb payload_reference
        timestamp observed_at
    }

    ALERT_DESTINATIONS {
        uuid id PK
        uuid org_id FK
        varchar type "slack | email"
        jsonb configuration
        boolean is_active
    }
```

### PostgreSQL RLS Policy Example
```sql
ALTER TABLE services ENABLE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_services ON services
    FOR ALL
    USING (org_id = NULLIF(current_setting('app.current_org_id', true), '')::UUID)
    WITH CHECK (org_id = NULLIF(current_setting('app.current_org_id', true), '')::UUID);
```

---

## 6. Telemetry Ingestion, Validation & Backpressure

Telemetry is ingested via standard OpenTelemetry Collector without custom vendor agents.

```mermaid
sequenceDiagram
    autonumber
    participant App as Monitored Service (OTel SDK)
    participant OTel as OpenTelemetry Collector
    participant Redis as Redis (Rate Limiter / Buffer)
    participant API as FastAPI Ingest Auth
    participant CH as ClickHouse Telemetry Store

    App->>OTel: Export OTLP/HTTP or gRPC (Header: x-microinsight-api-key)
    OTel->>API: HTTP Auth Extension Check Key
    API->>Redis: Check Key validity & Sliding Window Rate Limit
    alt Rate Limit Exceeded or Invalid Key
        Redis-->>API: Limit Exceeded (HTTP 429 / 401)
        API-->>OTel: Deny
        OTel-->>App: 429 Too Many Requests (Retry-After header)
    else Key Valid & Quota Available
        Redis-->>API: Authorized
        API-->>OTel: 200 OK (org_id context injected)
        OTel->>OTel: BatchProcessor + MemoryLimiter (Bounded buffer)
        OTel->>CH: Batch Insert (Logs, Spans, Metrics)
    end
```

### Ingestion Defense Rules:
1. **Per-Org Ingestion Keys**: Telemetry payloads must supply `x-microinsight-api-key`. Keys are hashed with SHA-256 in the database.
2. **Cardinality & Payload Caps**:
   - Max payload size: 5 MB per batch.
   - Max attributes per log/span: 32 attributes. Oversized attributes are truncated to 512 characters.
   - High cardinality tags (e.g. user IDs, arbitrary UUIDs) are sanitized into low-cardinality keys.
3. **Bounded Buffers & Memory Limiter**:
   - OTel Collector config defines `memory_limiter`: check interval 1s, limit 400 MiB, spike limit 100 MiB.
   - Drop/backpressure behavior: If buffer saturates, collector returns HTTP 429 to clients, forcing exponential backoff. System memory never grows unbounded.

---

## 7. Service Dependency Graph Generation

Service topology is constructed dynamically from trace spans rather than static configuration.

```mermaid
flowchart LR
    SpanClient["Client Span\n(service: 'api-gateway'\nkind: CLIENT\ntarget: 'http://auth/login')"]
    SpanServer["Server Span\n(service: 'auth-service'\nkind: SERVER\nparent: client_span_id)"]

    SpanClient -.->|"RPC / HTTP Link"| SpanServer
    SpanServer --> TopologyAggregator["Topology Aggregator\n(Windowed 1-min / 5-min buckets)"]
    TopologyAggregator --> EdgeRecord["Edge: (api-gateway -> auth-service)\n- Call Volume: 14,200 reqs\n- Error Count: 312 errors\n- p95 Latency: 184ms"]
    EdgeRecord --> GraphView["Real-Time Dependency Graph in UI"]
```

### Edge Calculation Rules:
1. Every time a `CLIENT` span pairs with a `SERVER` span matching `span.parent_span_id == client.span_id`, an edge $(S_{\text{client}} \to S_{\text{server}})$ is created.
2. When downstream traces lack explicit parent headers (e.g., direct DB queries, Redis calls), synthetic downstream nodes (e.g. `postgres:orders_db`, `redis:cache`) are inferred from semantic attributes (`db.system`, `net.peer.name`).
3. Metrics computed per edge:
   - Request rate (RPS)
   - Error rate percentage ($\text{errors} / \text{total}$)
   - p95 latency across the selected time range.

---

## 8. Anomaly Detection (v1)

The anomaly detection worker operates periodically on rolling windows over ClickHouse telemetry metrics.

### Monitored Dimensions
1. **HTTP/RPC Latency**: p95 and p99 response duration.
2. **Error Rate**: Percentage of spans and logs with status `ERROR` or HTTP $5xx$.
3. **Throughput / Request Volume**: Sudden drop ($> 80\%$ drop indicates network partition or upstream failure) or sudden spike ($> 300\%$ indicates DDoS or retry storms).
4. **System Resources**: CPU and memory utilization reported via OTel host/container metrics.

### Algorithm (Statistical Z-Score with Rolling Baselines)
For metric value $x_t$ at timestamp $t$:
1. Calculate rolling mean $\mu_{24h}$ and rolling standard deviation $\sigma_{24h}$ over identical time-of-day/day-of-week windows (excluding active incident periods).
2. Compute the Z-Score:
   $$Z(x_t) = \frac{x_t - \mu_{24h}}{\max(\sigma_{24h}, \epsilon)}$$
   where $\epsilon$ is a minimum floor to prevent division by zero in zero-variance periods.
3. Anomaly condition: $|Z(x_t)| > Z_{\text{threshold}}$ (default sensitivity = $3.0$).
4. **Cold Start & Insufficient History Fallback**: If history is $< 24$ hours, fallback to rule-based static thresholds:
   - Error rate $> 5.0\%$ for $> 2$ consecutive evaluation cycles.
   - p95 Latency $> 3 \times$ median baseline or $> 2000\text{ ms}$.

---

## 9. Root Cause Analysis (RCA v1) Specification

When an anomaly fires, the RCA Engine executes the following deterministic 6-step investigation:

```mermaid
flowchart TD
    Trigger["Anomaly Detected on Service D (Error Rate: 34%)"] --> Step1["1. Identify Incident Scope & Time Window [t0 - 15m, t0 + 5m]"]
    Step1 --> Step2["2. Build Local Topology Subgraph (Ancestors & Descendants)"]
    Step2 --> Step3["3. Walk Dependency Graph Upstream to Find Root Anomalous Service"]
    Step3 --> Step4["4. Extract Correlated Evidence (Traces, Error Logs, Metric Spikes)"]
    Step4 --> Step5["5. Rank Root Cause Hypotheses & Compute Confidence Score"]
    Step5 --> Step6["6. Synthesize Diagnosis with Strict Evidence Categorization"]
```

### Diagnosis Categorization (Strictly Enforced)
To guarantee data honesty and transparency, all output is partitioned into four distinct categories:
1. **Observed Facts**: Data points directly observed in raw telemetry without transformation (e.g. `auth-service returned HTTP 500 on 420 requests between 14:10 and 14:15 UTC`).
2. **Correlated Evidence**: Statistical or temporal co-occurrences (e.g. `PostgreSQL query latency on orders_db increased 450% concurrent with auth-service error spike`).
3. **Inferred Hypothesis**: System-generated synthesis clearly labeled as **Inference** (e.g. `Hypothesis: Database connection pool exhaustion in orders_db caused cascading timeouts in auth-service and checkout-service`).
4. **Recommended Remediation**: Actionable engineering steps (e.g. `Inspect active connections in orders_db and check pg_stat_activity for locked transactions`).

If evidence confidence is below threshold ($< 0.40$), the engine outputs **"Further investigation required"** and presents the observed facts without speculating.

---

## 10. Incidents, Grouping & Notification Interfaces

### Incident Lifecycle
- **Deduplication / Grouping**: Anomalies occurring within 10 minutes across connected services in the dependency graph are aggregated into a single `Incident` rather than triggering multiple independent alerts.
- **States**: `Open` $\to$ `Acknowledged` $\to$ `Resolved` (with support for `Reopen`).
- **Assignment**: Team members can be assigned ownership directly from the UI.

### Notification Architecture (Mockable Interface)
Notifications are designed behind an abstract Python interface to allow unit testing and local development without external credentials:

```python
from abc import ABC, abstractmethod
from pydantic import BaseModel

class IncidentAlertPayload(BaseModel):
    org_id: str
    incident_id: str
    title: str
    severity: str
    root_service: str
    confidence_score: float
    summary: str

class NotificationProvider(ABC):
    @abstractmethod
    async def send_incident_alert(self, destination: dict, payload: IncidentAlertPayload) -> bool:
        pass
```
Implementations:
- `SlackWebhookProvider`: Formats payload into Slack Block Kit cards.
- `EmailNotificationProvider`: Sends transactional alerts via SMTP / SendGrid.
- `MockNotificationProvider`: Logs notification payloads to stdout and test inspection queues; active in tests and dev environments.

---

## 11. Evaluation & Fault-Injection Harness

To ensure credibility, MicroInsight does not make unmeasured claims regarding anomaly detection and RCA performance.

### Fault Injection Suite
A dedicated test harness injects synthetic faults into an instrumented microservices environment (based on the OpenTelemetry Demo):
1. **Fault 1: Upstream Database Slowdown** (Injected $2000\text{ms}$ delay in database queries).
2. **Fault 2: Crashing / Panic Service** (Inject fatal unhandled exception / HTTP 500 in auth-service).
3. **Fault 3: Memory Leak / Resource Exhaustion** (Progressive memory allocation leading to OOM-kill).
4. **Fault 4: Cascading Latency Spike** (Inject downstream latency to verify RCA attributes root cause to the origin, not downstream victims).

### Measured Metrics Recorded in `PROJECT_STATUS.md`:
* **Detection Latency**: Time from fault injection to anomaly trigger (target: $< 60$ seconds).
* **Anomaly Detection Precision & Recall**: False positive rate on normal traffic vs true positive rate under injected faults.
* **RCA Top-1 Accuracy**: Does the RCA engine rank the true faulty service as the #1 candidate?
* **RCA Top-3 Accuracy**: Is the true root cause within the top-3 ranked hypotheses?

---

## 12. Security Architecture

1. **Authentication**: Argon2id password hashing with salt. Short-lived signed JWT session tokens stored in secure, `httpOnly`, `SameSite=Lax` cookies.
2. **Authorization**: Explicit role checks (`Owner`, `Member`) on administrative endpoints. Resource ID checks (`WHERE org_id = current_org_id`) on all read/write endpoints.
3. **PostgreSQL Row-Level Security (RLS)**: Enforces tenant isolation at the database connection level.
4. **XSS & Log Safety**: All logs and trace payloads rendered in the UI are sanitized and treated as untrusted text strings to prevent stored XSS.
5. **No Hardcoded Secrets**: Secrets are loaded strictly via `.env` files. `.env.example` is maintained with mock values.

---

## 13. UI Architecture & Design System Alignment

The frontend adheres to `docs/DESIGN.md`:
- **Tokens**: Semantic CSS variables configured in Tailwind theme (`bg`, `surface`, `accent`, `text`, `status`).
- **Typography**: Geist Sans + Geist Mono with tabular numbers (`tabular-nums`) for all performance metrics.
- **Glass Usage**: Translucent backdrop-blur reserved solely for floating toolbars, Cmd+K command palette, and modal overlays. Cards and tables remain opaque for high legibility.
- **Data Honesty**: A persistent badge "Sample data" is displayed whenever telemetry is sourced from synthetic or mock providers.
