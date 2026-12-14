from flask import Flask

from dashboard.growth_models import MarketingContextVersion, Organization, OrganizationBrand, Site
from dashboard.models import Brand, User, db
from dashboard.site_context_onboarding import inspect_homepage, register_site_and_context


def test_homepage_inference_and_site_registration_are_compact_and_idempotent(tmp_path):
    homepage = tmp_path / "index.html"
    homepage.write_text("""<html><head><title>Example</title><meta name="description" content="A useful business."></head><body><h1>Build useful things</h1><h2>For small teams</h2><p>Private long body</p></body></html>""")
    metadata = inspect_homepage(homepage)
    assert metadata == {
        "title": "Example", "description": "A useful business.",
        "headings": ["Build useful things", "For small teams"],
    }
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite:///:memory:", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    db.init_app(app)
    with app.app_context():
        db.create_all()
        user = User(email="owner@example.test", password_hash="test")
        brand = Brand(name="example", display_name="Example", description="Configured summary")
        organization = Organization(slug="org", display_name="Org")
        db.session.add_all([user, brand, organization]); db.session.flush()
        db.session.add(OrganizationBrand(organization_id=organization.id, brand_id=brand.id)); db.session.commit()
        first = register_site_and_context(
            organization_id=organization.id, brand_name="example", site_name="Website",
            base_url="https://example.test", adapter_type="static_git",
            repository_root=tmp_path, content_root=tmp_path, homepage_path=homepage,
            created_by_user_id=user.id,
        )
        second = register_site_and_context(
            organization_id=organization.id, brand_name="example", site_name="Website",
            base_url="https://example.test", adapter_type="static_git",
            repository_root=tmp_path, content_root=tmp_path, homepage_path=homepage,
            created_by_user_id=user.id,
        )
        assert first[2:] == (True, True)
        assert second[2:] == (False, False)
        assert Site.query.count() == 1 and MarketingContextVersion.query.count() == 1
        context = MarketingContextVersion.query.one()
        assert context.status == "review"
        assert context.context["website_summary"] == "A useful business."
        assert context.context["topics"] == ["Build useful things", "For small teams"]
        assert "Private long body" not in str(context.context)
