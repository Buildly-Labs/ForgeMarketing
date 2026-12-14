"""Authenticated, human-in-the-loop calendar onboarding endpoints."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from dashboard.action_models import ActionEvent, ActionItem
from dashboard.marketing_calendar_models import MarketingCalendar
from dashboard.calendar_models import CalendarProviderAccount, CalendarWorkProposal, SelectedCalendar
from dashboard.calendar_service import (
    discover_provider_calendars, resolve_calendar_access_token,
    preview_selected_calendar_events, select_discovered_calendar,
)
from dashboard.growth_models import (
    MarketingContextVersion, Organization, OrganizationBrand,
    OrganizationMembership, Site,
)
from dashboard.models import Brand, db
from integrations.calendar.google import GoogleCalendarProvider
from integrations.calendar.oauth import GoogleOAuthAuthorizationFlow, GoogleOAuthTokenManager
from integrations.secrets import SecretResolver
from automation.work_proposals import generate_work_proposals, local_workload_snapshot
from automation.weekly_planning import generate_weekly_planning_bundle
from automation.action_execution import ActionExecutionError, start_weekly_content_action
from dashboard.site_context_onboarding import normalized_context


calendar_onboarding_bp = Blueprint("calendar_onboarding", __name__)


def _resolver():
    factory = current_app.config.get("CALENDAR_SECRET_RESOLVER_FACTORY")
    return factory() if factory else SecretResolver()


def _require_organization(organization_id: str, *, owner=False):
    if getattr(current_user, "is_admin", False):
        return
    membership = OrganizationMembership.query.filter_by(
        organization_id=organization_id, user_id=current_user.id
    ).one_or_none()
    if membership is None or (owner and membership.role not in {"owner", "admin"}):
        from flask import abort
        abort(403)


def _oauth_flow():
    kwargs = {"resolver": _resolver()}
    if current_app.config.get("CALENDAR_OAUTH_TRANSPORT"):
        kwargs["transport"] = current_app.config["CALENDAR_OAUTH_TRANSPORT"]
    return GoogleOAuthAuthorizationFlow(**kwargs)


def _token_manager():
    kwargs = {"resolver": _resolver()}
    if current_app.config.get("CALENDAR_OAUTH_TRANSPORT"):
        kwargs["transport"] = current_app.config["CALENDAR_OAUTH_TRANSPORT"]
    return GoogleOAuthTokenManager(**kwargs)


@calendar_onboarding_bp.get("/growth/calendar-setup")
@login_required
def calendar_setup_page():
    return render_template("calendar_setup.html")


@calendar_onboarding_bp.get("/growth/marketing-context")
@login_required
def marketing_context_page():
    return render_template("marketing_context.html")


@calendar_onboarding_bp.post("/api/growth/calendar/oauth/begin")
@login_required
def begin_calendar_oauth():
    payload = request.get_json(silent=True) or {}
    organization_id = str(payload.get("organization_id", ""))
    account_email = str(payload.get("account_email", "")).strip()
    _require_organization(organization_id, owner=True)
    client_ref = current_app.config.get("GOOGLE_CALENDAR_CLIENT_CONFIG_REF")
    redirect_uri = current_app.config.get("GOOGLE_CALENDAR_REDIRECT_URI")
    token_prefix = current_app.config.get(
        "GOOGLE_CALENDAR_TOKEN_REF_PREFIX", "keychain://forgemarketing-google-calendar"
    )
    verifier_prefix = current_app.config.get(
        "GOOGLE_CALENDAR_VERIFIER_REF_PREFIX", "keychain://forgemarketing-google-oauth"
    )
    if not account_email or not client_ref or not redirect_uri:
        return jsonify({"error": "Calendar OAuth configuration is incomplete"}), 400
    account_key = quote(f"{organization_id}:{account_email}", safe="")
    verifier_key = quote(secrets.token_urlsafe(18), safe="")
    started = _oauth_flow().begin(
        organization_id=organization_id, user_id=current_user.id,
        account_email=account_email, client_config_ref=client_ref,
        token_secret_ref=f"{token_prefix}/{account_key}",
        verifier_secret_ref=f"{verifier_prefix}/{verifier_key}",
        redirect_uri=redirect_uri,
    )
    return jsonify({
        "transaction_id": started.transaction_id,
        "authorization_url": started.authorization_url,
        "expires_at": started.expires_at.isoformat(),
    })


@calendar_onboarding_bp.get("/api/growth/calendar/oauth/callback")
def complete_calendar_oauth():
    if request.args.get("error"):
        return jsonify({"error": "Google authorization was declined or failed"}), 400
    required = {key: request.args.get(key, "") for key in ("state", "code")}
    if not all(required.values()):
        return jsonify({"error": "OAuth callback is missing required values"}), 400
    try:
        account = _oauth_flow().complete(**required)
        return redirect(url_for(
            "calendar_onboarding.calendar_setup_page",
            organization_id=account.organization_id, account_id=account.id, connected="1",
        ))
    except Exception:
        return jsonify({"error": "Calendar authorization could not be completed"}), 400


@calendar_onboarding_bp.get("/api/growth/calendar/accounts")
@login_required
def list_calendar_accounts():
    organization_id = request.args.get("organization_id", "")
    _require_organization(organization_id)
    rows = CalendarProviderAccount.query.filter_by(organization_id=organization_id).all()
    return jsonify({"accounts": [{
        "id": row.id, "provider": row.provider, "account_email": row.account_email,
        "status": row.status, "enabled": row.enabled,
        "last_verified_at": row.last_verified_at.isoformat() if row.last_verified_at else None,
        "last_error": row.last_error,
    } for row in rows]})


@calendar_onboarding_bp.get("/api/growth/calendar/selected")
@login_required
def list_selected_calendars():
    organization_id = request.args.get("organization_id", "")
    _require_organization(organization_id)
    rows = SelectedCalendar.query.filter_by(
        organization_id=organization_id, selected=True
    ).order_by(SelectedCalendar.display_name).all()
    return jsonify({"calendars": [{
        "id": row.id, "provider_account_id": row.provider_account_id,
        "display_name": row.display_name, "timezone": row.timezone,
        "writable": row.writable, "purpose": row.purpose,
    } for row in rows]})


@calendar_onboarding_bp.get("/api/growth/organizations")
@login_required
def list_growth_organizations():
    if getattr(current_user, "is_admin", False):
        rows = Organization.query.filter_by(is_active=True).order_by(Organization.display_name).all()
    else:
        rows = (
            Organization.query.join(
                OrganizationMembership,
                OrganizationMembership.organization_id == Organization.id,
            ).filter(
                OrganizationMembership.user_id == current_user.id,
                Organization.is_active.is_(True),
            ).order_by(Organization.display_name).all()
        )
    return jsonify({"organizations": [{
        "id": row.id, "slug": row.slug, "display_name": row.display_name,
        "timezone": row.timezone,
    } for row in rows]})


def _context_dict(row: MarketingContextVersion | None) -> dict | None:
    if row is None:
        return None
    return {
        "id": row.id, "version": row.version, "status": row.status,
        "context": row.context, "source_summary": row.source_summary,
        "approved_at": row.approved_at.isoformat() if row.approved_at else None,
    }


@calendar_onboarding_bp.get("/api/growth/marketing-contexts")
@login_required
def list_marketing_contexts():
    organization_id = request.args.get("organization_id", "")
    _require_organization(organization_id)
    mappings = OrganizationBrand.query.filter_by(organization_id=organization_id).all()
    items = []
    for mapping in mappings:
        brand = db.session.get(Brand, mapping.brand_id)
        context = MarketingContextVersion.query.filter_by(
            organization_id=organization_id, brand_id=brand.id
        ).order_by(MarketingContextVersion.version.desc()).first()
        site = Site.query.filter_by(
            organization_id=organization_id, brand_id=brand.id, is_active=True
        ).first()
        items.append({
            "brand": {"id": brand.id, "name": brand.name, "display_name": brand.display_name},
            "site": ({"id": site.id, "name": site.name, "base_url": site.base_url,
                      "adapter_type": site.adapter_type} if site else None),
            "marketing_context": _context_dict(context),
        })
    return jsonify({"items": items})


def _organization_brand(organization_id: str, brand_id: int) -> Brand:
    mapping = OrganizationBrand.query.filter_by(
        organization_id=organization_id, brand_id=brand_id
    ).one_or_none()
    if mapping is None:
        from flask import abort
        abort(404)
    return db.session.get(Brand, brand_id)


@calendar_onboarding_bp.put("/api/growth/marketing-contexts/<int:brand_id>")
@login_required
def save_marketing_context(brand_id):
    payload = request.get_json(silent=True) or {}
    organization_id = str(payload.get("organization_id", ""))
    _require_organization(organization_id, owner=True)
    brand = _organization_brand(organization_id, brand_id)
    try:
        context_data = normalized_context(payload.get("context") or {}, brand_name=brand.display_name)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    latest = MarketingContextVersion.query.filter_by(
        organization_id=organization_id, brand_id=brand.id
    ).order_by(MarketingContextVersion.version.desc()).first()
    if latest is None or latest.status in {"approved", "superseded", "rejected"}:
        latest = MarketingContextVersion(
            organization_id=organization_id, brand_id=brand.id,
            version=(latest.version + 1 if latest else 1), status="review",
            created_by_user_id=current_user.id,
            source_summary="Edited by a user in Marketing Context onboarding.",
        )
        db.session.add(latest)
    latest.context = context_data
    latest.status = "review"
    db.session.commit()
    return jsonify({"marketing_context": _context_dict(latest)})


@calendar_onboarding_bp.post("/api/growth/marketing-contexts/<int:brand_id>/approve")
@login_required
def approve_marketing_context(brand_id):
    organization_id = str((request.get_json(silent=True) or {}).get("organization_id", ""))
    _require_organization(organization_id, owner=True)
    _organization_brand(organization_id, brand_id)
    latest = MarketingContextVersion.query.filter_by(
        organization_id=organization_id, brand_id=brand_id
    ).order_by(MarketingContextVersion.version.desc()).first()
    if latest is None or latest.status != "review":
        return jsonify({"error": "A reviewed Marketing Context draft is required"}), 400
    MarketingContextVersion.query.filter(
        MarketingContextVersion.organization_id == organization_id,
        MarketingContextVersion.brand_id == brand_id,
        MarketingContextVersion.status == "approved",
        MarketingContextVersion.id != latest.id,
    ).update({"status": "superseded"})
    latest.status = "approved"
    latest.approved_by_user_id = current_user.id
    latest.approved_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"marketing_context": _context_dict(latest)})


def _discover(account: CalendarProviderAccount):
    token = resolve_calendar_access_token(
        provider_account_id=account.id, token_manager=_token_manager()
    )
    kwargs = {"access_token": token.value}
    if current_app.config.get("CALENDAR_DISCOVERY_TRANSPORT"):
        kwargs["transport"] = current_app.config["CALENDAR_DISCOVERY_TRANSPORT"]
    return discover_provider_calendars(
        provider_account_id=account.id, provider=GoogleCalendarProvider(**kwargs)
    )


@calendar_onboarding_bp.get("/api/growth/calendar/accounts/<account_id>/discover")
@login_required
def discover_account_calendars(account_id):
    account = db.session.get(CalendarProviderAccount, account_id)
    if account is None:
        return jsonify({"error": "Calendar account not found"}), 404
    _require_organization(account.organization_id)
    try:
        return jsonify({"calendars": [item.to_dict() for item in _discover(account)]})
    except Exception:
        return jsonify({"error": "Calendars could not be loaded"}), 502


@calendar_onboarding_bp.post("/api/growth/calendar/accounts/<account_id>/select")
@login_required
def select_account_calendar(account_id):
    account = db.session.get(CalendarProviderAccount, account_id)
    if account is None:
        return jsonify({"error": "Calendar account not found"}), 404
    _require_organization(account.organization_id, owner=True)
    external_id = str((request.get_json(silent=True) or {}).get("external_id", ""))
    try:
        discovery = next(item for item in _discover(account) if item.external_id == external_id)
    except StopIteration:
        return jsonify({"error": "Calendar was not found in a fresh provider discovery"}), 400
    except Exception:
        return jsonify({"error": "Calendar selection could not be verified"}), 502
    row, created = select_discovered_calendar(
        provider_account_id=account.id, discovery=discovery
    )
    return jsonify({
        "selected": True, "created": created, "calendar": {
            "id": row.id, "display_name": row.display_name,
            "timezone": row.timezone, "writable": row.writable,
        },
    })


def _parse_preview_time(value: str, *, fallback: datetime) -> datetime:
    if not value:
        return fallback
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Preview timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


@calendar_onboarding_bp.get("/api/growth/calendar/selected/<selected_id>/events-preview")
@login_required
def preview_selected_calendar(selected_id):
    selected = db.session.get(SelectedCalendar, selected_id)
    if selected is None:
        return jsonify({"error": "Selected calendar not found"}), 404
    _require_organization(selected.organization_id)
    now = datetime.now(timezone.utc)
    try:
        starts_at = _parse_preview_time(request.args.get("from", ""), fallback=now)
        ends_at = _parse_preview_time(
            request.args.get("to", ""), fallback=starts_at + timedelta(days=14)
        )
        if ends_at <= starts_at or ends_at - starts_at > timedelta(days=31):
            raise ValueError("Preview window must be between zero and 31 days")
        account = db.session.get(CalendarProviderAccount, selected.provider_account_id)
        token = resolve_calendar_access_token(
            provider_account_id=account.id, token_manager=_token_manager()
        )
        kwargs = {"access_token": token.value}
        if current_app.config.get("CALENDAR_EVENT_TRANSPORT"):
            kwargs["transport"] = current_app.config["CALENDAR_EVENT_TRANSPORT"]
        events = preview_selected_calendar_events(
            selected_calendar_id=selected.id,
            provider=GoogleCalendarProvider(**kwargs),
            time_min=starts_at.isoformat().replace("+00:00", "Z"),
            time_max=ends_at.isoformat().replace("+00:00", "Z"),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        return jsonify({"error": "Calendar events could not be loaded"}), 502
    busy = [event for event in events if event.busy]
    return jsonify({
        "calendar": {
            "id": selected.id, "display_name": selected.display_name,
            "timezone": selected.timezone,
        },
        "window": {"from": starts_at.isoformat(), "to": ends_at.isoformat()},
        "availability": {
            "event_count": len(events), "busy_event_count": len(busy),
            "all_day_busy_count": sum(1 for event in busy if event.all_day),
            "note": "This is a read-only conflict preview; it does not schedule work.",
        },
        "events": [event.to_dict() for event in events],
    })


def _proposal_dict(row: CalendarWorkProposal) -> dict:
    def stamp(value):
        return value.replace(tzinfo=timezone.utc).isoformat() if value else None
    return {
        "id": row.id, "action_item_id": row.action_item_id,
        "brand_id": row.brand_id, "title": row.title,
        "duration_minutes": row.duration_minutes,
        "suggested_start": stamp(row.suggested_start),
        "suggested_end": stamp(row.suggested_end),
        "status": row.status, "reasons": row.reasons,
        "source_references": row.source_references,
        "workload_snapshot": row.workload_snapshot,
    }


@calendar_onboarding_bp.get("/api/growth/calendar/proposals")
@login_required
def list_work_proposals():
    organization_id = request.args.get("organization_id", "")
    _require_organization(organization_id)
    rows = CalendarWorkProposal.query.filter_by(
        organization_id=organization_id
    ).order_by(CalendarWorkProposal.suggested_start, CalendarWorkProposal.created_at).all()
    return jsonify({"proposals": [_proposal_dict(row) for row in rows]})


@calendar_onboarding_bp.post("/api/growth/calendar/proposals/preview")
@login_required
def create_work_proposal_preview():
    organization_id = str((request.get_json(silent=True) or {}).get("organization_id", ""))
    _require_organization(organization_id, owner=True)
    selected = SelectedCalendar.query.filter_by(
        organization_id=organization_id, selected=True, purpose="marketing"
    ).first()
    if selected is None:
        return jsonify({"error": "Select a marketing calendar first"}), 400
    account = db.session.get(CalendarProviderAccount, selected.provider_account_id)
    try:
        token = resolve_calendar_access_token(
            provider_account_id=account.id, token_manager=_token_manager()
        )
        kwargs = {"access_token": token.value}
        if current_app.config.get("CALENDAR_EVENT_TRANSPORT"):
            kwargs["transport"] = current_app.config["CALENDAR_EVENT_TRANSPORT"]
        start = datetime.now(timezone.utc)
        end = start + timedelta(days=15)
        events = preview_selected_calendar_events(
            selected_calendar_id=selected.id,
            provider=GoogleCalendarProvider(**kwargs),
            time_min=start.isoformat().replace("+00:00", "Z"),
            time_max=end.isoformat().replace("+00:00", "Z"),
        )
        workload = local_workload_snapshot(
            focus_db_path=current_app.config.get("FOCUS_DB_PATH"),
            yavin_db_path=current_app.config.get("YAVIN_DB_PATH"),
        )
        rows = generate_work_proposals(
            organization_id=organization_id, selected_calendar_id=selected.id,
            events=events, workload=workload, created_by_user_id=current_user.id,
            now=start,
        )
    except Exception:
        return jsonify({"error": "Work proposal preview could not be generated"}), 502
    return jsonify({
        "proposals": [_proposal_dict(row) for row in rows],
        "workload": workload,
        "calendar_writes": 0,
    })


@calendar_onboarding_bp.post("/api/growth/calendar/proposals/<proposal_id>/decision")
@login_required
def decide_work_proposal(proposal_id):
    row = db.session.get(CalendarWorkProposal, proposal_id)
    if row is None:
        return jsonify({"error": "Work proposal not found"}), 404
    _require_organization(row.organization_id, owner=True)
    decision = str((request.get_json(silent=True) or {}).get("decision", ""))
    if decision not in {"approved", "rejected"}:
        return jsonify({"error": "Decision must be approved or rejected"}), 400
    row.status = decision
    row.decided_by_user_id = current_user.id
    row.decided_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"proposal": _proposal_dict(row), "calendar_writes": 0})


def _action_dict(row: ActionItem) -> dict:
    return {
        "id": row.id, "brand_id": row.brand_id,
        "title": row.title, "description": row.description,
        "rationale": row.rationale, "action_type": row.action_type,
        "priority": row.priority, "status": row.status,
        "due_at": row.due_at.isoformat() if row.due_at else None,
        "requires_approval": row.requires_approval,
        "action_path": row.action_path,
    }


@calendar_onboarding_bp.get("/api/growth/planning/actions")
@login_required
def list_planning_actions():
    organization_id = request.args.get("organization_id", "")
    _require_organization(organization_id)
    rows = ActionItem.query.filter_by(
        organization_id=organization_id, source_type="weekly_planning_bundle"
    ).order_by(ActionItem.status, ActionItem.priority, ActionItem.created_at).all()
    return jsonify({"actions": [_action_dict(row) for row in rows]})


@calendar_onboarding_bp.post("/api/growth/planning/generate")
@login_required
def generate_planning_actions():
    organization_id = str((request.get_json(silent=True) or {}).get("organization_id", ""))
    _require_organization(organization_id, owner=True)
    try:
        result = generate_weekly_planning_bundle(
            organization_id=organization_id, assigned_user_id=current_user.id
        )
    except Exception:
        return jsonify({"error": "Weekly planning bundle could not be generated"}), 500
    return jsonify({
        "week": result["week"], "created_count": result["created_count"],
        "bundles": [{
            "brand": bundle["brand"], "readiness": bundle["readiness"],
            "actions": [_action_dict(row) for row in bundle["actions"]],
        } for bundle in result["bundles"]],
        "publishing_writes": 0, "calendar_writes": 0,
    })


@calendar_onboarding_bp.post("/api/growth/planning/actions/<action_id>/decision")
@login_required
def decide_planning_action(action_id):
    row = db.session.get(ActionItem, action_id)
    if row is None or row.source_type != "weekly_planning_bundle":
        return jsonify({"error": "Planning action not found"}), 404
    _require_organization(row.organization_id, owner=True)
    decision = str((request.get_json(silent=True) or {}).get("decision", ""))
    if decision not in {"accept", "reject"}:
        return jsonify({"error": "Decision must be accept or reject"}), 400
    previous = row.status
    row.status = "ready" if decision == "accept" else "dismissed"
    row.version += 1
    db.session.add(ActionEvent(
        action_item_id=row.id, event_type="planning_action_decided",
        actor_type="user", actor_id=str(current_user.id),
        from_status=previous, to_status=row.status,
        details={"decision": decision},
        idempotency_key=f"planning-decision:{row.id}:{row.version}",
    ))
    db.session.commit()
    return jsonify({
        "action": _action_dict(row), "publishing_writes": 0,
        "calendar_writes": 0,
    })


@calendar_onboarding_bp.get("/api/growth/planning/actions/<action_id>/campaigns")
@login_required
def list_action_campaigns(action_id):
    row = db.session.get(ActionItem, action_id)
    if row is None or row.action_type != "plan_weekly_content":
        return jsonify({"error": "Content planning action not found"}), 404
    _require_organization(row.organization_id)
    brand = db.session.get(Brand, row.brand_id) if row.brand_id else None
    if brand is None:
        return jsonify({"error": "Action brand is unavailable"}), 409
    campaigns = MarketingCalendar.query.filter_by(brand_name=brand.name).order_by(
        MarketingCalendar.start_date.desc(), MarketingCalendar.id.desc()
    ).all()
    return jsonify({"campaigns": [{
        "id": campaign.id, "name": campaign.campaign_name,
        "status": campaign.status,
        "start_date": campaign.start_date.isoformat(),
        "end_date": campaign.end_date.isoformat(),
    } for campaign in campaigns]})


@calendar_onboarding_bp.post("/api/growth/planning/actions/<action_id>/start-content")
@login_required
def start_action_content(action_id):
    row = db.session.get(ActionItem, action_id)
    if row is None:
        return jsonify({"error": "Planning action not found"}), 404
    _require_organization(row.organization_id, owner=True)
    campaign_id = (request.get_json(silent=True) or {}).get("campaign_id")
    try:
        campaign_id = int(campaign_id)
    except (TypeError, ValueError):
        return jsonify({"error": "Choose a campaign before starting content work"}), 400
    try:
        idea, created = start_weekly_content_action(
            action_id=row.id, campaign_id=campaign_id
        )
    except ActionExecutionError as exc:
        return jsonify({"error": str(exc)}), 409
    return jsonify({
        "action": _action_dict(db.session.get(ActionItem, row.id)),
        "content_idea": {"id": idea.id, "title": idea.title, "status": idea.status},
        "created": created, "publishing_writes": 0, "calendar_writes": 0,
    })
