"""Calendar providers, scheduling policy, and external event synchronization."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON

# Register referenced tables when this module is used outside dashboard.database.
from dashboard import report_models as _report_models  # noqa: F401
from dashboard import action_models as _action_models  # noqa: F401
from dashboard.growth_models import new_uuid
from dashboard.models import db


class CalendarProviderAccount(db.Model):
    __tablename__ = "growth_calendar_provider_accounts"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    provider = db.Column(db.String(50), nullable=False, index=True)
    account_email = db.Column(db.String(320), nullable=False)
    secret_ref = db.Column(db.String(500), nullable=False)
    enabled = db.Column(db.Boolean, nullable=False, default=True, index=True)
    status = db.Column(db.String(30), nullable=False, default="pending")
    last_verified_at = db.Column(db.DateTime, nullable=True)
    last_error = db.Column(db.Text, nullable=True)
    settings = db.Column(JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("organization_id", "provider", "account_email", name="uq_growth_calendar_account"),
        db.CheckConstraint("status IN ('pending', 'connected', 'error', 'revoked')", name="ck_growth_calendar_account_status"),
    )


class CalendarAuthorizationTransaction(db.Model):
    __tablename__ = "growth_calendar_authorization_transactions"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    provider = db.Column(db.String(50), nullable=False, index=True)
    account_email = db.Column(db.String(320), nullable=False)
    state_hash = db.Column(db.String(64), nullable=False, unique=True)
    client_config_ref = db.Column(db.String(500), nullable=False)
    token_secret_ref = db.Column(db.String(500), nullable=False)
    verifier_secret_ref = db.Column(db.String(500), nullable=False)
    redirect_uri = db.Column(db.String(1000), nullable=False)
    scopes = db.Column(JSON, nullable=False, default=list)
    status = db.Column(db.String(30), nullable=False, default="pending", index=True)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    error_code = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        db.CheckConstraint("status IN ('pending', 'completed', 'expired', 'failed')", name="ck_growth_calendar_authorization_status"),
    )


class SelectedCalendar(db.Model):
    __tablename__ = "growth_selected_calendars"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    provider_account_id = db.Column(db.String(36), db.ForeignKey("growth_calendar_provider_accounts.id"), nullable=False, index=True)
    external_calendar_id = db.Column(db.String(1000), nullable=False)
    display_name = db.Column(db.String(255), nullable=False)
    timezone = db.Column(db.String(100), nullable=False)
    purpose = db.Column(db.String(50), nullable=False, default="marketing")
    selected = db.Column(db.Boolean, nullable=False, default=True, index=True)
    writable = db.Column(db.Boolean, nullable=False, default=False)
    metadata_json = db.Column(JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("provider_account_id", "external_calendar_id", name="uq_growth_selected_calendar"),
    )


class CalendarConflictPolicy(db.Model):
    __tablename__ = "growth_calendar_conflict_policies"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    behavior = db.Column(db.String(30), nullable=False, default="ask")
    minimum_gap_minutes = db.Column(db.Integer, nullable=False, default=15)
    maximum_shift_minutes = db.Column(db.Integer, nullable=False, default=240)
    daily_capacity_minutes = db.Column(db.Integer, nullable=False, default=120)
    consider_focus_workload = db.Column(db.Boolean, nullable=False, default=True)
    consider_yavin_workload = db.Column(db.Boolean, nullable=False, default=True)
    settings = db.Column(JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("organization_id", "name", name="uq_growth_calendar_conflict_policy"),
        db.CheckConstraint("behavior IN ('skip', 'next_available', 'ask')", name="ck_growth_calendar_conflict_behavior"),
        db.CheckConstraint("minimum_gap_minutes >= 0 AND maximum_shift_minutes >= 0 AND daily_capacity_minutes >= 0", name="ck_growth_calendar_conflict_limits"),
    )


class AutomationSchedule(db.Model):
    __tablename__ = "growth_automation_schedules"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=True, index=True)
    selected_calendar_id = db.Column(db.String(36), db.ForeignKey("growth_selected_calendars.id"), nullable=True, index=True)
    automation_policy_id = db.Column(db.String(36), db.ForeignKey("automation_policies.id"), nullable=True, index=True)
    conflict_policy_id = db.Column(db.String(36), db.ForeignKey("growth_calendar_conflict_policies.id"), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    job_type = db.Column(db.String(100), nullable=False, index=True)
    mode = db.Column(db.String(30), nullable=False, default="assisted")
    timezone = db.Column(db.String(100), nullable=False)
    recurrence_rule = db.Column(db.String(1000), nullable=True)
    duration_minutes = db.Column(db.Integer, nullable=False, default=30)
    max_runs_per_day = db.Column(db.Integer, nullable=False, default=1)
    catch_up_policy = db.Column(db.String(30), nullable=False, default="ask")
    enabled = db.Column(db.Boolean, nullable=False, default=False, index=True)
    settings = db.Column(JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("organization_id", "name", name="uq_growth_automation_schedule"),
        db.CheckConstraint("mode IN ('manual', 'assisted', 'autopilot')", name="ck_growth_schedule_mode"),
        db.CheckConstraint("catch_up_policy IN ('skip', 'next_window', 'ask')", name="ck_growth_schedule_catch_up"),
        db.CheckConstraint("duration_minutes > 0 AND max_runs_per_day > 0", name="ck_growth_schedule_limits"),
    )


class ScheduleWorkingWindow(db.Model):
    __tablename__ = "growth_schedule_working_windows"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    schedule_id = db.Column(db.String(36), db.ForeignKey("growth_automation_schedules.id"), nullable=False, index=True)
    day_of_week = db.Column(db.Integer, nullable=False)
    starts_at = db.Column(db.Time, nullable=False)
    ends_at = db.Column(db.Time, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("schedule_id", "day_of_week", "starts_at", "ends_at", name="uq_growth_schedule_window"),
        db.CheckConstraint("day_of_week >= 0 AND day_of_week <= 6", name="ck_growth_schedule_window_day"),
        db.CheckConstraint("starts_at < ends_at", name="ck_growth_schedule_window_order"),
    )


class CalendarQuietPeriod(db.Model):
    __tablename__ = "growth_calendar_quiet_periods"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    timezone = db.Column(db.String(100), nullable=False)
    days_of_week = db.Column(JSON, nullable=False, default=list)
    starts_at = db.Column(db.Time, nullable=False)
    ends_at = db.Column(db.Time, nullable=False)
    enabled = db.Column(db.Boolean, nullable=False, default=True)


class CalendarBlackout(db.Model):
    __tablename__ = "growth_calendar_blackouts"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    starts_at = db.Column(db.DateTime, nullable=False, index=True)
    ends_at = db.Column(db.DateTime, nullable=False, index=True)
    reason = db.Column(db.Text, nullable=False, default="")
    enabled = db.Column(db.Boolean, nullable=False, default=True)

    __table_args__ = (
        db.CheckConstraint("starts_at < ends_at", name="ck_growth_calendar_blackout_order"),
    )


class CalendarEventMapping(db.Model):
    __tablename__ = "growth_calendar_event_mappings"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    schedule_id = db.Column(db.String(36), db.ForeignKey("growth_automation_schedules.id"), nullable=False, index=True)
    selected_calendar_id = db.Column(db.String(36), db.ForeignKey("growth_selected_calendars.id"), nullable=False, index=True)
    action_item_id = db.Column(db.String(36), db.ForeignKey("growth_action_items.id"), nullable=True, index=True)
    external_event_id = db.Column(db.String(1000), nullable=False)
    external_etag = db.Column(db.String(1000), nullable=True)
    idempotency_key = db.Column(db.String(255), nullable=False, unique=True)
    status = db.Column(db.String(30), nullable=False, default="planned", index=True)
    starts_at = db.Column(db.DateTime, nullable=False)
    ends_at = db.Column(db.DateTime, nullable=False)
    last_synced_at = db.Column(db.DateTime, nullable=True)
    metadata_json = db.Column(JSON, nullable=False, default=dict)

    __table_args__ = (
        db.UniqueConstraint("selected_calendar_id", "external_event_id", name="uq_growth_calendar_external_event"),
        db.CheckConstraint("status IN ('planned', 'confirmed', 'paused', 'cancelled', 'completed')", name="ck_growth_calendar_event_status"),
        db.CheckConstraint("starts_at < ends_at", name="ck_growth_calendar_event_order"),
    )


class CalendarSyncCursor(db.Model):
    __tablename__ = "growth_calendar_sync_cursors"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    provider_account_id = db.Column(db.String(36), db.ForeignKey("growth_calendar_provider_accounts.id"), nullable=False, index=True)
    selected_calendar_id = db.Column(db.String(36), db.ForeignKey("growth_selected_calendars.id"), nullable=False, index=True)
    stream = db.Column(db.String(100), nullable=False)
    cursor_value = db.Column(db.Text, nullable=True)
    last_synced_at = db.Column(db.DateTime, nullable=True)
    last_success_at = db.Column(db.DateTime, nullable=True)
    last_error = db.Column(db.Text, nullable=True)

    __table_args__ = (
        db.UniqueConstraint("selected_calendar_id", "stream", name="uq_growth_calendar_sync_cursor"),
    )


class CalendarWorkProposal(db.Model):
    """Approval-bound suggestion; it is not an external calendar event."""

    __tablename__ = "growth_calendar_work_proposals"

    id = db.Column(db.String(36), primary_key=True, default=new_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=True, index=True)
    action_item_id = db.Column(db.String(36), db.ForeignKey("growth_action_items.id"), nullable=False, index=True)
    selected_calendar_id = db.Column(db.String(36), db.ForeignKey("growth_selected_calendars.id"), nullable=False, index=True)
    fingerprint = db.Column(db.String(64), nullable=False, index=True)
    title = db.Column(db.String(500), nullable=False)
    duration_minutes = db.Column(db.Integer, nullable=False, default=30)
    suggested_start = db.Column(db.DateTime, nullable=True, index=True)
    suggested_end = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="proposed", index=True)
    reasons = db.Column(JSON, nullable=False, default=list)
    source_references = db.Column(JSON, nullable=False, default=list)
    workload_snapshot = db.Column(JSON, nullable=False, default=dict)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    decided_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    decided_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("organization_id", "fingerprint", name="uq_growth_calendar_work_proposal"),
        db.CheckConstraint("duration_minutes > 0", name="ck_growth_calendar_proposal_duration"),
        db.CheckConstraint(
            "status IN ('proposed', 'approved', 'rejected', 'expired')",
            name="ck_growth_calendar_proposal_status",
        ),
    )
