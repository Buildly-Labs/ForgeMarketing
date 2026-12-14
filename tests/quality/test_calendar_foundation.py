from datetime import datetime, time, timezone

from flask import Flask
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateTable

from dashboard.calendar_models import (
    AutomationSchedule, CalendarBlackout, CalendarConflictPolicy,
    CalendarEventMapping, CalendarProviderAccount, CalendarQuietPeriod,
    CalendarSyncCursor, CalendarWorkProposal, ScheduleWorkingWindow, SelectedCalendar,
)
from dashboard.growth_models import AutomationPolicy, Organization
from dashboard.models import db
from automation.calendar_policy import evaluate_schedule_candidate


CALENDAR_TABLES = {
    "growth_calendar_provider_accounts", "growth_selected_calendars",
    "growth_calendar_conflict_policies", "growth_automation_schedules",
    "growth_schedule_working_windows", "growth_calendar_quiet_periods",
    "growth_calendar_blackouts", "growth_calendar_event_mappings",
    "growth_calendar_sync_cursors", "growth_calendar_work_proposals",
}


def _app():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite:///:memory:", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    db.init_app(app)
    return app


def test_calendar_foundation_is_disabled_private_and_policy_bound_by_default():
    app = _app()
    with app.app_context():
        db.create_all()
        organization = Organization(slug="calendar-org", display_name="Calendar Org", timezone="America/Los_Angeles")
        db.session.add(organization)
        db.session.flush()
        approval = AutomationPolicy(
            organization_id=organization.id, action_type="publish_content",
            mode="approval_required",
        )
        account = CalendarProviderAccount(
            organization_id=organization.id, provider="google",
            account_email="owner@example.test", secret_ref="keychain://calendar/google/owner",
        )
        conflict = CalendarConflictPolicy(organization_id=organization.id, name="Conservative")
        db.session.add_all([approval, account, conflict])
        db.session.flush()
        selected = SelectedCalendar(
            organization_id=organization.id, provider_account_id=account.id,
            external_calendar_id="opaque-calendar-id", display_name="Marketing",
            timezone="America/Los_Angeles",
        )
        db.session.add(selected)
        db.session.flush()
        schedule = AutomationSchedule(
            organization_id=organization.id, selected_calendar_id=selected.id,
            automation_policy_id=approval.id, conflict_policy_id=conflict.id,
            name="Weekly review", job_type="weekly_marketing_review",
            timezone="America/Los_Angeles",
        )
        db.session.add(schedule)
        db.session.flush()
        db.session.add_all([
            ScheduleWorkingWindow(schedule_id=schedule.id, day_of_week=0, starts_at=time(9), ends_at=time(12)),
            CalendarQuietPeriod(
                organization_id=organization.id, name="Evenings",
                timezone="America/Los_Angeles", days_of_week=list(range(7)),
                starts_at=time(18), ends_at=time(8),
            ),
            CalendarBlackout(
                organization_id=organization.id, name="Vacation",
                starts_at=datetime(2026, 8, 20), ends_at=datetime(2026, 8, 25),
            ),
            CalendarSyncCursor(
                provider_account_id=account.id, selected_calendar_id=selected.id,
                stream="events",
            ),
        ])
        mapping = CalendarEventMapping(
            organization_id=organization.id, schedule_id=schedule.id,
            selected_calendar_id=selected.id, external_event_id="opaque-event-id",
            idempotency_key="calendar-org:weekly-review:2026-W34",
            starts_at=datetime(2026, 8, 17, 9), ends_at=datetime(2026, 8, 17, 9, 30),
        )
        db.session.add(mapping)
        db.session.commit()

        assert schedule.enabled is False
        assert schedule.mode == "assisted"
        assert approval.mode == "approval_required"
        assert selected.writable is False
        assert account.secret_ref.startswith("keychain://")
        assert not hasattr(account, "access_token")
        assert mapping.status == "planned"


def test_calendar_tables_compile_for_sqlite_and_postgresql():
    tables = [table for name, table in db.metadata.tables.items() if name in CALENDAR_TABLES]
    assert {table.name for table in tables} == CALENDAR_TABLES
    for table in tables:
        assert str(CreateTable(table).compile(dialect=sqlite.dialect()))
        assert str(CreateTable(table).compile(dialect=postgresql.dialect()))


