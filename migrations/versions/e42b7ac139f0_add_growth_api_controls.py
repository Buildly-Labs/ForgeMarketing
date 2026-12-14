"""add growth API rate limits and audit logs

Revision ID: e42b7ac139f0
Revises: d91a03ef5c22
Create Date: 2026-08-14 14:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "e42b7ac139f0"
down_revision = "d91a03ef5c22"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "growth_consumer_credentials",
        sa.Column("rate_limit_per_minute", sa.Integer(), nullable=False, server_default="60"),
    )
    op.create_table(
        "growth_consumer_audit_logs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("consumer_id", sa.String(length=36), nullable=False),
        sa.Column("credential_id", sa.String(length=36), nullable=False),
        sa.Column("method", sa.String(length=10), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["consumer_id"], ["growth_external_consumers.id"]),
        sa.ForeignKeyConstraint(["credential_id"], ["growth_consumer_credentials.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("consumer_id", "credential_id", "status_code", "request_id", "created_at"):
        op.create_index(f"ix_growth_consumer_audit_logs_{column}", "growth_consumer_audit_logs", [column])


def downgrade() -> None:
    op.drop_table("growth_consumer_audit_logs")
    op.drop_column("growth_consumer_credentials", "rate_limit_per_minute")
