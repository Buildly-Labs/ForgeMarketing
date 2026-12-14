"""Persist site audits and generate deterministic, linked HTML report bundles."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
from typing import Iterable

from automation.site_manifest import AuditFinding, SiteManifest
from dashboard.growth_models import Organization, Site
from dashboard.models import db
from dashboard.report_models import GeneratedReport, SiteAuditFinding, SiteAuditRun


SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _hash(value) -> str:
    return sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _manifest_hash(manifest: SiteManifest) -> str:
    payload = manifest.to_dict()
    payload.pop("generated_at", None)
    return _hash(payload)


def _finding_fingerprint(finding: AuditFinding) -> str:
    return _hash({
        "category": finding.category,
        "issue": finding.issue,
        "page_id": finding.page_id,
        "evidence": finding.evidence,
        "recommended_action": finding.recommended_action,
    })


def persist_audit(
    *,
    organization_id: str,
    site_id: str,
    manifest: SiteManifest,
    findings: Iterable[AuditFinding],
) -> tuple[SiteAuditRun, bool]:
    """Persist one logical site state once, even if exported more than once."""

    organization = db.session.get(Organization, organization_id)
    site = db.session.get(Site, site_id)
    if not organization or not site or site.organization_id != organization_id:
        raise ValueError("Site does not belong to the organization")

    digest = _manifest_hash(manifest)
    existing = SiteAuditRun.query.filter_by(
        organization_id=organization_id,
        site_id=site_id,
        manifest_hash=digest,
    ).first()
    if existing:
        return existing, False

    ordered = sorted(
        findings,
        key=lambda item: (
            SEVERITY_ORDER.get(item.severity, 99),
            item.category.casefold(),
            item.issue.casefold(),
            item.page_id or "",
        ),
    )
    severity_counts = Counter(item.severity for item in ordered)
    category_counts = Counter(item.category for item in ordered)
    run = SiteAuditRun(
        organization_id=organization_id,
        site_id=site_id,
        contract_version=manifest.contract_version,
        manifest_hash=digest,
        source_generated_at=manifest.generated_at,
        page_count=len(manifest.pages),
        finding_count=len(ordered),
        summary={
            "severity_counts": dict(sorted(severity_counts.items())),
            "category_counts": dict(sorted(category_counts.items())),
        },
    )
    db.session.add(run)
    db.session.flush()
    for finding in ordered:
        db.session.add(SiteAuditFinding(
            audit_run_id=run.id,
            fingerprint=_finding_fingerprint(finding),
            category=finding.category,
            issue=finding.issue,
            severity=finding.severity,
            page_id=finding.page_id,
            evidence=dict(finding.evidence),
            recommended_action=finding.recommended_action,
            estimated_effort=finding.estimated_effort,
            automatable=finding.automatable,
        ))
    db.session.commit()
    return run, True


def _safe_segment(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9._-]+", value):
        raise ValueError("Report path identifiers contain unsupported characters")
    return value


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    return slug or "other"


def _layout(title: str, body: str, *, relative_root: str = "") -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>{escape(title)}</title>
<link rel="stylesheet" href="{relative_root}assets/report.css"></head>
<body><header><a href="{relative_root}index.html">Growth report</a><span>Private report</span></header>
<main>{body}</main><footer>Generated deterministically by ForgeMarketing. No universal SEO score.</footer></body></html>
"""


def _finding_rows(findings: list[SiteAuditFinding]) -> str:
    rows = []
    for item in findings:
        evidence = escape(json.dumps(item.evidence, sort_keys=True, ensure_ascii=False))
        rows.append(
            f'<article class="finding severity-{escape(item.severity)}">'
            f'<div class="labels"><span>{escape(item.severity.upper())}</span><span>{escape(item.category)}</span></div>'
            f'<h3>{escape(item.issue)}</h3>'
            f'<p><strong>Page:</strong> {escape(item.page_id or "Site-wide")}</p>'
            f'<details><summary>Evidence</summary><pre>{evidence}</pre></details>'
            f'<p><strong>Recommended action:</strong> {escape(item.recommended_action)}</p>'
            f'<p><strong>Effort:</strong> {escape(item.estimated_effort)} · '
            f'<strong>Automatable preparation:</strong> {"Yes" if item.automatable else "No"}</p></article>'
        )
    return "\n".join(rows) or "<p>No findings in this section.</p>"


