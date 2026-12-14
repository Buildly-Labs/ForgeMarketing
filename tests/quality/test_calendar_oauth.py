from datetime import datetime, timedelta, timezone
import json
from urllib.parse import parse_qs, urlsplit

from flask import Flask

from dashboard.calendar_models import CalendarAuthorizationTransaction, CalendarProviderAccount
from dashboard.calendar_service import resolve_calendar_access_token
from dashboard.growth_models import Organization
from dashboard.models import db
from integrations.calendar.oauth import GoogleOAuthAuthorizationFlow, GoogleOAuthTokenManager
from integrations.secrets import EnvironmentSecretStore, SecretResolver, SecretStore


class MemorySecretStore(SecretStore):
    scheme = "memory"

    def __init__(self, values):
        self.values = dict(values)
        self.set_calls = []

    def get(self, reference):
        return self.values[reference]

    def set(self, reference, value):
        self.values[reference] = value
        self.set_calls.append((reference, value))

    def delete(self, reference):
        self.values.pop(reference, None)


def _app():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite:///:memory:", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    db.init_app(app)
    return app


def test_environment_secret_reference(monkeypatch):
    monkeypatch.setenv("TEST_CALENDAR_BUNDLE", "private-value")
    resolver = SecretResolver([EnvironmentSecretStore()])
    assert resolver.get("env://TEST_CALENDAR_BUNDLE") == "private-value"


def test_google_token_refresh_is_form_encoded_cached_and_rotates_in_secret_store():
    reference = "memory://google/calendar-owner"
    store = MemorySecretStore({reference: json.dumps({
        "client_id": "client-id", "client_secret": "client-secret",
        "refresh_token": "refresh-old",
    })})
    resolver = SecretResolver([store])
    current = [datetime(2026, 8, 14, 12, 0, tzinfo=timezone.utc)]
    calls = []
    def transport(url, body, headers, timeout):
        calls.append((url, body.decode(), headers, timeout))
        return {
            "access_token": "access-runtime-only", "expires_in": 3600,
            "token_type": "Bearer", "refresh_token": "refresh-new",
        }
    manager = GoogleOAuthTokenManager(
        resolver=resolver, transport=transport, now=lambda: current[0]
    )
    first = manager.access_token(reference)
    second = manager.access_token(reference)
    assert first is second
    assert len(calls) == 1
    assert calls[0][0] == "https://oauth2.googleapis.com/token"
    assert "grant_type=refresh_token" in calls[0][1]
    assert "refresh_token=refresh-old" in calls[0][1]
    assert calls[0][2]["Content-Type"] == "application/x-www-form-urlencoded"
    assert "access-runtime-only" not in store.values[reference]
    assert json.loads(store.values[reference])["refresh_token"] == "refresh-new"
    assert len(store.set_calls) == 1

    current[0] += timedelta(hours=2)
    manager.access_token(reference)
    assert len(calls) == 2


def test_database_account_stores_health_but_never_runtime_tokens():
    app = _app()
    with app.app_context():
        db.create_all()
        organization = Organization(slug="oauth-org", display_name="OAuth")
        db.session.add(organization)
        db.session.flush()
        reference = "memory://google/owner"
        account = CalendarProviderAccount(
            organization_id=organization.id, provider="google",
            account_email="owner@example.test", secret_ref=reference,
        )
        db.session.add(account)
        db.session.commit()
        store = MemorySecretStore({reference: json.dumps({
            "client_id": "client", "refresh_token": "refresh-private",
        })})
        manager = GoogleOAuthTokenManager(
            resolver=SecretResolver([store]),
            transport=lambda *_: {"access_token": "access-private", "expires_in": 900},
        )
        token = resolve_calendar_access_token(
            provider_account_id=account.id, token_manager=manager
        )
        assert token.value == "access-private"
        db.session.refresh(account)
        assert account.status == "connected"
        assert account.last_verified_at is not None
        serialized = json.dumps({
            "secret_ref": account.secret_ref, "settings": account.settings,
            "last_error": account.last_error,
        })
        assert "access-private" not in serialized
        assert "refresh-private" not in serialized


def test_oauth_failure_health_never_persists_exception_secret():
    app = _app()
    with app.app_context():
        db.create_all()
        organization = Organization(slug="oauth-error", display_name="OAuth Error")
        db.session.add(organization)
        db.session.flush()
        reference = "memory://google/error"
        account = CalendarProviderAccount(
            organization_id=organization.id, provider="google",
            account_email="error@example.test", secret_ref=reference,
        )
        db.session.add(account)
        db.session.commit()
        manager = GoogleOAuthTokenManager(
            resolver=SecretResolver([MemorySecretStore({reference: json.dumps({
                "client_id": "client", "refresh_token": "refresh-private",
            })})]),
            transport=lambda *_: (_ for _ in ()).throw(RuntimeError("leaked-secret-value")),
        )
        try:
            resolve_calendar_access_token(provider_account_id=account.id, token_manager=manager)
            assert False, "expected refresh failure"
        except RuntimeError:
            pass
        db.session.refresh(account)
        assert account.status == "error"
        assert "leaked-secret-value" not in account.last_error


