"""Deterministic, preview-only marketing workload proposals."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from dashboard.action_models import ActionItem
from dashboard.calendar_models import CalendarWorkProposal, SelectedCalendar
from dashboard.growth_models import WorkReference
from dashboard.models import db
from integrations.calendar.base import CalendarEventPreview


OPEN_ACTION_STATUSES = ("ready", "in_progress")


def _readonly_count(path: str | Path | None, table: str, status_column: str, statuses: tuple[str, ...]) -> dict:
    if not path:
        return {"available": False, "open_count": None}
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_file():
        return {"available": False, "open_count": None}
    connection = sqlite3.connect(f"file:{resolved}?mode=ro", uri=True)
    try:
        placeholders = ",".join("?" for _ in statuses)
        count = connection.execute(
            f"SELECT count(*) FROM {table} WHERE {status_column} IN ({placeholders})",
            statuses,
        ).fetchone()[0]
        return {"available": True, "open_count": int(count)}
    finally:
        connection.close()


def local_workload_snapshot(*, focus_db_path=None, yavin_db_path=None) -> dict:
    """Return counts only; task titles and bodies never leave their source DB."""
    return {
        "focus": _readonly_count(focus_db_path, "item", "status", ("open",)),
        "yavin": _readonly_count(yavin_db_path, "universal_todos", "status", ("pending",)),
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "privacy": "counts_only",
    }


def _duration(action: ActionItem) -> int:
    by_type = {
        "create_content": 90, "update_content": 60, "research": 60,
        "review": 30, "internal_link": 30, "outreach": 45,
    }
    return by_type.get(action.action_type, 45)


def _event_interval(event: CalendarEventPreview, zone: ZoneInfo) -> tuple[datetime, datetime]:
    if event.all_day:
        start = datetime.combine(date.fromisoformat(event.starts_at), time.min, zone)
        end = datetime.combine(date.fromisoformat(event.ends_at), time.min, zone)
        return start, end
    return (
        datetime.fromisoformat(event.starts_at.replace("Z", "+00:00")).astimezone(zone),
        datetime.fromisoformat(event.ends_at.replace("Z", "+00:00")).astimezone(zone),
    )


def _next_slot(*, duration: int, zone: ZoneInfo, events: list[CalendarEventPreview], occupied: list[tuple[datetime, datetime]], now: datetime) -> tuple[datetime | None, datetime | None]:
    busy = [_event_interval(event, zone) for event in events if event.busy] + occupied
    day = now.astimezone(zone).date()
    for offset in range(15):
        current = day + timedelta(days=offset)
        if current.weekday() >= 5:
            continue
        cursor = datetime.combine(current, time(9), zone)
        if cursor < now.astimezone(zone):
            minutes = ((now.astimezone(zone).minute + 29) // 30) * 30
            cursor = now.astimezone(zone).replace(second=0, microsecond=0, minute=0) + timedelta(minutes=minutes)
        end_of_day = datetime.combine(current, time(17), zone)
        while cursor + timedelta(minutes=duration) <= end_of_day:
            end = cursor + timedelta(minutes=duration)
            conflicts = [(start, finish) for start, finish in busy if start < end and finish > cursor]
            if not conflicts:
                return cursor, end
            cursor = max(finish for _start, finish in conflicts)
            minute = 0 if cursor.minute == 0 else 30 if cursor.minute <= 30 else 0
            cursor = cursor.replace(second=0, microsecond=0, minute=minute)
            if minute == 0 and any(finish.minute > 30 for _start, finish in conflicts):
                cursor += timedelta(hours=1)
    return None, None


def generate_work_proposals(*, organization_id: str, selected_calendar_id: str, events: list[CalendarEventPreview], workload: dict, created_by_user_id: int | None = None, now: datetime | None = None) -> list[CalendarWorkProposal]:
    selected = db.session.get(SelectedCalendar, selected_calendar_id)
    if selected is None or selected.organization_id != organization_id or not selected.selected:
        raise ValueError("Selected calendar is unavailable")
    zone = ZoneInfo(selected.timezone)
    now = now or datetime.now(timezone.utc)
    actions = ActionItem.query.filter(
        ActionItem.organization_id == organization_id,
        ActionItem.status.in_(OPEN_ACTION_STATUSES),
    ).order_by(ActionItem.due_at.is_(None), ActionItem.due_at, ActionItem.created_at).limit(25).all()
    occupied = [
        (row.suggested_start.replace(tzinfo=timezone.utc).astimezone(zone), row.suggested_end.replace(tzinfo=timezone.utc).astimezone(zone))
        for row in CalendarWorkProposal.query.filter(
            CalendarWorkProposal.organization_id == organization_id,
            CalendarWorkProposal.status.in_(("proposed", "approved")),
            CalendarWorkProposal.suggested_start.isnot(None),
        ).all()
    ]
    rows = []
    for action in actions:
        references = WorkReference.query.filter_by(
            organization_id=organization_id, fingerprint=action.fingerprint
        ).all()
        source_refs = sorted({row.source_system for row in references} | {action.source_type})
        proposal = CalendarWorkProposal.query.filter_by(
            organization_id=organization_id, fingerprint=action.fingerprint
        ).one_or_none()
        if proposal is not None and proposal.status in {"approved", "rejected"}:
            rows.append(proposal)
            continue
        duration = _duration(action)
        start, end = _next_slot(
            duration=duration, zone=zone, events=events, occupied=occupied,
            now=now,
        )
        if proposal is None:
            proposal = CalendarWorkProposal(
                organization_id=organization_id, action_item_id=action.id,
                fingerprint=action.fingerprint, selected_calendar_id=selected.id,
            )
            db.session.add(proposal)
        proposal.brand_id = action.brand_id
        proposal.title = action.title
        proposal.duration_minutes = duration
        proposal.suggested_start = start.astimezone(timezone.utc).replace(tzinfo=None) if start else None
        proposal.suggested_end = end.astimezone(timezone.utc).replace(tzinfo=None) if end else None
        proposal.status = "proposed"
        proposal.reasons = [
            "Uses the selected calendar's next open weekday window.",
            "Requires approval and does not create a calendar event.",
            f"Equivalent work observed in: {', '.join(source_refs)}.",
        ]
        proposal.source_references = source_refs
        proposal.workload_snapshot = workload
        proposal.created_by_user_id = created_by_user_id
        if start and end:
            occupied.append((start, end))
        rows.append(proposal)
    db.session.commit()
    return rows
