"""Add deployment to incident_evidence source check constraint

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-21 15:40:00.000000

"""
from typing import Sequence, Union
from alembic import op

revision: str = '0006'
down_revision: Union[str, None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE incident_evidence DROP CONSTRAINT IF EXISTS incident_evidence_source_check;")
    op.execute("""
        ALTER TABLE incident_evidence
        ADD CONSTRAINT incident_evidence_source_check
        CHECK (source IN ('metric', 'log', 'trace', 'graph', 'deployment'));
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE incident_evidence DROP CONSTRAINT IF EXISTS incident_evidence_source_check;")
    op.execute("""
        ALTER TABLE incident_evidence
        ADD CONSTRAINT incident_evidence_source_check
        CHECK (source IN ('metric', 'log', 'trace', 'graph'));
    """)
