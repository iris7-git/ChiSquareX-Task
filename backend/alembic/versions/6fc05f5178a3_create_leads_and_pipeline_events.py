"""create leads and pipeline events

Revision ID: 6fc05f5178a3
Revises: fafe24cf9fdb
Create Date: 2026-12-01 19:38:29.682372

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '6fc05f5178a3'
down_revision: Union[str, Sequence[str], None] = 'fafe24cf9fdb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "leads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("external_id", sa.String(128), nullable=True),
        sa.Column("dedup_hash", sa.String(64), nullable=False),
        sa.Column("pipeline_state", sa.String(16), nullable=False, server_default="QUEUED"),
        sa.Column("status", sa.String(20), nullable=True),
        sa.Column("extracted", postgresql.JSONB(), nullable=True),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column("enrichment", postgresql.JSONB(), nullable=True),
        sa.Column("routing_reason", sa.Text(), nullable=True),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("dedup_hash", name="uq_leads_dedup_hash"),
        sa.CheckConstraint(
            "pipeline_state IN ('QUEUED','PROCESSING','DONE','FAILED')",
            name="leads_pipeline_state_valid",
        ),
        sa.CheckConstraint(
            "status IS NULL OR status IN "
            "('AUTO_QUALIFIED','NEEDS_REVIEW','REJECTED','APPROVED')",
            name="leads_status_valid",
        ),
    )
    op.create_index("ix_leads_status_created", "leads", ["status", "created_at"])
    op.create_index("ix_leads_external_id", "leads", ["external_id"])

    op.create_table(
        "pipeline_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("lead_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage", sa.String(32), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("detail", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_pipeline_events_lead", "pipeline_events", ["lead_id", "created_at"])


def downgrade() -> None:
    op.drop_table("pipeline_events")
    op.drop_table("leads")
