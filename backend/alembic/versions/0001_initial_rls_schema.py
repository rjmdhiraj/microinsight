"""Initial RLS schema, tables, functions, and tenant isolation policies.

Revision ID: 0001
Revises:
Create Date: 2026-11-18 17:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def split_sql(sql_text: str):
    """Splits raw SQL into statements while respecting DO $$ ...

    $$ blocks.
    """
    statements = []
    current_stmt = []
    in_dollar_block = False

    for line in sql_text.splitlines():
        trimmed = line.strip()
        if "$$" in trimmed:
            in_dollar_block = not in_dollar_block

        current_stmt.append(line)

        if not in_dollar_block and trimmed.endswith(";"):
            statements.append("\n".join(current_stmt))
            current_stmt = []

    remainder = "\n".join(current_stmt).strip()
    if remainder:
        statements.append(remainder)

    return statements


def execute_sql(sql_text: str) -> None:
    for stmt in split_sql(sql_text):
        op.execute(stmt)


def upgrade() -> None:
    # 1. Exempt (Global) Tables
    execute_sql("""
    CREATE TABLE IF NOT EXISTS organizations (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        name VARCHAR(255) NOT NULL,
        slug VARCHAR(255) NOT NULL UNIQUE,
        is_active BOOLEAN NOT NULL DEFAULT true,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );

    CREATE TABLE IF NOT EXISTS users (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        email VARCHAR(255) NOT NULL UNIQUE,
        hashed_password VARCHAR(255) NOT NULL,
        full_name VARCHAR(255) NOT NULL,
        is_active BOOLEAN NOT NULL DEFAULT true,
        is_verified BOOLEAN NOT NULL DEFAULT false,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );

    CREATE TABLE IF NOT EXISTS sessions (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        org_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
        session_token_hash VARCHAR(255) NOT NULL UNIQUE,
        ip_address VARCHAR(45),
        user_agent TEXT,
        expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        last_activity_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
    CREATE INDEX IF NOT EXISTS idx_sessions_org_id ON sessions(org_id);

    CREATE TABLE IF NOT EXISTS tokens (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        token_type VARCHAR(50) NOT NULL CHECK (token_type IN ('email_verify', 'password_reset')),
        token_hash VARCHAR(255) NOT NULL UNIQUE,
        expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
        used_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS idx_tokens_user_id ON tokens(user_id);
    """)

    # 2. Tenant-Scoped Tables
    execute_sql("""
    CREATE TABLE IF NOT EXISTS organization_members (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        role VARCHAR(50) NOT NULL DEFAULT 'Member' CHECK (role IN ('Owner', 'Member')),
        joined_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        CONSTRAINT uq_org_member UNIQUE (org_id, user_id)
    );
    CREATE INDEX IF NOT EXISTS idx_org_members_org_id ON organization_members(org_id);
    CREATE INDEX IF NOT EXISTS idx_org_members_user_id ON organization_members(user_id);

    CREATE TABLE IF NOT EXISTS invitations (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        email VARCHAR(255) NOT NULL,
        role VARCHAR(50) NOT NULL DEFAULT 'Member' CHECK (role IN ('Owner', 'Member')),
        token_hash VARCHAR(255) NOT NULL UNIQUE,
        invited_by_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
        expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
        accepted_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS idx_invitations_org_id ON invitations(org_id);

    CREATE TABLE IF NOT EXISTS anomaly_settings (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE UNIQUE,
        sensitivity_z_score FLOAT NOT NULL DEFAULT 3.5,
        min_requests_volume INT NOT NULL DEFAULT 50,
        min_error_volume INT NOT NULL DEFAULT 10,
        min_latency_delta_ms FLOAT NOT NULL DEFAULT 50.0,
        min_error_rate_delta_pct FLOAT NOT NULL DEFAULT 2.0,
        min_resource_delta_pct FLOAT NOT NULL DEFAULT 15.0,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS idx_anomaly_settings_org_id ON anomaly_settings(org_id);

    CREATE TABLE IF NOT EXISTS api_keys (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        name VARCHAR(255) NOT NULL,
        key_hash VARCHAR(255) NOT NULL UNIQUE,
        key_prefix VARCHAR(16) NOT NULL,
        is_active BOOLEAN NOT NULL DEFAULT true,
        expires_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        last_used_at TIMESTAMP WITH TIME ZONE
    );
    CREATE INDEX IF NOT EXISTS idx_api_keys_org_id ON api_keys(org_id);

    CREATE TABLE IF NOT EXISTS services (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        name VARCHAR(255) NOT NULL,
        environment VARCHAR(50) NOT NULL DEFAULT 'production',
        status VARCHAR(50) NOT NULL DEFAULT 'unknown' CHECK (status IN ('healthy', 'degraded', 'critical', 'unknown', 'maintenance')),
        first_seen_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        CONSTRAINT uq_org_service_name UNIQUE (org_id, name)
    );
    CREATE INDEX IF NOT EXISTS idx_services_org_id ON services(org_id);

    CREATE TABLE IF NOT EXISTS anomalies (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        service_id UUID NOT NULL REFERENCES services(id) ON DELETE CASCADE,
        metric_name VARCHAR(100) NOT NULL,
        baseline_median FLOAT NOT NULL,
        baseline_mad FLOAT NOT NULL,
        observed_value FLOAT NOT NULL,
        modified_z_score FLOAT NOT NULL,
        detected_at TIMESTAMP WITH TIME ZONE NOT NULL,
        status VARCHAR(50) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'resolved')),
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS idx_anomalies_org_id ON anomalies(org_id);
    CREATE INDEX IF NOT EXISTS idx_anomalies_query ON anomalies(org_id, service_id, detected_at);
    CREATE INDEX IF NOT EXISTS idx_anomalies_status ON anomalies(org_id, status, detected_at);

    CREATE TABLE IF NOT EXISTS alert_destinations (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        destination_type VARCHAR(50) NOT NULL CHECK (destination_type IN ('slack', 'email')),
        name VARCHAR(255) NOT NULL,
        config_encrypted TEXT NOT NULL,
        is_active BOOLEAN NOT NULL DEFAULT true,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS idx_alert_destinations_org_id ON alert_destinations(org_id);

    CREATE TABLE IF NOT EXISTS alert_policies (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        destination_id UUID NOT NULL REFERENCES alert_destinations(id) ON DELETE CASCADE,
        name VARCHAR(255) NOT NULL,
        severity_threshold VARCHAR(50) NOT NULL DEFAULT 'medium' CHECK (severity_threshold IN ('critical', 'high', 'medium', 'low', 'P1', 'P2', 'P3', 'P4')),
        cooldown_minutes INT NOT NULL DEFAULT 60,
        is_enabled BOOLEAN NOT NULL DEFAULT true,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS idx_alert_policies_org_id ON alert_policies(org_id);

    CREATE TABLE IF NOT EXISTS incidents (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        service_id UUID REFERENCES services(id) ON DELETE SET NULL,
        root_service_id UUID REFERENCES services(id) ON DELETE SET NULL,
        assigned_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
        title VARCHAR(255) NOT NULL,
        status VARCHAR(50) NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'acknowledged', 'resolved', 'active', 'reopened')),
        severity VARCHAR(50) NOT NULL DEFAULT 'medium' CHECK (severity IN ('critical', 'high', 'medium', 'low', 'major', 'minor', 'P1', 'P2', 'P3', 'P4')),
        confidence_score FLOAT,
        summary TEXT,
        hypothesis TEXT,
        inferred_hypothesis TEXT,
        recommendations JSONB,
        started_at TIMESTAMP WITH TIME ZONE NOT NULL,
        resolved_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS idx_incidents_org_id ON incidents(org_id);
    CREATE INDEX IF NOT EXISTS idx_incidents_query ON incidents(org_id, status, started_at);

    CREATE TABLE IF NOT EXISTS incident_events (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        incident_id UUID NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
        event_type VARCHAR(50) NOT NULL CHECK (event_type IN ('created', 'acknowledged', 'resolved', 'assigned', 'comment')),
        description TEXT,
        actor_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
        payload JSONB,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS idx_incident_events_org_id ON incident_events(org_id);
    CREATE INDEX IF NOT EXISTS idx_incident_events_incident_id ON incident_events(incident_id);

    CREATE TABLE IF NOT EXISTS incident_evidence (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        incident_id UUID NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
        evidence_type VARCHAR(50) NOT NULL CHECK (evidence_type IN ('observed_fact', 'correlated_evidence', 'inferred_hypothesis', 'suggested_remediation')),
        source VARCHAR(50) NOT NULL DEFAULT 'graph' CHECK (source IN ('metric', 'log', 'trace', 'graph')),
        title VARCHAR(255),
        description TEXT,
        snippet TEXT,
        reference_id VARCHAR(255),
        payload_reference JSONB,
        observed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        captured_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS idx_incident_evidence_org_id ON incident_evidence(org_id);
    CREATE INDEX IF NOT EXISTS idx_incident_evidence_incident_id ON incident_evidence(incident_id);

    CREATE TABLE IF NOT EXISTS incident_assignments (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        incident_id UUID NOT NULL REFERENCES incidents(id) ON DELETE CASCADE UNIQUE,
        assigned_to_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        assigned_by_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
        assigned_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS idx_incident_assignments_org_id ON incident_assignments(org_id);

    CREATE TABLE IF NOT EXISTS incident_anomalies (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        incident_id UUID NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
        anomaly_id UUID NOT NULL REFERENCES anomalies(id) ON DELETE CASCADE,
        service_id UUID REFERENCES services(id) ON DELETE SET NULL,
        metric_name VARCHAR(100),
        detected_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        z_score FLOAT,
        is_root_cause BOOLEAN NOT NULL DEFAULT false,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        CONSTRAINT uq_incident_anomaly UNIQUE (incident_id, anomaly_id)
    );
    CREATE INDEX IF NOT EXISTS idx_incident_anomalies_org_id ON incident_anomalies(org_id);
    CREATE INDEX IF NOT EXISTS idx_incident_anomalies_incident_id ON incident_anomalies(incident_id);
    """)

    # 3. Enable and Force RLS with Tenant Isolation Policies (USING and WITH CHECK)
    execute_sql("""
    DO $$
    DECLARE
        tbl TEXT;
        tables TEXT[] := ARRAY[
            'organization_members', 'invitations', 'anomaly_settings',
            'api_keys', 'services', 'anomalies', 'alert_destinations', 'alert_policies',
            'incidents', 'incident_events', 'incident_evidence',
            'incident_assignments', 'incident_anomalies'
        ];
    BEGIN
        FOREACH tbl IN ARRAY tables LOOP
            EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
            EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
            EXECUTE format('DROP POLICY IF EXISTS tenant_isolation_policy ON %I;', tbl);
            EXECUTE format('CREATE POLICY tenant_isolation_policy ON %I FOR ALL USING (org_id = NULLIF(current_setting(''app.current_org_id'', true), '''')::uuid) WITH CHECK (org_id = NULLIF(current_setting(''app.current_org_id'', true), '''')::uuid);', tbl);
        END LOOP;
    END
    $$;
    """)

    # 4. Security Definer Functions (owned by microinsight_secdef_owner)
    execute_sql("""
    GRANT ALL ON SCHEMA public TO microinsight_secdef_owner;
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO microinsight_secdef_owner;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO microinsight_secdef_owner;

    CREATE OR REPLACE FUNCTION lookup_api_key(p_key_hash TEXT)
    RETURNS TABLE(org_id UUID, key_id UUID, is_active BOOLEAN)
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
    BEGIN
        RETURN QUERY
        SELECT k.org_id, k.id AS key_id, (k.is_active AND o.is_active AND (k.expires_at IS NULL OR k.expires_at > now())) AS is_active
        FROM api_keys k
        JOIN organizations o ON o.id = k.org_id
        WHERE k.key_hash = p_key_hash;
    END;
    $$ LANGUAGE plpgsql;

    ALTER FUNCTION lookup_api_key(TEXT) OWNER TO microinsight_secdef_owner;

    CREATE OR REPLACE FUNCTION accept_invitation(
        p_token_hash TEXT,
        p_user_id UUID,
        p_user_email TEXT
    )
    RETURNS UUID
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
    DECLARE
        v_org_id UUID;
        v_role VARCHAR(50);
        v_invitation_id UUID;
        v_is_verified BOOLEAN;
    BEGIN
        -- 1. Check user exists and is verified
        SELECT is_verified INTO v_is_verified
        FROM users
        WHERE id = p_user_id;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'User not found';
        END IF;

        IF NOT v_is_verified THEN
            RAISE EXCEPTION 'User must be verified to accept invitation';
        END IF;

        -- 2. Lock invitation row and verify email and expiry
        SELECT id, org_id, role
        INTO v_invitation_id, v_org_id, v_role
        FROM invitations
        WHERE token_hash = p_token_hash
          AND email = p_user_email
          AND accepted_at IS NULL
          AND expires_at > now()
        FOR UPDATE;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'Invalid, expired, or email mismatch for invitation token';
        END IF;

        -- 3. Link organization member
        INSERT INTO organization_members (org_id, user_id, role)
        VALUES (v_org_id, p_user_id, v_role)
        ON CONFLICT (org_id, user_id) DO NOTHING;

        -- 4. Mark accepted
        UPDATE invitations
        SET accepted_at = now()
        WHERE id = v_invitation_id;

        RETURN v_org_id;
    END;
    $$ LANGUAGE plpgsql;

    ALTER FUNCTION accept_invitation(TEXT, UUID, TEXT) OWNER TO microinsight_secdef_owner;

    CREATE OR REPLACE FUNCTION list_user_memberships(p_user_id UUID)
    RETURNS TABLE(org_id UUID, role VARCHAR(50), org_name VARCHAR(255), slug VARCHAR(255))
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
    BEGIN
        RETURN QUERY
        SELECT m.org_id, m.role, o.name AS org_name, o.slug
        FROM organization_members m
        JOIN organizations o ON o.id = m.org_id
        WHERE m.user_id = p_user_id
          AND o.is_active = true
        ORDER BY m.joined_at DESC;
    END;
    $$ LANGUAGE plpgsql;

    ALTER FUNCTION list_user_memberships(UUID) OWNER TO microinsight_secdef_owner;

    CREATE OR REPLACE FUNCTION list_active_org_ids()
    RETURNS TABLE(org_id UUID)
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
    BEGIN
        RETURN QUERY
        SELECT o.id AS org_id
        FROM organizations o
        WHERE o.is_active = true;
    END;
    $$ LANGUAGE plpgsql;

    ALTER FUNCTION list_active_org_ids() OWNER TO microinsight_secdef_owner;
    """)

    # 5. Grants to microinsight_app and Lock alembic_version
    execute_sql("""
    GRANT USAGE ON SCHEMA public TO microinsight_app;
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO microinsight_app;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO microinsight_app;

    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO microinsight_app;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO microinsight_app;

    -- Explicitly protect alembic_version: microinsight_app CANNOT modify alembic_version
    CREATE TABLE IF NOT EXISTS alembic_version (
        version_num VARCHAR(32) NOT NULL,
        CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
    );
    REVOKE ALL ON TABLE alembic_version FROM microinsight_app;
    GRANT SELECT ON TABLE alembic_version TO microinsight_app;

    REVOKE EXECUTE ON FUNCTION lookup_api_key(TEXT) FROM PUBLIC;
    REVOKE EXECUTE ON FUNCTION accept_invitation(TEXT, UUID, TEXT) FROM PUBLIC;
    REVOKE EXECUTE ON FUNCTION list_user_memberships(UUID) FROM PUBLIC;
    REVOKE EXECUTE ON FUNCTION list_active_org_ids() FROM PUBLIC;

    GRANT EXECUTE ON FUNCTION lookup_api_key(TEXT) TO microinsight_app;
    GRANT EXECUTE ON FUNCTION accept_invitation(TEXT, UUID, TEXT) TO microinsight_app;
    GRANT EXECUTE ON FUNCTION list_user_memberships(UUID) TO microinsight_app;
    GRANT EXECUTE ON FUNCTION list_active_org_ids() TO microinsight_app;
    """)


def downgrade() -> None:
    execute_sql("""
    DROP FUNCTION IF EXISTS list_active_org_ids();
    DROP FUNCTION IF EXISTS list_user_memberships(UUID);
    DROP FUNCTION IF EXISTS accept_invitation(TEXT, UUID, TEXT);
    DROP FUNCTION IF EXISTS lookup_api_key(TEXT);

    DROP TABLE IF EXISTS incident_anomalies CASCADE;
    DROP TABLE IF EXISTS incident_assignments CASCADE;
    DROP TABLE IF EXISTS incident_evidence CASCADE;
    DROP TABLE IF EXISTS incident_events CASCADE;
    DROP TABLE IF EXISTS incidents CASCADE;
    DROP TABLE IF EXISTS alert_policies CASCADE;
    DROP TABLE IF EXISTS alert_destinations CASCADE;
    DROP TABLE IF EXISTS anomalies CASCADE;
    DROP TABLE IF EXISTS services CASCADE;
    DROP TABLE IF EXISTS api_keys CASCADE;
    DROP TABLE IF EXISTS anomaly_settings CASCADE;
    DROP TABLE IF EXISTS invitations CASCADE;
    DROP TABLE IF EXISTS organization_members CASCADE;
    DROP TABLE IF EXISTS tokens CASCADE;
    DROP TABLE IF EXISTS sessions CASCADE;
    DROP TABLE IF EXISTS users CASCADE;
    DROP TABLE IF EXISTS organizations CASCADE;
    """)
