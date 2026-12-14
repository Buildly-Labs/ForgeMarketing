"""add calendar OAuth authorization transactions

Revision ID: a28d9e5b731c
Revises: f17c8d4a620b
Create Date: 2026-08-14 18:00:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "a28d9e5b731c"
down_revision = "f17c8d4a620b"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "growth_calendar_authorization_transactions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id")),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("account_email", sa.String(320), nullable=False),
        sa.Column("state_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("client_config_ref", sa.String(500), nullable=False),
        sa.Column("token_secret_ref", sa.String(500), nullable=False),
        sa.Column("verifier_secret_ref", sa.String(500), nullable=False),
        sa.Column("redirect_uri", sa.String(1000), nullable=False),
        sa.Column("scopes", sa.JSON, nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.Column("completed_at", sa.DateTime),
        sa.Column("error_code", sa.String(100)),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.CheckConstraint("status IN ('pending', 'completed', 'expired', 'failed')", name="ck_growth_calendar_authorization_status"),
    )
    for column in ("organization_id", "user_id", "provider", "status", "expires_at"):
        op.create_index(f"ix_growth_calendar_authorization_transactions_{column}", "growth_calendar_authorization_transactions", [column])


def downgrade():
    op.drop_table("growth_calendar_authorization_transactions")
