"""Deterministic, provider-independent calendar timing policy evaluation."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dashboard.calendar_models import (
    AutomationSchedule, CalendarBlackout, CalendarEventMapping,
    CalendarConflictPolicy, CalendarQuietPeriod, ScheduleWorkingWindow, SelectedCalendar,
)
from dashboard.growth_models import AutomationPolicy
from dashboard.models import db


@dataclass(frozen=True)
class ScheduleDecision:
    timing_allowed: bool
    execution_allowed: bool
    requires_approval: bool
    local_start: str
    local_end: str
    reasons: tuple[str, ...]
    conflict_event_ids: tuple[str, ...] = ()

    def to_dict(self):
        return asdict(self)


def _as_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _time_in_period(value: time, starts_at: time, ends_at: time) -> bool:
    if starts_at < ends_at:
        return starts_at <= value < ends_at
    return value >= starts_at or value < ends_at


def _quiet_applies(local: datetime, period: CalendarQuietPeriod) -> bool:
    days = set(period.days_of_week or [])
    if period.starts_at < period.ends_at:
        return local.weekday() in days and _time_in_period(local.time(), period.starts_at, period.ends_at)
    # A Monday 18:00–08:00 period includes Monday evening and Tuesday morning.
    if local.time() >= period.starts_at:
        return local.weekday() in days
    previous_day = (local.weekday() - 1) % 7
    return local.time() < period.ends_at and previous_day in days


def evaluate_schedule_candidate(
    *, schedule_id: str, candidate_start: datetime,
    duration_minutes: int | None = None, focus_workload_minutes: int | None = None,
    yavin_workload_minutes: int | None = None,
) -> ScheduleDecision:
    """Evaluate timing only; this function never creates events or runs jobs."""
    if candidate_start.tzinfo is None:
        raise ValueError("candidate_start must be timezone-aware")
    schedule = db.session.get(AutomationSchedule, schedule_id)
    if schedule is None:
        raise ValueError("Schedule was not found")
    try:
        zone = ZoneInfo(schedule.timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown schedule timezone: {schedule.timezone}") from exc
    local_start = candidate_start.astimezone(zone)
    minutes = duration_minutes or schedule.duration_minutes
    if minutes <= 0:
        raise ValueError("duration_minutes must be positive")
    local_end = (candidate_start + timedelta(minutes=minutes)).astimezone(zone)
    utc_start = _as_utc_naive(candidate_start)
    utc_end = _as_utc_naive(candidate_start + timedelta(minutes=minutes))
    reasons: list[str] = []

    if not schedule.enabled:
        reasons.append("schedule_disabled")
    selected = db.session.get(SelectedCalendar, schedule.selected_calendar_id) if schedule.selected_calendar_id else None
    if selected is None or not selected.selected:
        reasons.append("calendar_not_selected")

    windows = ScheduleWorkingWindow.query.filter_by(
        schedule_id=schedule.id, day_of_week=local_start.weekday()
    ).all()
    if not any(
        window.starts_at <= local_start.time()
        and local_end.date() == local_start.date()
        and local_end.time() <= window.ends_at
        for window in windows
    ):
        reasons.append("outside_working_window")

    quiet_periods = CalendarQuietPeriod.query.filter_by(
        organization_id=schedule.organization_id, enabled=True
    ).all()
    for period in quiet_periods:
        quiet_zone = ZoneInfo(period.timezone)
        if _quiet_applies(candidate_start.astimezone(quiet_zone), period):
            reasons.append(f"quiet_period:{period.name}")

    blackouts = CalendarBlackout.query.filter(
        CalendarBlackout.organization_id == schedule.organization_id,
        CalendarBlackout.enabled.is_(True),
        CalendarBlackout.starts_at < utc_end,
        CalendarBlackout.ends_at > utc_start,
    ).all()
    reasons.extend(f"blackout:{item.name}" for item in blackouts)

    conflict_policy = (
        db.session.get(CalendarConflictPolicy, schedule.conflict_policy_id)
        if schedule.conflict_policy_id else None
    )
    padding = timedelta(minutes=conflict_policy.minimum_gap_minutes if conflict_policy else 0)
    conflicts = CalendarEventMapping.query.filter(
        CalendarEventMapping.organization_id == schedule.organization_id,
        CalendarEventMapping.status.in_(("planned", "confirmed")),
        CalendarEventMapping.starts_at < utc_end + padding,
        CalendarEventMapping.ends_at > utc_start - padding,
    ).all()
    if conflicts:
        behavior = conflict_policy.behavior if conflict_policy else "ask"
        reasons.append(f"calendar_conflict:{behavior}")

    day_start_local = datetime.combine(local_start.date(), time.min, tzinfo=zone)
    day_end_local = day_start_local + timedelta(days=1)
    day_events = CalendarEventMapping.query.filter(
        CalendarEventMapping.organization_id == schedule.organization_id,
        CalendarEventMapping.status.in_(("planned", "confirmed", "completed")),
        CalendarEventMapping.starts_at >= _as_utc_naive(day_start_local),
        CalendarEventMapping.starts_at < _as_utc_naive(day_end_local),
    ).all()
    scheduled_minutes = sum(
        max(0, int((event.ends_at - event.starts_at).total_seconds() // 60))
        for event in day_events
    )
    focus_required = bool(conflict_policy and conflict_policy.consider_focus_workload)
    yavin_required = bool(conflict_policy and conflict_policy.consider_yavin_workload)
    if focus_required and focus_workload_minutes is None:
        reasons.append("focus_workload_unknown")
    if yavin_required and yavin_workload_minutes is None:
        reasons.append("yavin_workload_unknown")
    total = scheduled_minutes + minutes + (focus_workload_minutes or 0) + (yavin_workload_minutes or 0)
    if conflict_policy and total > conflict_policy.daily_capacity_minutes:
        reasons.append("daily_capacity_exceeded")

    runs_today = sum(1 for event in day_events if event.schedule_id == schedule.id)
    if runs_today >= schedule.max_runs_per_day:
        reasons.append("daily_run_limit_reached")

    approval = db.session.get(AutomationPolicy, schedule.automation_policy_id) if schedule.automation_policy_id else None
    requires_approval = approval is None or approval.mode != "automatic"
    timing_allowed = not reasons
    execution_allowed = timing_allowed and not requires_approval
    return ScheduleDecision(
        timing_allowed=timing_allowed,
        execution_allowed=execution_allowed,
        requires_approval=requires_approval,
        local_start=local_start.isoformat(), local_end=local_end.isoformat(),
        reasons=tuple(reasons), conflict_event_ids=tuple(item.external_event_id for item in conflicts),
    )
