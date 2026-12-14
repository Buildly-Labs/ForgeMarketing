"""Human action delivery, consumer authentication, and sync state."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON

from dashboard.growth_models import new_uuid
from dashboard.models import db


class ActionItem(db.Model):
    __tablename__ = "growth_action_items"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=True, index=True)
    site_id = db.Column(
        db.String(36), db.ForeignKey("growth_sites.id"), nullable=True, index=True
    )
    fingerprint = db.Column(db.String(64), nullable=False, index=True)
    action_type = db.Column(db.String(100), nullable=False, index=True)
    title = db.Column(db.String(500), nullable=False)
    description = db.Column(db.Text, nullable=False)
    rationale = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="suggested", index=True)
    priority = db.Column(db.String(30), nullable=False, default="medium", index=True)
    due_at = db.Column(db.DateTime, nullable=True, index=True)
    requires_approval = db.Column(db.Boolean, nullable=False, default=True)
    assigned_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    source_type = db.Column(db.String(100), nullable=False)
    source_id = db.Column(db.String(500), nullable=False)
    report_id = db.Column(
        db.String(36), db.ForeignKey("generated_reports.id"), nullable=True, index=True
    )
    report_path = db.Column(db.String(1000), nullable=True)
    action_path = db.Column(db.String(1000), nullable=True)
    tags = db.Column(JSON, nullable=False, default=list)
    version = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )
    completed_at = db.Column(db.DateTime, nullable=True)

    __table_args__ = (
        db.UniqueConstraint(
            "organization_id", "fingerprint", name="uq_growth_action_fingerprint"
        ),
        db.CheckConstraint(
            "status IN ('suggested', 'ready', 'in_progress', 'blocked', 'completed', 'dismissed')",
            name="ck_growth_action_status",
        ),
        db.CheckConstraint(
            "priority IN ('urgent', 'high', 'medium', 'low')",
            name="ck_growth_action_priority",
        ),
    )


class ActionAssignment(db.Model):
    __tablename__ = "growth_action_assignments"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    action_item_id = db.Column(
        db.String(36), db.ForeignKey("growth_action_items.id"), nullable=False, index=True
    )
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    assignment_type = db.Column(db.String(50), nullable=False, default="owner")
    assigned_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    acknowledged_at = db.Column(db.DateTime, nullable=True)

    __table_args__ = (
        db.UniqueConstraint("action_item_id", "user_id", name="uq_growth_action_assignment"),
    )


class ActionEvent(db.Model):
    __tablename__ = "growth_action_events"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    action_item_id = db.Column(
        db.String(36), db.ForeignKey("growth_action_items.id"), nullable=False, index=True
    )
    event_type = db.Column(db.String(100), nullable=False, index=True)
    actor_type = db.Column(db.String(50), nullable=False)
    actor_id = db.Column(db.String(255), nullable=True)
    from_status = db.Column(db.String(30), nullable=True)
    to_status = db.Column(db.String(30), nullable=True)
    details = db.Column(JSON, nullable=False, default=dict)
    idempotency_key = db.Column(db.String(255), nullable=True, unique=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)


class ExternalConsumer(db.Model):
    __tablename__ = "growth_external_consumers"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    name = db.Column(db.String(255), nullable=False)
    consumer_type = db.Column(db.String(100), nullable=False, index=True)
    base_url = db.Column(db.String(1000), nullable=True)
    enabled = db.Column(db.Boolean, nullable=False, default=True, index=True)
    settings = db.Column(JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    __table_args__ = (
        db.UniqueConstraint(
            "organization_id", "name", name="uq_growth_external_consumer"
        ),
    )


class ConsumerCredential(db.Model):
    """Hashed API credential metadata; raw tokens are never stored."""

    __tablename__ = "growth_consumer_credentials"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    consumer_id = db.Column(
        db.String(36), db.ForeignKey("growth_external_consumers.id"), nullable=False, index=True
    )
    token_prefix = db.Column(db.String(32), nullable=False, index=True)
    token_hash = db.Column(db.String(255), nullable=False)
    scopes = db.Column(JSON, nullable=False, default=list)
    rate_limit_per_minute = db.Column(db.Integer, nullable=False, default=60)
    active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    last_used_at = db.Column(db.DateTime, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=True)
    revoked_at = db.Column(db.DateTime, nullable=True)


class ConsumerAuditLog(db.Model):
    """Security-safe request history; authorization headers are never recorded."""

    __tablename__ = "growth_consumer_audit_logs"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    consumer_id = db.Column(
        db.String(36), db.ForeignKey("growth_external_consumers.id"), nullable=False, index=True
    )
    credential_id = db.Column(
        db.String(36), db.ForeignKey("growth_consumer_credentials.id"), nullable=False, index=True
    )
    method = db.Column(db.String(10), nullable=False)
    path = db.Column(db.String(500), nullable=False)
    status_code = db.Column(db.Integer, nullable=False, index=True)
    request_id = db.Column(db.String(64), nullable=False, index=True)
    details = db.Column(JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)


class ExternalSyncCursor(db.Model):
    __tablename__ = "growth_external_sync_cursors"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    consumer_id = db.Column(
        db.String(36), db.ForeignKey("growth_external_consumers.id"), nullable=False, index=True
    )
    stream = db.Column(db.String(100), nullable=False)
    cursor_value = db.Column(db.String(1000), nullable=True)
    last_synced_at = db.Column(db.DateTime, nullable=True)
    last_success_at = db.Column(db.DateTime, nullable=True)
    last_error = db.Column(db.Text, nullable=True)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    __table_args__ = (
        db.UniqueConstraint("consumer_id", "stream", name="uq_growth_external_sync_cursor"),
    )
