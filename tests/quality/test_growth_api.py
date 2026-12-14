from flask import Flask
from datetime import datetime
from hashlib import sha256
import json

from dashboard.action_api_service import (
    issue_consumer_token, list_consumer_credentials, revoke_consumer_credential,
)
from dashboard.action_models import ActionItem, ConsumerAuditLog, ConsumerCredential
from dashboard.growth_api import growth_api_bp
from dashboard.growth_models import Organization
from dashboard.models import db
from dashboard.report_models import GeneratedReport
from integrations.action_consumers import focus_projection, yavin_projection


def _app():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite:///:memory:", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    db.init_app(app)
    app.register_blueprint(growth_api_bp)
    return app


def _seed():
    first = Organization(slug="first-api", display_name="First")
    second = Organization(slug="second-api", display_name="Second")
    db.session.add_all([first, second])
    db.session.flush()
    for index in range(3):
        db.session.add(ActionItem(
            organization_id=first.id, fingerprint=f"first-{index}", action_type="review",
            title=f"First {index}", description="Review it", rationale="Useful",
            source_type="audit", source_id=str(index), action_path=f"/actions/{index}",
        ))
    db.session.add(ActionItem(
        organization_id=second.id, fingerprint="secret", action_type="review",
        title="Other tenant", description="Hidden", rationale="Hidden",
        source_type="audit", source_id="other",
    ))
    db.session.commit()
    _, credential, token = issue_consumer_token(
        organization_id=first.id, name="Focus", consumer_type="focus",
        scopes=["actions:read", "reports:read"], rate_limit_per_minute=20,
    )
    return first, credential, token


def test_api_requires_auth_and_isolates_tenants_with_cursor_and_etag():
    app = _app()
    with app.app_context():
        db.create_all()
        _organization, credential, token = _seed()
        assert token not in credential.token_hash
        client = app.test_client()
        assert client.get("/api/v1/action-items").status_code == 401
        headers = {"Authorization": f"Bearer {token}"}
        first = client.get("/api/v1/action-items?limit=2", headers=headers)
        assert first.status_code == 200
        assert len(first.json["items"]) == 2
        assert all(item["title"].startswith("First") for item in first.json["items"])
        second = client.get(
            f"/api/v1/action-items?limit=2&cursor={first.json['next_cursor']}", headers=headers
        )
        assert len(second.json["items"]) == 1
        assert second.json["next_cursor"] is None
        assert second.json["checkpoint_cursor"]
        assert {x["id"] for x in first.json["items"]}.isdisjoint({x["id"] for x in second.json["items"]})
        detail = client.get(f"/api/v1/action-items/{first.json['items'][0]['id']}", headers=headers)
        assert detail.status_code == 200
        cached = client.get(
            f"/api/v1/action-items/{first.json['items'][0]['id']}",
            headers={**headers, "If-None-Match": detail.headers["ETag"]},
        )
        assert cached.status_code == 304
        assert ConsumerAuditLog.query.count() == 4


def test_scope_and_rate_limit_are_enforced():
    app = _app()
    with app.app_context():
        db.create_all()
        organization, _credential, _token = _seed()
        _, _, report_only = issue_consumer_token(
            organization_id=organization.id, name="Reports", consumer_type="reporter",
            scopes=["reports:read"], rate_limit_per_minute=1,
        )
        client = app.test_client()
        headers = {"Authorization": f"Bearer {report_only}"}
        assert client.get("/api/v1/action-items", headers=headers).status_code == 403
        assert client.get("/api/v1/reports", headers=headers).status_code == 200
        assert client.get("/api/v1/reports", headers=headers).status_code == 429


def test_credential_administration_lists_no_secrets_and_revokes_within_tenant():
    app = _app()
    with app.app_context():
        db.create_all()
        organization, credential, token = _seed()
        listing = list_consumer_credentials(organization_id=organization.id)
        assert listing[0]["token_prefix"] == credential.token_prefix
        assert "token_hash" not in listing[0]
        assert token not in json.dumps(listing)
        assert revoke_consumer_credential(
            organization_id=organization.id, token_prefix=credential.token_prefix
        )
        assert app.test_client().get(
            "/api/v1/action-items", headers={"Authorization": f"Bearer {token}"}
        ).status_code == 401


