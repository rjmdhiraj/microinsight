"""Add is_seed flag to api_keys

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-22 17:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = '0009'
down_revision: Union[str, None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'api_keys',
        sa.Column('is_seed', sa.Boolean(), nullable=False, server_default=sa.text('false'))
    )
    # Mark any test/seeded keys
    op.execute("UPDATE api_keys SET is_seed = true WHERE key_prefix LIKE '%test%' OR name LIKE '%Seed%' OR name LIKE '%Test%';")

    # Create pre-auth SECURITY DEFINER function so startup can check across all tenants
    op.execute("""
    CREATE OR REPLACE FUNCTION count_seeded_api_keys()
    RETURNS integer
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = public
    AS $$
        SELECT count(*)::integer FROM api_keys WHERE is_seed = true;
    $$;
    """)
    op.execute("ALTER FUNCTION count_seeded_api_keys() OWNER TO microinsight_secdef_owner;")
    op.execute("GRANT EXECUTE ON FUNCTION count_seeded_api_keys() TO microinsight_app;")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS count_seeded_api_keys();")
    op.drop_column('api_keys', 'is_seed')