def _policy_fixture(*, day=0, start=time(9), end=time(12), approval_mode="approval_required"):
    organization = Organization(slug="policy-org", display_name="Policy Org", timezone="America/Los_Angeles")
    db.session.add(organization)
    db.session.flush()
    approval = AutomationPolicy(
        organization_id=organization.id, action_type="connector_sync", mode=approval_mode
    )
    account = CalendarProviderAccount(
        organization_id=organization.id, provider="google",
        account_email="owner@example.test", secret_ref="keychain://calendar/test",
        status="connected",
    )
    conflict = CalendarConflictPolicy(
        organization_id=organization.id, name="Policy", daily_capacity_minutes=180,
    )
    db.session.add_all([approval, account, conflict])
    db.session.flush()
    selected = SelectedCalendar(
        organization_id=organization.id, provider_account_id=account.id,
        external_calendar_id="marketing", display_name="Marketing",
        timezone="America/Los_Angeles", selected=True,
    )
    db.session.add(selected)
    db.session.flush()
    schedule = AutomationSchedule(
        organization_id=organization.id, selected_calendar_id=selected.id,
        automation_policy_id=approval.id, conflict_policy_id=conflict.id,
        name="Connector sync", job_type="connector_sync",
        timezone="America/Los_Angeles", enabled=True, duration_minutes=30,
    )
    db.session.add(schedule)
    db.session.flush()
    db.session.add(ScheduleWorkingWindow(
        schedule_id=schedule.id, day_of_week=day, starts_at=start, ends_at=end
    ))
    db.session.commit()
    return organization, schedule, selected


def test_policy_allows_timing_but_preserves_human_approval():
    app = _app()
    with app.app_context():
        db.create_all()
        _organization, schedule, _selected = _policy_fixture()
        decision = evaluate_schedule_candidate(
            schedule_id=schedule.id,
            candidate_start=datetime(2026, 8, 17, 16, 0, tzinfo=timezone.utc),
            focus_workload_minutes=0, yavin_workload_minutes=0,
        )
        assert decision.timing_allowed is True
        assert decision.requires_approval is True
        assert decision.execution_allowed is False
        assert decision.reasons == ()


def test_policy_handles_dst_and_cross_midnight_quiet_periods():
    app = _app()
    with app.app_context():
        db.create_all()
        organization, schedule, _selected = _policy_fixture(day=6, start=time(1), end=time(4))
        dst = evaluate_schedule_candidate(
            schedule_id=schedule.id,
            candidate_start=datetime(2026, 3, 8, 9, 30, tzinfo=timezone.utc),
            duration_minutes=30, focus_workload_minutes=0, yavin_workload_minutes=0,
        )
        assert dst.timing_allowed is True
        assert dst.local_start.endswith("-08:00")
        assert dst.local_end.endswith("-07:00")

        db.session.add(CalendarQuietPeriod(
            organization_id=organization.id, name="Monday night",
            timezone="America/Los_Angeles", days_of_week=[0],
            starts_at=time(18), ends_at=time(8), enabled=True,
        ))
        schedule_window = ScheduleWorkingWindow(
            schedule_id=schedule.id, day_of_week=1, starts_at=time(6), ends_at=time(10)
        )
        db.session.add(schedule_window)
        db.session.commit()
        quiet = evaluate_schedule_candidate(
            schedule_id=schedule.id,
            candidate_start=datetime(2026, 8, 18, 14, 0, tzinfo=timezone.utc),
            focus_workload_minutes=0, yavin_workload_minutes=0,
        )
        assert "quiet_period:Monday night" in quiet.reasons


def test_policy_blocks_blackouts_conflicts_unknown_workload_and_capacity():
    app = _app()
    with app.app_context():
        db.create_all()
        organization, schedule, selected = _policy_fixture()
        start = datetime(2026, 8, 17, 16, 0)
        db.session.add_all([
            CalendarBlackout(
                organization_id=organization.id, name="Launch freeze",
                starts_at=start, ends_at=datetime(2026, 8, 17, 18, 0), enabled=True,
            ),
            CalendarEventMapping(
                organization_id=organization.id, schedule_id=schedule.id,
                selected_calendar_id=selected.id, external_event_id="busy-event",
                idempotency_key="busy-event-key", status="confirmed",
                starts_at=datetime(2026, 8, 17, 15, 55),
                ends_at=datetime(2026, 8, 17, 17, 55),
            ),
        ])
        db.session.commit()
        decision = evaluate_schedule_candidate(
            schedule_id=schedule.id,
            candidate_start=start.replace(tzinfo=timezone.utc),
        )
        assert "blackout:Launch freeze" in decision.reasons
        assert "calendar_conflict:ask" in decision.reasons
        assert "focus_workload_unknown" in decision.reasons
        assert "yavin_workload_unknown" in decision.reasons
        assert "daily_capacity_exceeded" not in decision.reasons
        assert decision.conflict_event_ids == ("busy-event",)
