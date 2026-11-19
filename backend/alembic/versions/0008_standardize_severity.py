"""Standardize severity vocabulary on critical, high, medium, low

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-22 15:50:00.000000

"""
from typing import Sequence, Union
from alembic import op

revision: str = '0008'
down_revision: Union[str, None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Temporarily disable RLS for data migration across all tenants
    op.execute("ALTER TABLE incidents NO FORCE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE incidents DISABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE alert_policies NO FORCE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE alert_policies DISABLE ROW LEVEL SECURITY;")

    # 2. Migrate existing rows in incidents table
    op.execute("UPDATE incidents SET severity = 'critical' WHERE severity IN ('P1');")
    op.execute("UPDATE incidents SET severity = 'high' WHERE severity IN ('major', 'P2');")
    op.execute("UPDATE incidents SET severity = 'medium' WHERE severity IN ('P3');")
    op.execute("UPDATE incidents SET severity = 'low' WHERE severity IN ('minor', 'P4');")
    op.execute("UPDATE incidents SET severity = 'medium' WHERE severity NOT IN ('critical', 'high', 'medium', 'low');")

    # 3. Tighten check constraint on incidents
    op.execute("ALTER TABLE incidents DROP CONSTRAINT IF EXISTS incidents_severity_check;")
    op.execute("""
        ALTER TABLE incidents
        ADD CONSTRAINT incidents_severity_check
        CHECK (severity IN ('critical', 'high', 'medium', 'low'));
    """)
    op.execute("ALTER TABLE incidents ALTER COLUMN severity SET DEFAULT 'medium';")

    # 4. Migrate existing rows in alert_policies table
    op.execute("UPDATE alert_policies SET severity_threshold = 'critical' WHERE severity_threshold IN ('P1');")
    op.execute("UPDATE alert_policies SET severity_threshold = 'high' WHERE severity_threshold IN ('major', 'P2');")
    op.execute("UPDATE alert_policies SET severity_threshold = 'medium' WHERE severity_threshold IN ('P3');")
    op.execute("UPDATE alert_policies SET severity_threshold = 'low' WHERE severity_threshold IN ('minor', 'P4');")
    op.execute("UPDATE alert_policies SET severity_threshold = 'medium' WHERE severity_threshold NOT IN ('critical', 'high', 'medium', 'low');")

    # 5. Tighten check constraint on alert_policies
    op.execute("ALTER TABLE alert_policies DROP CONSTRAINT IF EXISTS alert_policies_severity_threshold_check;")
    op.execute("""
        ALTER TABLE alert_policies
        ADD CONSTRAINT alert_policies_severity_threshold_check
        CHECK (severity_threshold IN ('critical', 'high', 'medium', 'low'));
    """)
    op.execute("ALTER TABLE alert_policies ALTER COLUMN severity_threshold SET DEFAULT 'medium';")

    # 6. Re-enable and force RLS
    op.execute("ALTER TABLE incidents ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE incidents FORCE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE alert_policies ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE alert_policies FORCE ROW LEVEL SECURITY;")


def downgrade() -> None:
    op.execute("ALTER TABLE incidents DROP CONSTRAINT IF EXISTS incidents_severity_check;")
    op.execute("""
        ALTER TABLE incidents
        ADD CONSTRAINT incidents_severity_check
        CHECK (severity IN ('critical', 'high', 'medium', 'low', 'major', 'minor', 'P1', 'P2', 'P3', 'P4'));
    """)
    op.execute("ALTER TABLE alert_policies DROP CONSTRAINT IF EXISTS alert_policies_severity_threshold_check;")
    op.execute("""
        ALTER TABLE alert_policies
        ADD CONSTRAINT alert_policies_severity_threshold_check
        CHECK (severity_threshold IN ('critical', 'high', 'medium', 'low', 'P1', 'P2', 'P3', 'P4'));
    """)
