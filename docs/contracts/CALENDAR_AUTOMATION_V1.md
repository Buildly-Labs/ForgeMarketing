# Calendar automation contract v1

Calendar events constrain and explain automation timing; they never grant
permission to publish, edit published content, contact people, spend money,
delete data, or change a brand. Those actions continue to use
`AutomationPolicy`, with approval required by default.

## Core records

- `CalendarProviderAccount` references credentials through `secret_ref`; OAuth
  tokens are not stored in this schema.
- `SelectedCalendar` stores the opaque provider calendar ID and is read-only by
  default.
- `AutomationSchedule` binds a job type to timezone, recurrence, approval policy,
  conflict policy, capacity, and catch-up behavior. It is disabled by default.
- `ScheduleWorkingWindow`, `CalendarQuietPeriod`, and `CalendarBlackout` define
  when work may or may not run.
- `CalendarEventMapping` provides stable idempotency and event lifecycle state.
- `CalendarSyncCursor` supports incremental, recoverable provider synchronization.

Conflict behavior is explicit: `skip`, `next_available`, or `ask`. Workload
checks include Focus and Yavin by default. Calendar reconciliation must preview
changes before writes and must not silently enable a schedule or writable
calendar.

The first configured account for the current deployment is expected to be
`greg@buildly.io` with the user-selected `Marketing` calendar, but neither value
is seeded until OAuth secret storage and provider authorization are complete.

## Timing evaluation

`automation.calendar_policy.evaluate_schedule_candidate` accepts a timezone-aware
instant and returns separate `timing_allowed`, `execution_allowed`, and
`requires_approval` decisions plus explainable reason codes. It evaluates:

- schedule/calendar enabled and selected state;
- local working windows using IANA timezones and real DST offsets;
- same-day and cross-midnight quiet periods;
- UTC-normalized blackout overlap;
- mapped-event conflicts and minimum gaps;
- daily scheduled, Focus, and Yavin workload capacity;
- per-schedule daily run limits; and
- the linked approval policy.

Unknown required Focus/Yavin workload is a conservative denial, not zero work.
The evaluator never creates an event, shifts a time, or executes a job.

## Provider discovery

Calendar discovery uses the provider-neutral `CalendarProvider` interface. The
Google adapter calls Calendar API v3 `users/me/calendarList`, follows
`nextPageToken`, caps pages at Google's 250-entry limit, excludes deleted/hidden
entries, and requests a minimum reader role. It requires the narrow
`calendar.calendarlist.readonly` scope.

Discovery returns immutable previews and never selects or creates a calendar.
`select_discovered_calendar` is a separate explicit local action. Runtime access
tokens are passed directly to the adapter and are never placed in database
records, metadata, logs, or object representations.

Selected calendars expose a read-only event preview for an explicitly bounded
window of at most 31 days. The provider uses Google Events `list` with
`singleEvents=true`, excludes cancelled events, follows pagination, and returns
only event ID, summary, start/end, all-day/busy state, and status. Descriptions,
attendees, conferencing data, and provider tokens are excluded. Previewed events
are not persisted as `CalendarEventMapping` rows and cannot enable scheduling.

`CalendarWorkProposal` is the approval boundary between an open tenant-scoped
`ActionItem` and any future external event. Proposals reuse the action fingerprint
to prevent duplicate work, record source-system names and counts-only Focus/Yavin
workload snapshots, and suggest weekday times that do not overlap live busy
events or other open proposals. Approving or rejecting a proposal updates local
decision state only; it never calls a provider write endpoint.

Official references:

- https://developers.google.com/workspace/calendar/api/v3/reference/calendarList/list
- https://developers.google.com/workspace/calendar/api/auth

## Secret and token lifecycle

Provider accounts store only opaque references. `SecretResolver` currently
supports `env://VARIABLE` and `keychain://service/account`; additional stores can
implement the same interface. A Google secret bundle contains `client_id`, an
optional `client_secret`, and `refresh_token` inside that external store.

`GoogleOAuthTokenManager` sends a form-encoded refresh request to Google's token
endpoint, caches the returned access token in process memory with an expiry
margin, and writes a rotated refresh token only back to the same secret store.
Neither token is persisted in ForgeMarketing models, metadata, representations,
or error messages. Revoked accounts cannot resolve tokens.

Official OAuth reference:

- https://developers.google.com/identity/protocols/oauth2/web-server

Authorization begins as a short-lived `CalendarAuthorizationTransaction`.
ForgeMarketing stores only a SHA-256 state hash and secret references. The raw
state is returned in the Google authorization URL, while the PKCE verifier is
placed in the configured secret store. Redirect URIs must use HTTPS except for
explicit loopback hosts.

Callbacks require an unexpired pending transaction, constant-time state match,
and PKCE authorization-code exchange. Transactions are single-use and become
terminal on mismatch or exchange failure. The authorization code, state, PKCE
verifier, access token, and refresh token are never stored in application tables.
The one-time verifier is deleted on every terminal path.

## Onboarding API

The local onboarding blueprint requires a signed-in organization member for
account listing/discovery and an owner/admin for connection and selection.
OAuth callback completion relies on the one-time state rather than a browser
session. It redirects back to the setup screen only after a connected account is
created.

Calendar selection always performs a fresh provider discovery and accepts only
an external ID present in that response. The setup screen explains that choosing
a calendar does not enable scheduling. API errors are deliberately generic so
provider credentials and callback details are not exposed to the browser.