def test_focus_and_yavin_projections_preserve_identity_and_read_only_state():
    action = {
        "id": "a-1", "version": 3, "title": "Review article", "description": "Check facts",
        "rationale": "Human approval", "status": "ready", "priority": "high",
        "due_at": None, "requires_approval": True,
        "links": {"report": "reports/1/index.html", "action": "/growth/actions/a-1"},
    }
    focus = focus_projection(action, "https://marketing.test/")
    yavin = yavin_projection(action, "https://marketing.test/")
    assert focus["external_id"] == yavin["source_id"] == "a-1"
    assert focus["external_version"] == yavin["source_version"] == 3
    assert focus["read_only"] and yavin["read_only"]
    assert focus["source_url"] == yavin["canonical_url"]


def test_private_report_delivery_is_scoped_manifest_limited_and_hash_checked(tmp_path):
    app = _app()
    app.config["GROWTH_REPORT_ROOTS"] = [str(tmp_path)]
    app.config["GROWTH_REPORT_SIGNING_KEY"] = "test-only-signing-key"
    app.config["GROWTH_REPORT_SECURE_COOKIE"] = False
    with app.app_context():
        db.create_all()
        organization, _credential, token = _seed()
        bundle = tmp_path / organization.id / "report-one"
        bundle.mkdir(parents=True)
        html = b"<html><body>Private report</body></html>"
        (bundle / "index.html").write_bytes(html)
        manifest = {"files": {"index.html": sha256(html).hexdigest()}}
        (bundle / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        report = GeneratedReport(
            organization_id=organization.id, report_type="site-audit",
            storage_key=f"{organization.id}/report-one",
            entrypoint=f"{organization.id}/report-one/index.html",
            manifest_hash="a" * 64, private=True,
        )
        db.session.add(report)
        db.session.commit()
        headers = {"Authorization": f"Bearer {token}"}
        response = app.test_client().get(
            f"/api/v1/reports/{report.id}/content/", headers=headers
        )
        assert response.status_code == 200
        assert response.data == html
        assert response.headers["X-Robots-Tag"].startswith("noindex")
        assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
        assert app.test_client().get(
            f"/api/v1/reports/{report.id}/content/manifest.json", headers=headers
        ).status_code == 404
        (bundle / "index.html").write_text("tampered", encoding="utf-8")
        assert app.test_client().get(
            f"/api/v1/reports/{report.id}/content/", headers=headers
        ).status_code == 404


def test_short_lived_report_link_exchanges_for_scoped_cookie_and_honors_revocation(tmp_path):
    app = _app()
    app.config.update(
        GROWTH_REPORT_ROOTS=[str(tmp_path)],
        GROWTH_REPORT_SIGNING_KEY="test-only-signing-key",
        GROWTH_REPORT_SECURE_COOKIE=False,
        GROWTH_REPORT_LINK_TTL=600,
    )
    with app.app_context():
        db.create_all()
        organization, credential, token = _seed()
        bundle = tmp_path / organization.id / "report-link"
        bundle.mkdir(parents=True)
        html = b"<html><body>Browser report</body></html>"
        (bundle / "index.html").write_bytes(html)
        (bundle / "manifest.json").write_text(json.dumps({
            "files": {"index.html": sha256(html).hexdigest()}
        }), encoding="utf-8")
        report = GeneratedReport(
            organization_id=organization.id, report_type="site-audit",
            storage_key=f"{organization.id}/report-link",
            entrypoint=f"{organization.id}/report-link/index.html",
            manifest_hash="b" * 64, private=True,
        )
        db.session.add(report)
        db.session.commit()
        client = app.test_client()
        issued = client.post(
            f"/api/v1/reports/{report.id}/access-link",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert issued.status_code == 200
        assert token not in issued.json["access_url"]
        exchanged = client.get(issued.json["access_url"])
        assert exchanged.status_code == 302
        assert "HttpOnly" in exchanged.headers["Set-Cookie"]
        assert f"growth_report_{report.id}" in exchanged.headers["Set-Cookie"]
        opened = client.get(exchanged.headers["Location"])
        assert opened.status_code == 200
        assert opened.data == html
        credential.revoked_at = datetime.utcnow()
        credential.active = False
        db.session.commit()
        assert client.get(exchanged.headers["Location"]).status_code == 401
