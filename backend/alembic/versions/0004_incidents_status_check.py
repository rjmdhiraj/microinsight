"""incidents status check constraint

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-20 12:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Disable RLS temporarily to update existing legacy statuses across all tenants
    op.execute("ALTER TABLE incidents DISABLE ROW LEVEL SECURITY;")
    op.execute("UPDATE incidents SET status = 'open' WHERE status NOT IN ('open', 'acknowledged', 'resolved');")
    op.execute("ALTER TABLE incidents ENABLE ROW LEVEL SECURITY;")

    # 2. Drop legacy CHECK constraint if present
    op.execute("ALTER TABLE incidents DROP CONSTRAINT IF EXISTS incidents_status_check;")

    # 3. Alter column default to 'open'
    op.execute("ALTER TABLE incidents ALTER COLUMN status SET DEFAULT 'open';")

    # 4. Enforce strict CHECK constraint: status IN ('open', 'acknowledged', 'resolved')
    op.execute("""
        ALTER TABLE incidents
        ADD CONSTRAINT incidents_status_check
        CHECK (status IN ('open', 'acknowledged', 'resolved'));
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE incidents DROP CONSTRAINT IF EXISTS incidents_status_check;")
    op.execute("""
        ALTER TABLE incidents
        ADD CONSTRAINT incidents_status_check
        CHECK (status IN ('open', 'acknowledged', 'resolved', 'active', 'reopened'));
    """)
