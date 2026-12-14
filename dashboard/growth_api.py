"""Tenant-scoped, read-only API for Focus, Yavin, and other task consumers."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import uuid

from flask import Blueprint, current_app, g, jsonify, redirect, request, send_file, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import and_, or_

from dashboard.action_api_service import ConsumerAuthError, authenticate_consumer
from dashboard.action_models import (
    ActionItem, ConsumerAuditLog, ConsumerCredential, ExternalConsumer,
)
from dashboard.models import db
from dashboard.report_models import GeneratedReport


growth_api_bp = Blueprint("growth_api", __name__, url_prefix="/api/v1")


def _error(message, status):
    return jsonify({"error": {"message": message, "request_id": getattr(g, "request_id", None)}}), status


def _encode_cursor(updated_at, row_id):
    raw = json.dumps({"t": updated_at.isoformat(), "id": row_id}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _decode_cursor(value):
    try:
        padded = value + "=" * (-len(value) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded).decode())
        return datetime.fromisoformat(data["t"]), str(data["id"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise ConsumerAuthError("Invalid cursor", 400)


def _authorize(scope):
    header = request.headers.get("Authorization", "")
    token = header[7:].strip() if header.lower().startswith("bearer ") else None
    consumer, credential = authenticate_consumer(token, scope)
    minute_ago = datetime.utcnow() - timedelta(minutes=1)
    count = ConsumerAuditLog.query.filter(
        ConsumerAuditLog.credential_id == credential.id,
        ConsumerAuditLog.created_at >= minute_ago,
    ).count()
    if count >= credential.rate_limit_per_minute:
        raise ConsumerAuthError("Rate limit exceeded", 429)
    g.consumer, g.credential = consumer, credential


def _report_signer():
    secret = current_app.config.get("GROWTH_REPORT_SIGNING_KEY")
    if not secret:
        raise ConsumerAuthError("Report link signing is not configured", 503)
    return URLSafeTimedSerializer(secret, salt="growth-report-browser-v1")


def _link_ttl() -> int:
    return max(60, min(int(current_app.config.get("GROWTH_REPORT_LINK_TTL", 600)), 3600))


def _authorize_report_browser(report_id: str):
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        _authorize("reports:read")
        return
    cookie_name = f"growth_report_{report_id}"
    signed = request.cookies.get(cookie_name)
    if not signed:
        raise ConsumerAuthError("Report browser access is required")
    try:
        payload = _report_signer().loads(signed, max_age=_link_ttl())
    except SignatureExpired as exc:
        raise ConsumerAuthError("Report browser access has expired") from exc
    except BadSignature as exc:
        raise ConsumerAuthError("Report browser access is invalid") from exc
    if payload.get("report_id") != report_id:
        raise ConsumerAuthError("Report browser access is invalid")
    credential = db.session.get(ConsumerCredential, payload.get("credential_id"))
    consumer = db.session.get(ExternalConsumer, payload.get("consumer_id"))
    now = datetime.utcnow()
    if (
        credential is None or consumer is None or not credential.active or not consumer.enabled
        or credential.consumer_id != consumer.id or "reports:read" not in (credential.scopes or [])
        or credential.revoked_at or (credential.expires_at and credential.expires_at <= now)
    ):
        raise ConsumerAuthError("Report browser access is no longer active")
    g.consumer, g.credential = consumer, credential


@growth_api_bp.before_request
def _prepare_request():
    g.request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex


@growth_api_bp.after_request
def _audit(response):
    credential = getattr(g, "credential", None)
    consumer = getattr(g, "consumer", None)
    if credential and consumer:
        credential.last_used_at = datetime.utcnow()
        db.session.add(ConsumerAuditLog(
            consumer_id=consumer.id, credential_id=credential.id,
            method=request.method, path=request.path,
            status_code=response.status_code, request_id=g.request_id,
        ))
        db.session.commit()
    response.headers["X-Request-ID"] = g.request_id
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _action_json(item):
    report_url = (
        url_for("growth_api.get_report_content", report_id=item.report_id, _external=True)
        if item.report_id else item.report_path
    )
    return {
        "id": item.id, "version": item.version, "type": item.action_type,
        "title": item.title, "description": item.description,
        "rationale": item.rationale, "status": item.status,
        "priority": item.priority, "due_at": item.due_at.isoformat() if item.due_at else None,
        "requires_approval": item.requires_approval, "brand_id": item.brand_id,
        "site_id": item.site_id, "source": {"type": item.source_type, "id": item.source_id},
        "links": {
            "report": report_url,
            "report_id": item.report_id,
            "report_access_endpoint": (
                url_for("growth_api.create_report_access_link", report_id=item.report_id, _external=True)
                if item.report_id else None
            ),
            "action": item.action_path,
        },
        "tags": item.tags or [], "updated_at": item.updated_at.isoformat(),
    }


@growth_api_bp.get("/action-items")
def list_action_items():
    try:
        _authorize("actions:read")
        limit = max(1, min(int(request.args.get("limit", 50)), 100))
        query = ActionItem.query.filter_by(organization_id=g.consumer.organization_id)
        if request.args.get("status"):
            query = query.filter(ActionItem.status == request.args["status"])
        if request.args.get("cursor"):
            stamp, row_id = _decode_cursor(request.args["cursor"])
            query = query.filter(or_(ActionItem.updated_at > stamp, and_(ActionItem.updated_at == stamp, ActionItem.id > row_id)))
        rows = query.order_by(ActionItem.updated_at, ActionItem.id).limit(limit + 1).all()
        visible = rows[:limit]
        next_cursor = _encode_cursor(visible[-1].updated_at, visible[-1].id) if len(rows) > limit else None
        checkpoint_cursor = _encode_cursor(visible[-1].updated_at, visible[-1].id) if visible else request.args.get("cursor")
        return jsonify({
            "items": [_action_json(row) for row in visible],
            "next_cursor": next_cursor,
            "checkpoint_cursor": checkpoint_cursor,
        })
    except (ConsumerAuthError, ValueError) as exc:
        return _error(str(exc), getattr(exc, "status_code", 400))


@growth_api_bp.get("/action-items/<item_id>")
def get_action_item(item_id):
    try:
        _authorize("actions:read")
        item = ActionItem.query.filter_by(id=item_id, organization_id=g.consumer.organization_id).one_or_none()
        if item is None:
            return _error("Action item not found", 404)
        etag = f'W/"{item.id}-{item.version}"'
        if request.headers.get("If-None-Match") == etag:
            return "", 304, {"ETag": etag}
        response = jsonify(_action_json(item))
        response.headers["ETag"] = etag
        return response
    except ConsumerAuthError as exc:
        return _error(str(exc), exc.status_code)


def _report_json(item):
    return {
        "id": item.id, "site_id": item.site_id, "type": item.report_type,
        "status": item.status, "private": item.private,
        "entrypoint": item.entrypoint, "manifest_hash": item.manifest_hash,
        "delivery_url": url_for("growth_api.get_report_content", report_id=item.id, _external=True),
        "generated_at": item.generated_at.isoformat(),
        "expires_at": item.expires_at.isoformat() if item.expires_at else None,
        "metadata": item.metadata_json or {},
    }


@growth_api_bp.get("/reports")
def list_reports():
    try:
        _authorize("reports:read")
        limit = max(1, min(int(request.args.get("limit", 50)), 100))
        query = GeneratedReport.query.filter_by(organization_id=g.consumer.organization_id)
        if request.args.get("cursor"):
            stamp, row_id = _decode_cursor(request.args["cursor"])
            query = query.filter(or_(GeneratedReport.generated_at > stamp, and_(GeneratedReport.generated_at == stamp, GeneratedReport.id > row_id)))
        rows = query.order_by(GeneratedReport.generated_at, GeneratedReport.id).limit(limit + 1).all()
        visible = rows[:limit]
        next_cursor = _encode_cursor(visible[-1].generated_at, visible[-1].id) if len(rows) > limit else None
        checkpoint_cursor = _encode_cursor(visible[-1].generated_at, visible[-1].id) if visible else request.args.get("cursor")
        return jsonify({
            "items": [_report_json(row) for row in visible],
            "next_cursor": next_cursor,
            "checkpoint_cursor": checkpoint_cursor,
        })
    except (ConsumerAuthError, ValueError) as exc:
        return _error(str(exc), getattr(exc, "status_code", 400))


@growth_api_bp.get("/reports/<report_id>")
def get_report(report_id):
    try:
        _authorize("reports:read")
        item = GeneratedReport.query.filter_by(id=report_id, organization_id=g.consumer.organization_id).one_or_none()
        return _error("Report not found", 404) if item is None else jsonify(_report_json(item))
    except ConsumerAuthError as exc:
        return _error(str(exc), exc.status_code)


@growth_api_bp.post("/reports/<report_id>/access-link")
def create_report_access_link(report_id):
    try:
        _authorize("reports:read")
        report = GeneratedReport.query.filter_by(
            id=report_id, organization_id=g.consumer.organization_id, private=True
        ).one_or_none()
        if report is None:
            return _error("Report not found", 404)
        signed = _report_signer().dumps({
            "report_id": report.id,
            "consumer_id": g.consumer.id,
            "credential_id": g.credential.id,
        })
        return jsonify({
            "access_url": url_for("growth_api.exchange_report_access", signed=signed, _external=True),
            "expires_in": _link_ttl(),
        })
    except ConsumerAuthError as exc:
        return _error(str(exc), exc.status_code)


@growth_api_bp.get("/report-access/<signed>")
def exchange_report_access(signed):
    try:
        try:
            payload = _report_signer().loads(signed, max_age=_link_ttl())
        except SignatureExpired as exc:
            raise ConsumerAuthError("Report access link has expired") from exc
        except BadSignature as exc:
            raise ConsumerAuthError("Report access link is invalid") from exc
        report_id = str(payload.get("report_id", ""))
        credential = db.session.get(ConsumerCredential, payload.get("credential_id"))
        consumer = db.session.get(ExternalConsumer, payload.get("consumer_id"))
        report = db.session.get(GeneratedReport, report_id)
        now = datetime.utcnow()
        if (
            not report or not report.private or not credential or not consumer
            or report.organization_id != consumer.organization_id
            or credential.consumer_id != consumer.id or not credential.active or not consumer.enabled
            or "reports:read" not in (credential.scopes or []) or credential.revoked_at
            or (credential.expires_at and credential.expires_at <= now)
        ):
            raise ConsumerAuthError("Report access link is no longer active")
        g.consumer, g.credential = consumer, credential
        response = redirect(url_for("growth_api.get_report_content", report_id=report_id))
        response.set_cookie(
            f"growth_report_{report_id}", signed, max_age=_link_ttl(),
            httponly=True, secure=current_app.config.get("GROWTH_REPORT_SECURE_COOKIE", True),
            samesite="Lax", path=f"/api/v1/reports/{report_id}/content/",
        )
        return response
    except ConsumerAuthError as exc:
        return _error(str(exc), exc.status_code)


def _report_roots() -> list[Path]:
    configured = current_app.config.get("GROWTH_REPORT_ROOTS") or []
    if isinstance(configured, str):
        configured = [part for part in configured.split(":") if part]
    return [Path(value).expanduser().resolve() for value in configured]


def _resolve_report_file(report: GeneratedReport, relative_path: str) -> Path | None:
    if report.storage_adapter != "filesystem" or not _report_roots():
        return None
    safe_relative = Path(relative_path)
    if safe_relative.is_absolute() or ".." in safe_relative.parts:
        return None
    for root in _report_roots():
        bundle = (root / report.storage_key).resolve()
        try:
            bundle.relative_to(root)
        except ValueError:
            continue
        manifest_path = bundle / "manifest.json"
        if not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        expected_hash = (manifest.get("files") or {}).get(safe_relative.as_posix())
        candidate = (bundle / safe_relative).resolve()
        try:
            candidate.relative_to(bundle)
        except ValueError:
            continue
        if not expected_hash or not candidate.is_file():
            continue
        if sha256(candidate.read_bytes()).hexdigest() != expected_hash:
            return None
        return candidate
    return None


@growth_api_bp.get("/reports/<report_id>/content/")
@growth_api_bp.get("/reports/<report_id>/content/<path:relative_path>")
def get_report_content(report_id, relative_path="index.html"):
    try:
        _authorize_report_browser(report_id)
        report = GeneratedReport.query.filter_by(
            id=report_id, organization_id=g.consumer.organization_id
        ).one_or_none()
        if report is None or not report.private:
            return _error("Report not found", 404)
        path = _resolve_report_file(report, relative_path)
        if path is None:
            return _error("Report file is unavailable", 404)
        response = send_file(path, conditional=True)
        response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'"
        return response
    except ConsumerAuthError as exc:
        return _error(str(exc), exc.status_code)
