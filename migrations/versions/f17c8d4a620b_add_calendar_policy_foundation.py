"""add calendar provider and scheduling policy foundation

Revision ID: f17c8d4a620b
Revises: e42b7ac139f0
Create Date: 2026-08-14 16:00:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "f17c8d4a620b"
down_revision = "e42b7ac139f0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("growth_calendar_provider_accounts",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id")), sa.Column("provider", sa.String(50), nullable=False), sa.Column("account_email", sa.String(320), nullable=False),
        sa.Column("secret_ref", sa.String(500), nullable=False), sa.Column("enabled", sa.Boolean, nullable=False), sa.Column("status", sa.String(30), nullable=False),
        sa.Column("last_verified_at", sa.DateTime), sa.Column("last_error", sa.Text), sa.Column("settings", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False), sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("organization_id", "provider", "account_email", name="uq_growth_calendar_account"),
        sa.CheckConstraint("status IN ('pending', 'connected', 'error', 'revoked')", name="ck_growth_calendar_account_status"))
    op.create_table("growth_selected_calendars",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("provider_account_id", sa.String(36), sa.ForeignKey("growth_calendar_provider_accounts.id"), nullable=False), sa.Column("external_calendar_id", sa.String(1000), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=False), sa.Column("timezone", sa.String(100), nullable=False), sa.Column("purpose", sa.String(50), nullable=False),
        sa.Column("selected", sa.Boolean, nullable=False), sa.Column("writable", sa.Boolean, nullable=False), sa.Column("metadata_json", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False), sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("provider_account_id", "external_calendar_id", name="uq_growth_selected_calendar"))
    op.create_table("growth_calendar_conflict_policies",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False), sa.Column("behavior", sa.String(30), nullable=False), sa.Column("minimum_gap_minutes", sa.Integer, nullable=False),
        sa.Column("maximum_shift_minutes", sa.Integer, nullable=False), sa.Column("daily_capacity_minutes", sa.Integer, nullable=False),
        sa.Column("consider_focus_workload", sa.Boolean, nullable=False), sa.Column("consider_yavin_workload", sa.Boolean, nullable=False),
        sa.Column("settings", sa.JSON, nullable=False), sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("organization_id", "name", name="uq_growth_calendar_conflict_policy"),
        sa.CheckConstraint("behavior IN ('skip', 'next_available', 'ask')", name="ck_growth_calendar_conflict_behavior"),
        sa.CheckConstraint("minimum_gap_minutes >= 0 AND maximum_shift_minutes >= 0 AND daily_capacity_minutes >= 0", name="ck_growth_calendar_conflict_limits"))
    op.create_table("growth_automation_schedules",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("brand_id", sa.Integer, sa.ForeignKey("brands.id")), sa.Column("selected_calendar_id", sa.String(36), sa.ForeignKey("growth_selected_calendars.id")),
        sa.Column("automation_policy_id", sa.String(36), sa.ForeignKey("automation_policies.id")), sa.Column("conflict_policy_id", sa.String(36), sa.ForeignKey("growth_calendar_conflict_policies.id"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False), sa.Column("job_type", sa.String(100), nullable=False), sa.Column("mode", sa.String(30), nullable=False),
        sa.Column("timezone", sa.String(100), nullable=False), sa.Column("recurrence_rule", sa.String(1000)), sa.Column("duration_minutes", sa.Integer, nullable=False),
        sa.Column("max_runs_per_day", sa.Integer, nullable=False), sa.Column("catch_up_policy", sa.String(30), nullable=False), sa.Column("enabled", sa.Boolean, nullable=False),
        sa.Column("settings", sa.JSON, nullable=False), sa.Column("created_at", sa.DateTime, nullable=False), sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("organization_id", "name", name="uq_growth_automation_schedule"), sa.CheckConstraint("mode IN ('manual', 'assisted', 'autopilot')", name="ck_growth_schedule_mode"),
        sa.CheckConstraint("catch_up_policy IN ('skip', 'next_window', 'ask')", name="ck_growth_schedule_catch_up"), sa.CheckConstraint("duration_minutes > 0 AND max_runs_per_day > 0", name="ck_growth_schedule_limits"))
    op.create_table("growth_schedule_working_windows",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("schedule_id", sa.String(36), sa.ForeignKey("growth_automation_schedules.id"), nullable=False),
        sa.Column("day_of_week", sa.Integer, nullable=False), sa.Column("starts_at", sa.Time, nullable=False), sa.Column("ends_at", sa.Time, nullable=False),
        sa.UniqueConstraint("schedule_id", "day_of_week", "starts_at", "ends_at", name="uq_growth_schedule_window"),
        sa.CheckConstraint("day_of_week >= 0 AND day_of_week <= 6", name="ck_growth_schedule_window_day"), sa.CheckConstraint("starts_at < ends_at", name="ck_growth_schedule_window_order"))
    op.create_table("growth_calendar_quiet_periods",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False), sa.Column("timezone", sa.String(100), nullable=False), sa.Column("days_of_week", sa.JSON, nullable=False),
        sa.Column("starts_at", sa.Time, nullable=False), sa.Column("ends_at", sa.Time, nullable=False), sa.Column("enabled", sa.Boolean, nullable=False))
    op.create_table("growth_calendar_blackouts",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False), sa.Column("starts_at", sa.DateTime, nullable=False), sa.Column("ends_at", sa.DateTime, nullable=False),
        sa.Column("reason", sa.Text, nullable=False), sa.Column("enabled", sa.Boolean, nullable=False), sa.CheckConstraint("starts_at < ends_at", name="ck_growth_calendar_blackout_order"))
    op.create_table("growth_calendar_event_mappings",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("schedule_id", sa.String(36), sa.ForeignKey("growth_automation_schedules.id"), nullable=False), sa.Column("selected_calendar_id", sa.String(36), sa.ForeignKey("growth_selected_calendars.id"), nullable=False),
        sa.Column("action_item_id", sa.String(36), sa.ForeignKey("growth_action_items.id")), sa.Column("external_event_id", sa.String(1000), nullable=False),
        sa.Column("external_etag", sa.String(1000)), sa.Column("idempotency_key", sa.String(255), nullable=False, unique=True), sa.Column("status", sa.String(30), nullable=False),
        sa.Column("starts_at", sa.DateTime, nullable=False), sa.Column("ends_at", sa.DateTime, nullable=False), sa.Column("last_synced_at", sa.DateTime), sa.Column("metadata_json", sa.JSON, nullable=False),
        sa.UniqueConstraint("selected_calendar_id", "external_event_id", name="uq_growth_calendar_external_event"),
        sa.CheckConstraint("status IN ('planned', 'confirmed', 'paused', 'cancelled', 'completed')", name="ck_growth_calendar_event_status"), sa.CheckConstraint("starts_at < ends_at", name="ck_growth_calendar_event_order"))
    op.create_table("growth_calendar_sync_cursors",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("provider_account_id", sa.String(36), sa.ForeignKey("growth_calendar_provider_accounts.id"), nullable=False),
        sa.Column("selected_calendar_id", sa.String(36), sa.ForeignKey("growth_selected_calendars.id"), nullable=False), sa.Column("stream", sa.String(100), nullable=False),
        sa.Column("cursor_value", sa.Text), sa.Column("last_synced_at", sa.DateTime), sa.Column("last_success_at", sa.DateTime), sa.Column("last_error", sa.Text),
        sa.UniqueConstraint("selected_calendar_id", "stream", name="uq_growth_calendar_sync_cursor"))
    for table, columns in {
        "growth_calendar_provider_accounts": ("organization_id", "user_id", "provider", "enabled"),
        "growth_selected_calendars": ("organization_id", "provider_account_id", "selected"),
        "growth_calendar_conflict_policies": ("organization_id",),
        "growth_automation_schedules": ("organization_id", "brand_id", "selected_calendar_id", "automation_policy_id", "conflict_policy_id", "job_type", "enabled"),
        "growth_schedule_working_windows": ("schedule_id",), "growth_calendar_quiet_periods": ("organization_id",),
        "growth_calendar_blackouts": ("organization_id", "starts_at", "ends_at"),
        "growth_calendar_event_mappings": ("organization_id", "schedule_id", "selected_calendar_id", "action_item_id", "status"),
        "growth_calendar_sync_cursors": ("provider_account_id", "selected_calendar_id"),
    }.items():
        for column in columns:
            op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade():
    for table in ("growth_calendar_sync_cursors", "growth_calendar_event_mappings", "growth_calendar_blackouts", "growth_calendar_quiet_periods", "growth_schedule_working_windows", "growth_automation_schedules", "growth_calendar_conflict_policies", "growth_selected_calendars", "growth_calendar_provider_accounts"):
        op.drop_table(table)
