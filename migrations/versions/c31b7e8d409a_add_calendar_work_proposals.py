"""add calendar work proposals

Revision ID: c31b7e8d409a
Revises: a28d9e5b731c
"""

from alembic import op
import sqlalchemy as sa


revision = "c31b7e8d409a"
down_revision = "a28d9e5b731c"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "growth_calendar_work_proposals",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.Integer(), nullable=True),
        sa.Column("action_item_id", sa.String(length=36), nullable=False),
        sa.Column("selected_calendar_id", sa.String(length=36), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("suggested_start", sa.DateTime(), nullable=True),
        sa.Column("suggested_end", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("reasons", sa.JSON(), nullable=False),
        sa.Column("source_references", sa.JSON(), nullable=False),
        sa.Column("workload_snapshot", sa.JSON(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("decided_by_user_id", sa.Integer(), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("duration_minutes > 0", name="ck_growth_calendar_proposal_duration"),
        sa.CheckConstraint("status IN ('proposed', 'approved', 'rejected', 'expired')", name="ck_growth_calendar_proposal_status"),
        sa.ForeignKeyConstraint(["action_item_id"], ["growth_action_items.id"]),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["decided_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["selected_calendar_id"], ["growth_selected_calendars.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "fingerprint", name="uq_growth_calendar_work_proposal"),
    )
    for column in ("organization_id", "brand_id", "action_item_id", "selected_calendar_id", "fingerprint", "suggested_start", "status"):
        op.create_index(f"ix_growth_calendar_work_proposals_{column}", "growth_calendar_work_proposals", [column])


def downgrade():
    op.drop_table("growth_calendar_work_proposals")
