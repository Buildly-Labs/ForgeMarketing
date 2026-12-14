"""Conservative, configuration-driven weekly marketing action planning."""

from __future__ import annotations

from datetime import datetime, timedelta

from automation.ecosystem_registry import work_fingerprint
from dashboard.action_models import ActionEvent, ActionItem
from dashboard.growth_models import (
    Channel, MarketingContextVersion, Organization, OrganizationBrand, Site,
)
from dashboard.models import Brand, db
from dashboard.report_models import SiteAuditRun


def _upsert_action(*, organization: Organization, brand: Brand, action_type: str,
                   title: str, description: str, rationale: str, priority: str,
                   source_id: str, assigned_user_id: int | None,
                   recurring_week: str = "") -> tuple[ActionItem, bool]:
    fingerprint = work_fingerprint(
        organization=organization.slug, brand=brand.name,
        objective=title, action_type=action_type,
        source_entity=source_id, time_window=recurring_week,
    )
    row = ActionItem.query.filter_by(
        organization_id=organization.id, fingerprint=fingerprint
    ).one_or_none()
    created = row is None
    if row is None:
        row = ActionItem(
            organization_id=organization.id, fingerprint=fingerprint,
            status="suggested", brand_id=brand.id, action_type=action_type,
            title=title, description=description, rationale=rationale,
            priority=priority, requires_approval=True,
            assigned_user_id=assigned_user_id,
            source_type="weekly_planning_bundle", source_id=source_id,
        )
        db.session.add(row)
        db.session.flush()
    if row.status not in {"completed", "dismissed"}:
        row.brand_id = brand.id
        row.action_type = action_type
        row.title = title
        row.description = description
        row.rationale = rationale
        row.priority = priority
        row.requires_approval = True
        row.assigned_user_id = assigned_user_id
        row.source_type = "weekly_planning_bundle"
        row.source_id = source_id
        row.tags = ["weekly-planning", brand.name, action_type.replace("_", "-")]
        row.due_at = datetime.utcnow() + timedelta(days=7)
    event_key = f"weekly-planning:{source_id}:{fingerprint}"
    if not ActionEvent.query.filter_by(idempotency_key=event_key).first():
        db.session.add(ActionEvent(
            action_item_id=row.id, event_type="proposed_by_weekly_planner",
            actor_type="system", to_status=row.status,
            details={"brand_id": brand.id, "action_type": action_type},
            idempotency_key=event_key,
        ))
    return row, created


def _complete_prerequisite(*, organization_id: str, brand_id: int, action_type: str) -> None:
    rows = ActionItem.query.filter(
        ActionItem.organization_id == organization_id,
        ActionItem.brand_id == brand_id,
        ActionItem.action_type == action_type,
        ActionItem.source_type == "weekly_planning_bundle",
        ActionItem.status.in_(("suggested", "ready", "in_progress")),
    ).all()
    for row in rows:
        previous = row.status
        row.status = "completed"
        row.completed_at = datetime.utcnow()
        row.version += 1
        event_key = f"planning-prerequisite-completed:{row.id}:{row.version}"
        db.session.add(ActionEvent(
            action_item_id=row.id, event_type="prerequisite_observed_complete",
            actor_type="system", from_status=previous, to_status="completed",
            details={"action_type": action_type}, idempotency_key=event_key,
        ))


