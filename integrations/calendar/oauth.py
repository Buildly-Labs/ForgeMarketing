"""Google OAuth refresh lifecycle backed by opaque secret references."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import base64
from hashlib import sha256
import hmac
import json
import secrets
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from integrations.secrets import SecretResolver
from dashboard.calendar_models import (
    CalendarAuthorizationTransaction, CalendarProviderAccount,
)
from dashboard.models import db


TokenTransport = Callable[[str, bytes, dict[str, str], float], dict[str, Any]]


class OAuthTokenError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class AccessToken:
    value: str
    expires_at: datetime
    token_type: str = "Bearer"


def _post_form(url: str, body: bytes, headers: dict[str, str], timeout: float) -> dict[str, Any]:
    request = Request(url, data=body, headers=headers, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise OAuthTokenError(
            f"Google OAuth returned HTTP {exc.code}",
            retryable=exc.code == 429 or exc.code >= 500,
        ) from exc
    except URLError as exc:
        raise OAuthTokenError(f"Google OAuth is unavailable: {exc.reason}", retryable=True) from exc


class GoogleOAuthTokenManager:
    token_endpoint = "https://oauth2.googleapis.com/token"

    def __init__(
        self, *, resolver: SecretResolver, transport: TokenTransport = _post_form,
        timeout_seconds: float = 15, now: Callable[[], datetime] | None = None,
    ):
        self.resolver = resolver
        self.transport = transport
        self.timeout_seconds = timeout_seconds
        self.now = now or (lambda: datetime.now(timezone.utc))
        self._cache: dict[str, AccessToken] = {}

    def access_token(self, secret_ref: str) -> AccessToken:
        cached = self._cache.get(secret_ref)
        if cached and cached.expires_at > self.now() + timedelta(seconds=60):
            return cached
        try:
            bundle = json.loads(self.resolver.get(secret_ref))
        except (json.JSONDecodeError, TypeError) as exc:
            raise OAuthTokenError("OAuth secret bundle is invalid") from exc
        required = ("client_id", "refresh_token")
        if any(not bundle.get(field) for field in required):
            raise OAuthTokenError("OAuth secret bundle is missing required fields")
        form = {
            "client_id": bundle["client_id"],
            "refresh_token": bundle["refresh_token"],
            "grant_type": "refresh_token",
        }
        if bundle.get("client_secret"):
            form["client_secret"] = bundle["client_secret"]
        payload = self.transport(
            self.token_endpoint, urlencode(form).encode("utf-8"),
            {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            self.timeout_seconds,
        )
        if not payload.get("access_token"):
            raise OAuthTokenError("Google OAuth response is missing an access token")
        token = AccessToken(
            value=str(payload["access_token"]),
            expires_at=self.now() + timedelta(seconds=max(1, int(payload.get("expires_in", 3600)))),
            token_type=str(payload.get("token_type", "Bearer")),
        )
        self._cache[secret_ref] = token
        if payload.get("refresh_token") and payload["refresh_token"] != bundle["refresh_token"]:
            bundle["refresh_token"] = payload["refresh_token"]
            self.resolver.set(secret_ref, json.dumps(bundle, sort_keys=True))
        return token

    def clear(self, secret_ref: str) -> None:
        self._cache.pop(secret_ref, None)


@dataclass(frozen=True)
class AuthorizationStart:
    transaction_id: str
    authorization_url: str
    expires_at: datetime


class GoogleOAuthAuthorizationFlow:
    authorization_endpoint = "https://accounts.google.com/o/oauth2/v2/auth"
    token_endpoint = "https://oauth2.googleapis.com/token"
    discovery_scope = "https://www.googleapis.com/auth/calendar.calendarlist.readonly"

    def __init__(
        self, *, resolver: SecretResolver, transport: TokenTransport = _post_form,
        timeout_seconds: float = 15, now: Callable[[], datetime] | None = None,
        transaction_ttl_minutes: int = 10,
    ):
        self.resolver = resolver
        self.transport = transport
        self.timeout_seconds = timeout_seconds
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.transaction_ttl_minutes = max(2, min(transaction_ttl_minutes, 30))

    @staticmethod
    def _client_config(resolver: SecretResolver, reference: str) -> dict[str, Any]:
        try:
            config = json.loads(resolver.get(reference))
        except (json.JSONDecodeError, TypeError) as exc:
            raise OAuthTokenError("OAuth client configuration is invalid") from exc
        if not config.get("client_id"):
            raise OAuthTokenError("OAuth client configuration is missing client_id")
        return config

    @staticmethod
    def _valid_redirect_uri(value: str) -> bool:
        parsed = urlsplit(value)
        return parsed.scheme == "https" or (
            parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
        )

    def begin(
        self, *, organization_id: str, account_email: str,
        client_config_ref: str, token_secret_ref: str, verifier_secret_ref: str,
        redirect_uri: str, user_id: int | None = None,
    ) -> AuthorizationStart:
        if not self._valid_redirect_uri(redirect_uri):
            raise ValueError("OAuth redirect URI must use HTTPS or a loopback HTTP host")
        client = self._client_config(self.resolver, client_config_ref)
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        self.resolver.set(verifier_secret_ref, verifier)
        now = self.now()
        expires_at = now + timedelta(minutes=self.transaction_ttl_minutes)
        transaction = CalendarAuthorizationTransaction(
            organization_id=organization_id, user_id=user_id, provider="google",
            account_email=account_email, state_hash=sha256(state.encode()).hexdigest(),
            client_config_ref=client_config_ref, token_secret_ref=token_secret_ref,
            verifier_secret_ref=verifier_secret_ref, redirect_uri=redirect_uri,
            scopes=[self.discovery_scope], expires_at=expires_at.replace(tzinfo=None),
        )
        db.session.add(transaction)
        db.session.commit()
        query = urlencode({
            "client_id": client["client_id"], "redirect_uri": redirect_uri,
            "response_type": "code", "scope": self.discovery_scope,
            "access_type": "offline", "include_granted_scopes": "true",
            "prompt": "consent", "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256",
        })
        return AuthorizationStart(
            transaction_id=transaction.id,
            authorization_url=f"{self.authorization_endpoint}?{query}",
            expires_at=expires_at,
        )

    def complete(
        self, *, state: str, code: str, transaction_id: str | None = None
    ) -> CalendarProviderAccount:
        state_hash = sha256(state.encode()).hexdigest()
        transaction = (
            db.session.get(CalendarAuthorizationTransaction, transaction_id)
            if transaction_id else
            CalendarAuthorizationTransaction.query.filter_by(state_hash=state_hash).one_or_none()
        )
        if transaction is None or transaction.provider != "google":
            raise OAuthTokenError("OAuth transaction was not found")
        if transaction.status != "pending":
            raise OAuthTokenError("OAuth transaction has already been used")
        now = self.now()
        if transaction.expires_at <= now.replace(tzinfo=None):
            transaction.status = "expired"
            transaction.error_code = "expired"
            db.session.commit()
            self.resolver.delete(transaction.verifier_secret_ref)
            raise OAuthTokenError("OAuth transaction has expired")
        if not hmac.compare_digest(transaction.state_hash, state_hash):
            transaction.status = "failed"
            transaction.error_code = "state_mismatch"
            db.session.commit()
            self.resolver.delete(transaction.verifier_secret_ref)
            raise OAuthTokenError("OAuth state validation failed")
        client = self._client_config(self.resolver, transaction.client_config_ref)
        verifier = self.resolver.get(transaction.verifier_secret_ref)
        form = {
            "client_id": client["client_id"], "code": code,
            "code_verifier": verifier, "redirect_uri": transaction.redirect_uri,
            "grant_type": "authorization_code",
        }
        if client.get("client_secret"):
            form["client_secret"] = client["client_secret"]
        try:
            payload = self.transport(
                self.token_endpoint, urlencode(form).encode(),
                {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
                self.timeout_seconds,
            )
            if not payload.get("refresh_token") or not payload.get("access_token"):
                raise OAuthTokenError("OAuth response is missing required tokens")
            self.resolver.delete(transaction.verifier_secret_ref)
            self.resolver.set(transaction.token_secret_ref, json.dumps({
                "client_id": client["client_id"],
                "client_secret": client.get("client_secret"),
                "refresh_token": payload["refresh_token"],
            }, sort_keys=True))
        except Exception:
            transaction.status = "failed"
            transaction.error_code = "token_exchange_failed"
            db.session.commit()
            try:
                self.resolver.delete(transaction.verifier_secret_ref)
            except Exception:
                pass
            raise
        account = CalendarProviderAccount.query.filter_by(
            organization_id=transaction.organization_id, provider="google",
            account_email=transaction.account_email,
        ).one_or_none()
        if account is None:
            account = CalendarProviderAccount(
                organization_id=transaction.organization_id,
                user_id=transaction.user_id, provider="google",
                account_email=transaction.account_email,
                secret_ref=transaction.token_secret_ref,
            )
            db.session.add(account)
        account.secret_ref = transaction.token_secret_ref
        account.enabled = True
        account.status = "connected"
        account.last_verified_at = now.replace(tzinfo=None)
        account.last_error = None
        transaction.status = "completed"
        transaction.completed_at = now.replace(tzinfo=None)
        db.session.commit()
        return account
