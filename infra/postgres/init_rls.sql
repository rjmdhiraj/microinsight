-- PostgreSQL Initialization & Multi-Tenant RLS Schema for MicroInsight
-- Executed on database container startup

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Create Roles
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'microinsight_secdef_owner') THEN
        CREATE ROLE microinsight_secdef_owner WITH NOLOGIN NOINHERIT BYPASSRLS;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'microinsight_app') THEN
        CREATE ROLE microinsight_app WITH LOGIN PASSWORD 'microinsight_app_pwd' NOSUPERUSER NOBYPASSRLS;
    END IF;
END
$$;

-- 2. Exempt (Global) Tables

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

CREATE TABLE IF NOT EXISTS tokens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_type VARCHAR(50) NOT NULL, -- email_verify | password_reset
    token_hash VARCHAR(255) NOT NULL UNIQUE,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    used_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

-- 3. Tenant-Scoped Tables

CREATE TABLE IF NOT EXISTS organization_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL DEFAULT 'Member', -- Owner | Member
    joined_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    CONSTRAINT uq_org_member UNIQUE (org_id, user_id)
);

CREATE TABLE IF NOT EXISTS invitations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    email VARCHAR(255) NOT NULL,
    role VARCHAR(50) NOT NULL DEFAULT 'Member',
    token_hash VARCHAR(255) NOT NULL UNIQUE,
    invited_by_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    accepted_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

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

CREATE TABLE IF NOT EXISTS api_keys (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    key_hash VARCHAR(255) NOT NULL UNIQUE,
    key_prefix VARCHAR(16) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    last_used_at TIMESTAMP WITH TIME ZONE
);

CREATE TABLE IF NOT EXISTS services (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    environment VARCHAR(50) NOT NULL DEFAULT 'production',
    status VARCHAR(50) NOT NULL DEFAULT 'unknown',
    first_seen_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    CONSTRAINT uq_org_service UNIQUE (org_id, name)
);

CREATE TABLE IF NOT EXISTS anomalies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    service_id UUID NOT NULL REFERENCES services(id) ON DELETE CASCADE,
    metric_name VARCHAR(255) NOT NULL,
    baseline_median FLOAT NOT NULL,
    baseline_mad FLOAT NOT NULL,
    observed_value FLOAT NOT NULL,
    modified_z_score FLOAT NOT NULL,
    detected_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    status VARCHAR(50) NOT NULL DEFAULT 'active'
);

CREATE TABLE IF NOT EXISTS incidents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    root_service_id UUID REFERENCES services(id) ON DELETE SET NULL,
    assigned_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    title VARCHAR(255) NOT NULL,
    status VARCHAR(50) NOT NULL DEFAULT 'open', -- open | acknowledged | resolved
    severity VARCHAR(50) NOT NULL DEFAULT 'medium', -- critical | high | medium | low
    confidence_score FLOAT NOT NULL DEFAULT 0.0,
    summary TEXT,
    hypothesis TEXT,
    recommendations JSONB DEFAULT '[]'::jsonb,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    resolved_at TIMESTAMP WITH TIME ZONE
);

CREATE TABLE IF NOT EXISTS incident_anomalies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    incident_id UUID NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    anomaly_id UUID NOT NULL REFERENCES anomalies(id) ON DELETE CASCADE,
    linked_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    CONSTRAINT uq_incident_anomaly UNIQUE (incident_id, anomaly_id)
);

CREATE TABLE IF NOT EXISTS incident_evidence (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    incident_id UUID NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    evidence_type VARCHAR(50) NOT NULL, -- observed_fact | correlated_evidence | inferred_hypothesis
    source VARCHAR(50) NOT NULL, -- metric | log | trace | graph
    description TEXT NOT NULL,
    payload_reference JSONB,
    observed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS incident_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    incident_id UUID NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    event_type VARCHAR(50) NOT NULL,
    description TEXT NOT NULL,
    actor_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    payload JSONB,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS alert_destinations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    type VARCHAR(50) NOT NULL, -- slack | email
    configuration JSONB NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS alert_policies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    destination_id UUID NOT NULL REFERENCES alert_destinations(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    severity_threshold VARCHAR(50) NOT NULL DEFAULT 'high',
    is_enabled BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

-- 4. Enable and FORCE Row Level Security on Tenant-Scoped Tables

DO $$
DECLARE
    t text;
    tenant_tables text[] := ARRAY[
        'organization_members',
        'invitations',
        'anomaly_settings',
        'api_keys',
        'services',
        'anomalies',
        'incidents',
        'incident_anomalies',
        'incident_evidence',
        'incident_events',
        'alert_destinations',
        'alert_policies'
    ];
BEGIN
    FOREACH t IN ARRAY tenant_tables LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation_policy ON %I;', t);
        EXECUTE format('
            CREATE POLICY tenant_isolation_policy ON %I
            FOR ALL
            USING (org_id = NULLIF(current_setting(''app.current_org_id'', true), '''')::UUID)
            WITH CHECK (org_id = NULLIF(current_setting(''app.current_org_id'', true), '''')::UUID);
        ', t);
    END LOOP;
END
$$;

-- 5. Grant Permissions to microinsight_app

GRANT USAGE ON SCHEMA public TO microinsight_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO microinsight_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO microinsight_app;

-- 6. SECURITY DEFINER Helper Functions (Owned by microinsight_secdef_owner)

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

CREATE OR REPLACE FUNCTION accept_invitation(p_token_hash VARCHAR, p_user_id UUID)
RETURNS UUID
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_inv invitations%ROWTYPE;
    v_user_email VARCHAR;
BEGIN
    SELECT email INTO v_user_email FROM users WHERE id = p_user_id;
    IF v_user_email IS NULL THEN
        RAISE EXCEPTION 'User not found';
    END IF;

    SELECT * INTO v_inv
    FROM invitations
    WHERE token_hash = p_token_hash AND expires_at > now() AND accepted_at IS NULL
    FOR UPDATE;

    IF v_inv.id IS NULL THEN
        RAISE EXCEPTION 'Invalid or expired invitation token';
    END IF;

    IF lower(v_user_email) <> lower(v_inv.email) THEN
        RAISE EXCEPTION 'Invitation email does not match authenticated user email';
    END IF;

    INSERT INTO organization_members (id, org_id, user_id, role, joined_at)
    VALUES (gen_random_uuid(), v_inv.org_id, p_user_id, v_inv.role, now())
    ON CONFLICT (org_id, user_id) DO UPDATE SET role = EXCLUDED.role;

    UPDATE invitations SET accepted_at = now() WHERE id = v_inv.id;
    RETURN v_inv.org_id;
END;
$$ LANGUAGE plpgsql;
ALTER FUNCTION accept_invitation(VARCHAR, UUID) OWNER TO microinsight_secdef_owner;
REVOKE ALL ON FUNCTION accept_invitation(VARCHAR, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION accept_invitation(VARCHAR, UUID) TO microinsight_app;

CREATE OR REPLACE FUNCTION list_user_memberships(p_user_id UUID)
RETURNS TABLE (org_id UUID, org_name VARCHAR, org_slug VARCHAR, role VARCHAR, joined_at TIMESTAMP WITH TIME ZONE)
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
