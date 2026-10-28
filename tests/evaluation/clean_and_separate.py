import asyncio
import uuid
from dotenv import dotenv_values
import asyncpg
import clickhouse_connect

env = dotenv_values(".env")

async def purge_pg():
    conn = await asyncpg.connect(
        host="127.0.0.1",
        port=5432,
        user="postgres",
        password=env.get("POSTGRES_PASSWORD", "postgres_superuser_secret_dev"),
        database="microinsight",
    )
    synth_org_id = uuid.UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")
    await conn.execute(
        """
        INSERT INTO organizations (id, name, slug)
        VALUES ($1, 'Synthetic Evaluation Org', 'synthetic-eval-org')
        ON CONFLICT (id) DO NOTHING;
        """,
        synth_org_id,
    )
    await conn.execute(
        """
        INSERT INTO anomaly_settings (id, org_id)
        VALUES (gen_random_uuid(), $1)
        ON CONFLICT (org_id) DO NOTHING;
        """,
        synth_org_id,
    )

    dev_org_id = uuid.UUID("00000000-0000-0000-0000-000000000001")
    bad_svcs = await conn.fetch(
        "SELECT id FROM services WHERE org_id = $1 AND name IN ('payment-service', 'e2e-service');",
        dev_org_id,
    )
    bad_ids = [r["id"] for r in bad_svcs]
    if bad_ids:
        await conn.execute(
            "DELETE FROM incident_evidence WHERE incident_id IN (SELECT id FROM incidents WHERE root_service_id = ANY($1::uuid[]));",
            bad_ids,
        )
        await conn.execute(
            "DELETE FROM incident_anomalies WHERE anomaly_id IN (SELECT id FROM anomalies WHERE service_id = ANY($1::uuid[]));",
            bad_ids,
        )
        await conn.execute(
            "DELETE FROM incidents WHERE root_service_id = ANY($1::uuid[]);",
            bad_ids,
        )
        await conn.execute(
            "DELETE FROM anomalies WHERE service_id = ANY($1::uuid[]);",
            bad_ids,
        )
        await conn.execute(
            "DELETE FROM services WHERE id = ANY($1::uuid[]);",
            bad_ids,
        )
    print("Purged Postgres dev org test records.")
    await conn.close()

def purge_ch():
    ch = clickhouse_connect.get_client(
        host="127.0.0.1",
        port=8123,
        user="microinsight_admin",
        password=env.get("CLICKHOUSE_ADMIN_PASSWORD", "admin_secret_dev_pass_123"),
        database="microinsight_telemetry",
    )
    ch.command(
        """
        ALTER TABLE otel_spans DELETE WHERE org_id = '00000000-0000-0000-0000-000000000001'
        AND service_name IN ('payment-service', 'e2e-service');
        """
    )
    ch.command(
        """
        ALTER TABLE otel_logs DELETE WHERE org_id = '00000000-0000-0000-0000-000000000001'
        AND service_name IN ('payment-service', 'e2e-service');
        """
    )
    ch.command(
        """
        ALTER TABLE service_metrics_1m DELETE WHERE org_id = '00000000-0000-0000-0000-000000000001'
        AND service_name IN ('payment-service', 'e2e-service');
        """
    )
    ch.command(
        """
        ALTER TABLE service_dependencies_windowed DELETE WHERE org_id = '00000000-0000-0000-0000-000000000001'
        AND (caller_service IN ('payment-service', 'e2e-service') OR callee_service IN ('payment-service', 'e2e-service'));
        """
    )
    print("Purged ClickHouse dev org test records.")

if __name__ == "__main__":
    asyncio.run(purge_pg())
    purge_ch()
