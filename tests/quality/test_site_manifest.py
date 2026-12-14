from datetime import datetime, timezone

import pytest

from automation.site_manifest import CONTRACT_VERSION, audit_manifest, manifest_from_dict


def _payload():
    return {
        "contract_version": CONTRACT_VERSION,
        "site_id": "example",
        "base_url": "https://example.test",
        "generated_at": "2026-08-14T17:00:00Z",
        "robots_txt_present": False,
        "sitemap_urls": [],
        "pages": [
            {
                "page_id": "home",
                "url": "https://example.test/",
                "path": "/",
                "kind": "home",
                "title": "Example",
                "meta_description": "Example home",
                "canonical_url": "https://example.test/",
                "headings": [{"level": 1, "text": "Example"}],
                "links": [{"target": "https://example.test/blog", "internal": True}],
                "word_count": 80,
            },
            {
                "page_id": "blog",
                "url": "https://example.test/blog",
                "path": "/blog",
                "kind": "article",
                "title": "Example",
                "meta_description": "Example home",
                "canonical_url": "",
                "headings": [],
                "links": [{"target": "https://outside.test/missing", "internal": False, "status_code": 404}],
                "structured_data_types": [],
                "word_count": 100,
                "updated_at": "2024-01-01T00:00:00Z",
            },
            {
                "page_id": "orphan",
                "url": "https://example.test/orphan",
                "path": "/orphan",
                "title": "",
                "meta_description": "",
                "headings": [{"level": 1, "text": "Orphan"}],
                "word_count": 300,
            },
        ],
    }


def test_manifest_validation_and_explainable_audit_findings():
    manifest = manifest_from_dict(_payload())
    findings = audit_manifest(
        manifest, now=datetime(2026, 8, 14, tzinfo=timezone.utc)
    )
    issues = {finding.issue for finding in findings}

    assert "robots.txt is missing" in issues
    assert "No sitemap was declared" in issues
    assert "Duplicate page title" in issues
    assert "Duplicate meta description" in issues
    assert "Page title is missing" in issues
    assert "Canonical URL is missing" in issues
    assert "Page has no H1 heading" in issues
    assert "Article structured data is missing" in issues
    assert "Broken link detected" in issues
    assert "Article has not been updated recently" in issues
    assert "Indexable page has no inbound internal links" in issues
    assert all(finding.evidence for finding in findings)


def test_manifest_rejects_unknown_contract_and_duplicate_pages():
    payload = _payload()
    payload["contract_version"] = "future"
    with pytest.raises(ValueError, match="Unsupported"):
        manifest_from_dict(payload)

    payload = _payload()
    payload["pages"].append(dict(payload["pages"][0]))
    with pytest.raises(ValueError, match="Duplicate"):
        manifest_from_dict(payload)


def test_internal_link_matching_normalizes_static_html_routes():
    payload = _payload()
    payload["pages"] = [
        payload["pages"][0],
        {
            **payload["pages"][2],
            "page_id": "about.html",
            "url": "https://example.test/about",
            "path": "/about",
        },
    ]
    payload["pages"][0]["links"] = [
        {"target": "https://example.test/about.html", "internal": True}
    ]

    findings = audit_manifest(manifest_from_dict(payload))

    assert not any(
        finding.issue == "Indexable page has no inbound internal links"
        and finding.page_id == "about.html"
        for finding in findings
    )
