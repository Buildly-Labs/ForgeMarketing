"""add growth actions and external consumer sync

Revision ID: d91a03ef5c22
Revises: b7e2c41d90aa
Create Date: 2026-08-14 12:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "d91a03ef5c22"
down_revision = "b7e2c41d90aa"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "growth_action_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.Integer(), nullable=True),
        sa.Column("site_id", sa.String(length=36), nullable=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("action_type", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("priority", sa.String(length=30), nullable=False),
        sa.Column("due_at", sa.DateTime(), nullable=True),
        sa.Column("requires_approval", sa.Boolean(), nullable=False),
        sa.Column("assigned_user_id", sa.Integer(), nullable=True),
        sa.Column("source_type", sa.String(length=100), nullable=False),
        sa.Column("source_id", sa.String(length=500), nullable=False),
        sa.Column("report_id", sa.String(length=36), nullable=True),
        sa.Column("report_path", sa.String(length=1000), nullable=True),
        sa.Column("action_path", sa.String(length=1000), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("status IN ('suggested', 'ready', 'in_progress', 'blocked', 'completed', 'dismissed')", name="ck_growth_action_status"),
        sa.CheckConstraint("priority IN ('urgent', 'high', 'medium', 'low')", name="ck_growth_action_priority"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"]),
        sa.ForeignKeyConstraint(["site_id"], ["growth_sites.id"]),
        sa.ForeignKeyConstraint(["assigned_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["report_id"], ["generated_reports.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "fingerprint", name="uq_growth_action_fingerprint"),
    )
    for column in ("organization_id", "brand_id", "site_id", "fingerprint", "action_type", "status", "priority", "due_at", "assigned_user_id", "report_id"):
        op.create_index(f"ix_growth_action_items_{column}", "growth_action_items", [column])

    op.create_table(
        "growth_action_assignments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("action_item_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("assignment_type", sa.String(length=50), nullable=False),
        sa.Column("assigned_at", sa.DateTime(), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["action_item_id"], ["growth_action_items.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("action_item_id", "user_id", name="uq_growth_action_assignment"),
    )
    op.create_index("ix_growth_action_assignments_action_item_id", "growth_action_assignments", ["action_item_id"])
    op.create_index("ix_growth_action_assignments_user_id", "growth_action_assignments", ["user_id"])

    op.create_table(
        "growth_action_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("action_item_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column("actor_type", sa.String(length=50), nullable=False),
        sa.Column("actor_id", sa.String(length=255), nullable=True),
        sa.Column("from_status", sa.String(length=30), nullable=True),
        sa.Column("to_status", sa.String(length=30), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["action_item_id"], ["growth_action_items.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index("ix_growth_action_events_action_item_id", "growth_action_events", ["action_item_id"])
    op.create_index("ix_growth_action_events_event_type", "growth_action_events", ["event_type"])
    op.create_index("ix_growth_action_events_created_at", "growth_action_events", ["created_at"])

    op.create_table(
        "growth_external_consumers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("consumer_type", sa.String(length=100), nullable=False),
        sa.Column("base_url", sa.String(length=1000), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "name", name="uq_growth_external_consumer"),
    )
    op.create_index("ix_growth_external_consumers_organization_id", "growth_external_consumers", ["organization_id"])
    op.create_index("ix_growth_external_consumers_consumer_type", "growth_external_consumers", ["consumer_type"])
    op.create_index("ix_growth_external_consumers_enabled", "growth_external_consumers", ["enabled"])

    op.create_table(
        "growth_consumer_credentials",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("consumer_id", sa.String(length=36), nullable=False),
        sa.Column("token_prefix", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(length=255), nullable=False),
        sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["consumer_id"], ["growth_external_consumers.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_growth_consumer_credentials_consumer_id", "growth_consumer_credentials", ["consumer_id"])
    op.create_index("ix_growth_consumer_credentials_token_prefix", "growth_consumer_credentials", ["token_prefix"])
    op.create_index("ix_growth_consumer_credentials_active", "growth_consumer_credentials", ["active"])

    op.create_table(
        "growth_external_sync_cursors",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("consumer_id", sa.String(length=36), nullable=False),
        sa.Column("stream", sa.String(length=100), nullable=False),
        sa.Column("cursor_value", sa.String(length=1000), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("last_success_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["consumer_id"], ["growth_external_consumers.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("consumer_id", "stream", name="uq_growth_external_sync_cursor"),
    )
    op.create_index("ix_growth_external_sync_cursors_consumer_id", "growth_external_sync_cursors", ["consumer_id"])


def downgrade() -> None:
    op.drop_table("growth_external_sync_cursors")
    op.drop_table("growth_consumer_credentials")
    op.drop_table("growth_external_consumers")
    op.drop_table("growth_action_events")
    op.drop_table("growth_action_assignments")
    op.drop_table("growth_action_items")
