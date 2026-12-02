"""done requires status

Revision ID: e98c2c28b665
Revises: 6fc05f5178a3
Create Date: 2026-12-02 15:34:13.537929

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e98c2c28b665'
down_revision: Union[str, Sequence[str], None] = '6fc05f5178a3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Rows finished in Stages 2-3 (before routing existed) would violate the new constraint.
    op.execute(
        """
        UPDATE leads
           SET status = 'NEEDS_REVIEW',
               routing_reason = 'Processed before routing existed; needs manual review.'
         WHERE pipeline_state = 'DONE' AND status IS NULL
        """
    )
    op.create_check_constraint(
        "leads_done_has_status", "leads", "pipeline_state <> 'DONE' OR status IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_constraint("leads_done_has_status", "leads", type_="check")
