"""Persistent audit findings and generated report metadata."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON

from dashboard.growth_models import new_uuid
from dashboard.models import db


class SiteAuditRun(db.Model):
    __tablename__ = "site_audit_runs"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    site_id = db.Column(
        db.String(36), db.ForeignKey("growth_sites.id"), nullable=False, index=True
    )
    contract_version = db.Column(db.String(100), nullable=False)
    manifest_hash = db.Column(db.String(64), nullable=False)
    generated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    source_generated_at = db.Column(db.String(100), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="completed", index=True)
    page_count = db.Column(db.Integer, nullable=False, default=0)
    finding_count = db.Column(db.Integer, nullable=False, default=0)
    summary = db.Column(JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint(
            "organization_id", "site_id", "manifest_hash", name="uq_site_audit_manifest"
        ),
    )


class SiteAuditFinding(db.Model):
    __tablename__ = "site_audit_findings"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    audit_run_id = db.Column(
        db.String(36), db.ForeignKey("site_audit_runs.id"), nullable=False, index=True
    )
    fingerprint = db.Column(db.String(64), nullable=False, index=True)
    category = db.Column(db.String(100), nullable=False, index=True)
    issue = db.Column(db.String(500), nullable=False)
    severity = db.Column(db.String(30), nullable=False, index=True)
    page_id = db.Column(db.String(500), nullable=True, index=True)
    evidence = db.Column(JSON, nullable=False, default=dict)
    recommended_action = db.Column(db.Text, nullable=False)
    estimated_effort = db.Column(db.String(50), nullable=False)
    automatable = db.Column(db.Boolean, nullable=False, default=False)
    status = db.Column(db.String(30), nullable=False, default="open", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint(
            "audit_run_id", "fingerprint", name="uq_site_audit_finding"
        ),
        db.CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low', 'info')",
            name="ck_site_audit_finding_severity",
        ),
        db.CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved', 'suppressed')",
            name="ck_site_audit_finding_status",
        ),
    )


class ReportDefinition(db.Model):
    __tablename__ = "report_definitions"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    site_id = db.Column(
        db.String(36), db.ForeignKey("growth_sites.id"), nullable=True, index=True
    )
    name = db.Column(db.String(255), nullable=False)
    report_type = db.Column(db.String(100), nullable=False, default="site-audit")
    enabled = db.Column(db.Boolean, nullable=False, default=True, index=True)
    private = db.Column(db.Boolean, nullable=False, default=True)
    schedule_id = db.Column(db.String(36), nullable=True)
    settings = db.Column(JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class GeneratedReport(db.Model):
    __tablename__ = "generated_reports"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(
        db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    site_id = db.Column(
        db.String(36), db.ForeignKey("growth_sites.id"), nullable=True, index=True
    )
    definition_id = db.Column(
        db.String(36), db.ForeignKey("report_definitions.id"), nullable=True, index=True
    )
    audit_run_id = db.Column(
        db.String(36), db.ForeignKey("site_audit_runs.id"), nullable=True, index=True
    )
    report_type = db.Column(db.String(100), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="generated", index=True)
    private = db.Column(db.Boolean, nullable=False, default=True)
    storage_adapter = db.Column(db.String(100), nullable=False, default="filesystem")
    storage_key = db.Column(db.String(1000), nullable=False)
    entrypoint = db.Column(db.String(1000), nullable=False)
    manifest_hash = db.Column(db.String(64), nullable=False)
    generated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=True)
    metadata_json = db.Column(JSON, nullable=False, default=dict)

    __table_args__ = (
        db.UniqueConstraint(
            "organization_id",
            "report_type",
            "audit_run_id",
            name="uq_generated_report_audit",
        ),
    )
