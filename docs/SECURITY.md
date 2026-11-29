# MicroInsight Platform Security Architecture & Controls

**Document Version:** 1.0.0  
**Status:** Production Hardened  
**Last Updated:** November 2026  

---

## 1. Executive Summary & Threat Model

MicroInsight is a multi-tenant observability and root-cause analysis (RCA) platform ingesting high-throughput OpenTelemetry traces, logs, and metrics. The platform is architected around **defense-in-depth**, **zero implicit trust between tenants**, and **strict server-side enforcement**.

### Key Threat Vectors Addressed
1. **Cross-Tenant Data Leakage:** Accidental or malicious exposure of traces, metrics, logs, services, or incidents across organization boundaries.
2. **Server-Side Request Forgery (SSRF):** Exploitation of outbound webhook alert dispatchers to probe cloud metadata endpoints (e.g., `169.254.169.254`), private RFC 1918 subnets, or internal infrastructure.
3. **Authentication & Session Hijacking:** Credential enumeration, token theft via XSS, CSRF attacks on mutating actions, and stale session retention post-revocation.
4. **Denial of Service (DoS) & Resource Exhaustion:** Malicious or runaway telemetry ingestion overwhelming ClickHouse memory/disk or PostgreSQL query engines.
5. **Data Tampering & Ingestion Spoofing:** Forging tenant identifiers (`org_id`) in client-submitted telemetry payloads.

---

## 2. Multi-Tenancy & Data Isolation

### 2.1 PostgreSQL Row Level Security (RLS)
MicroInsight enforces PostgreSQL Row-Level Security at the database engine level. Frontend or API-level filters are never trusted as the sole boundary.

- **Mandatory Policy Enforcement:** Every tenant-scoped table has both `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` set:
  - Tables: `organization_members`, `invitations`, `anomaly_settings`, `api_keys`, `services`, `incidents`, `incident_hypotheses`, `incident_evidence`, `alert_destinations`, `alert_rules`, `alert_history`, `events`.
- **Session Pinning:** Database operations are wrapped in `tenant_transaction(org_id)` which executes:
  ```sql
  SELECT set_config('app.current_org_id', $1, true);
  ```
- **Policy Definition:**
  ```sql
  CREATE POLICY tenant_isolation_policy ON <table>
    AS RESTRICTIVE
    USING (org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);
  ```
- **Role Isolation:** The application runtime connects as `microinsight_app`, which does NOT hold `BYPASSRLS` privileges. Migration operations execute under a separate `microinsight_migrator` role.

### 2.2 ClickHouse Telemetry Isolation
ClickHouse stores raw spans (`otel_spans`), logs (`otel_logs`), and aggregated rollups (`service_metrics_1m`, `service_dependencies_windowed`).
- **Org ID Server Stamping:** Incoming telemetry payloads are never trusted for `org_id`. During OTLP ingestion, `org_id` is stamped strictly from the validated API key session. Any client-supplied `org_id` attribute is dropped or overwritten.
- **Strict Parameterized Filtering:** Telemetry queries enforce parameterized `WHERE org_id = %(org_id)s` at the SQL level. String concatenation is forbidden.
- **User Profile Resource Guardrails:** Runtime queries run under `microinsight_app` with enforced user profile limits:
  - `max_execution_time = 5s`
  - `max_memory_usage = 2,000,000,000` (2 GB)
  - `max_rows_to_read = 5,000,000`
  - `max_concurrent_queries_for_user = 10`

---

## 3. Authentication, Authorization & Session Management

### 3.1 Password Security
- Plaintext passwords are never stored. Passwords are hashed using **Argon2id** with pinned OWASP-compliant parameters:
  - `time_cost = 3`
  - `memory_cost = 65,536 KiB` (64 MB)
  - `parallelism = 4`
  - `hash_len = 32`
- User enumeration resistance: Registration, login failure, and password reset endpoints return identical generic error messages.

### 3.2 Session Tokens
- **Cryptographic Generation:** 32-byte cryptographically secure pseudorandom tokens (`secrets.token_urlsafe(32)`).
- **Storage:** Only the SHA-256 hash of the session token is stored in the database (`sessions.session_token_hash`).
- **Transmission:** Transported strictly via `httpOnly`, `SameSite=Lax`, and `Secure` (in staging/production) cookies. Never written to `localStorage` or `sessionStorage`.
- **Real-Time Continuous Verification:** On every single HTTP request, PostgreSQL verifies:
  1. `s.expires_at > now()`
  2. `u.is_active = true`
  3. `o.is_active = true`
  4. User is an active member in `organization_members` for the session's active `org_id`.
  - *Result:* Member removal, role changes, or org deactivations revoke sessions immediately without waiting for token expiry.

### 3.3 CSRF Protection
- Double-submit cookie verification is enforced on all mutating HTTP methods (`POST`, `PUT`, `PATCH`, `DELETE`).
- Requests must include matching `csrf_token` cookie and `x-csrf-token` header. Mismatches trigger HTTP 403 Forbidden.

### 3.4 API Key Ingestion Authentication
- Ingestion endpoints (`/v1/traces`, `/v1/logs`, `/v1/metrics`) require the `x-microinsight-api-key` header.
- API keys are hashed with SHA-256 and authenticated via the PostgreSQL `SECURITY DEFINER` function `lookup_api_key`.
- In deployed environments (`production`, `staging`), any API key with prefix `pk_live_test_key` or containing `test` is refused startup.