def test_pkce_authorization_is_hashed_single_use_and_stores_tokens_only_in_secret_store():
    app = _app()
    with app.app_context():
        db.create_all()
        organization = Organization(slug="oauth-flow", display_name="OAuth Flow")
        db.session.add(organization)
        db.session.commit()
        client_ref = "memory://google/client"
        token_ref = "memory://google/account-token"
        verifier_ref = "memory://google/transaction-verifier"
        store = MemorySecretStore({client_ref: json.dumps({
            "client_id": "client-id", "client_secret": "client-secret",
        })})
        calls = []
        def transport(url, body, headers, timeout):
            calls.append((url, body.decode(), headers, timeout))
            return {"access_token": "access-private", "refresh_token": "refresh-private"}
        flow = GoogleOAuthAuthorizationFlow(
            resolver=SecretResolver([store]), transport=transport,
            now=lambda: datetime(2026, 8, 14, 12, 0, tzinfo=timezone.utc),
        )
        started = flow.begin(
            organization_id=organization.id, account_email="owner@example.test",
            client_config_ref=client_ref, token_secret_ref=token_ref,
            verifier_secret_ref=verifier_ref,
            redirect_uri="http://127.0.0.1:8000/api/calendar/oauth/callback",
        )
        query = parse_qs(urlsplit(started.authorization_url).query)
        state = query["state"][0]
        assert query["code_challenge_method"] == ["S256"]
        assert query["access_type"] == ["offline"]
        assert query["scope"] == [flow.discovery_scope]
        transaction = db.session.get(CalendarAuthorizationTransaction, started.transaction_id)
        assert transaction.state_hash != state
        verifier = store.values[verifier_ref]
        assert verifier not in transaction.state_hash

        account = flow.complete(
            transaction_id=started.transaction_id, state=state, code="authorization-code-private"
        )
        assert account.status == "connected"
        assert account.secret_ref == token_ref
        assert "grant_type=authorization_code" in calls[0][1]
        assert "code_verifier=" in calls[0][1]
        assert "authorization-code-private" in calls[0][1]
        bundle = json.loads(store.values[token_ref])
        assert bundle["refresh_token"] == "refresh-private"
        db.session.refresh(transaction)
        persisted = json.dumps({
            "state_hash": transaction.state_hash, "status": transaction.status,
            "error": transaction.error_code, "account": account.settings,
        })
        assert verifier_ref not in store.values
        for secret in (state, "authorization-code-private", "access-private", "refresh-private", verifier):
            assert secret not in persisted
        try:
            flow.complete(transaction_id=started.transaction_id, state=state, code="replay")
            assert False, "expected replay rejection"
        except Exception as exc:
            assert "already been used" in str(exc)


def test_pkce_state_mismatch_is_terminal_and_insecure_redirect_is_rejected():
    app = _app()
    with app.app_context():
        db.create_all()
        organization = Organization(slug="oauth-state", display_name="OAuth State")
        db.session.add(organization)
        db.session.commit()
        client_ref = "memory://google/client"
        store = MemorySecretStore({client_ref: json.dumps({"client_id": "client-id"})})
        flow = GoogleOAuthAuthorizationFlow(resolver=SecretResolver([store]))
        try:
            flow.begin(
                organization_id=organization.id, account_email="owner@example.test",
                client_config_ref=client_ref, token_secret_ref="memory://token",
                verifier_secret_ref="memory://verifier", redirect_uri="http://example.test/callback",
            )
            assert False, "expected redirect rejection"
        except ValueError as exc:
            assert "HTTPS" in str(exc)
        started = flow.begin(
            organization_id=organization.id, account_email="owner@example.test",
            client_config_ref=client_ref, token_secret_ref="memory://token",
            verifier_secret_ref="memory://verifier", redirect_uri="https://marketing.test/callback",
        )
        try:
            flow.complete(transaction_id=started.transaction_id, state="wrong-state", code="unused")
            assert False, "expected state rejection"
        except Exception as exc:
            assert "state validation" in str(exc)
        transaction = db.session.get(CalendarAuthorizationTransaction, started.transaction_id)
        assert transaction.status == "failed"
        assert transaction.error_code == "state_mismatch"
