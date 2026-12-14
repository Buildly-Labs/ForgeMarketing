from flask import Flask
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateTable

from automation.action_promotion import promote_audit_findings
from dashboard.action_models import (
    ActionEvent,
    ActionItem,
    ConsumerCredential,
    ExternalConsumer,
    ExternalSyncCursor,
)
from dashboard.growth_models import Organization, OrganizationBrand, Site
from dashboard.models import Brand, db
from dashboard.report_models import GeneratedReport, SiteAuditFinding, SiteAuditRun


def _app():
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    return app


def _audit_fixture():
    organization = Organization(slug="actions", display_name="Actions")
    brand = Brand(name="action-brand", display_name="Action Brand")
    db.session.add_all([organization, brand])
    db.session.flush()
    db.session.add(OrganizationBrand(organization_id=organization.id, brand_id=brand.id))
    site = Site(
        organization_id=organization.id,
        brand_id=brand.id,
        name="Action Site",
        base_url="https://actions.test",
    )
    db.session.add(site)
    db.session.flush()
    run = SiteAuditRun(
        organization_id=organization.id,
        site_id=site.id,
        contract_version="forgeweb.site-manifest/v1",
        manifest_hash="a" * 64,
        source_generated_at="2026-08-14T00:00:00Z",
        page_count=4,
        finding_count=5,
    )
    db.session.add(run)
    db.session.flush()
    report = GeneratedReport(
        organization_id=organization.id,
        site_id=site.id,
        audit_run_id=run.id,
        report_type="site-audit",
        storage_key="private/report",
        entrypoint="private/report/index.html",
        manifest_hash="b" * 64,
    )
    db.session.add(report)
    findings = [
        ("Technical", "Broken link", "high", "one.html", False),
        ("Technical", "Missing canonical", "medium", "two.html", True),
        ("Content", "Missing H1", "medium", "one.html", True),
        ("Content", "Thin content", "medium", "three.html", False),
        ("Freshness", "Old article", "low", "four.html", False),
    ]
    for index, (category, issue, severity, page_id, automatable) in enumerate(findings):
        db.session.add(SiteAuditFinding(
            audit_run_id=run.id,
            fingerprint=f"{index:064d}",
            category=category,
            issue=issue,
            severity=severity,
            page_id=page_id,
            evidence={"page": page_id},
            recommended_action=f"Review {issue}",
            estimated_effort="small",
            automatable=automatable,
        ))
    db.session.commit()
    return organization, site, run, report


def test_promotion_groups_caps_explains_and_deduplicates():
    app = _app()
    with app.app_context():
        db.create_all()
        _organization, _site, run, report = _audit_fixture()
        result = promote_audit_findings(audit_run_id=run.id, max_actions=2)

        assert result["promoted_count"] == 2
        assert ActionItem.query.count() == 2
        assert ActionEvent.query.count() == 2
        actions = ActionItem.query.order_by(ActionItem.priority).all()
        assert all(action.requires_approval for action in actions)
        assert all("Promoted because" in action.rationale for action in actions)
        assert all(action.report_id == report.id for action in actions)
        assert not any("Freshness" in action.title for action in actions)
        versions = {action.id: action.version for action in actions}

        repeated = promote_audit_findings(audit_run_id=run.id, max_actions=2)
        assert repeated["promoted_count"] == 2
        assert ActionItem.query.count() == 2
        assert ActionEvent.query.count() == 2
        assert {action.id: action.version for action in ActionItem.query.all()} == versions


def test_terminal_action_is_not_silently_reopened():
    app = _app()
    with app.app_context():
        db.create_all()
        _organization, _site, run, _report = _audit_fixture()
        result = promote_audit_findings(audit_run_id=run.id, max_actions=1)
        action = result["created"][0]
        action.status = "completed"
        db.session.commit()

        repeated = promote_audit_findings(audit_run_id=run.id, max_actions=1)
        assert repeated["promoted_count"] == 0
        assert repeated["skipped_terminal"][0].id == action.id
        assert db.session.get(ActionItem, action.id).status == "completed"


def test_consumer_schema_stores_hash_metadata_not_raw_tokens():
    columns = ConsumerCredential.__table__.columns.keys()
    assert "token_hash" in columns
    assert "token_prefix" in columns
    assert "token" not in columns
    assert "password" not in columns


def test_action_tables_compile_for_sqlite_and_postgresql():
    names = {
        "growth_action_items",
        "growth_action_assignments",
        "growth_action_events",
        "growth_external_consumers",
        "growth_consumer_credentials",
        "growth_external_sync_cursors",
    }
    tables = [table for name, table in db.metadata.tables.items() if name in names]
    assert {table.name for table in tables} == names
    for table in tables:
        assert str(CreateTable(table).compile(dialect=sqlite.dialect()))
        assert str(CreateTable(table).compile(dialect=postgresql.dialect()))
