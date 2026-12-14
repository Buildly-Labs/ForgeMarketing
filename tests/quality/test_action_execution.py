from datetime import datetime, timedelta

import pytest
from flask import Flask
from flask_login import LoginManager

from automation.action_execution import ActionExecutionError, start_weekly_content_action
from dashboard.action_models import ActionEvent, ActionItem
from dashboard.calendar_onboarding_api import calendar_onboarding_bp
from dashboard.growth_models import Organization, OrganizationBrand, OrganizationMembership, WorkReference
from dashboard.marketing_calendar_models import ContentIdea, MarketingCalendar
from dashboard.models import Brand, User, db
from dashboard import report_models  # noqa: F401 - registers report FK tables


def _app():
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY="test",
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    login = LoginManager(app)
    login.user_loader(lambda user_id: db.session.get(User, int(user_id)))
    app.register_blueprint(calendar_onboarding_bp)
    return app


def _login(client, user):
    with client.session_transaction() as session:
        session["_user_id"] = str(user.id)
        session["_fresh"] = True


def _records():
    brand = Brand(name="configured-brand", display_name="Configured Brand", is_active=True)
    organization = Organization(slug="configured-org", display_name="Configured Org")
    db.session.add_all([brand, organization])
    db.session.flush()
    db.session.add(OrganizationBrand(
        organization_id=organization.id, brand_id=brand.id
    ))
    campaign = MarketingCalendar(
        brand_name=brand.name, campaign_name="Autumn", campaign_slug="autumn",
        start_date=datetime.utcnow(), end_date=datetime.utcnow() + timedelta(days=30),
    )
    action = ActionItem(
        organization_id=organization.id, brand_id=brand.id,
        fingerprint="a" * 64, action_type="plan_weekly_content",
        title="Plan one useful article", description="Prepare an evidence-backed idea.",
        rationale="The approved context and site audit support this work.",
        status="ready", priority="medium", requires_approval=True,
        source_type="weekly_planning_bundle", source_id="weekly-content:1",
    )
    db.session.add_all([campaign, action])
    db.session.commit()
    return brand, organization, campaign, action


def test_ready_action_reuses_content_idea_workflow_and_is_idempotent():
    app = _app()
    with app.app_context():
        db.create_all()
        _, _, campaign, action = _records()

        idea, created = start_weekly_content_action(
            action_id=action.id, campaign_id=campaign.id
        )
        same_idea, created_again = start_weekly_content_action(
            action_id=action.id, campaign_id=campaign.id
        )

        assert created is True
        assert created_again is False
        assert same_idea.id == idea.id
        assert ContentIdea.query.count() == 1
        assert WorkReference.query.count() == 1
        assert ActionEvent.query.filter_by(
            event_type="started_existing_content_workflow"
        ).count() == 1
        assert db.session.get(ActionItem, action.id).status == "in_progress"
        assert db.session.get(ActionItem, action.id).action_path.endswith(
            f"idea_id={idea.id}"
        )


def test_unapproved_action_cannot_start_content_work():
    app = _app()
    with app.app_context():
        db.create_all()
        _, _, campaign, action = _records()
        action.status = "suggested"
        db.session.commit()

        with pytest.raises(ActionExecutionError, match="approved"):
            start_weekly_content_action(action_id=action.id, campaign_id=campaign.id)

        assert ContentIdea.query.count() == 0


def test_campaign_must_match_action_brand():
    app = _app()
    with app.app_context():
        db.create_all()
        _, _, _, action = _records()
        other = Brand(name="other", display_name="Other", is_active=True)
        db.session.add(other)
        db.session.flush()
        campaign = MarketingCalendar(
            brand_name=other.name, campaign_name="Other", campaign_slug="other",
            start_date=datetime.utcnow(), end_date=datetime.utcnow() + timedelta(days=2),
        )
        db.session.add(campaign)
        db.session.commit()

        with pytest.raises(ActionExecutionError, match="different brand"):
            start_weekly_content_action(action_id=action.id, campaign_id=campaign.id)


def test_owner_can_choose_campaign_and_start_existing_content_workflow():
    app = _app()
    with app.app_context():
        db.create_all()
        _, organization, campaign, action = _records()
        user = User(email="owner@example.test", password_hash="test")
        db.session.add(user)
        db.session.flush()
        db.session.add(OrganizationMembership(
            organization_id=organization.id, user_id=user.id, role="owner"
        ))
        db.session.commit()
        client = app.test_client()
        _login(client, user)

        campaigns = client.get(
            f"/api/growth/planning/actions/{action.id}/campaigns"
        )
        started = client.post(
            f"/api/growth/planning/actions/{action.id}/start-content",
            json={"campaign_id": campaign.id},
        )
        repeated = client.post(
            f"/api/growth/planning/actions/{action.id}/start-content",
            json={"campaign_id": campaign.id},
        )

        assert campaigns.status_code == 200
        assert campaigns.json["campaigns"] == [{
            "id": campaign.id, "name": "Autumn", "status": "draft",
            "start_date": campaign.start_date.isoformat(),
            "end_date": campaign.end_date.isoformat(),
        }]
        assert started.status_code == 200
        assert started.json["created"] is True
        assert started.json["publishing_writes"] == 0
        assert started.json["calendar_writes"] == 0
        assert repeated.status_code == 200
        assert repeated.json["created"] is False
