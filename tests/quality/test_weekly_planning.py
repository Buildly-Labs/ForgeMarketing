from datetime import datetime

from flask import Flask

from automation.weekly_planning import generate_weekly_planning_bundle
from dashboard.action_models import ActionItem
from dashboard.growth_models import Organization, OrganizationBrand
from dashboard.models import Brand, User, db


def _app():
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    return app


def test_weekly_planner_prioritizes_missing_context_and_site_without_duplicates():
    app = _app()
    with app.app_context():
        db.create_all()
        user = User(email="owner@example.test", password_hash="test")
        organization = Organization(slug="planning", display_name="Planning")
        brands = [
            Brand(name="one", display_name="One", description="First configured brand"),
            Brand(name="two", display_name="Two", description="Second configured brand"),
        ]
        db.session.add_all([user, organization, *brands])
        db.session.flush()
        db.session.add_all([
            OrganizationBrand(organization_id=organization.id, brand_id=brand.id)
            for brand in brands
        ])
        db.session.commit()
        first = generate_weekly_planning_bundle(
            organization_id=organization.id, assigned_user_id=user.id,
            now=datetime(2026, 8, 14),
        )
        second = generate_weekly_planning_bundle(
            organization_id=organization.id, assigned_user_id=user.id,
            now=datetime(2026, 8, 14),
        )
        assert first["created_count"] == 4
        assert second["created_count"] == 0
        assert ActionItem.query.count() == 4
        assert {item.action_type for item in ActionItem.query.all()} == {
            "complete_marketing_context", "configure_site",
        }
        assert all(item.requires_approval for item in ActionItem.query.all())
        assert all(item.status == "suggested" for item in ActionItem.query.all())
        assert all("content generation is paused" in item.rationale.lower() or "verified site" in item.rationale.lower() for item in ActionItem.query.all())
