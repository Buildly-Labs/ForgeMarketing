"""add growth, ecosystem, and work-reference foundation

Revision ID: 8c4a1f7b2d90
Revises: 4f2c8b9d1e3a
Create Date: 2026-08-14 10:30:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "8c4a1f7b2d90"
down_revision = "4f2c8b9d1e3a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("timezone", sa.String(length=100), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_organizations_slug", "organizations", ["slug"], unique=True)
    op.create_index("ix_organizations_is_active", "organizations", ["is_active"])

    op.create_table(
        "organization_memberships",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_organization_membership"),
    )
    op.create_index("ix_organization_memberships_organization_id", "organization_memberships", ["organization_id"])
    op.create_index("ix_organization_memberships_user_id", "organization_memberships", ["user_id"])

    op.create_table(
        "organization_brands",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("brand_id"),
        sa.UniqueConstraint("organization_id", "brand_id", name="uq_organization_brand"),
    )
    op.create_index("ix_organization_brands_organization_id", "organization_brands", ["organization_id"])
    op.create_index("ix_organization_brands_brand_id", "organization_brands", ["brand_id"], unique=True)

    op.create_table(
        "growth_sites",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("base_url", sa.String(length=1000), nullable=False),
        sa.Column("adapter_type", sa.String(length=100), nullable=False),
        sa.Column("environment", sa.String(length=50), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "base_url", name="uq_growth_site_base_url"),
    )
    op.create_index("ix_growth_sites_organization_id", "growth_sites", ["organization_id"])
    op.create_index("ix_growth_sites_brand_id", "growth_sites", ["brand_id"])
    op.create_index("ix_growth_sites_is_active", "growth_sites", ["is_active"])

    op.create_table(
        "marketing_context_versions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("context", sa.JSON(), nullable=False),
        sa.Column("source_summary", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("approved_by_user_id", sa.Integer(), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'review', 'approved', 'superseded', 'rejected')", name="ck_marketing_context_status"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "brand_id", "version", name="uq_marketing_context_version"),
    )
    op.create_index("ix_marketing_context_versions_organization_id", "marketing_context_versions", ["organization_id"])
    op.create_index("ix_marketing_context_versions_brand_id", "marketing_context_versions", ["brand_id"])
    op.create_index("ix_marketing_context_versions_status", "marketing_context_versions", ["status"])

    op.create_table(
        "brand_kit_versions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("kit", sa.JSON(), nullable=False),
        sa.Column("approved_by_user_id", sa.Integer(), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'review', 'approved', 'superseded', 'rejected')", name="ck_brand_kit_status"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"]),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "brand_id", "version", name="uq_brand_kit_version"),
    )
    op.create_index("ix_brand_kit_versions_organization_id", "brand_kit_versions", ["organization_id"])
    op.create_index("ix_brand_kit_versions_brand_id", "brand_kit_versions", ["brand_id"])
    op.create_index("ix_brand_kit_versions_status", "brand_kit_versions", ["status"])

    op.create_table(
        "growth_channels",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.Integer(), nullable=False),
        sa.Column("channel_type", sa.String(length=100), nullable=False),
        sa.Column("account_label", sa.String(length=255), nullable=False),
        sa.Column("external_account_ref", sa.String(length=500), nullable=True),
        sa.Column("preferred_adapter", sa.String(length=100), nullable=True),
        sa.Column("secret_ref", sa.String(length=500), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "brand_id", "channel_type", "account_label", name="uq_growth_channel_account"),
    )
    op.create_index("ix_growth_channels_organization_id", "growth_channels", ["organization_id"])
    op.create_index("ix_growth_channels_brand_id", "growth_channels", ["brand_id"])
    op.create_index("ix_growth_channels_channel_type", "growth_channels", ["channel_type"])
    op.create_index("ix_growth_channels_enabled", "growth_channels", ["enabled"])

    op.create_table(
        "automation_policies",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.Integer(), nullable=True),
        sa.Column("channel_id", sa.String(length=36), nullable=True),
        sa.Column("action_type", sa.String(length=100), nullable=False),
        sa.Column("mode", sa.String(length=30), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("mode IN ('automatic', 'approval_required', 'disabled')", name="ck_automation_policy_mode"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"]),
        sa.ForeignKeyConstraint(["channel_id"], ["growth_channels.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_automation_policies_organization_id", "automation_policies", ["organization_id"])
    op.create_index("ix_automation_policies_brand_id", "automation_policies", ["brand_id"])
    op.create_index("ix_automation_policies_channel_id", "automation_policies", ["channel_id"])
    op.create_index("ix_automation_policies_action_type", "automation_policies", ["action_type"])

    op.create_table(
        "ecosystem_resources",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("external_key", sa.String(length=500), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("resource_type", sa.String(length=100), nullable=False),
        sa.Column("environment", sa.String(length=50), nullable=False),
        sa.Column("endpoint", sa.String(length=1000), nullable=True),
        sa.Column("root_path", sa.String(length=1000), nullable=True),
        sa.Column("manifest_path", sa.String(length=1000), nullable=True),
        sa.Column("private", sa.Boolean(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("last_verified_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "external_key", name="uq_ecosystem_resource_external_key"),
    )
    op.create_index("ix_ecosystem_resources_organization_id", "ecosystem_resources", ["organization_id"])
    op.create_index("ix_ecosystem_resources_resource_type", "ecosystem_resources", ["resource_type"])
    op.create_index("ix_ecosystem_resources_enabled", "ecosystem_resources", ["enabled"])

    op.create_table(
        "ecosystem_capabilities",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("resource_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_verified_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_ecosystem_capability_confidence"),
        sa.ForeignKeyConstraint(["resource_id"], ["ecosystem_resources.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("resource_id", "name", name="uq_ecosystem_capability"),
    )
    op.create_index("ix_ecosystem_capabilities_resource_id", "ecosystem_capabilities", ["resource_id"])

    op.create_table(
        "work_references",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.Integer(), nullable=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("source_system", sa.String(length=100), nullable=False),
        sa.Column("source_id", sa.String(length=500), nullable=False),
        sa.Column("source_version", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("is_status_owner", sa.Boolean(), nullable=False),
        sa.Column("deep_link", sa.String(length=1000), nullable=True),
        sa.Column("last_observed_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "source_system", "source_id", name="uq_work_reference_source"),
    )
    op.create_index("ix_work_references_organization_id", "work_references", ["organization_id"])
    op.create_index("ix_work_references_brand_id", "work_references", ["brand_id"])
    op.create_index("ix_work_references_fingerprint", "work_references", ["fingerprint"])
    op.create_index("ix_work_references_status", "work_references", ["status"])


def downgrade() -> None:
    op.drop_table("work_references")
    op.drop_table("ecosystem_capabilities")
    op.drop_table("ecosystem_resources")
    op.drop_table("automation_policies")
    op.drop_table("growth_channels")
    op.drop_table("brand_kit_versions")
    op.drop_table("marketing_context_versions")
    op.drop_table("growth_sites")
    op.drop_table("organization_brands")
    op.drop_table("organization_memberships")
    op.drop_table("organizations")
