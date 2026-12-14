# ForgeWeb Site Manifest v1

`forgeweb.site-manifest/v1` is the read-only inventory contract between a site
publisher and ForgeMarketing. ForgeWeb is the default producer, but any adapter
may emit the same structure. Producing a manifest does not authorize edits or
publication.

## Envelope

```json
{
  "contract_version": "forgeweb.site-manifest/v1",
  "site_id": "configured-site-id",
  "base_url": "https://example.com",
  "generated_at": "2026-08-14T17:00:00Z",
  "robots_txt_present": true,
  "sitemap_urls": ["https://example.com/sitemap.xml"],
  "pages": [],
  "metadata": {}
}
```

## Page

Each page contains a stable `page_id`, absolute URL, path, kind, title,
description, canonical URL, semantic headings, outgoing links, structured-data
types, indexability, word count, and optional publication/update dates.

Links may carry a status code when the producer has verified one. Missing status
means unknown, not healthy. A producer must not invent dates, link status, word
counts, or structured data.

## Compatibility and privacy

- Consumers reject unknown contract versions rather than guessing.
- Page IDs remain stable across builds when the logical page is unchanged.
- Local filesystem paths, credentials, draft content, private routes, and build
  secrets must not appear in a hosted manifest.
- Private or preview sites require authenticated transport and tenant isolation.
- The manifest may be transferred as JSON, through an authenticated endpoint, or
  as a local generated file.

## Audit output

ForgeMarketing returns findings containing category, issue, severity, evidence,
recommended action, estimated effort, automation eligibility, and optional page
ID. It does not produce a universal SEO score. Initial categories are Technical,
Content, Discoverability, Internal Linking, Structured Data, Freshness, and AI
Discoverability.

Automatable means a deterministic fix can be prepared; it does not mean the fix
may be published without the configured approval.
