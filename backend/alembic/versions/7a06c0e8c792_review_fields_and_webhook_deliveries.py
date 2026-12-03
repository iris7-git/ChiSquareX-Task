"""review fields and webhook deliveries

Revision ID: 7a06c0e8c792
Revises: e98c2c28b665
Create Date: 2026-12-03 08:43:59.178162

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7a06c0e8c792'
down_revision: Union[str, Sequence[str], None] = 'e98c2c28b665'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


def upgrade() -> None:
    op.add_column("leads", sa.Column("reviewed_by", sa.String(60), nullable=True))
    op.add_column("leads", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("leads", sa.Column("review_note", sa.Text(), nullable=True))
    op.create_check_constraint(
        "leads_approved_has_reviewer", "leads", "status <> 'APPROVED' OR reviewed_by IS NOT NULL"
    )
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("lead_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("delivery_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event", sa.String(40), nullable=False),
        sa.Column("trigger", sa.String(16), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("url_display", sa.String(255), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(40), nullable=True),
        sa.Column("response_snippet", sa.Text(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["lead_id"], ["leads.id"], ondelete="CASCADE"),
        sa.CheckConstraint("status IN ('SUCCESS','FAILED')", name="webhook_deliveries_status_valid"),
    )
    op.create_index("ix_webhook_deliveries_lead", "webhook_deliveries", ["lead_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_webhook_deliveries_lead", table_name="webhook_deliveries")
    op.drop_table("webhook_deliveries")
    op.drop_constraint("leads_approved_has_reviewer", "leads", type_="check")
    op.drop_column("leads", "review_note")
    op.drop_column("leads", "reviewed_at")
    op.drop_column("leads", "reviewed_by")
