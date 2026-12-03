"""csv batches

Revision ID: c41d8e5a7b20
Revises: 7a06c0e8c792
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c41d8e5a7b20"
down_revision: str | Sequence[str] | None = "7a06c0e8c792"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "batches",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "batch_rows",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("batch_id", UUID, nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("row_status", sa.String(12), nullable=False),
        sa.Column("lead_id", UUID, nullable=True),
        sa.Column("source", sa.String(64), nullable=True),
        sa.Column("external_id", sa.String(128), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["batch_id"], ["batches.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["lead_id"], ["leads.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "row_status IN ('ACCEPTED','DUPLICATE','INVALID','ERROR')",
            name="batch_rows_status_valid",
        ),
        sa.UniqueConstraint("batch_id", "row_number", name="uq_batch_rows_batch_row"),
    )
    op.create_index("ix_batch_rows_lead", "batch_rows", ["lead_id"])
    # leads.batch_id was a plain, never-populated column; clear it so the FK can attach.
    op.execute("UPDATE leads SET batch_id = NULL WHERE batch_id IS NOT NULL")
    op.create_foreign_key(
        "fk_leads_batch_id", "leads", "batches", ["batch_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_leads_batch_id", "leads", ["batch_id"])


def downgrade() -> None:
    op.drop_index("ix_leads_batch_id", table_name="leads")
    op.drop_constraint("fk_leads_batch_id", "leads", type_="foreignkey")
    op.drop_index("ix_batch_rows_lead", table_name="batch_rows")
    op.drop_table("batch_rows")
    op.drop_table("batches")