"""Add idempotency_key with unique constraint to alert_dispatches

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-21 16:00:00.000000

"""
from typing import Sequence, Union
from alembic import op

revision: str = '0007'
down_revision: Union[str, None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE alert_dispatches ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(255);")
    op.execute("ALTER TABLE alert_dispatches DROP CONSTRAINT IF EXISTS uq_alert_dispatches_idempotency_key;")
    op.execute("""
        ALTER TABLE alert_dispatches
        ADD CONSTRAINT uq_alert_dispatches_idempotency_key
        UNIQUE (idempotency_key);
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE alert_dispatches DROP CONSTRAINT IF EXISTS uq_alert_dispatches_idempotency_key;")
    op.execute("ALTER TABLE alert_dispatches DROP COLUMN IF EXISTS idempotency_key;")
