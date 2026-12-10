# WLN docs publishing build

## Session ecosystem declaration
- PRIMARY_REPO: docs_sekondbrain
- Build mode: MID-FLIGHT; add missing WLN-05 and WLN-06 implementation to existing static docs repo.
- Branch: DEV_MANUS_1012_WLNDocsPublishing
- Stack: Python 3.12 standard library CLI; GitHub Actions; existing GitHub Pages site; existing Notion editorial database.
- Submodules: none declared by this repository. No AI inference or feature-to-feature service calls; do not introduce unrelated services or submodules.
- Source stories: WLN-05/S9N-11698; WLN-06/S9N-11699. Reuse existing tickets, properties and customer update database.
- Tests: positive valid bundle, negative sensitive/invalid payload, boundary duplicates/retries, authorization approval revocation and merge gates.
- Ownership: feed agent owns tools/wln_feed.py + tests/test_wln_feed.py; publisher agent owns tools/wln_publish.py + tests/test_wln_publish.py; parent owns workflow, runbook, CI, tracker and integration checks.
- Deployment: branch/review PR only. No human approval/status changes, merges, tags, sends or live schedules in this build.

## Acceptance gates
- [x] Strict public feed, preservation of history, safe direct links.
- [x] Approved Notion record -> deterministic review branch/PR, current state rechecked.
- [x] Exact human-merged PR + exact deployed feed -> private reconciliation evidence, never premature tags.
- [x] Empty/stale newsletter destination fails validation.
- [x] Unit tests and existing repository preflight pass.
- [x] Review PR and source tracker evidence delivered; operational setup gaps listed.

## Real-data dry-run follow-up

- Fragment agent owned canonical updates/index.html, tests/test_wln_page.py and the private standalone browser harness; parent owned tracker, contract, runbook and commit/PR updates. No overlapping file edits.
- [x] Two real unapproved draft items generated outside the public repository; no publication or source-state mutation.
- [x] Cold async item/section fragment bug reproduced, fixed and checked with immediate and delayed feeds.
- [x] 83 unit tests, preflight, alias generation and diff checks pass; both standalone Chromium fixture and real-draft runs pass 85 checks each.
- [x] Seven real-draft backend checks pass with intercepted HTTP; no database or email-provider access.
- [ ] Human review, live editorial approval and deployment remain separate rollout gates.

## Known-issues clarification

- Feed agent owned tools/wln_feed.py and tests/test_wln_feed.py; parent owned documentation, empty-state wording, Notion rules and the paused schedule instruction. No overlapping edits.
- [x] Bug/current-status scope recorded for Kemory, Chrome Extension, kReasoning and Core Backend with plain end-user copy and existing tracker fields.
- [x] Explicit issue status, stable-ID newer-date refresh and stale/same-date conflict holds implemented; shipped updates and kinds stay immutable.
- [x] 98 unit tests pass, including 15 added status-lifecycle regressions and date-only freshness rejection; preflight passes.
- [x] Existing schedule remains paused with timing, connectors and run mode unchanged. No public content, bug status, approval or send changed.
