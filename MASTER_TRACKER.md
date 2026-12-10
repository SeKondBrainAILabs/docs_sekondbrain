# WLN docs publishing tracker

PRIMARY_REPO: docs_sekondbrain. Branch: DEV_MANUS_1012_WLNDocsPublishing. Additive Python standard-library CLI and GitHub Actions integration; no AI inference, database migration, shared service or new submodule.

This tracks implementation of existing WLN-05 and WLN-06, not editorial approval or deployment. Source ticket statuses are independent of code-test status.

| Story | Build | Positive | Negative | Boundary | Auth | Evidence |
|---|---|---|---|---|---|---|
| WLN-05 approved Notion record -> docs review PR | Implemented; awaiting review | Pass | Pass | Pass | Pass | tools/wln_publish.py; tests/test_wln_publish.py; real local Git retry test |
| WLN-06 verify human merge and deployed content | Implemented; human reconciliation | Pass | Pass | Pass | Pass | Exact immutable merged receipt, current source hash, exact live public entries; private evidence only |
| Newsletter destination validation | Implemented | Pass | Pass | Pass | N/A | Root/section/dynamic item anchors; safe UTM fields; empty feed rejected |

## Test evidence

`python3 -m unittest discover -s tests -p 'test_wln*.py' -q`: 98 tests passed, including four async-fragment source-contract tests and 15 additional known-issue status regressions. Two tests use a real local bare Git remote with mocked Notion/GitHub APIs to exercise initial preparation, retry and revoked approval without a network write. The remaining tests cover pure feed, service-boundary and authorization behavior.

`python3 tools/preflight.py`: passed. Existing llms, sitemap and compatibility-mirror generators passed; the canonical and compatibility feeds match byte-for-byte. Workflow YAML parsed successfully. `git diff --check` passed.

A read-only live `check-link` invocation correctly rejected the currently empty public feed with a nonzero exit. No live approval-to-PR run was possible because no Ready to publish record exists.

## Real-data backfill dry run

The frozen rolling 14-day run ending 2026-12-10T13:36:54Z returned 36 complete candidates. Nineteen fallback-date candidates were held for bulk-close days. Independent review of the remaining 17 produced two safe drafts, 12 review holds and three internal-only exclusions. Public sync was not a gate. The draft and private source evidence remain outside this public repository; the checked-in feed is unchanged.

Local generation passed strict validation, exact-byte retry idempotence, item/link matching and private-identifier exclusion. Seven intercepted-HTTP backend cases using the real two-item draft passed. No Notion record, approval, source tag, live content, email or schedule was changed by this run.

Browser testing exposed a real regression: cold item-fragment links did not select or scroll to asynchronously inserted rows. After both lists render, the page now safely decodes the current fragment and retries native fragment navigation for an existing target with `location.replace(location.href)`. The exact URL, attribution parameters and history remain unchanged.

The standalone Chromium harness passed 85/85 checks with a synthetic update/known-issue fixture and 85/85 with the real unapproved draft. Each run includes 13 pure checks and 72 browser checks. Coverage includes immediate/350ms feeds, `:target` and viewport position, static known-issues layout shifts, current hash changes during loading, encoded/malformed/missing fragments and URL/history preservation. All HTTP was intercepted. Real drafts, screenshots, source mappings and per-item reviews were not uploaded to GitHub. Browser behavior was checked in Chromium, not Safari or Firefox.

## Known-issues scope and lifecycle

Sachin clarified that known issues are end-user-readable bugs and their current status for Kemory, Chrome Extension, kReasoning and Core Backend. Source existing tracker bug types and component evidence, not only the legacy inline issues table. No new tracker columns or product-setting changes. Public sync remains irrelevant; customer-safety review and human approval remain required. Open approved issues stay visible until verified resolution; the newsletter window selects substantive new status evidence, not the age of the underlying bug.

New issue bundles require explicit open/resolved status. Richer supported status belongs in the customer-readable body; Done, a merge or staging alone never establishes resolution. A fresh approved bundle can refresh one stable issue ID only with a strictly newer substantive status date. Tests cover resolve/reopen, one row, history/order preservation, detached inputs, exact retry, stale replay, same-date holds, date-only freshness rejection, immutable shipped updates and kinds, legacy compatibility and privacy. Same-day conflicting changes need explicit reviewed correction, not invented dates. The page's empty state now says no known issues published rather than claiming no bugs exist.

The existing Notion WLN plan and shared engine spec were updated with this rule, and the existing schedule instruction was updated while preserving pause, cron, timezone, connectors and run mode. No actual bug draft, issue approval, public feed change or send was created in this clarification step.

The follow-up standalone harness passed 86/86 checks with the synthetic issue fixture and 86/86 with the unchanged real draft. It adds an explicit newer-date status-refresh check and verifies the new publication-only empty-state wording. Final unit suite: 98 passed. Compatibility generation and preflight passed.

## Rollout dependencies

Human-review and merge the implementation. Configure NOTION_UPDATES_TOKEN with access to the existing editorial database. Enable GitHub Actions to create PRs (the repository reported that option disabled); the CLI can otherwise use an authorized GitHub account. Review a current customer-update bundle and mark it Ready to publish, then manually dispatch prepare. Human merge the content PR, wait for deployment, dispatch verify, and perform exact-source reconciliation.

No automatic Notion publication/approval status writes, no automatic source tags, no merge or email send. The Notion-event receiver is supplied but a live Notion bridge subscription is not installed. The companion Core_Backend release guard has its own review/deployment. The Friday Manus drafting prompt was repaired but remains paused.

## Review handoff

Docs implementation: [PR #64](https://github.com/SeKondBrainAILabs/docs_sekondbrain/pull/64), with green implementation PR CI. Companion newsletter release guard: [Core_Backend PR #1019](https://github.com/SeKondBrainAILabs/Core_Backend/pull/1019). Its focused suite passes 30 tests with 100% statement coverage of the new gate; the database-free newsletter regression suite passes 530 tests, and five import-layer tests pass. PostgreSQL-backed suites and provider sends were not run. Backend CI status is not readable with the current integration scope.

Both existing WLN task bodies contain review links, test evidence and activation dependencies. They remain In progress pending human review and rollout, not complete or published. The schedule remains paused; its timezone metadata changed on the detail-only update and must be corrected/revalidated against the intended Friday time before activation. No recurring process was enabled.
