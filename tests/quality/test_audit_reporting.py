import json
from pathlib import Path

from flask import Flask
import pytest
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateTable

from automation.audit_reporting import generate_site_audit_report, persist_audit
from automation.site_manifest import audit_manifest, manifest_from_dict
from dashboard.growth_models import Organization, OrganizationBrand, Site
from dashboard.models import Brand, db
from dashboard.report_models import GeneratedReport, SiteAuditFinding, SiteAuditRun


@pytest.fixture()
def app():
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()


def _tenant():
    organization = Organization(slug="reports", display_name="Reports")
    brand = Brand(name="report-brand", display_name="Report Brand")
    db.session.add_all([organization, brand])
    db.session.flush()
    db.session.add(OrganizationBrand(organization_id=organization.id, brand_id=brand.id))
    site = Site(
        organization_id=organization.id,
        brand_id=brand.id,
        name="Report Site",
        base_url="https://report.test",
    )
    db.session.add(site)
    db.session.commit()
    return organization, brand, site


def _manifest():
    return manifest_from_dict({
        "contract_version": "forgeweb.site-manifest/v1",
        "site_id": "report-site",
        "base_url": "https://report.test",
        "generated_at": "2026-08-14T18:00:00Z",
        "robots_txt_present": False,
        "sitemap_urls": [],
        "pages": [{
            "page_id": "index.html",
            "url": "https://report.test/",
            "path": "/",
            "kind": "home",
            "title": "Report",
            "meta_description": "",
            "canonical_url": "",
            "headings": [{"level": 1, "text": "Report"}],
            "links": [],
            "word_count": 50,
        }],
    })


def test_audit_persistence_and_report_generation_are_idempotent(app, tmp_path: Path):
    with app.app_context():
        organization, _brand, site = _tenant()
        manifest = _manifest()
        findings = audit_manifest(manifest)
        first, created = persist_audit(
            organization_id=organization.id,
            site_id=site.id,
            manifest=manifest,
            findings=findings,
        )
        duplicate, created_again = persist_audit(
            organization_id=organization.id,
            site_id=site.id,
            manifest=manifest,
            findings=findings,
        )

        assert created is True
        assert created_again is False
        assert first.id == duplicate.id
        assert SiteAuditRun.query.count() == 1
        assert SiteAuditFinding.query.count() == len(findings)

        report = generate_site_audit_report(audit_run_id=first.id, output_root=tmp_path)
        first_hash = report.manifest_hash
        repeated = generate_site_audit_report(audit_run_id=first.id, output_root=tmp_path)
        assert repeated.id == report.id
        assert repeated.manifest_hash == first_hash
        assert GeneratedReport.query.count() == 1

        bundle = tmp_path / report.storage_key
        assert (bundle / "index.html").is_file()
        assert (bundle / "findings.html").is_file()
        assert (bundle / "manifest.json").is_file()
        payload = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
        assert payload["private"] is True
        assert payload["entrypoint"] == "index.html"
        assert payload["bundle_hash"] == first_hash
        rendered = "".join(
            path.read_text(encoding="utf-8")
            for path in bundle.rglob("*")
            if path.is_file()
        )
        assert str(tmp_path) not in rendered
        assert "noindex,nofollow" in (bundle / "index.html").read_text(encoding="utf-8")


def test_audit_rejects_cross_tenant_site(app):
    with app.app_context():
        organization, _brand, site = _tenant()
        other = Organization(slug="other", display_name="Other")
        db.session.add(other)
        db.session.commit()
        with pytest.raises(ValueError, match="does not belong"):
            persist_audit(
                organization_id=other.id,
                site_id=site.id,
                manifest=_manifest(),
                findings=[],
            )


def test_report_tables_compile_for_sqlite_and_postgresql():
    names = {
        "site_audit_runs",
        "site_audit_findings",
        "report_definitions",
        "generated_reports",
    }
    tables = [table for name, table in db.metadata.tables.items() if name in names]
    assert {table.name for table in tables} == names
    for table in tables:
        assert str(CreateTable(table).compile(dialect=sqlite.dialect()))
        assert str(CreateTable(table).compile(dialect=postgresql.dialect()))
