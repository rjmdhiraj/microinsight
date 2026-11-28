# MicroInsight Backup, Disaster Recovery & Restore Runbook

**Document Version:** 1.0.0  
**Target Environments:** Production & Staging  
**Last Updated:** November 2026  

---

## 1. RPO & RTO Objectives

| Metric | Target | Description | Operational Mechanism |
|---|---|---|---|
| **RPO** (Recovery Point Objective) | **≤ 1 Hour** (Standard) / **≤ 5 Minutes** (WAL Archiving) | Maximum acceptable data loss period in disaster | PostgreSQL WAL continuous streaming + hourly snapshots; ClickHouse hourly partition backup |
| **RTO** (Recovery Time Objective) | **≤ 15 Minutes** | Time required to restore full operational service from backup | Automated shell restore pipelines (`restore_postgres.sh`, `restore_clickhouse.sh`) |

---

## 2. Backup Architecture & Storage

MicroInsight maintains distinct backup streams for relational metadata (PostgreSQL) and time-series telemetry (ClickHouse):

```
                        +-------------------------------------+
                        |          MicroInsight Stack         |
                        +------------------+------------------+
                                           |
                  +------------------------+------------------------+
                  |                                                 |
         [PostgreSQL DB]                                   [ClickHouse DB]
      (Users, Orgs, Policies,                           (Spans, Logs, Metrics,
      Incidents, Anomaly Settings)                       Rollups, Dependencies)
                  |                                                 |
                  v                                                 v
         infra/scripts/backup_postgres.sh                  infra/scripts/backup_clickhouse.sh
                  |                                                 |
                  v                                                 v
        pg_dump (Custom/Gzip)                           Native ClickHouse BACKUP TO Disk
      (Preserves RLS Policies & Flags)                    (Zero lock, incremental parts)
                  |                                                 |
                  +------------------------+------------------------+
                                           v
                              [Offsite Encrypted Storage]
                            (S3 / GCS / Glacier Archive)
                                 Retention: 30 Days
```

---

## 3. PostgreSQL Backup & Restore

### 3.1 Backup Procedure
PostgreSQL stores critical relational metadata, user credentials (Argon2id), organization memberships, incident records, alert policies, and encryption metadata.

- **Command:**
  ```bash
  ./infra/scripts/backup_postgres.sh
  ```
- **Guarantees:**
  - Preserves Row-Level Security (`ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY`).
  - Exports schema, tables, indexes, triggers, and security definer functions (`lookup_api_key`, `list_user_memberships`).
  - Generates compressed gzip artifact in `backups/postgres/`.

### 3.2 Restore Procedure
Restores database state into a fresh or recovered PostgreSQL cluster:
```bash
./infra/scripts/restore_postgres.sh <path_to_backup.sql.gz> [target_database]
```
Example:
```bash
./infra/scripts/restore_postgres.sh backups/postgres/postgres_backup_20261124_120000Z.sql.gz microinsight
```

---

## 4. ClickHouse Telemetry Backup & Restore

### 4.1 Backup Procedure
ClickHouse stores raw high-cardinality telemetry (`otel_spans`, `otel_logs`) and aggregated rollups (`service_metrics_1m`, `service_dependencies_windowed`).
- Uses ClickHouse native atomic backup engine:
  ```bash
  ./infra/scripts/backup_clickhouse.sh [backup_name]
  ```
- Backups utilize local or S3-backed ClickHouse disks (`Disk('default', 'backups/<name>')`).

### 4.2 Restore Procedure
Restores ClickHouse telemetry tables without dropping existing operational databases:
```bash
./infra/scripts/restore_clickhouse.sh <backup_name> [target_database]
```

---

## 5. Automated Verification & Disaster Recovery Drills

Verification tests are automated in `tests/test_backup_restore.py`:
- `test_postgres_backup_restore_and_rls_preservation`: Validates that a complete backup and restore round-trip preserves tenant rows and forces RLS on all 15 tenant tables without permission degradation.
- `test_clickhouse_backup_and_restore`: Validates atomic table restoration.

Regular disaster recovery drills should be executed monthly in staging to guarantee RTO ≤ 15 minutes.
