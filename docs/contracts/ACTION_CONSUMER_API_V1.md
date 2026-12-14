# Action Consumer API v1

ForgeMarketing is the source of truth for marketing action status. Focus,
Yavin, dashboards, and future consumers pull read-only projections and retain
the returned opaque cursor. They must not infer completion or mutate source
records.

## Authentication

Send `Authorization: Bearer <token>`. Tokens are shown once when issued; only a
SHA-256 hash and non-secret prefix are stored. Credentials are organization
scoped, independently revocable, rate limited, and granted `actions:read`
and/or `reports:read` scopes. Never put tokens in URLs or logs.

## Endpoints

- `GET /api/v1/action-items?status=&limit=&cursor=`
- `GET /api/v1/action-items/{id}` (supports `If-None-Match`)
- `GET /api/v1/reports?limit=&cursor=`
- `GET /api/v1/reports/{id}`
- `GET /api/v1/reports/{id}/content/{relative-path}`
- `POST /api/v1/reports/{id}/access-link`

List responses contain `items`, `next_cursor`, and `checkpoint_cursor`.
`next_cursor` continues the current multi-page fetch; consumers persist the
latest `checkpoint_cursor` only after all local writes commit successfully.
Cursors are opaque and must be returned unchanged. Results and detail lookups are always filtered to the
credential's organization. Responses use `Cache-Control: private, no-store`
and include `X-Request-ID`; authenticated requests are recorded without the
authorization header.

Action `links` include `report_id` and `report_access_endpoint` when a generated
report exists. Consumers store that endpoint, not an expiring browser URL, and
request a fresh access link when the user clicks. Consumers must verify that the
endpoint uses their configured ForgeMarketing origin before sending a bearer
credential.

Private report files are served only from explicitly configured
`GROWTH_REPORT_ROOTS`. Paths must be present in the report bundle manifest and
their SHA-256 hash must still match. Traversal, unlisted files, modified files,
cross-tenant reports, and unconfigured storage all return 404. HTML responses
carry restrictive CSP and `X-Robots-Tag` headers.

For a human browser, an authenticated consumer requests `access-link`. The
response contains a short-lived signed URL and its lifetime, never the bearer
token. Opening that URL validates the still-active consumer credential and
exchanges it for a report-specific, HttpOnly, SameSite cookie. The cookie is
path-scoped to one report and is rejected immediately if the source credential
is revoked. Production deployments must configure `GROWTH_REPORT_SIGNING_KEY`,
`GROWTH_REPORT_ROOTS`, HTTPS, and secure cookies.

## Credential administration

`scripts/manage_action_consumers.py` issues, lists, and revokes credentials by
organization slug. Issue output shows the raw token once. List output omits both
the token and its hash. Prefer one credential per consumer with only the scopes
it needs; Focus and Yavin normally need `actions:read`, while a report-link
broker also needs `reports:read`.

## Consumer semantics

`integrations.action_consumers` supplies initial Focus and Yavin projections.
Both retain the ForgeMarketing ID/version, mark records read-only, and link to
the canonical API resource and private report entrypoint. Writeback is outside
v1 and requires an explicit conflict/approval contract.
