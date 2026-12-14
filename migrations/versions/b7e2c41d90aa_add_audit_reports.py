"""add site audit and generated report records

Revision ID: b7e2c41d90aa
Revises: 8c4a1f7b2d90
Create Date: 2026-08-14 11:20:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "b7e2c41d90aa"
down_revision = "8c4a1f7b2d90"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "site_audit_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("site_id", sa.String(length=36), nullable=False),
        sa.Column("contract_version", sa.String(length=100), nullable=False),
        sa.Column("manifest_hash", sa.String(length=64), nullable=False),
        sa.Column("generated_at", sa.DateTime(), nullable=False),
        sa.Column("source_generated_at", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("finding_count", sa.Integer(), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["site_id"], ["growth_sites.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "site_id", "manifest_hash", name="uq_site_audit_manifest"),
    )
    op.create_index("ix_site_audit_runs_organization_id", "site_audit_runs", ["organization_id"])
    op.create_index("ix_site_audit_runs_site_id", "site_audit_runs", ["site_id"])
    op.create_index("ix_site_audit_runs_status", "site_audit_runs", ["status"])

    op.create_table(
        "site_audit_findings",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("audit_run_id", sa.String(length=36), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("issue", sa.String(length=500), nullable=False),
        sa.Column("severity", sa.String(length=30), nullable=False),
        sa.Column("page_id", sa.String(length=500), nullable=True),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("estimated_effort", sa.String(length=50), nullable=False),
        sa.Column("automatable", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("severity IN ('critical', 'high', 'medium', 'low', 'info')", name="ck_site_audit_finding_severity"),
        sa.CheckConstraint("status IN ('open', 'acknowledged', 'resolved', 'suppressed')", name="ck_site_audit_finding_status"),
        sa.ForeignKeyConstraint(["audit_run_id"], ["site_audit_runs.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("audit_run_id", "fingerprint", name="uq_site_audit_finding"),
    )
    op.create_index("ix_site_audit_findings_audit_run_id", "site_audit_findings", ["audit_run_id"])
    op.create_index("ix_site_audit_findings_fingerprint", "site_audit_findings", ["fingerprint"])
    op.create_index("ix_site_audit_findings_category", "site_audit_findings", ["category"])
    op.create_index("ix_site_audit_findings_severity", "site_audit_findings", ["severity"])
    op.create_index("ix_site_audit_findings_page_id", "site_audit_findings", ["page_id"])
    op.create_index("ix_site_audit_findings_status", "site_audit_findings", ["status"])

    op.create_table(
        "report_definitions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("site_id", sa.String(length=36), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("report_type", sa.String(length=100), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("private", sa.Boolean(), nullable=False),
        sa.Column("schedule_id", sa.String(length=36), nullable=True),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["site_id"], ["growth_sites.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_report_definitions_organization_id", "report_definitions", ["organization_id"])
    op.create_index("ix_report_definitions_site_id", "report_definitions", ["site_id"])
    op.create_index("ix_report_definitions_enabled", "report_definitions", ["enabled"])

    op.create_table(
        "generated_reports",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("site_id", sa.String(length=36), nullable=True),
        sa.Column("definition_id", sa.String(length=36), nullable=True),
        sa.Column("audit_run_id", sa.String(length=36), nullable=True),
        sa.Column("report_type", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("private", sa.Boolean(), nullable=False),
        sa.Column("storage_adapter", sa.String(length=100), nullable=False),
        sa.Column("storage_key", sa.String(length=1000), nullable=False),
        sa.Column("entrypoint", sa.String(length=1000), nullable=False),
        sa.Column("manifest_hash", sa.String(length=64), nullable=False),
        sa.Column("generated_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["site_id"], ["growth_sites.id"]),
        sa.ForeignKeyConstraint(["definition_id"], ["report_definitions.id"]),
        sa.ForeignKeyConstraint(["audit_run_id"], ["site_audit_runs.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "report_type", "audit_run_id", name="uq_generated_report_audit"),
    )
    op.create_index("ix_generated_reports_organization_id", "generated_reports", ["organization_id"])
    op.create_index("ix_generated_reports_site_id", "generated_reports", ["site_id"])
    op.create_index("ix_generated_reports_definition_id", "generated_reports", ["definition_id"])
    op.create_index("ix_generated_reports_audit_run_id", "generated_reports", ["audit_run_id"])
    op.create_index("ix_generated_reports_status", "generated_reports", ["status"])


def downgrade() -> None:
    op.drop_table("generated_reports")
    op.drop_table("report_definitions")
    op.drop_table("site_audit_findings")
    op.drop_table("site_audit_runs")
