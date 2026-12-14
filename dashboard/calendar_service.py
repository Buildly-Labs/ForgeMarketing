"""Calendar discovery orchestration and explicit local selection."""

from __future__ import annotations

from integrations.calendar.base import CalendarDiscovery, CalendarEventPreview, CalendarProvider
from dashboard.calendar_models import CalendarProviderAccount, SelectedCalendar
from dashboard.models import db
from integrations.calendar.oauth import GoogleOAuthTokenManager


def discover_provider_calendars(
    *, provider_account_id: str, provider: CalendarProvider
) -> list[CalendarDiscovery]:
    account = db.session.get(CalendarProviderAccount, provider_account_id)
    if account is None:
        raise ValueError("Calendar provider account was not found")
    if not account.enabled or account.status != "connected":
        raise ValueError("Calendar provider account is not connected")
    if account.provider != provider.name:
        raise ValueError("Calendar provider does not match the configured account")
    return provider.discover_calendars()


def select_discovered_calendar(
    *, provider_account_id: str, discovery: CalendarDiscovery,
    purpose: str = "marketing",
) -> tuple[SelectedCalendar, bool]:
    """Persist an explicit user selection; performs no provider write."""
    account = db.session.get(CalendarProviderAccount, provider_account_id)
    if account is None or not account.enabled or account.status != "connected":
        raise ValueError("Calendar provider account is not connected")
    if account.provider != discovery.provider:
        raise ValueError("Discovered calendar provider does not match the account")
    row = SelectedCalendar.query.filter_by(
        provider_account_id=account.id, external_calendar_id=discovery.external_id
    ).one_or_none()
    created = row is None
    if row is None:
        row = SelectedCalendar(
            organization_id=account.organization_id,
            provider_account_id=account.id,
            external_calendar_id=discovery.external_id,
            display_name=discovery.display_name,
            timezone=discovery.timezone,
        )
        db.session.add(row)
    row.display_name = discovery.display_name
    row.timezone = discovery.timezone
    row.purpose = purpose
    row.selected = True
    row.writable = discovery.writable
    row.metadata_json = {
        **discovery.metadata,
        "access_role": discovery.access_role,
        "primary": discovery.primary,
        "selected_by_provider": discovery.selected_by_provider,
    }
    db.session.commit()
    return row, created


def resolve_calendar_access_token(
    *, provider_account_id: str, token_manager: GoogleOAuthTokenManager
):
    """Resolve/refresh a runtime token while persisting only health metadata."""
    account = db.session.get(CalendarProviderAccount, provider_account_id)
    if account is None or not account.enabled or account.status == "revoked":
        raise ValueError("Calendar provider account is unavailable")
    if account.provider != "google":
        raise ValueError("No OAuth token manager is configured for this provider")
    try:
        token = token_manager.access_token(account.secret_ref)
        from datetime import datetime
        account.status = "connected"
        account.last_verified_at = datetime.utcnow()
        account.last_error = None
        db.session.commit()
        return token
    except Exception as exc:
        account.status = "error"
        account.last_error = f"{type(exc).__name__}: calendar credential verification failed"
        db.session.commit()
        raise


def preview_selected_calendar_events(
    *, selected_calendar_id: str, provider: CalendarProvider,
    time_min: str, time_max: str,
) -> list[CalendarEventPreview]:
    """Read provider events for an explicitly selected calendar without persisting them."""
    selected = db.session.get(SelectedCalendar, selected_calendar_id)
    if selected is None or not selected.selected:
        raise ValueError("Selected calendar was not found")
    account = db.session.get(CalendarProviderAccount, selected.provider_account_id)
    if account is None or not account.enabled or account.status != "connected":
        raise ValueError("Calendar provider account is not connected")
    preview = getattr(provider, "preview_events", None)
    if not callable(preview) or account.provider != provider.name:
        raise ValueError("Calendar provider does not support event previews")
    return preview(
        calendar_id=selected.external_calendar_id,
        time_min=time_min,
        time_max=time_max,
    )
