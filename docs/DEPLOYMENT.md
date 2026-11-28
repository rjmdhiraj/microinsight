# MicroInsight Production Deployment Guide

**Target Environment:** Containerized Cloud / On-Premise Infrastructure  
**Stack Version:** 1.0.0 (Release Candidate)  

---

## 1. Production Architecture & Decoupling

In deployed environments (`production` and `staging`), MicroInsight decouples runtime application containers from local development tooling.

### Compose File Matrix
- **`docker-compose.yml`**: Production deployable stack. Contains strictly the core services:
  - `postgres` (PostgreSQL 16 Alpine with RLS)
  - `clickhouse` (ClickHouse 26.8 LTS with users & backup engine)
  - `redis` (Redis 7.4 Alpine with AUTH)
  - `migrate` (One-shot Alembic migration runner)
  - `backend` (FastAPI Core API & Ingestion Gateway)
  - `worker` (ARQ Intelligence Worker: Rollups, Anomaly Detection, RCA)
  - `frontend` (Next.js Standalone Container)
  - `otel-collector` (OpenTelemetry Collector Ingestion Agent)
- **`docker-compose.dev.yml`**: Local development overlay only. Adds:
  - `mailpit` (Local SMTP server and webmail inspector)
  - `alert-receiver` (Webhook signature verification tester)
  - `flagd` & OpenTelemetry Demo microservices (`demo-app`, `demo-frontend`, `demo-loadgenerator`)

---

## 2. Environment Variables & Secret Configuration

Production deployments must set the following mandatory environment variables in `.env` (or via Kubernetes Secrets / HashiCorp Vault):

```bash
# Environment Mode (Must be 'production' or 'staging')
ENVIRONMENT=production
LOG_LEVEL=info

# PostgreSQL Configuration
POSTGRES_USER=postgres
POSTGRES_PASSWORD=<STRONG_RANDOM_SUPERUSER_PASSWORD>
POSTGRES_MIGRATOR_PASSWORD=<STRONG_RANDOM_MIGRATOR_PASSWORD>
POSTGRES_APP_PASSWORD=<STRONG_RANDOM_APP_PASSWORD>
POSTGRES_DB=microinsight
DATABASE_URL=postgresql+asyncpg://microinsight_app:<STRONG_RANDOM_APP_PASSWORD>@postgres:5432/microinsight
MIGRATION_DATABASE_URL=postgresql+asyncpg://microinsight_migrator:<STRONG_RANDOM_MIGRATOR_PASSWORD>@postgres:5432/microinsight

# ClickHouse Configuration
CLICKHOUSE_HOST=clickhouse
CLICKHOUSE_PORT=8123
CLICKHOUSE_NATIVE_PORT=9000
CLICKHOUSE_ADMIN_PASSWORD=<STRONG_RANDOM_CH_ADMIN_PASSWORD>
CLICKHOUSE_INGEST_PASSWORD=<STRONG_RANDOM_CH_INGEST_PASSWORD>
CLICKHOUSE_APP_PASSWORD=<STRONG_RANDOM_CH_APP_PASSWORD>
CLICKHOUSE_WORKER_PASSWORD=<STRONG_RANDOM_CH_WORKER_PASSWORD>
CLICKHOUSE_DB=microinsight_telemetry

# Redis Configuration (Auth Enforced)
REDIS_HOST=redis
REDIS_PORT=6379
REDIS_PASSWORD=<STRONG_RANDOM_REDIS_PASSWORD>
REDIS_URL=redis://:<STRONG_RANDOM_REDIS_PASSWORD>@redis:6379/0

# Encryption Keys (AES-256-GCM 32-Byte Hex Key)
ALERT_ENCRYPTION_KEY=<64_HEX_CHARACTERS_CRYPTOGRAPHIC_KEY>
SECRET_KEY=<MIN_32_CHARACTERS_JWT_SECRET_KEY>

# Outbound Email (Real SMTP Provider)
SMTP_HOST=smtp.sendgrid.net
SMTP_PORT=587
SMTP_USER=apikey
SMTP_PASSWORD=<YOUR_SENDGRID_OR_AWS_SES_API_KEY>
SMTP_USE_TLS=true
SMTP_FROM=alerts@yourcompany.com
```

### Deployed Environment Hardening Guards
The backend container validates all configuration at boot:
1. **Refusal of Default Passwords:** Rejects startup if any password matches known default/dev passwords (`app_secure_pass_dev_456`, `redis_auth_secret_dev_xyz`, etc.).
2. **Refusal of ClickHouse Default User:** Connects unauthenticated to ClickHouse; if queries succeed as `default`, container halts immediately.
3. **Refusal of Seeded API Keys:** Prohibits boot if any seeded/demo API key exists in PostgreSQL.

---

## 3. Reverse Proxy & Ingress TLS Termination

Terminating TLS in front of the application stack (e.g., via Nginx, Traefik, or Cloud Load Balancer):

```nginx
# Nginx Reverse Proxy Configuration Example
server {
    listen 443 ssl http2;
    server_name observability.yourdomain.com;

    ssl_certificate /etc/letsencrypt/live/observability.yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/observability.yourdomain.com/privkey.pem;

    # Forward to Next.js Frontend
    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # Forward API calls directly to Backend Gateway
    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # Forward OTLP Ingestion
    location /v1/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        client_max_body_size 25M;
    }
}
```

---

## 4. Disaster Recovery & Healthchecks

- **Liveness:** `GET /healthz` (returns 200 OK)
- **Readiness:** `GET /readyz` (verifies PostgreSQL connection, ClickHouse connection, and Redis ping; returns 503 if any dependency is degraded)
- **Automated Backup:** See [docs/BACKUP_RESTORE.md](BACKUP_RESTORE.md)
