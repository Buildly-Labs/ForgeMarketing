"""Authentication and serialization helpers for external action consumers."""

from __future__ import annotations

from datetime import datetime
import hashlib
import hmac
import secrets

from dashboard.action_models import ConsumerCredential, ExternalConsumer
from dashboard.models import db


class ConsumerAuthError(Exception):
    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.status_code = status_code


def issue_consumer_token(
    *, organization_id: str, name: str, consumer_type: str, scopes: list[str],
    base_url: str | None = None, rate_limit_per_minute: int = 60,
) -> tuple[ExternalConsumer, ConsumerCredential, str]:
    """Create a consumer and return its raw token exactly once."""
    consumer = ExternalConsumer.query.filter_by(
        organization_id=organization_id, name=name
    ).one_or_none()
    if consumer is None:
        consumer = ExternalConsumer(
            organization_id=organization_id, name=name,
            consumer_type=consumer_type, base_url=base_url,
        )
        db.session.add(consumer)
        db.session.flush()

    prefix = secrets.token_hex(6)
    raw_token = f"fm_{prefix}_{secrets.token_urlsafe(32)}"
    credential = ConsumerCredential(
        consumer_id=consumer.id,
        token_prefix=prefix,
        token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
        scopes=sorted(set(scopes)),
        rate_limit_per_minute=max(1, min(rate_limit_per_minute, 10_000)),
    )
    db.session.add(credential)
    db.session.commit()
    return consumer, credential, raw_token


def authenticate_consumer(raw_token: str | None, required_scope: str):
    if not raw_token or not raw_token.startswith("fm_"):
        raise ConsumerAuthError("A valid bearer token is required")
    parts = raw_token.split("_", 2)
    if len(parts) != 3:
        raise ConsumerAuthError("A valid bearer token is required")
    credential = ConsumerCredential.query.filter_by(
        token_prefix=parts[1], active=True
    ).one_or_none()
    if credential is None or not hmac.compare_digest(
        credential.token_hash, hashlib.sha256(raw_token.encode()).hexdigest()
    ):
        raise ConsumerAuthError("A valid bearer token is required")
    now = datetime.utcnow()
    if credential.revoked_at or (credential.expires_at and credential.expires_at <= now):
        raise ConsumerAuthError("Credential is no longer active")
    consumer = db.session.get(ExternalConsumer, credential.consumer_id)
    if consumer is None or not consumer.enabled:
        raise ConsumerAuthError("Consumer is disabled", 403)
    if required_scope not in (credential.scopes or []):
        raise ConsumerAuthError(f"Missing required scope: {required_scope}", 403)
    return consumer, credential


def list_consumer_credentials(*, organization_id: str) -> list[dict]:
    """Return non-secret credential metadata for one organization."""
    rows = (
        db.session.query(ConsumerCredential, ExternalConsumer)
        .join(ExternalConsumer, ExternalConsumer.id == ConsumerCredential.consumer_id)
        .filter(ExternalConsumer.organization_id == organization_id)
        .order_by(ExternalConsumer.name, ConsumerCredential.created_at.desc())
        .all()
    )
    return [{
        "credential_id": credential.id,
        "consumer_id": consumer.id,
        "consumer_name": consumer.name,
        "consumer_type": consumer.consumer_type,
        "token_prefix": credential.token_prefix,
        "scopes": credential.scopes or [],
        "active": credential.active and credential.revoked_at is None,
        "created_at": credential.created_at.isoformat(),
        "last_used_at": credential.last_used_at.isoformat() if credential.last_used_at else None,
        "expires_at": credential.expires_at.isoformat() if credential.expires_at else None,
        "revoked_at": credential.revoked_at.isoformat() if credential.revoked_at else None,
        "rate_limit_per_minute": credential.rate_limit_per_minute,
    } for credential, consumer in rows]


def revoke_consumer_credential(*, organization_id: str, token_prefix: str) -> bool:
    """Revoke a credential only when its consumer belongs to the organization."""
    row = (
        db.session.query(ConsumerCredential)
        .join(ExternalConsumer, ExternalConsumer.id == ConsumerCredential.consumer_id)
        .filter(
            ExternalConsumer.organization_id == organization_id,
            ConsumerCredential.token_prefix == token_prefix,
        )
        .one_or_none()
    )
    if row is None:
        return False
    row.active = False
    row.revoked_at = datetime.utcnow()
    db.session.commit()
    return True
