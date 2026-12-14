"""Bridge approved growth actions into existing ForgeMarketing workflows."""

from __future__ import annotations

from datetime import datetime

from dashboard.action_models import ActionEvent, ActionItem
from dashboard.growth_models import OrganizationBrand, WorkReference
from dashboard.marketing_calendar_models import ContentIdea, MarketingCalendar
from dashboard.models import Brand, db


class ActionExecutionError(ValueError):
    """Raised when an action cannot safely enter an execution workflow."""


def start_weekly_content_action(*, action_id: str, campaign_id: int) -> tuple[ContentIdea, bool]:
    """Create or return the ContentIdea owned by one ready planning action.

    This deliberately stops at the existing idea workflow. It does not draft,
    schedule, publish, contact anyone, or write an external calendar event.
    """

    action = db.session.get(ActionItem, action_id)
    if action is None:
        raise ActionExecutionError("Action was not found")
    if action.action_type != "plan_weekly_content":
        raise ActionExecutionError("Action is not a weekly content action")
    if action.status not in {"ready", "in_progress"}:
        raise ActionExecutionError("Action must be approved before content work starts")
    if action.brand_id is None:
        raise ActionExecutionError("Action has no configured brand")

    membership = OrganizationBrand.query.filter_by(
        organization_id=action.organization_id, brand_id=action.brand_id
    ).one_or_none()
    if membership is None:
        raise ActionExecutionError("Action brand is outside the organization")
    brand = db.session.get(Brand, action.brand_id)
    if brand is None:
        raise ActionExecutionError("Action brand is unavailable")

    campaign = db.session.get(MarketingCalendar, campaign_id)
    if campaign is None:
        raise ActionExecutionError("Campaign was not found")
    if campaign.brand_name != brand.name:
        raise ActionExecutionError("Campaign belongs to a different brand")

    reference = WorkReference.query.filter_by(
        organization_id=action.organization_id,
        source_system="forge_marketing_content_idea",
        fingerprint=action.fingerprint,
    ).one_or_none()
    if reference is not None:
        idea = db.session.get(ContentIdea, int(reference.source_id))
        if idea is None:
            raise ActionExecutionError("The linked content idea is unavailable")
        return idea, False

    idea = ContentIdea(
        campaign_id=campaign.id,
        title=action.title,
        audience=None,
        message=action.description,
        source_notes=action.rationale,
        status="idea",
        owner=brand.name,
        due_date=action.due_at,
    )
    db.session.add(idea)
    db.session.flush()

    action_path = f"/content-calendar?idea_id={idea.id}"
    db.session.add(WorkReference(
        organization_id=action.organization_id,
        brand_id=action.brand_id,
        fingerprint=action.fingerprint,
        source_system="forge_marketing_content_idea",
        source_id=str(idea.id),
        source_version=str(action.version),
        status="open",
        is_status_owner=True,
        deep_link=action_path,
    ))
    previous = action.status
    action.status = "in_progress"
    action.action_path = action_path
    action.version += 1
    db.session.add(ActionEvent(
        action_item_id=action.id,
        event_type="started_existing_content_workflow",
        actor_type="system",
        from_status=previous,
        to_status=action.status,
        details={"campaign_id": campaign.id, "content_idea_id": idea.id},
        idempotency_key=f"content-workflow:{action.id}:{idea.id}",
        created_at=datetime.utcnow(),
    ))
    db.session.commit()
    return idea, True
