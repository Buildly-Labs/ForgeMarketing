from flask import Flask

from dashboard.growth_models import Organization, OrganizationBrand, OrganizationMembership
from dashboard.models import Brand, User, db
from dashboard.organization_bootstrap import bootstrap_organization


def test_legacy_organization_bootstrap_is_explicit_and_idempotent():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite:///:memory:", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    db.init_app(app)
    with app.app_context():
        db.create_all()
        db.session.add_all([
            User(email="owner@example.test", password_hash="test", display_name="Owner"),
            Brand(name="buildly", display_name="Buildly"),
            Brand(name="foundry", display_name="Foundry"),
        ])
        db.session.commit()
        first, created = bootstrap_organization(
            slug="marketing", display_name="Marketing", user_email="owner@example.test",
            brand_names=["buildly", "foundry"], timezone="America/Los_Angeles",
        )
        second, repeated_created = bootstrap_organization(
            slug="marketing", display_name="Marketing", user_email="owner@example.test",
            brand_names=["buildly", "foundry"], timezone="America/Los_Angeles",
        )
        assert created is True and repeated_created is False
        assert first.id == second.id
        assert Organization.query.count() == 1
        assert OrganizationMembership.query.count() == 1
        assert OrganizationBrand.query.count() == 2
