# WLN docs publishing tracker

PRIMARY_REPO: docs_sekondbrain. Branch: DEV_MANUS_1012_WLNDocsPublishing. Additive Python standard-library CLI and GitHub Actions integration; no AI inference, database migration, shared service or new submodule.

This tracks implementation of existing WLN-05 and WLN-06, not editorial approval or deployment. Source ticket statuses are independent of code-test status.

| Story | Build | Positive | Negative | Boundary | Auth | Evidence |
|---|---|---|---|---|---|---|
| WLN-05 approved Notion record -> docs review PR | Implemented; awaiting review | Pass | Pass | Pass | Pass | tools/wln_publish.py; tests/test_wln_publish.py; real local Git retry test |
| WLN-06 verify human merge and deployed content | Implemented; human reconciliation | Pass | Pass | Pass | Pass | Exact immutable merged receipt, current source hash, exact live public entries; private evidence only |
| Newsletter destination validation | Implemented | Pass | Pass | Pass | N/A | Root/section/dynamic item anchors; safe UTM fields; empty feed rejected |

## Test evidence

`python3 -m unittest discover -s tests -p 'test_wln*.py' -q`: 79 tests passed. Two tests use a real local bare Git remote with mocked Notion/GitHub APIs to exercise initial preparation, retry and revoked approval without a network write. The remaining tests cover pure feed, service-boundary and authorization behavior.

`python3 tools/preflight.py`: passed. Existing llms, sitemap and compatibility-mirror generators passed; the canonical and compatibility feeds match byte-for-byte. Workflow YAML parsed successfully. `git diff --check` passed.

A read-only live `check-link` invocation correctly rejected the currently empty public feed with a nonzero exit. No live approval-to-PR run was possible because no Ready to publish record exists.

## Rollout dependencies

Human-review and merge the implementation. Configure NOTION_UPDATES_TOKEN with access to the existing editorial database. Enable GitHub Actions to create PRs (the repository reported that option disabled); the CLI can otherwise use an authorized GitHub account. Review a current customer-update bundle and mark it Ready to publish, then manually dispatch prepare. Human merge the content PR, wait for deployment, dispatch verify, and perform exact-source reconciliation.

No automatic Notion publication/approval status writes, no automatic source tags, no merge or email send. The Notion-event receiver is supplied but a live Notion bridge subscription is not installed. The companion Core_Backend release guard has its own review/deployment. The Friday Manus drafting prompt was repaired but remains paused.

## Review handoff

Docs implementation: [PR #64](https://github.com/SeKondBrainAILabs/docs_sekondbrain/pull/64), with green implementation PR CI. Companion newsletter release guard: [Core_Backend PR #1019](https://github.com/SeKondBrainAILabs/Core_Backend/pull/1019). Its focused suite passes 30 tests with 100% statement coverage of the new gate; the database-free newsletter regression suite passes 530 tests, and five import-layer tests pass. PostgreSQL-backed suites and provider sends were not run. Backend CI status is not readable with the current integration scope.

Both existing WLN task bodies contain review links, test evidence and activation dependencies. They remain In progress pending human review and rollout, not complete or published. The schedule remains paused; its timezone metadata changed on the detail-only update and must be corrected/revalidated against the intended Friday time before activation. No recurring process was enabled.
