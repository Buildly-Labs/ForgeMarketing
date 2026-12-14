import json
from urllib.parse import parse_qs, urlsplit

from flask import Flask
from flask_login import LoginManager

from dashboard.action_models import ActionItem
from dashboard.calendar_models import CalendarProviderAccount, CalendarWorkProposal, SelectedCalendar
from dashboard.calendar_onboarding_api import calendar_onboarding_bp
from dashboard.growth_models import MarketingContextVersion, Organization, OrganizationBrand, OrganizationMembership
from dashboard.models import Brand, User, db
from integrations.secrets import SecretResolver, SecretStore


class MemoryStore(SecretStore):
    scheme = "memory"

    def __init__(self):
        self.values = {}

    def get(self, reference):
        return self.values[reference]

    def set(self, reference, value):
        self.values[reference] = value

    def delete(self, reference):
        self.values.pop(reference, None)


def _app(store):
    app = Flask(__name__, template_folder="../../dashboard/templates")
    app.config.update(
        SECRET_KEY="test", SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        CALENDAR_SECRET_RESOLVER_FACTORY=lambda: SecretResolver([store]),
        GOOGLE_CALENDAR_CLIENT_CONFIG_REF="memory://google/client",
        GOOGLE_CALENDAR_REDIRECT_URI="https://marketing.test/api/growth/calendar/oauth/callback",
        GOOGLE_CALENDAR_TOKEN_REF_PREFIX="memory://google-token",
        GOOGLE_CALENDAR_VERIFIER_REF_PREFIX="memory://google-verifier",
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


def test_authenticated_onboarding_begin_callback_discover_and_explicit_select():
    store = MemoryStore()
    store.values["memory://google/client"] = json.dumps({
        "client_id": "client-id", "client_secret": "client-secret",
    })
    app = _app(store)
    oauth_calls = []
    def oauth_transport(url, body, headers, timeout):
        form = body.decode()
        oauth_calls.append(form)
        if "grant_type=authorization_code" in form:
            return {"access_token": "initial-access", "refresh_token": "refresh-secret"}
        return {"access_token": "discovery-access", "expires_in": 3600}
    discovery_calls = []
    app.config["CALENDAR_OAUTH_TRANSPORT"] = oauth_transport
    app.config["CALENDAR_DISCOVERY_TRANSPORT"] = lambda url, headers, timeout: (
        discovery_calls.append((url, headers, timeout)) or {"items": [{
            "id": "marketing-calendar-id", "summary": "Marketing",
            "timeZone": "America/Los_Angeles", "accessRole": "owner",
        }]}
    )
    event_calls = []
    app.config["CALENDAR_EVENT_TRANSPORT"] = lambda url, headers, timeout: (
        event_calls.append((url, headers, timeout)) or {"items": [{
            "id": "review-event", "summary": "Weekly review",
            "start": {"dateTime": "2026-08-17T09:00:00-07:00"},
            "end": {"dateTime": "2026-08-17T09:30:00-07:00"},
            "status": "confirmed",
        }]}
    )
    with app.app_context():
        db.create_all()
        user = User(email="owner@example.test", password_hash="test", display_name="Owner")
        organization = Organization(slug="onboarding", display_name="Onboarding")
        brand = Brand(name="example", display_name="Example")
        db.session.add_all([user, organization, brand])
        db.session.flush()
        db.session.add_all([
            OrganizationMembership(organization_id=organization.id, user_id=user.id, role="owner"),
            OrganizationBrand(organization_id=organization.id, brand_id=brand.id),
        ])
        db.session.add(ActionItem(
            organization_id=organization.id,
            fingerprint="a" * 64, action_type="review",
            title="Review monthly content plan", description="Review the plan.",
            rationale="Human approval is required.", priority="high",
            status="ready",
            source_type="forge-marketing", source_id="review-one",
        ))
        db.session.commit()
        client = app.test_client()
        _login(client, user)
        organizations = client.get("/api/growth/organizations")
        assert organizations.status_code == 200
        assert organizations.json["organizations"][0]["display_name"] == "Onboarding"
        saved_context = client.put(
            f"/api/growth/marketing-contexts/{brand.id}",
            json={"organization_id": organization.id, "context": {
                "brand": "Example", "products": ["Platform"], "services": [],
                "audiences": ["Owners"], "locations": [], "differentiators": [],
                "competitors": [], "topics": ["Useful systems"],
                "brand_voice": ["Clear"], "prohibited_claims": [],
                "goals": ["Help customers"], "website_summary": "Useful platform.",
            }},
        )
        assert saved_context.status_code == 200
        assert saved_context.json["marketing_context"]["status"] == "review"
        approved_context = client.post(
            f"/api/growth/marketing-contexts/{brand.id}/approve",
            json={"organization_id": organization.id},
        )
        assert approved_context.status_code == 200
        assert approved_context.json["marketing_context"]["status"] == "approved"
        assert MarketingContextVersion.query.count() == 1
        begun = client.post("/api/growth/calendar/oauth/begin", json={
            "organization_id": organization.id, "account_email": "owner@example.test",
        })
        assert begun.status_code == 200
        state = parse_qs(urlsplit(begun.json["authorization_url"]).query)["state"][0]
        callback = client.get(
            "/api/growth/calendar/oauth/callback",
            query_string={"state": state, "code": "private-code"},
        )
        assert callback.status_code == 302
        callback_query = parse_qs(urlsplit(callback.headers["Location"]).query)
        account_id = callback_query["account_id"][0]
        account = db.session.get(CalendarProviderAccount, account_id)
        assert account.status == "connected"
        assert "private-code" not in json.dumps(account.settings)

        preview = client.get(f"/api/growth/calendar/accounts/{account_id}/discover")
        assert preview.status_code == 200
        assert preview.json["calendars"][0]["display_name"] == "Marketing"
        assert SelectedCalendar.query.count() == 0
        selected = client.post(
            f"/api/growth/calendar/accounts/{account_id}/select",
            json={"external_id": "marketing-calendar-id"},
        )
        assert selected.status_code == 200
        assert selected.json["calendar"]["display_name"] == "Marketing"
        assert SelectedCalendar.query.count() == 1
        selected_id = selected.json["calendar"]["id"]
        selected_list = client.get(
            "/api/growth/calendar/selected", query_string={"organization_id": organization.id}
        )
        assert selected_list.status_code == 200
        assert selected_list.json["calendars"][0]["id"] == selected_id
        event_preview = client.get(
            f"/api/growth/calendar/selected/{selected_id}/events-preview",
            query_string={
                "from": "2026-08-17T00:00:00Z", "to": "2026-08-31T00:00:00Z",
            },
        )
        assert event_preview.status_code == 200
        assert event_preview.json["events"][0]["summary"] == "Weekly review"
        assert event_preview.json["availability"]["busy_event_count"] == 1
        assert "does not schedule" in event_preview.json["availability"]["note"]
        proposals = client.post(
            "/api/growth/calendar/proposals/preview",
            json={"organization_id": organization.id},
        )
        assert proposals.status_code == 200
        assert proposals.json["calendar_writes"] == 0
        assert proposals.json["proposals"][0]["title"] == "Review monthly content plan"
        assert proposals.json["proposals"][0]["status"] == "proposed"
        proposal_id = proposals.json["proposals"][0]["id"]
        repeated = client.post(
            "/api/growth/calendar/proposals/preview",
            json={"organization_id": organization.id},
        )
        assert repeated.status_code == 200
        assert repeated.json["proposals"][0]["id"] == proposal_id
        assert CalendarWorkProposal.query.count() == 1
        approved = client.post(
            f"/api/growth/calendar/proposals/{proposal_id}/decision",
            json={"decision": "approved"},
        )
        assert approved.status_code == 200
        assert approved.json["proposal"]["status"] == "approved"
        assert approved.json["calendar_writes"] == 0
        assert CalendarWorkProposal.query.count() == 1
        assert len(event_calls) == 3
        assert len(discovery_calls) == 2
        assert all("Bearer discovery-access" == call[1]["Authorization"] for call in discovery_calls)


def test_onboarding_rejects_user_outside_organization():
    store = MemoryStore()
    store.values["memory://google/client"] = json.dumps({"client_id": "client-id"})
    app = _app(store)
    with app.app_context():
        db.create_all()
        user = User(email="member@example.test", password_hash="test", display_name="Member")
        organization = Organization(slug="private-org", display_name="Private")
        db.session.add_all([user, organization])
        db.session.commit()
        client = app.test_client()
        _login(client, user)
        response = client.post("/api/growth/calendar/oauth/begin", json={
            "organization_id": organization.id, "account_email": "member@example.test",
        })
        assert response.status_code == 403
