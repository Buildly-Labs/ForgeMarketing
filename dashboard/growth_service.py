"""Tenant-safe services for the growth and ecosystem foundation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Optional

from sqlalchemy import func

from automation.ecosystem_registry import EcosystemResource
from dashboard.growth_models import (
    EcosystemCapabilityRecord,
    EcosystemResourceRecord,
    MarketingContextVersion,
    Organization,
    OrganizationBrand,
    OrganizationMembership,
    WorkReference,
)
from dashboard.models import Brand, User, db


class GrowthServiceError(ValueError):
    """Base error for an invalid or unauthorized growth operation."""


class TenantAccessError(GrowthServiceError):
    pass


class InvalidTransitionError(GrowthServiceError):
    pass


@dataclass(frozen=True)
class ResolvedGrowthContext:
    organization: Organization
    brand: Brand
    membership: Optional[OrganizationMembership]


class GrowthContextResolver:
    """Resolve an organization/brand pair and enforce user membership."""

    @staticmethod
    def resolve(*, user_id: int, organization_id: str, brand_id: int) -> ResolvedGrowthContext:
        user = db.session.get(User, user_id)
        organization = db.session.get(Organization, organization_id)
        brand = db.session.get(Brand, brand_id)
        if not user or not organization or not organization.is_active or not brand:
            raise TenantAccessError("Organization, brand, or user is unavailable")

        association = OrganizationBrand.query.filter_by(
            organization_id=organization_id, brand_id=brand_id
        ).first()
        if not association:
            raise TenantAccessError("Brand does not belong to the organization")

        membership = OrganizationMembership.query.filter_by(
            organization_id=organization_id, user_id=user_id
        ).first()
        if not user.is_admin and not membership:
            raise TenantAccessError("User is not a member of the organization")

        return ResolvedGrowthContext(
            organization=organization,
            brand=brand,
            membership=membership,
        )


class MarketingContextService:
    REVIEW_ROLES = {"owner", "admin", "editor"}
    APPROVAL_ROLES = {"owner", "admin"}

    @classmethod
    def create_draft(
        cls,
        *,
        user_id: int,
        organization_id: str,
        brand_id: int,
        context: dict,
        source_summary: str = "",
    ) -> MarketingContextVersion:
        resolved = GrowthContextResolver.resolve(
            user_id=user_id, organization_id=organization_id, brand_id=brand_id
        )
        if not resolved.membership and not db.session.get(User, user_id).is_admin:
            raise TenantAccessError("Membership is required")

        current = db.session.query(func.max(MarketingContextVersion.version)).filter_by(
            organization_id=organization_id, brand_id=brand_id
        ).scalar()
        draft = MarketingContextVersion(
            organization_id=organization_id,
            brand_id=brand_id,
            version=(current or 0) + 1,
            status="draft",
            context=context,
            source_summary=source_summary,
            created_by_user_id=user_id,
        )
        db.session.add(draft)
        db.session.commit()
        return draft

    @classmethod
    def submit_for_review(cls, *, context_id: str, user_id: int) -> MarketingContextVersion:
        context = cls._load_for_user(context_id=context_id, user_id=user_id)
        cls._require_role(context, user_id, cls.REVIEW_ROLES)
        if context.status != "draft":
            raise InvalidTransitionError("Only a draft can be submitted for review")
        context.status = "review"
        db.session.commit()
        return context

    @classmethod
    def approve(cls, *, context_id: str, user_id: int) -> MarketingContextVersion:
        context = cls._load_for_user(context_id=context_id, user_id=user_id)
        cls._require_role(context, user_id, cls.APPROVAL_ROLES)
        if context.status != "review":
            raise InvalidTransitionError("Only a reviewed context can be approved")

        MarketingContextVersion.query.filter(
            MarketingContextVersion.organization_id == context.organization_id,
            MarketingContextVersion.brand_id == context.brand_id,
            MarketingContextVersion.status == "approved",
            MarketingContextVersion.id != context.id,
        ).update({"status": "superseded"}, synchronize_session=False)
        context.status = "approved"
        context.approved_by_user_id = user_id
        context.approved_at = datetime.utcnow()
        db.session.commit()
        return context

    @classmethod
    def reject(cls, *, context_id: str, user_id: int) -> MarketingContextVersion:
        context = cls._load_for_user(context_id=context_id, user_id=user_id)
        cls._require_role(context, user_id, cls.APPROVAL_ROLES)
        if context.status != "review":
            raise InvalidTransitionError("Only a reviewed context can be rejected")
        context.status = "rejected"
        db.session.commit()
        return context

    @staticmethod
    def _load_for_user(*, context_id: str, user_id: int) -> MarketingContextVersion:
        context = db.session.get(MarketingContextVersion, context_id)
        if not context:
            raise GrowthServiceError("Marketing Context was not found")
        GrowthContextResolver.resolve(
            user_id=user_id,
            organization_id=context.organization_id,
            brand_id=context.brand_id,
        )
        return context

    @staticmethod
    def _require_role(
        context: MarketingContextVersion, user_id: int, allowed: set[str]
    ) -> None:
        user = db.session.get(User, user_id)
        if user and user.is_admin:
            return
        membership = OrganizationMembership.query.filter_by(
            organization_id=context.organization_id, user_id=user_id
        ).first()
        if not membership or membership.role not in allowed:
            raise TenantAccessError("User role cannot perform this transition")


class EcosystemRegistryService:
    """Idempotently persist normalized resources for one organization."""

    @staticmethod
    def import_resources(
        *, organization_id: str, resources: Iterable[EcosystemResource]
    ) -> dict[str, int]:
        if not db.session.get(Organization, organization_id):
            raise GrowthServiceError("Organization was not found")

        created = updated = 0
        for resource in resources:
            record = EcosystemResourceRecord.query.filter_by(
                organization_id=organization_id, external_key=resource.resource_id
            ).first()
            values = {
                "name": resource.name,
                "resource_type": resource.source_kind,
                "environment": resource.environment,
                "endpoint": (
                    f"http://{resource.hostname}:{resource.port}"
                    if resource.hostname and resource.port
                    else resource.hostname
                ),
                "root_path": resource.root_path,
                "manifest_path": resource.source_path,
                "private": resource.private,
                "metadata_json": dict(resource.metadata),
                "last_verified_at": datetime.utcnow(),
            }
            if record is None:
                record = EcosystemResourceRecord(
                    organization_id=organization_id,
                    external_key=resource.resource_id,
                    **values,
                )
                db.session.add(record)
                db.session.flush()
                created += 1
            else:
                for key, value in values.items():
                    setattr(record, key, value)
                updated += 1

            incoming = {capability.name: capability for capability in resource.capabilities}
            existing = {item.name: item for item in EcosystemCapabilityRecord.query.filter_by(
                resource_id=record.id
            ).all()}
            for name, capability in incoming.items():
                item = existing.get(name)
                if item is None:
                    db.session.add(EcosystemCapabilityRecord(
                        resource_id=record.id,
                        name=name,
                        source=capability.source,
                        confidence=capability.confidence,
                        enabled=True,
                        last_verified_at=datetime.utcnow(),
                    ))
                else:
                    item.source = capability.source
                    item.confidence = capability.confidence
                    item.enabled = True
                    item.last_verified_at = datetime.utcnow()
            for name, item in existing.items():
                if name not in incoming:
                    item.enabled = False

        db.session.commit()
        return {"created": created, "updated": updated}


class WorkReferenceService:
    @staticmethod
    def register(
        *,
        organization_id: str,
        fingerprint: str,
        source_system: str,
        source_id: str,
        brand_id: Optional[int] = None,
        source_version: Optional[str] = None,
        status: str = "open",
        is_status_owner: bool = False,
        deep_link: Optional[str] = None,
    ) -> tuple[WorkReference, bool]:
        record = WorkReference.query.filter_by(
            organization_id=organization_id,
            source_system=source_system,
            source_id=source_id,
        ).first()
        created = record is None
        if record is None:
            record = WorkReference(
                organization_id=organization_id,
                source_system=source_system,
                source_id=source_id,
                fingerprint=fingerprint,
            )
            db.session.add(record)
        record.brand_id = brand_id
        record.fingerprint = fingerprint
        record.source_version = source_version
        record.status = status
        record.is_status_owner = is_status_owner
        record.deep_link = deep_link
        record.last_observed_at = datetime.utcnow()
        db.session.commit()
        return record, created

    @staticmethod
    def find_equivalent(
        *, organization_id: str, fingerprint: str, statuses: tuple[str, ...] = ("open", "scheduled", "in_progress")
    ) -> list[WorkReference]:
        return WorkReference.query.filter(
            WorkReference.organization_id == organization_id,
            WorkReference.fingerprint == fingerprint,
            WorkReference.status.in_(statuses),
        ).order_by(WorkReference.updated_at.desc()).all()
