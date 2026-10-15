"""Add onset_bucket and confirmed_at columns to anomalies table.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-20 14:00:00.000000

"""
from typing import Sequence, Union
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: Union[str, None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add onset_bucket column
    op.execute("ALTER TABLE anomalies ADD COLUMN IF NOT EXISTS onset_bucket TIMESTAMP WITH TIME ZONE DEFAULT now();")
    op.execute("UPDATE anomalies SET onset_bucket = detected_at WHERE onset_bucket IS NULL;")
    op.execute("ALTER TABLE anomalies ALTER COLUMN onset_bucket SET NOT NULL;")
    op.execute("ALTER TABLE anomalies ALTER COLUMN onset_bucket SET DEFAULT now();")

    # 2. Add confirmed_at column
    op.execute("ALTER TABLE anomalies ADD COLUMN IF NOT EXISTS confirmed_at TIMESTAMP WITH TIME ZONE;")

    # 3. Update status check constraint to support pending, confirmed, active, resolved
    op.execute("ALTER TABLE anomalies DROP CONSTRAINT IF EXISTS anomalies_status_check;")
    op.execute("""
    ALTER TABLE anomalies ADD CONSTRAINT anomalies_status_check 
        CHECK (status IN ('pending', 'confirmed', 'active', 'resolved'));
    """)

    # 4. Add query indexes
    op.execute("CREATE INDEX IF NOT EXISTS idx_anomalies_onset_bucket ON anomalies(org_id, service_id, onset_bucket);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_anomalies_confirmed ON anomalies(org_id, status, confirmed_at);")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_anomalies_confirmed;")
    op.execute("DROP INDEX IF EXISTS idx_anomalies_onset_bucket;")
    op.execute("ALTER TABLE anomalies DROP CONSTRAINT IF EXISTS anomalies_status_check;")
    op.execute("ALTER TABLE anomalies ADD CONSTRAINT anomalies_status_check CHECK (status IN ('active', 'resolved'));")
    op.execute("ALTER TABLE anomalies DROP COLUMN IF EXISTS confirmed_at;")
    op.execute("ALTER TABLE anomalies DROP COLUMN IF EXISTS onset_bucket;")
