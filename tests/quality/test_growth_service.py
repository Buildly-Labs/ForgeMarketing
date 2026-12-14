from pathlib import Path

from flask import Flask
import pytest
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateTable

from automation.ecosystem_registry import load_launchpad_registry, work_fingerprint
from dashboard.growth_models import (
    EcosystemResourceRecord,
    MarketingContextVersion,
    Organization,
    OrganizationBrand,
    OrganizationMembership,
)
from dashboard.growth_service import (
    EcosystemRegistryService,
    GrowthContextResolver,
    InvalidTransitionError,
    MarketingContextService,
    TenantAccessError,
    WorkReferenceService,
)
from dashboard.models import Brand, User, db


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


def _seed_tenant():
    owner = User(email="owner@tenant.test", password_hash="test", display_name="Owner")
    outsider = User(email="outside@tenant.test", password_hash="test", display_name="Outside")
    brand = Brand(name="tenant-brand", display_name="Tenant Brand")
    organization = Organization(slug="tenant", display_name="Tenant")
    db.session.add_all([owner, outsider, brand, organization])
    db.session.flush()
    db.session.add_all([
        OrganizationMembership(
            organization_id=organization.id, user_id=owner.id, role="owner"
        ),
        OrganizationBrand(organization_id=organization.id, brand_id=brand.id),
    ])
    db.session.commit()
    return owner, outsider, brand, organization


def test_context_approval_is_tenant_scoped_and_supersedes_previous(app):
    with app.app_context():
        owner, outsider, brand, organization = _seed_tenant()
        first = MarketingContextService.create_draft(
            user_id=owner.id,
            organization_id=organization.id,
            brand_id=brand.id,
            context={"brand": "First"},
        )
        MarketingContextService.submit_for_review(context_id=first.id, user_id=owner.id)
        MarketingContextService.approve(context_id=first.id, user_id=owner.id)

        second = MarketingContextService.create_draft(
            user_id=owner.id,
            organization_id=organization.id,
            brand_id=brand.id,
            context={"brand": "Second"},
        )
        MarketingContextService.submit_for_review(context_id=second.id, user_id=owner.id)
        MarketingContextService.approve(context_id=second.id, user_id=owner.id)

        assert db.session.get(MarketingContextVersion, first.id).status == "superseded"
        assert db.session.get(MarketingContextVersion, second.id).status == "approved"
        with pytest.raises(TenantAccessError):
            GrowthContextResolver.resolve(
                user_id=outsider.id,
                organization_id=organization.id,
                brand_id=brand.id,
            )
        with pytest.raises(InvalidTransitionError):
            MarketingContextService.approve(context_id=second.id, user_id=owner.id)


def test_registry_import_and_work_reference_are_idempotent(app, tmp_path: Path):
    with app.app_context():
        _owner, _outsider, brand, organization = _seed_tenant()
        registry = tmp_path / "services.yaml"
        registry.write_text(
            "services:\n  - id: focus\n    name: Focus\n    metadata:\n      tags: [dashboard]\n",
            encoding="utf-8",
        )
        resources = load_launchpad_registry(registry)
        assert EcosystemRegistryService.import_resources(
            organization_id=organization.id, resources=resources
        ) == {"created": 1, "updated": 0}
        assert EcosystemRegistryService.import_resources(
            organization_id=organization.id, resources=resources
        ) == {"created": 0, "updated": 1}
        assert EcosystemResourceRecord.query.count() == 1

        fingerprint = work_fingerprint(
            organization=organization.slug,
            brand=brand.name,
            objective="Review report",
            action_type="review",
        )
        first, created = WorkReferenceService.register(
            organization_id=organization.id,
            brand_id=brand.id,
            fingerprint=fingerprint,
            source_system="focus",
            source_id="item:1",
        )
        second, created_again = WorkReferenceService.register(
            organization_id=organization.id,
            brand_id=brand.id,
            fingerprint=fingerprint,
            source_system="focus",
            source_id="item:1",
            source_version="2",
        )
        assert created is True
        assert created_again is False
        assert first.id == second.id
        assert len(WorkReferenceService.find_equivalent(
            organization_id=organization.id, fingerprint=fingerprint
        )) == 1


def test_growth_tables_compile_for_sqlite_and_postgresql():
    table_names = {
        "organizations",
        "growth_sites",
        "marketing_context_versions",
        "brand_kit_versions",
        "growth_channels",
        "automation_policies",
        "ecosystem_resources",
        "ecosystem_capabilities",
        "work_references",
    }
    tables = [table for name, table in db.metadata.tables.items() if name in table_names]
    assert {table.name for table in tables} == table_names
    for table in tables:
        assert str(CreateTable(table).compile(dialect=sqlite.dialect()))
        assert str(CreateTable(table).compile(dialect=postgresql.dialect()))
