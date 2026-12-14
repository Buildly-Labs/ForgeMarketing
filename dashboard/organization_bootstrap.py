"""Explicit, idempotent migration of legacy user/brand ownership into an organization."""

from dashboard.growth_models import Organization, OrganizationBrand, OrganizationMembership
from dashboard.models import Brand, User, db


def bootstrap_organization(*, slug, display_name, user_email, brand_names, timezone="UTC"):
    user = User.query.filter_by(email=user_email).one_or_none()
    if user is None:
        raise ValueError(f"User not found: {user_email}")
    brands = Brand.query.filter(Brand.name.in_(brand_names)).all()
    found = {brand.name for brand in brands}
    missing = sorted(set(brand_names) - found)
    if missing:
        raise ValueError(f"Brands not found: {', '.join(missing)}")
    organization = Organization.query.filter_by(slug=slug).one_or_none()
    created = organization is None
    if organization is None:
        organization = Organization(slug=slug, display_name=display_name, timezone=timezone)
        db.session.add(organization)
        db.session.flush()
    else:
        organization.display_name = display_name
        organization.timezone = timezone
    membership = OrganizationMembership.query.filter_by(
        organization_id=organization.id, user_id=user.id
    ).one_or_none()
    if membership is None:
        db.session.add(OrganizationMembership(
            organization_id=organization.id, user_id=user.id, role="owner"
        ))
    else:
        membership.role = "owner"
    for brand in brands:
        mapping = OrganizationBrand.query.filter_by(brand_id=brand.id).one_or_none()
        if mapping and mapping.organization_id != organization.id:
            raise ValueError(f"Brand already belongs to another organization: {brand.name}")
        if mapping is None:
            db.session.add(OrganizationBrand(
                organization_id=organization.id, brand_id=brand.id
            ))
    db.session.commit()
    return organization, created
