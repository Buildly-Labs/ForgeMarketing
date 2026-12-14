# ForgeMarketing Reuse and Consolidation Audit

**Date:** 2026-08-14  
**Scope:** Existing ForgeMarketing code relevant to the autonomous marketing,
SEO, content, approval, scheduling, reporting, outreach, and audience-growth
work.

## Outcome

ForgeMarketing already contains a useful marketing execution system. The new
Growth/SEO work must be an orchestration and intelligence layer over that
system, not a replacement application.

The authority boundary is:

- `ActionItem` is a recommendation or human obligation that may be consumed by
  ForgeMarketing, Focus, Yavin, reports, or calendar proposals.
- `MarketingCalendar` and `MarketingTask` remain the campaign execution and
  scheduled-work records.
- `ContentIdea`, `SocialPostDraft`, `Asset`, and `PerformanceSnapshot` remain the
  existing content execution records.
- `ManualTask` remains the checklist for a human platform action associated with
  a campaign, idea, or social draft. It must not become a second copy of every
  `ActionItem`.
- `MarketingContextVersion`, `Site`, audits, reports, and future opportunities,
  briefs, evidence, and content lineage provide reusable intelligence to the
  existing execution workflow.
- `WorkReference` and the shared work fingerprint link one logical obligation
  across systems without cloning ownership.

## Existing components to reuse

| Need | Existing authority | Reuse decision |
| --- | --- | --- |
| Brands and users | `dashboard.models.Brand`, `User` | Keep; organization models map to them. |
| Campaign planning | `MarketingCalendar` | Keep as campaign authority. |
| Scheduled marketing work | `MarketingTask` | Keep as execution authority; calendar events are references/proposals. |
| Content concepts | `ContentPillar`, `ContentIdea` | Extend rather than create a parallel generic idea table. |
| Social drafts and review | `SocialPostDraft` | Reuse for channel-specific copy and approval state. |
| Human platform steps | `ManualTask` | Reuse only for execution checklists, not general recommendations. |
| Assets | `Asset` | Extend with lineage/brand-kit references when needed. |
| Results | `PerformanceSnapshot`, `MarketingWeekly`, analytics modules | Normalize through adapters; do not replace immediately. |
| Local AI | `OllamaClient`, `AIContentGenerator` | Preserve and place behind a provider-neutral interface. |
| Hosted AI | provider-aware helpers in `marketing_calendar_api.py` | Extract into the same provider interface; remove route-owned HTTP logic. |
| Outreach | `multi_brand_outreach`, `influencer_discovery`, `press_contact_discovery` | Consolidate behind discovery/provider services. |
| Scheduling | `centralized_cron_manager`, calendar policy/provider code | Keep job execution internal; use Google Calendar as approved human schedule authority. |
| Reports | existing campaign/influencer/weekly reports plus new report bundles | Move to one report registry and delivery contract. |
| Publishing | `article_publisher.py` | Adapt to the versioned `ContentPackage` contract; do not add another direct publisher. |

## Duplication and technical debt found

1. AI provider resolution and HTTP calls live inside a large API route module,
   while a separate Ollama client/generator is used by background automation.
   These are two paths for the same capability.
2. `ActionItem`, `MarketingTask`, and `ManualTask` can all look like a todo but
   have different intended ownership. Without an explicit bridge, future code
   could create three disconnected copies of one obligation.
3. Reporting is spread across campaign, influencer, website, email, analytics,
   and the new deterministic bundle generator.
4. Scheduling includes legacy cron installation, task execution, marketing
   calendar dates, and the new Google Calendar proposal layer. External calendar
   writes must remain separate from job execution and approval.
5. Outreach and influencer discovery contain brand-specific and website-specific
   implementations alongside newer database-driven behavior.
6. The legacy models use brand names as foreign keys, while the growth layer
   uses stable brand IDs and organization scope. Bridges must validate both.
7. The current Pytest configuration intentionally runs only `tests/quality`.
   Many older files under `tests/` are scripts or live-service diagnostics, not
   isolated tests, so counting them as a passing unit suite would be misleading.
8. The local database predates the current Alembic history and was partly made
   with `create_all`; fresh database migrations pass, but the local revision
   baseline needs a non-destructive reconciliation procedure.

## Integration rules

1. Search the capability registry and this authority table before adding a
   model, client, scheduler, report generator, or publisher.
2. Recommendations remain `ActionItem` records until a human or policy chooses
   an execution workflow.
3. Starting content work creates or links an existing `ContentIdea`; scheduling
   it creates or links a `MarketingTask` within a `MarketingCalendar`.
4. A human posting/setup checklist may create a `ManualTask`, linked to the
   originating idea/draft and the same work fingerprint.
5. Focus, Yavin, reports, and Google Calendar receive references and deep links;
   they do not become independent status authorities by default.
6. No AI client, publishing adapter, or social adapter may be implemented inside
   a Flask route. Routes call a tested service interface.

## First consolidation milestone

Create an `ActionItem` execution bridge that:

1. accepts one approved/ready action;
2. resolves its organization and brand;
3. finds an existing matching campaign/content idea/task using the work
   fingerprint and `WorkReference`;
4. links the existing record when found;
5. otherwise creates the minimum appropriate existing execution record;
6. records an immutable `ActionEvent` and deep link;
7. never publishes, posts, contacts anyone, or writes a Google event;
8. is idempotent and tenant-scoped.

The first supported mapping should be `plan_weekly_content` to `ContentIdea` in
an existing or explicitly selected `MarketingCalendar`. Other action types stay
as recommendations until their mapping is deliberately implemented.

Implemented in `automation/action_execution.py`: the service requires an
approved action and an explicit same-brand campaign, reuses `ContentIdea`, and
records a `WorkReference` plus immutable event. It intentionally has no route or
automatic trigger. The Growth calendar screen now asks the user to select an
existing same-brand campaign before calling the bridge and provides a deep link
to the resulting content idea.

## Verification baseline

- `python -m pytest -q`: **64 passed** on 2026-08-14 after adding the execution
  bridge and authenticated endpoint coverage (the pre-bridge baseline was 60).
- The configured suite is `tests/quality`.
- No paid API or live external service is needed for this suite.
- Warnings: Python 3.10 support will age out for current Google libraries; move
  the development/runtime baseline to Python 3.11 or newer.