REPORT_CSS = """
:root{color-scheme:light;--ink:#172033;--muted:#637083;--line:#dfe4ea;--bg:#f6f8fb;--card:#fff;--high:#b42318;--med:#b54708;--low:#175cd3}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
header,main,footer{max-width:1100px;margin:auto;padding:20px}header{display:flex;justify-content:space-between}header a{font-weight:700;color:inherit}
h1{font-size:2rem}.summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}.card,.finding{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;margin:14px 0}.card strong{font-size:1.6rem;display:block}
.labels{display:flex;gap:8px}.labels span{font-size:.75rem;font-weight:700;background:#eef2f6;padding:3px 8px;border-radius:99px}.severity-high{border-left:5px solid var(--high)}.severity-critical{border-left:5px solid #7a271a}.severity-medium{border-left:5px solid var(--med)}.severity-low{border-left:5px solid var(--low)}
nav ul{display:flex;flex-wrap:wrap;gap:10px;list-style:none;padding:0}nav a{display:block;background:#fff;border:1px solid var(--line);padding:8px 12px;border-radius:8px;color:inherit}pre{white-space:pre-wrap;overflow-wrap:anywhere}footer{color:var(--muted);font-size:.85rem}
""".strip() + "\n"


def generate_site_audit_report(
    *, audit_run_id: str, output_root: Path | str, private: bool = True
) -> GeneratedReport:
    run = db.session.get(SiteAuditRun, audit_run_id)
    if not run:
        raise ValueError("Audit run was not found")
    findings = SiteAuditFinding.query.filter_by(audit_run_id=run.id).all()
    findings.sort(key=lambda item: (
        SEVERITY_ORDER.get(item.severity, 99), item.category.casefold(), item.issue.casefold(), item.page_id or ""
    ))

    storage_key = "/".join([
        _safe_segment(run.organization_id), _safe_segment(run.site_id), _safe_segment(run.id)
    ])
    bundle = Path(output_root).expanduser().resolve() / storage_key
    assets = bundle / "assets"
    categories_dir = bundle / "categories"
    assets.mkdir(parents=True, exist_ok=True)
    categories_dir.mkdir(parents=True, exist_ok=True)

    severity_counts = Counter(item.severity for item in findings)
    by_category: dict[str, list[SiteAuditFinding]] = defaultdict(list)
    for item in findings:
        by_category[item.category].append(item)

    category_links = "".join(
        f'<li><a href="categories/{_slug(category)}.html">{escape(category)} ({len(items)})</a></li>'
        for category, items in sorted(by_category.items())
    )
    summary_cards = "".join(
        f'<div class="card"><strong>{severity_counts.get(level, 0)}</strong>{escape(level.title())}</div>'
        for level in ("critical", "high", "medium", "low", "info")
    )
    index_body = (
        f"<h1>Site health report</h1><p>Pages inspected: {run.page_count}. "
        f"Explainable findings: {run.finding_count}.</p>"
        f'<section class="summary">{summary_cards}</section>'
        f'<nav><h2>Categories</h2><ul>{category_links}</ul></nav>'
        '<p><a href="findings.html">View every finding</a></p>'
    )
    files: dict[str, str] = {
        "index.html": _layout("Site health report", index_body),
        "findings.html": _layout(
            "All site findings", f"<h1>All findings</h1>{_finding_rows(findings)}"
        ),
        "assets/report.css": REPORT_CSS,
    }
    for category, items in sorted(by_category.items()):
        files[f"categories/{_slug(category)}.html"] = _layout(
            f"{category} findings",
            f"<h1>{escape(category)}</h1>{_finding_rows(items)}",
            relative_root="../",
        )

    file_hashes = {name: sha256(content.encode("utf-8")).hexdigest() for name, content in sorted(files.items())}
    bundle_hash = _hash(file_hashes)
    report_manifest = {
        "contract_version": "forgemarketing.report-bundle/v1",
        "report_type": "site-audit",
        "audit_run_id": run.id,
        "organization_id": run.organization_id,
        "site_id": run.site_id,
        "private": private,
        "entrypoint": "index.html",
        "files": file_hashes,
        "bundle_hash": bundle_hash,
        "summary": run.summary,
    }
    files["manifest.json"] = json.dumps(report_manifest, indent=2, sort_keys=True) + "\n"
    for relative, content in files.items():
        destination = bundle / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")

    record = GeneratedReport.query.filter_by(
        organization_id=run.organization_id,
        report_type="site-audit",
        audit_run_id=run.id,
    ).first()
    if record is None:
        record = GeneratedReport(
            organization_id=run.organization_id,
            site_id=run.site_id,
            audit_run_id=run.id,
            report_type="site-audit",
            storage_key=storage_key,
            entrypoint=f"{storage_key}/index.html",
            manifest_hash=bundle_hash,
        )
        db.session.add(record)
    record.private = private
    record.storage_adapter = "filesystem"
    record.status = "generated"
    record.storage_key = storage_key
    record.entrypoint = f"{storage_key}/index.html"
    record.manifest_hash = bundle_hash
    record.generated_at = datetime.utcnow()
    record.metadata_json = {
        "file_count": len(files),
        "finding_count": run.finding_count,
        "page_count": run.page_count,
    }
    db.session.commit()
    return record