def generate_weekly_planning_bundle(*, organization_id: str, assigned_user_id: int | None = None, now: datetime | None = None) -> dict:
    organization = db.session.get(Organization, organization_id)
    if organization is None or not organization.is_active:
        raise ValueError("Organization is unavailable")
    now = now or datetime.utcnow()
    iso_week = f"{now.isocalendar().year}-W{now.isocalendar().week:02d}"
    mappings = OrganizationBrand.query.filter_by(organization_id=organization.id).all()
    bundles = []
    created_count = 0
    for mapping in mappings:
        brand = db.session.get(Brand, mapping.brand_id)
        if brand is None or not brand.is_active:
            continue
        context = MarketingContextVersion.query.filter(
            MarketingContextVersion.organization_id == organization.id,
            MarketingContextVersion.brand_id == brand.id,
        ).order_by(MarketingContextVersion.version.desc()).first()
        approved_context = MarketingContextVersion.query.filter_by(
            organization_id=organization.id, brand_id=brand.id, status="approved"
        ).order_by(MarketingContextVersion.version.desc()).first()
        sites = Site.query.filter_by(
            organization_id=organization.id, brand_id=brand.id, is_active=True
        ).all()
        channels = Channel.query.filter_by(
            organization_id=organization.id, brand_id=brand.id, enabled=True
        ).all()
        actions = []
        if approved_context is None:
            action, created = _upsert_action(
                organization=organization, brand=brand,
                action_type="complete_marketing_context",
                title=f"Complete {brand.display_name} marketing context",
                description=("Review the inferred website draft and add audiences, offerings, differentiators, goals, voice, topics, and prohibited claims."
                             if context and context.status == "review" else
                             f"Review the configured brand summary ({brand.description or 'no summary yet'}) and add audiences, offerings, differentiators, goals, voice, topics, and prohibited claims."),
                rationale="Content generation is paused until reusable brand context is reviewed, preventing generic or off-brand work.",
                priority="high", source_id=f"brand-context:{brand.id}",
                assigned_user_id=assigned_user_id,
            )
            actions.append(action); created_count += int(created)
        if not sites:
            action, created = _upsert_action(
                organization=organization, brand=brand,
                action_type="configure_site",
                title=f"Connect {brand.display_name}'s primary website",
                description="Add the production website URL and publishing adapter so ForgeMarketing can audit existing content and avoid duplicate topics.",
                rationale="A verified site is required before useful SEO auditing, internal-link analysis, or publishing previews can run.",
                priority="high", source_id=f"primary-site:{brand.id}",
                assigned_user_id=assigned_user_id,
            )
            actions.append(action); created_count += int(created)
        else:
            _complete_prerequisite(
                organization_id=organization.id, brand_id=brand.id,
                action_type="configure_site",
            )
        if approved_context is not None:
            _complete_prerequisite(
                organization_id=organization.id, brand_id=brand.id,
                action_type="complete_marketing_context",
            )
        if approved_context is not None and sites:
            latest_audit = SiteAuditRun.query.filter_by(
                organization_id=organization.id, site_id=sites[0].id
            ).order_by(SiteAuditRun.generated_at.desc()).first()
            if latest_audit is None:
                action, created = _upsert_action(
                    organization=organization, brand=brand,
                    action_type="review_site_health",
                    title=f"Audit {brand.display_name}'s website",
                    description="Run a read-only site audit covering metadata, structure, internal links, freshness, and Search & AI Discoverability.",
                    rationale="The brand has approved context and a site but no current audit, so evidence should precede content production.",
                    priority="high", source_id=f"site-audit:{sites[0].id}",
                    assigned_user_id=assigned_user_id,
                )
            else:
                action, created = _upsert_action(
                    organization=organization, brand=brand,
                    action_type="plan_weekly_content",
                    title=f"Review {brand.display_name}'s weekly content opportunity",
                    description="Choose the smallest useful blog or podcast opportunity supported by current context and site evidence, then prepare a research brief.",
                    rationale="Context and audit evidence are available; this is the next controlled step before drafting or distribution.",
                    priority="medium", source_id=f"weekly-content:{brand.id}",
                    assigned_user_id=assigned_user_id, recurring_week=iso_week,
                )
            actions.append(action); created_count += int(created)
        bundles.append({
            "brand": {"id": brand.id, "name": brand.name, "display_name": brand.display_name},
            "readiness": {
                "marketing_context": ("ready" if approved_context else "review" if context else "needed"),
                "primary_site": "ready" if sites else "needed",
                "enabled_channels": len(channels),
            },
            "actions": actions,
        })
    db.session.commit()
    return {"week": iso_week, "created_count": created_count, "bundles": bundles}
