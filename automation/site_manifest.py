"""Versioned ForgeWeb site manifest and deterministic audit rules."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Optional
from urllib.parse import urlparse


CONTRACT_VERSION = "forgeweb.site-manifest/v1"


@dataclass(frozen=True)
class Heading:
    level: int
    text: str


@dataclass(frozen=True)
class SiteLink:
    target: str
    anchor_text: str = ""
    status_code: Optional[int] = None
    internal: bool = True


@dataclass(frozen=True)
class SitePage:
    page_id: str
    url: str
    path: str
    kind: str = "page"
    title: str = ""
    meta_description: str = ""
    canonical_url: str = ""
    headings: tuple[Heading, ...] = ()
    links: tuple[SiteLink, ...] = ()
    structured_data_types: tuple[str, ...] = ()
    indexable: bool = True
    word_count: int = 0
    published_at: Optional[str] = None
    updated_at: Optional[str] = None


@dataclass(frozen=True)
class SiteManifest:
    site_id: str
    base_url: str
    generated_at: str
    pages: tuple[SitePage, ...]
    contract_version: str = CONTRACT_VERSION
    sitemap_urls: tuple[str, ...] = ()
    robots_txt_present: bool = False
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AuditFinding:
    category: str
    issue: str
    severity: str
    evidence: Mapping[str, Any]
    recommended_action: str
    estimated_effort: str
    automatable: bool
    page_id: Optional[str] = None


def _required_text(payload: Mapping[str, Any], key: str) -> str:
    value = str(payload.get(key, "")).strip()
    if not value:
        raise ValueError(f"Site manifest requires '{key}'")
    return value


def _absolute_http_url(value: str, field_name: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{field_name} must be an absolute HTTP(S) URL")
    return value


def manifest_from_dict(payload: Mapping[str, Any]) -> SiteManifest:
    if payload.get("contract_version") != CONTRACT_VERSION:
        raise ValueError(f"Unsupported site manifest contract: {payload.get('contract_version')}")
    site_id = _required_text(payload, "site_id")
    base_url = _absolute_http_url(_required_text(payload, "base_url"), "base_url")
    generated_at = _required_text(payload, "generated_at")
    raw_pages = payload.get("pages")
    if not isinstance(raw_pages, list):
        raise ValueError("Site manifest 'pages' must be a list")

    pages: list[SitePage] = []
    page_ids: set[str] = set()
    page_urls: set[str] = set()
    for raw in raw_pages:
        if not isinstance(raw, Mapping):
            raise ValueError("Each site page must be an object")
        page_id = _required_text(raw, "page_id")
        url = _absolute_http_url(_required_text(raw, "url"), "page.url")
        if page_id in page_ids or url in page_urls:
            raise ValueError(f"Duplicate site page identity: {page_id} / {url}")
        page_ids.add(page_id)
        page_urls.add(url)

        raw_headings = raw.get("headings", [])
        raw_links = raw.get("links", [])
        if not isinstance(raw_headings, list) or not isinstance(raw_links, list):
            raise ValueError("Page headings and links must be lists")
        headings = tuple(
            Heading(level=int(item["level"]), text=str(item.get("text", "")).strip())
            for item in raw_headings
            if isinstance(item, Mapping)
        )
        if any(item.level < 1 or item.level > 6 for item in headings):
            raise ValueError("Heading levels must be between 1 and 6")
        links = tuple(
            SiteLink(
                target=str(item.get("target", "")).strip(),
                anchor_text=str(item.get("anchor_text", "")).strip(),
                status_code=item.get("status_code") if isinstance(item.get("status_code"), int) else None,
                internal=bool(item.get("internal", True)),
            )
            for item in raw_links
            if isinstance(item, Mapping) and str(item.get("target", "")).strip()
        )
        pages.append(SitePage(
            page_id=page_id,
            url=url,
            path=str(raw.get("path", urlparse(url).path or "/")),
            kind=str(raw.get("kind", "page")),
            title=str(raw.get("title", "")).strip(),
            meta_description=str(raw.get("meta_description", "")).strip(),
            canonical_url=str(raw.get("canonical_url", "")).strip(),
            headings=headings,
            links=links,
            structured_data_types=tuple(sorted({str(item) for item in raw.get("structured_data_types", [])})),
            indexable=bool(raw.get("indexable", True)),
            word_count=max(0, int(raw.get("word_count", 0))),
            published_at=raw.get("published_at"),
            updated_at=raw.get("updated_at"),
        ))
    return SiteManifest(
        site_id=site_id,
        base_url=base_url,
        generated_at=generated_at,
        pages=tuple(pages),
        sitemap_urls=tuple(str(item) for item in payload.get("sitemap_urls", [])),
        robots_txt_present=bool(payload.get("robots_txt_present", False)),
        metadata=payload.get("metadata", {}) if isinstance(payload.get("metadata", {}), Mapping) else {},
    )


def _finding(
    category: str,
    issue: str,
    severity: str,
    evidence: Mapping[str, Any],
    action: str,
    effort: str,
    automatable: bool,
    page: Optional[SitePage] = None,
) -> AuditFinding:
    return AuditFinding(
        category=category,
        issue=issue,
        severity=severity,
        evidence=evidence,
        recommended_action=action,
        estimated_effort=effort,
        automatable=automatable,
        page_id=page.page_id if page else None,
    )


def _route_key(url: str) -> str:
    parsed = urlparse(url)
    path = parsed.path or "/"
    if path.endswith("/index.html"):
        path = path[: -len("index.html")]
    elif path.endswith(".html"):
        path = path[:-5]
    if path != "/":
        path = path.rstrip("/")
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{path}"


def audit_manifest(manifest: SiteManifest, *, now: Optional[datetime] = None) -> list[AuditFinding]:
    """Return explainable findings; intentionally produces no universal score."""

    findings: list[AuditFinding] = []
    active_pages = [page for page in manifest.pages if page.indexable]
    title_map: dict[str, list[SitePage]] = {}
    description_map: dict[str, list[SitePage]] = {}
    page_by_route = {_route_key(page.url): page for page in active_pages}
    inbound = {page.page_id: 0 for page in active_pages}
    now = now or datetime.now(timezone.utc)

    if not manifest.robots_txt_present:
        findings.append(_finding(
            "Technical", "robots.txt is missing", "medium",
            {"base_url": manifest.base_url},
            "Add a reviewed robots.txt appropriate for this environment.", "small", True,
        ))
    if not manifest.sitemap_urls:
        findings.append(_finding(
            "Discoverability", "No sitemap was declared", "high",
            {"base_url": manifest.base_url},
            "Generate and publish a sitemap containing canonical indexable URLs.", "small", True,
        ))

    for page in active_pages:
        if not page.title:
            findings.append(_finding(
                "Discoverability", "Page title is missing", "high", {"url": page.url},
                "Write a specific title matching the page purpose.", "small", True, page,
            ))
        else:
            title_map.setdefault(page.title.casefold(), []).append(page)
        if not page.meta_description:
            findings.append(_finding(
                "Discoverability", "Meta description is missing", "medium", {"url": page.url},
                "Add a concise, accurate description for search and sharing previews.", "small", True, page,
            ))
        else:
            description_map.setdefault(page.meta_description.casefold(), []).append(page)
        h1s = [heading for heading in page.headings if heading.level == 1]
        if not h1s:
            findings.append(_finding(
                "Content", "Page has no H1 heading", "medium", {"url": page.url},
                "Add one clear primary heading describing the page.", "small", True, page,
            ))
        elif len(h1s) > 1:
            findings.append(_finding(
                "Content", "Page has multiple H1 headings", "low",
                {"url": page.url, "count": len(h1s)},
                "Review heading semantics and retain one primary page heading.", "small", False, page,
            ))
        if not page.canonical_url:
            findings.append(_finding(
                "Technical", "Canonical URL is missing", "medium", {"url": page.url},
                "Set a canonical URL after confirming the preferred page address.", "small", True, page,
            ))
        if page.word_count < 200 and page.kind not in {"home", "landing", "utility"}:
            findings.append(_finding(
                "Content", "Page may be thin", "low",
                {"url": page.url, "word_count": page.word_count},
                "Review whether the page fully answers its intended audience question.", "medium", False, page,
            ))
        if page.kind == "article" and not page.structured_data_types:
            findings.append(_finding(
                "Structured Data", "Article structured data is missing", "medium", {"url": page.url},
                "Add validated Article or BlogPosting structured data.", "small", True, page,
            ))
        for link in page.links:
            if link.status_code is not None and link.status_code >= 400:
                findings.append(_finding(
                    "Technical", "Broken link detected", "high",
                    {"source_url": page.url, "target": link.target, "status_code": link.status_code},
                    "Repair, replace, or remove the broken link after verification.", "small", False, page,
                ))
            if link.internal:
                target_page = page_by_route.get(_route_key(link.target))
                if target_page:
                    inbound[target_page.page_id] += 1
        date_value = page.updated_at or page.published_at
        if page.kind == "article" and date_value:
            try:
                parsed = datetime.fromisoformat(str(date_value).replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                age_days = (now - parsed).days
                if age_days > 365:
                    findings.append(_finding(
                        "Freshness", "Article has not been updated recently", "low",
                        {"url": page.url, "age_days": age_days},
                        "Verify facts, sources, links, positioning, and update dates before changing it.",
                        "medium", False, page,
                    ))
            except ValueError:
                findings.append(_finding(
                    "Freshness", "Article date is invalid", "medium",
                    {"url": page.url, "date": date_value},
                    "Store the publication/update date in ISO-8601 form.", "small", True, page,
                ))

    for label, values, issue in (
        ("title", title_map, "Duplicate page title"),
        ("description", description_map, "Duplicate meta description"),
    ):
        for normalized, pages in values.items():
            if normalized and len(pages) > 1:
                findings.append(_finding(
                    "Discoverability", issue, "medium",
                    {label: getattr(pages[0], "title" if label == "title" else "meta_description"),
                     "urls": [page.url for page in pages]},
                    f"Give each page a distinct, purpose-specific {label}.", "small", False,
                ))

    root_url = manifest.base_url.rstrip("/") + "/"
    for page in active_pages:
        if _route_key(page.url) != _route_key(root_url) and inbound.get(page.page_id, 0) == 0:
            findings.append(_finding(
                "Internal Linking", "Indexable page has no inbound internal links", "medium",
                {"url": page.url},
                "Add a relevant contextual link from an existing page after review.", "small", False, page,
            ))
    return findings
