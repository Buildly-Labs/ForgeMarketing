"""
Regression tests for Lead Radar source adapters.

Production was consistently producing 0 candidates from its real
prospecting sources (google_search, website_directory, rss_feed): the
adapters returned title/url/text-only items with no name or company,
and create_candidate_from_manual() silently discards any item that has
neither - so every fetched result was dropped with no error anywhere.
These tests pin the fix: each adapter must populate at least one of
raw_name/raw_company so results survive candidate creation.
"""
from unittest.mock import patch

from flask import Flask

from dashboard.lead_radar_adapters import (
    GitHubAdapter,
    GoogleManualSearchAdapter,
    RSSFeedAdapter,
    WebsiteDirectoryAdapter,
    _resolve_ddg_redirect,
)
from dashboard.lead_radar_service import create_candidate_from_manual
from dashboard.models import Brand, db


FAKE_DDG_HTML = """
<html><body>
<div class="result">
  <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Facmestartup.com%2Fblog%2Fwe-need-a-cto&rut=abc">We are looking for CTO - Acme Startup</a>
  <a class="result__snippet">We need a CTO to lead our engineering team as we scale.</a>
</div>
<div class="result">
  <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwidgetco.io%2Fcareers&rut=def">Hiring: Technical Cofounder - WidgetCo</a>
  <a class="result__snippet">Looking for a technical partner to join as cofounder.</a>
</div>
</body></html>
"""

FAKE_PRODUCT_HUNT_RSS = """<?xml version="1.0"?>
<rss><channel>
<item>
  <title>Acme Widgets - The best widget tool</title>
  <link>https://www.producthunt.com/posts/acme-widgets</link>
  <description>A new widget tool for startups.</description>
</item>
</channel></rss>
"""

FAKE_DIRECTORY_HTML = """
<html><body>
<a href="https://accelerator.example/portfolio/foo-startup">Foo Startup - SEA Accelerator Cohort</a>
</body></html>
"""


def _app():
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    return app


def _lead_source(source_type, keywords, url=""):
    from dashboard.lead_radar_models import LeadSource

    brand = Brand(name="acme", display_name="Acme")
    db.session.add(brand)
    db.session.flush()
    source = LeadSource(
        brand_name="acme",
        name=f"test {source_type}",
        source_type=source_type,
        url=url,
        query_keywords=keywords,
        run_frequency="manual",
    )
    db.session.add(source)
    db.session.flush()
    return source


def test_resolve_ddg_redirect_unwraps_target_url():
    wrapped = "//duckduckgo.com/l/?uddg=https%3A%2F%2Facmestartup.com%2Fblog&rut=abc123"
    assert _resolve_ddg_redirect(wrapped) == "https://acmestartup.com/blog"


def test_resolve_ddg_redirect_passes_through_plain_url():
    plain = "https://example.com/page"
    assert _resolve_ddg_redirect(plain) == plain


def test_google_search_results_survive_candidate_creation():
    """The core regression: google_search fetched items must not be silently dropped."""
    app = _app()
    with app.app_context():
        db.create_all()
        # A single keyword so the mocked HTML (2 results) maps to exactly
        # 2 fetched items - the adapter re-fetches per keyword, so multiple
        # keywords against the same mock would multiply the count.
        source = _lead_source("google_search", ["looking for CTO"])

        adapter = GoogleManualSearchAdapter()
        with patch.object(adapter, "_http_get_text", return_value=FAKE_DDG_HTML):
            items = adapter.fetch_candidates(source, payload={})

        assert len(items) == 2
        # Every item must carry a non-empty name or company, or
        # create_candidate_from_manual() will discard it (see models.py
        # BaseModel gate at line ~853).
        for item in items:
            assert item["name"] or item["company"], f"item has no name/company: {item}"

        # Company should resolve to the real target domain, not
        # duckduckgo.com (the un-unwrapped redirect host).
        companies = {item["company"] for item in items}
        assert "duckduckgo.com" not in companies
        assert "acmestartup.com" in companies
        assert "widgetco.io" in companies

        created = [c for c in (create_candidate_from_manual(source, it, research_job_id=None) for it in items) if c]
        assert len(created) == 2, "adapter results were silently discarded by create_candidate_from_manual"


def test_google_search_sets_last_warning_on_fetch_failure():
    app = _app()
    with app.app_context():
        db.create_all()
        source = _lead_source("google_search", ["looking for CTO"])

        adapter = GoogleManualSearchAdapter()
        with patch.object(adapter, "_http_get_text", side_effect=ConnectionError("boom")):
            items = adapter.fetch_candidates(source, payload={})

        assert items == []
        assert "boom" in adapter.last_warning
        assert "looking for CTO" in adapter.last_warning


def test_google_search_last_warning_resets_between_calls():
    """last_warning must not leak across calls on the reused singleton adapter."""
    app = _app()
    with app.app_context():
        db.create_all()
        source = _lead_source("google_search", ["looking for CTO"])

        adapter = GoogleManualSearchAdapter()
        with patch.object(adapter, "_http_get_text", side_effect=ConnectionError("boom")):
            adapter.fetch_candidates(source, payload={})
        assert adapter.last_warning

        with patch.object(adapter, "_http_get_text", return_value=FAKE_DDG_HTML):
            adapter.fetch_candidates(source, payload={})
        assert adapter.last_warning == ""


def test_rss_feed_results_survive_candidate_creation():
    app = _app()
    with app.app_context():
        db.create_all()
        source = _lead_source(
            "product_hunt", ["widget"], url="https://www.producthunt.com/feed"
        )

        adapter = RSSFeedAdapter()
        with patch.object(adapter, "_http_get_text", return_value=FAKE_PRODUCT_HUNT_RSS):
            items = adapter.fetch_candidates(source, payload={})

        assert len(items) == 1
        assert items[0]["name"] or items[0]["company"]
        assert items[0]["company"] == "producthunt.com"

        created = create_candidate_from_manual(source, items[0], research_job_id=None)
        assert created is not None


def test_website_directory_results_survive_candidate_creation():
    app = _app()
    with app.app_context():
        db.create_all()
        source = _lead_source(
            "website_directory", ["startup"], url="https://accelerator.example/portfolio"
        )

        adapter = WebsiteDirectoryAdapter()
        with patch.object(adapter, "_http_get_text", return_value=FAKE_DIRECTORY_HTML):
            items = adapter.fetch_candidates(source, payload={})

        assert len(items) == 1
        assert items[0]["company"] == "accelerator.example"

        created = create_candidate_from_manual(source, items[0], research_job_id=None)
        assert created is not None


def test_github_adapter_sets_last_warning_on_fetch_failure():
    app = _app()
    with app.app_context():
        db.create_all()
        source = _lead_source("github", ["buildly"])

        adapter = GitHubAdapter()
        with patch.object(adapter, "_http_get_json", side_effect=TimeoutError("slow")):
            items = adapter.fetch_candidates(source, payload={})

        assert items == []
        assert "slow" in adapter.last_warning
