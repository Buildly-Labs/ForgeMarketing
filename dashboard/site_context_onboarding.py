"""Local-first Site registration and compact Marketing Context inference."""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path

from dashboard.growth_models import MarketingContextVersion, OrganizationBrand, Site
from dashboard.models import Brand, db


CONTEXT_FIELDS = (
    "brand", "products", "services", "audiences", "locations",
    "differentiators", "competitors", "topics", "brand_voice",
    "prohibited_claims", "goals", "website_summary",
)


class _HomepageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self.description = ""
        self.headings: list[str] = []
        self._capture = None
        self._buffer: list[str] = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "meta" and values.get("name", "").lower() == "description":
            self.description = values.get("content", "").strip()
        if tag in {"title", "h1", "h2"}:
            self._capture = tag
            self._buffer = []

    def handle_data(self, data):
        if self._capture:
            self._buffer.append(data)

    def handle_endtag(self, tag):
        if tag != self._capture:
            return
        value = " ".join(" ".join(self._buffer).split())
        if tag == "title":
            self.title = value
        elif value and value not in self.headings:
            self.headings.append(value)
        self._capture = None
        self._buffer = []


def inspect_homepage(path: str | Path) -> dict:
    homepage = Path(path).expanduser().resolve()
    parser = _HomepageParser()
    parser.feed(homepage.read_text(encoding="utf-8", errors="replace"))
    return {
        "title": parser.title[:500],
        "description": parser.description[:1000],
        "headings": parser.headings[:12],
    }


def register_site_and_context(
    *, organization_id: str, brand_name: str, site_name: str, base_url: str,
    adapter_type: str, repository_root: str, content_root: str, homepage_path: str,
    created_by_user_id: int | None = None,
) -> tuple[Site, MarketingContextVersion, bool, bool]:
    mapping = OrganizationBrand.query.filter_by(organization_id=organization_id).join(
        Brand, Brand.id == OrganizationBrand.brand_id
    ).filter(Brand.name == brand_name).one_or_none()
    if mapping is None:
        raise ValueError(f"Brand is not attached to the organization: {brand_name}")
    brand = db.session.get(Brand, mapping.brand_id)
    site = Site.query.filter_by(
        organization_id=organization_id, base_url=base_url
    ).one_or_none()
    site_created = site is None
    if site is None:
        site = Site(organization_id=organization_id, brand_id=brand.id, base_url=base_url)
        db.session.add(site)
    site.name = site_name
    site.adapter_type = adapter_type
    site.environment = "production"
    site.is_active = True
    site.settings = {
        "repository_root": str(Path(repository_root).expanduser().resolve()),
        "content_root": str(Path(content_root).expanduser().resolve()),
        "homepage_path": str(Path(homepage_path).expanduser().resolve()),
        "local_first": True,
    }
    metadata = inspect_homepage(homepage_path)
    context = MarketingContextVersion.query.filter_by(
        organization_id=organization_id, brand_id=brand.id
    ).order_by(MarketingContextVersion.version.desc()).first()
    context_created = context is None
    if context is None:
        context = MarketingContextVersion(
            organization_id=organization_id, brand_id=brand.id, version=1,
            status="review", created_by_user_id=created_by_user_id,
            context={
                "brand": brand.display_name,
                "products": [], "services": [], "audiences": [], "locations": [],
                "differentiators": [], "competitors": [],
                "topics": metadata["headings"], "brand_voice": [],
                "prohibited_claims": [], "goals": [],
                "website_summary": metadata["description"] or brand.description or "",
            },
            source_summary=(
                f"Drafted locally from configured brand record and homepage metadata at {base_url}. "
                "All inferred fields require human review."
            ),
        )
        db.session.add(context)
    db.session.commit()
    return site, context, site_created, context_created


def normalized_context(payload: dict, *, brand_name: str) -> dict:
    result = {"brand": str(payload.get("brand") or brand_name).strip()}
    for field in CONTEXT_FIELDS:
        if field == "brand":
            continue
        value = payload.get(field, [] if field != "website_summary" else "")
        if field == "website_summary":
            result[field] = str(value or "").strip()
        elif isinstance(value, list):
            result[field] = list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))
        else:
            raise ValueError(f"{field} must be a list")
    return result
