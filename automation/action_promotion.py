"""Conservatively promote audit findings into a small human action queue."""

from __future__ import annotations

from collections import Counter, defaultdict
from hashlib import sha256
import json
from typing import Optional

from dashboard.action_models import ActionEvent, ActionItem
from dashboard.growth_models import Site
from dashboard.models import db
from dashboard.report_models import GeneratedReport, SiteAuditFinding, SiteAuditRun


SEVERITY_WEIGHT = {"critical": 13, "high": 8, "medium": 3, "low": 1, "info": 0}
TERMINAL_STATUSES = {"completed", "dismissed"}


def _fingerprint(*, site_id: str, category: str) -> str:
    payload = json.dumps(
        {
            "action_type": "review_site_health",
            "site_id": site_id,
            "category": category.casefold().strip(),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def _priority(counts: Counter) -> str:
    if counts["critical"]:
        return "urgent"
    if counts["high"]:
        return "high"
    if counts["medium"] >= 3:
        return "medium"
    return "low"


def _candidate(category: str, findings: list[SiteAuditFinding]) -> dict:
    counts = Counter(item.severity for item in findings)
    page_count = len({item.page_id for item in findings if item.page_id})
    issue_names = sorted({item.issue for item in findings})
    automatable_count = sum(1 for item in findings if item.automatable)
    score = (
        sum(SEVERITY_WEIGHT.get(item.severity, 0) for item in findings)
        + min(page_count, 10)
        + min(automatable_count, 3)
    )
    headline = []
    for severity in ("critical", "high", "medium"):
        if counts[severity]:
            headline.append(f"{counts[severity]} {severity}")
    severity_text = ", ".join(headline) or f"{len(findings)} lower-priority"
    rationale = (
        f"Promoted because {category} has {severity_text} finding(s) across "
        f"{page_count or 'site-wide'} page(s). Related findings are grouped into "
        "one review task to avoid duplicate work."
    )
    description = (
        f"Review {len(findings)} {category} finding(s): "
        + "; ".join(issue_names[:6])
        + ("; and related findings." if len(issue_names) > 6 else ".")
    )
    return {
        "category": category,
        "findings": findings,
        "score": score,
        "priority": _priority(counts),
        "title": f"Review {category} findings for the site",
        "description": description,
        "rationale": rationale,
        "tags": ["site-audit", category.casefold().replace(" ", "-")],
        "counts": dict(counts),
    }


def promote_audit_findings(
    *,
    audit_run_id: str,
    max_actions: int = 3,
    assigned_user_id: Optional[int] = None,
) -> dict:
    """Promote the most useful categories without reopening terminal work."""

    if max_actions < 1 or max_actions > 10:
        raise ValueError("max_actions must be between 1 and 10")
    run = db.session.get(SiteAuditRun, audit_run_id)
    if not run:
        raise ValueError("Audit run was not found")
    site = db.session.get(Site, run.site_id)
    if not site or site.organization_id != run.organization_id:
        raise ValueError("Audit site scope is invalid")

    findings = SiteAuditFinding.query.filter(
        SiteAuditFinding.audit_run_id == run.id,
        SiteAuditFinding.status == "open",
        SiteAuditFinding.severity.in_(("critical", "high", "medium")),
    ).all()
    grouped: dict[str, list[SiteAuditFinding]] = defaultdict(list)
    for finding in findings:
        grouped[finding.category].append(finding)
    candidates = sorted(
        (_candidate(category, items) for category, items in grouped.items()),
        key=lambda item: (-item["score"], item["category"].casefold()),
    )[:max_actions]

    report = GeneratedReport.query.filter_by(
        audit_run_id=run.id, report_type="site-audit"
    ).first()
    created: list[ActionItem] = []
    updated: list[ActionItem] = []
    skipped: list[ActionItem] = []
    for candidate in candidates:
        fingerprint = _fingerprint(site_id=site.id, category=candidate["category"])
        action = ActionItem.query.filter_by(
            organization_id=run.organization_id, fingerprint=fingerprint
        ).first()
        if action and action.status in TERMINAL_STATUSES:
            skipped.append(action)
            continue

        values = {
            "brand_id": site.brand_id,
            "site_id": site.id,
            "action_type": "review_site_health",
            "title": candidate["title"],
            "description": candidate["description"],
            "rationale": candidate["rationale"],
            "priority": candidate["priority"],
            "requires_approval": True,
            "assigned_user_id": assigned_user_id,
            "source_type": "site_audit",
            "source_id": run.id,
            "report_id": report.id if report else None,
            "report_path": report.entrypoint if report else None,
            "tags": candidate["tags"],
        }
        if action is None:
            action = ActionItem(
                organization_id=run.organization_id,
                fingerprint=fingerprint,
                status="suggested",
                **values,
            )
            db.session.add(action)
            db.session.flush()
            created.append(action)
        else:
            changed = any(getattr(action, key) != value for key, value in values.items())
            for key, value in values.items():
                setattr(action, key, value)
            if changed:
                action.version += 1
            updated.append(action)

        event_key = f"audit-promotion:{run.id}:{fingerprint}"
        if not ActionEvent.query.filter_by(idempotency_key=event_key).first():
            db.session.add(ActionEvent(
                action_item_id=action.id,
                event_type="promoted_from_audit",
                actor_type="system",
                to_status=action.status,
                details={
                    "audit_run_id": run.id,
                    "category": candidate["category"],
                    "score": candidate["score"],
                    "finding_count": len(candidate["findings"]),
                    "severity_counts": candidate["counts"],
                },
                idempotency_key=event_key,
            ))
    db.session.commit()
    return {
        "created": created,
        "updated": updated,
        "skipped_terminal": skipped,
        "candidate_count": len(grouped),
        "promoted_count": len(created) + len(updated),
    }
