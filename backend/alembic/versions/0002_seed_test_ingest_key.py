"""Seed test organization and test ingestion API key.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-20 12:00:00.000000

"""
import os
from typing import Sequence, Union
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Strictly do not seed test organizations or test keys in production
    if os.getenv("ENVIRONMENT") == "production":
        return

    # 1. Insert demo organization (global table, no RLS)
    op.execute("""
    INSERT INTO organizations (id, name, slug)
    VALUES ('00000000-0000-0000-0000-000000000001', 'Demo Organization', 'demo-org')
    ON CONFLICT (id) DO NOTHING;
    """)

    # 2. Set tenant context so RLS policy allows insert into tenant-scoped api_keys table
    op.execute("SET app.current_org_id = '00000000-0000-0000-0000-000000000001';")

    # 3. Insert test ingestion API key for OTel Collector & Demo app
    op.execute("""
    INSERT INTO api_keys (id, org_id, name, key_hash, key_prefix, is_active)
    VALUES (
        '00000000-0000-0000-0000-000000000002',
        '00000000-0000-0000-0000-000000000001',
        'Test Ingest Key',
        '5444ae2145c74976d3d9186611967bbdff6957291ac25ec2305e16b060c6cb13',
        'pk_live_test_',
        true
    )
    ON CONFLICT (key_hash) DO NOTHING;
    """)

    # Reset tenant context
    op.execute("RESET app.current_org_id;")


def downgrade() -> None:
    op.execute("SET app.current_org_id = '00000000-0000-0000-0000-000000000001';")
    op.execute("DELETE FROM api_keys WHERE key_hash = '5444ae2145c74976d3d9186611967bbdff6957291ac25ec2305e16b060c6cb13';")
    op.execute("RESET app.current_org_id;")
    op.execute("DELETE FROM organizations WHERE id = '00000000-0000-0000-0000-000000000001';")
