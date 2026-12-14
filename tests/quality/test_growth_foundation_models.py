from flask import Flask
from sqlalchemy.exc import IntegrityError

from automation.ecosystem_registry import work_fingerprint
from dashboard.models import Brand, User, db
from dashboard.growth_models import (
    AutomationPolicy,
    BrandKitVersion,
    Channel,
    EcosystemCapabilityRecord,
    EcosystemResourceRecord,
    MarketingContextVersion,
    Organization,
    OrganizationBrand,
    OrganizationMembership,
    Site,
    WorkReference,
)


def _app() -> Flask:
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    return app


def test_growth_foundation_persists_tenant_context_and_work_references():
    app = _app()
    with app.app_context():
        db.create_all()
        user = User(email="owner@example.test", password_hash="test", display_name="Owner")
        brand = Brand(name="example", display_name="Example")
        organization = Organization(slug="example-org", display_name="Example Org")
        db.session.add_all([user, brand, organization])
        db.session.flush()

        db.session.add_all([
            OrganizationMembership(
                organization_id=organization.id, user_id=user.id, role="owner"
            ),
            OrganizationBrand(organization_id=organization.id, brand_id=brand.id),
            Site(
                organization_id=organization.id,
                brand_id=brand.id,
                name="Website",
                base_url="https://example.test",
            ),
            MarketingContextVersion(
                organization_id=organization.id,
                brand_id=brand.id,
                version=1,
                status="draft",
                context={"brand": "Example", "audiences": ["owners"]},
                created_by_user_id=user.id,
            ),
            BrandKitVersion(
                organization_id=organization.id,
                brand_id=brand.id,
                version=1,
                status="draft",
                kit={"voice": "clear", "colors": ["#000000"]},
            ),
        ])

        channel = Channel(
            organization_id=organization.id,
            brand_id=brand.id,
            channel_type="linkedin",
            account_label="Company Page",
            preferred_adapter="reviewed-export",
            secret_ref="keychain://forgemarketing/example/linkedin",
        )
        db.session.add(channel)
        db.session.flush()
        db.session.add(AutomationPolicy(
            organization_id=organization.id,
            brand_id=brand.id,
            channel_id=channel.id,
            action_type="publish_social",
            mode="approval_required",
        ))

        resource = EcosystemResourceRecord(
            organization_id=organization.id,
            external_key="launchpad:focus",
            name="Focus",
            resource_type="action-consumer",
        )
        db.session.add(resource)
        db.session.flush()
        db.session.add(EcosystemCapabilityRecord(
            resource_id=resource.id,
            name="present-actions",
            source="launchpad",
        ))

        fingerprint = work_fingerprint(
            organization=organization.slug,
            brand=brand.name,
            objective="Review weekly report",
            action_type="review",
            source_entity="report:1",
            time_window="2026-W33",
        )
        db.session.add(WorkReference(
            organization_id=organization.id,
            brand_id=brand.id,
            fingerprint=fingerprint,
            source_system="forgemarketing",
            source_id="action:1",
            is_status_owner=True,
        ))
        db.session.commit()

        assert MarketingContextVersion.query.one().context["brand"] == "Example"
        assert BrandKitVersion.query.one().kit["voice"] == "clear"
        assert AutomationPolicy.query.one().mode == "approval_required"
        assert EcosystemCapabilityRecord.query.one().name == "present-actions"
        assert WorkReference.query.one().fingerprint == fingerprint


def test_brand_cannot_be_attached_to_two_organizations():
    app = _app()
    with app.app_context():
        db.create_all()
        brand = Brand(name="single-owner", display_name="Single Owner")
        first = Organization(slug="first", display_name="First")
        second = Organization(slug="second", display_name="Second")
        db.session.add_all([brand, first, second])
        db.session.flush()
        db.session.add(OrganizationBrand(organization_id=first.id, brand_id=brand.id))
        db.session.commit()

        db.session.add(OrganizationBrand(organization_id=second.id, brand_id=brand.id))
        try:
            db.session.commit()
            raised = False
        except IntegrityError:
            db.session.rollback()
            raised = True

        assert raised is True
