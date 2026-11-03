"""Task 8 alerts, webhooks, and deployments schema

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-21 14:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = '0005'
down_revision: Union[str, None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Update alert_destinations check constraint to include 'webhook'
    op.execute("ALTER TABLE alert_destinations DROP CONSTRAINT IF EXISTS alert_destinations_destination_type_check;")
    op.execute("""
        ALTER TABLE alert_destinations
        ADD CONSTRAINT alert_destinations_destination_type_check
        CHECK (destination_type IN ('slack', 'email', 'webhook'));
    """)

    # 2. Add escalation_minutes to alert_policies
    op.execute("ALTER TABLE alert_policies ADD COLUMN IF NOT EXISTS escalation_minutes INT DEFAULT 0;")

    # 3. Create deployments table with strict RLS
    op.execute("""
        CREATE TABLE IF NOT EXISTS deployments (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            service_id UUID REFERENCES services(id) ON DELETE SET NULL,
            service_name VARCHAR(255) NOT NULL,
            version VARCHAR(100) NOT NULL,
            deployed_by VARCHAR(255),
            deployed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
        );
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_deployments_org_id ON deployments(org_id);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_deployments_lookup ON deployments(org_id, service_name, deployed_at);")
    op.execute("ALTER TABLE deployments ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE deployments FORCE ROW LEVEL SECURITY;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON deployments;")
    op.execute("""
        CREATE POLICY tenant_isolation_policy ON deployments FOR ALL
        USING (org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
        WITH CHECK (org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);
    """)

    # 4. Create alert_dispatches audit and dedup table with strict RLS
    op.execute("""
        CREATE TABLE IF NOT EXISTS alert_dispatches (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            destination_id UUID NOT NULL REFERENCES alert_destinations(id) ON DELETE CASCADE,
            incident_id UUID REFERENCES incidents(id) ON DELETE CASCADE,
            dispatch_type VARCHAR(50) NOT NULL CHECK (dispatch_type IN ('initial', 'escalation', 'resolved', 'test')),
            status VARCHAR(50) NOT NULL CHECK (status IN ('delivered', 'failed', 'pending')),
            attempt_count INT NOT NULL DEFAULT 1,
            error_message TEXT,
            payload_preview JSONB,
            dispatched_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
        );
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_alert_dispatches_org_id ON alert_dispatches(org_id);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_alert_dispatches_dedup ON alert_dispatches(org_id, destination_id, incident_id, dispatched_at);")
    op.execute("ALTER TABLE alert_dispatches ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE alert_dispatches FORCE ROW LEVEL SECURITY;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON alert_dispatches;")
    op.execute("""
        CREATE POLICY tenant_isolation_policy ON alert_dispatches FOR ALL
        USING (org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
        WITH CHECK (org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);
    """)

    # 5. Grant table permissions to microinsight_app
    op.execute("GRANT ALL ON deployments TO microinsight_app;")
    op.execute("GRANT ALL ON alert_dispatches TO microinsight_app;")

    # 6. Update incident_events check constraint to include all lifecycle event types
    op.execute("ALTER TABLE incident_events DROP CONSTRAINT IF EXISTS incident_events_event_type_check;")
    op.execute("""
        ALTER TABLE incident_events
        ADD CONSTRAINT incident_events_event_type_check
        CHECK (event_type IN ('created', 'status_change', 'acknowledged', 'resolved', 'reopened', 'assigned', 'unassigned', 'auto_resolved', 'regrouped', 'comment'));
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS alert_dispatches CASCADE;")
    op.execute("DROP TABLE IF EXISTS deployments CASCADE;")
    op.execute("ALTER TABLE alert_policies DROP COLUMN IF EXISTS escalation_minutes;")
    op.execute("ALTER TABLE alert_destinations DROP CONSTRAINT IF EXISTS alert_destinations_destination_type_check;")
    op.execute("""
        ALTER TABLE alert_destinations
        ADD CONSTRAINT alert_destinations_destination_type_check
        CHECK (destination_type IN ('slack', 'email'));
    """)
