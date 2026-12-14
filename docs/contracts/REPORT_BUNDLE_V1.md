# ForgeMarketing Report Bundle v1

`forgemarketing.report-bundle/v1` is a linked static report format for local or
hosted private delivery. The first report type is `site-audit`.

Each bundle contains:

- `index.html` — concise overview and category navigation;
- `findings.html` — every evidence-backed finding;
- `categories/*.html` — focused category pages;
- `assets/report.css` — self-contained presentation; and
- `manifest.json` — file hashes, entrypoint, scope IDs, privacy flag, and summary.

Reports are private and `noindex,nofollow` by default. They must not expose local
filesystem roots, credentials, browser sessions, unpublished content, or private
service topology. Hosted storage should serve them through authenticated access
or short-lived signed URLs.

Generation is deterministic and does not require an LLM. An optional narrative
summary may be added later as a separately identified artifact, but it cannot
alter deterministic counts, evidence, or severity.

An audit finding being present in a report does not automatically create a user
todo. Action promotion is a separate explainable and deduplicated workflow.
