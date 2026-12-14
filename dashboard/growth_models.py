"""Tenant, context, ecosystem, and cross-system work models.

These models extend the existing Brand and User catalog without forcing a
destructive rewrite.  Existing brands are attached to organizations through an
explicit mapping table, which allows installations to migrate incrementally.
Secrets and browser session material are intentionally absent from this schema;
only opaque secret references may be stored by future provider models.
"""

from __future__ import annotations

from datetime import datetime
import uuid

from sqlalchemy import JSON

from dashboard.models import db


def new_uuid() -> str:
    return str(uuid.uuid4())


class Organization(db.Model):
    __tablename__ = "organizations"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    slug = db.Column(db.String(120), nullable=False, unique=True, index=True)
    display_name = db.Column(db.String(255), nullable=False)
    timezone = db.Column(db.String(100), nullable=False, default="UTC")
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )


class OrganizationMembership(db.Model):
    __tablename__ = "organization_memberships"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    role = db.Column(db.String(50), nullable=False, default="member")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint(
            "organization_id", "user_id", name="uq_organization_membership"
        ),
    )


class OrganizationBrand(db.Model):
    """Incrementally scopes an existing Brand to exactly one organization."""

    __tablename__ = "organization_brands"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    brand_id = db.Column(
        db.Integer, db.ForeignKey("brands.id"), nullable=False, unique=True, index=True
    )
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint(
            "organization_id", "brand_id", name="uq_organization_brand"
        ),
    )


class Site(db.Model):
    __tablename__ = "growth_sites"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    base_url = db.Column(db.String(1000), nullable=False)
    adapter_type = db.Column(db.String(100), nullable=False, default="forgeweb")
    environment = db.Column(db.String(50), nullable=False, default="production")
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    settings = db.Column(JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    __table_args__ = (
        db.UniqueConstraint(
            "organization_id", "base_url", name="uq_growth_site_base_url"
        ),
    )


class MarketingContextVersion(db.Model):
    __tablename__ = "marketing_context_versions"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=False, index=True)
    version = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="draft", index=True)
    context = db.Column(JSON, nullable=False, default=dict)
    source_summary = db.Column(db.Text, nullable=False, default="")
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    approved_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    approved_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint(
            "organization_id",
            "brand_id",
            "version",
            name="uq_marketing_context_version",
        ),
        db.CheckConstraint(
            "status IN ('draft', 'review', 'approved', 'superseded', 'rejected')",
            name="ck_marketing_context_status",
        ),
    )


class BrandKitVersion(db.Model):
    __tablename__ = "brand_kit_versions"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=False, index=True)
    version = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="draft", index=True)
    kit = db.Column(JSON, nullable=False, default=dict)
    approved_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    approved_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint(
            "organization_id", "brand_id", "version", name="uq_brand_kit_version"
        ),
        db.CheckConstraint(
            "status IN ('draft', 'review', 'approved', 'superseded', 'rejected')",
            name="ck_brand_kit_status",
        ),
    )


class Channel(db.Model):
    __tablename__ = "growth_channels"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=False, index=True)
    channel_type = db.Column(db.String(100), nullable=False, index=True)
    account_label = db.Column(db.String(255), nullable=False)
    external_account_ref = db.Column(db.String(500), nullable=True)
    preferred_adapter = db.Column(db.String(100), nullable=True)
    secret_ref = db.Column(db.String(500), nullable=True)
    enabled = db.Column(db.Boolean, nullable=False, default=True, index=True)
    settings = db.Column(JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    __table_args__ = (
        db.UniqueConstraint(
            "organization_id",
            "brand_id",
            "channel_type",
            "account_label",
            name="uq_growth_channel_account",
        ),
    )


class AutomationPolicy(db.Model):
    __tablename__ = "automation_policies"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=True, index=True)
    channel_id = db.Column(
        db.String(36), db.ForeignKey("growth_channels.id"), nullable=True, index=True
    )
    action_type = db.Column(db.String(100), nullable=False, index=True)
    mode = db.Column(db.String(30), nullable=False, default="approval_required")
    settings = db.Column(JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    __table_args__ = (
        db.CheckConstraint(
            "mode IN ('automatic', 'approval_required', 'disabled')",
            name="ck_automation_policy_mode",
        ),
    )


class EcosystemResourceRecord(db.Model):
    __tablename__ = "ecosystem_resources"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    external_key = db.Column(db.String(500), nullable=False)
    name = db.Column(db.String(255), nullable=False)
    resource_type = db.Column(db.String(100), nullable=False, index=True)
    environment = db.Column(db.String(50), nullable=False, default="local")
    endpoint = db.Column(db.String(1000), nullable=True)
    root_path = db.Column(db.String(1000), nullable=True)
    manifest_path = db.Column(db.String(1000), nullable=True)
    private = db.Column(db.Boolean, nullable=False, default=True)
    enabled = db.Column(db.Boolean, nullable=False, default=True, index=True)
    metadata_json = db.Column(JSON, nullable=False, default=dict)
    last_verified_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    __table_args__ = (
        db.UniqueConstraint(
            "organization_id", "external_key", name="uq_ecosystem_resource_external_key"
        ),
    )


class EcosystemCapabilityRecord(db.Model):
    __tablename__ = "ecosystem_capabilities"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    resource_id = db.Column(
        db.String(36), db.ForeignKey("ecosystem_resources.id"), nullable=False, index=True
    )
    name = db.Column(db.String(150), nullable=False)
    source = db.Column(db.String(100), nullable=False)
    confidence = db.Column(db.Float, nullable=False, default=1.0)
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    last_verified_at = db.Column(db.DateTime, nullable=True)

    __table_args__ = (
        db.UniqueConstraint("resource_id", "name", name="uq_ecosystem_capability"),
        db.CheckConstraint(
            "confidence >= 0.0 AND confidence <= 1.0",
            name="ck_ecosystem_capability_confidence",
        ),
    )


class WorkReference(db.Model):
    """A reference to one logical obligation in an external or local system."""

    __tablename__ = "work_references"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=True, index=True)
    fingerprint = db.Column(db.String(64), nullable=False, index=True)
    source_system = db.Column(db.String(100), nullable=False)
    source_id = db.Column(db.String(500), nullable=False)
    source_version = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(50), nullable=False, default="open", index=True)
    is_status_owner = db.Column(db.Boolean, nullable=False, default=False)
    deep_link = db.Column(db.String(1000), nullable=True)
    last_observed_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    __table_args__ = (
        db.UniqueConstraint(
            "organization_id",
            "source_system",
            "source_id",
            name="uq_work_reference_source",
        ),
    )