---

## 4. Network Hardening & SSRF Protection

### 4.1 Outbound Webhook SSRF Guardrails
When dispatching alert webhooks, MicroInsight's `safe_dispatch_http` enforces multi-layer network protection:
1. **URL Scheme Enforcement:** Strict `https://` required in deployed environments (`http://` permitted only in development).
2. **IP Blacklisting:** Rejects any target resolving to:
   - Private subnets: `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`
   - Link-local & Cloud Metadata: `169.254.0.0/16` (including AWS/GCP/Azure `169.254.169.254`)
   - Loopback: `127.0.0.0/8`, `::1`
   - Shared carrier-grade NAT: `100.64.0.0/10`
   - Multicast & Reserved: `224.0.0.0/4`, `240.0.0.0/4`
   - IPv6 link-local and unique local: `fe80::/10`, `fc00::/7`
3. **DNS Resolution Verification:** Resolves hostname and validates **all** returned A and AAAA records against the prohibited IP set before dialing.
4. **Direct IP Pinning:** Uses `custom_allowed_ip` transport mapping to prevent DNS rebinding attacks between check and connect.
5. **Redirect Disablement:** HTTP redirects (`follow_redirects=False`) are disabled to prevent redirect-based SSRF.

### 4.2 Webhook Signature Verification
Outbound webhooks include HMAC-SHA256 signatures:
- Header: `x-microinsight-signature-256: t=<timestamp>,v1=<signature>`
- Payload: Computed over `f"t={timestamp}.{body}"` using the tenant's secret.
- Replay tolerance: 300 seconds maximum drift.

---

## 5. Telemetry Data Protection, Redaction & Tenant Deletion

### 5.1 Sensitive Attribute Redaction at Ingestion
Telemetry is sanitized in-memory by `app.ingest.redaction` before touching the buffer or database:
1. **Authentication Tokens & Cookies:** Attribute keys matching `authorization`, `cookie`, `set-cookie`, `password`, `secret`, `token`, `apikey` are redacted to `[REDACTED]`.
2. **Primary Account Number (PAN) Pattern Redaction (Not PCI Certified):** Attribute values containing 13 to 19 digit numbers passing the **Luhn algorithm** checksum are redacted to `[REDACTED_PAN]`. MicroInsight provides in-stream PAN pattern sanitization strictly as a defensive heuristic to prevent accidental payment card leakage into telemetry, but MicroInsight is NOT certified for PCI DSS compliance, must never be used as a Cardholder Data Environment (CDE), and does not claim PCI certification.
3. **Attribute Truncation:** Large strings exceeding 2,048 characters are truncated with an ellipsis to prevent memory amplification attacks.

### 5.2 Tenant Data Deletion SLA & Verification
When an organization is deleted via `DELETE /api/v1/orgs/current` (Owner-only):
1. **PostgreSQL Tenant Metadata & State:** Synchronously cascade-deleted within **< 500 ms** across all cascading foreign key constraints (`organizations`, `organization_members`, `invitations`, `api_keys`, `incidents`, `incident_anomalies`, `incident_evidence`, `incident_events`, `alert_destinations`, `alert_policies`, `anomaly_settings`). Active sessions and Redis rate limiters are invalidated immediately.
2. **ClickHouse Partition Telemetry Purge:** Deletion mutations (`ALTER TABLE <table> DELETE WHERE org_id = %(org_id)s`) are dispatched across all raw and rollup tables (`otel_spans`, `otel_logs`, `otel_metrics`, `service_metrics_1m`, `service_dependencies_windowed`).
3. **Deletion SLA:** Deletion mutations are tracked through `system.mutations` with an operational SLA of **< 60 seconds** (typically resolving within 2 seconds under standard load). Verification tests poll `system.mutations WHERE is_done = 0` to confirm complete physical eradication.

---

## 6. Frontend Security Headers

Configured in `frontend/next.config.ts`:
- **Content-Security-Policy (CSP):** `default-src 'self'; script-src 'self' 'unsafe-eval' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; font-src 'self' data:; connect-src 'self' http: https: ws: wss:; frame-ancestors 'none';`
- **Strict-Transport-Security (HSTS):** `max-age=63072000; includeSubDomains; preload` (conditionally enabled in deployed environments: `ENVIRONMENT=production` and `ENVIRONMENT=staging`; excluded in development to permit localhost development without TLS)
- **X-Frame-Options:** `DENY` (prevents clickjacking)
- **X-Content-Type-Options:** `nosniff` (prevents MIME type sniffing)
- **Referrer-Policy:** `strict-origin-when-cross-origin`
- **Permissions-Policy:** `camera=(), microphone=(), geolocation=()`

---

## 7. Known Security Limitations & Operational Guidelines

1. **Self-Hosted Collector Ingest Security:** In production deployments behind cloud load balancers, terminate TLS at the ingress or reverse proxy (Nginx/Envoy) before forwarding to the backend container.
2. **Encryption Key Management:** `ALERT_ENCRYPTION_KEY` must be supplied via secure secrets manager (AWS Secrets Manager, HashiCorp Vault, GCP Secret Manager) and never committed to source control.
3. **ClickHouse Multi-Tenancy:** While ClickHouse enforces `WHERE org_id = ...` at the query engine level, ClickHouse does not have native per-tenant Row Level Security like PostgreSQL. Logical tenant separation is strictly maintained by application-level query parameters and database role isolation.
