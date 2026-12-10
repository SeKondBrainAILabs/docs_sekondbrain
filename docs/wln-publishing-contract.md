# WLN publishing contract

Version 1.3. Existing work items: WLN-05/S9N-11698 and WLN-06/S9N-11699. This is an additive CLI integration for the existing static docs repository, not a new editorial system or sender.

## Inputs and trust boundaries

Only a current, unarchived customer-update record in the configured Notion database with Status exactly Ready to publish can drive preparation. An event carries only its page identity. It cannot supply approval or public copy. The builder reads the current page and its exact JSON bundle and repeats that check before the external write. The private source map must cover every public item.

The public feed is a strict projection of allowed item fields. Validation catches common private identifiers, credentials, internal links and markup but does not replace the upstream sensitive-data audit or human editorial decision. Input sizes and network requests must be bounded. Unknown fields fail closed.

## External systems

Notion REST uses a token from NOTION_TOKEN and the existing editorial properties; no schema additions. GitHub operations use authenticated gh and the fixed documentation repository by default. Each update has one deterministic branch and review PR; default-branch pushes and automatic merges are forbidden. Production publication continues through the existing human merge and Pages workflow.

Public HTTP verification reads only the canonical docs origin. A successful status code alone does not establish publication. It must match the exact expected approved items and the merged receipt. Publication status and source tagging remain human-operated in this version.

## Outputs

Tracked output consists of the canonical public feed and a receipt containing only public item data and its hash. Source IDs and private bundles remain in Notion or private local temporary files. They must not enter committed receipts, PR bodies, logs or uploaded workflow artifacts. There is no email, recipient, account-activity or SendGrid access.

## Retry and revocation

An identical event reuses the review PR and does not duplicate feed items. Shipped update records and item kinds are immutable. A freshly human-approved known_issue bundle may refresh the existing stable ID in place only with a strictly newer substantive status date. A date-only change is rejected. Exact retries are no-ops; older or equal-date conflicts fail closed for manual correction. Other historical entries retain their content and order. Revoked approval, changed source content, wrong database, archived source, malformed source map, unmerged PR or stale public deployment must fail before reconciliation. Unrelated tracker tags are preserved.

Known issues are end-user-readable bugs and current status for Kemory, Chrome Extension, kReasoning and Core Backend. Source them from existing tracker bug types and component/product evidence, not only the legacy inline issues table. Shipped-release filters do not determine whether an unresolved bug exists. New approval bundles require explicit open/resolved status; richer supported status belongs in the body. Done or a merge alone never means resolved. Keep unresolved approved issues visible; the newsletter's 14-day window selects new substantive status evidence. Never invent a newer date, fix, workaround or ETA to pass a gate. Customer-safety review and separate human publication approval remain required.

## Docs coverage and publication date

Docs source coverage is the last 30 days before the frozen cutoff for updates and substantive known-issue status evidence. Newsletter lanes and its 14-day window are unchanged. Retain existing published items, historical data and unresolved approved issues; the browser must not hide entries based on age. The coverage label does not certify completed review or backfill.

The visible Updated at date is generated into a semantic `<time>` in the canonical HTML from the committer timestamp of the last commit changing `sekondbrain/updates/updates.json`, normalized to UTC. It is independent of individual item/status dates and the current browser/build time. A rebuild or unrelated commit must not advance it. Missing/invalid metadata, shallow history and uncommitted feed edits fail closed. Run generation before content-derived files and the shared `/kemory/` compatibility mirror. Do not add publication metadata to the in-product feed schema or maintain a separate alias feed.

## Test gate

Standard-library unittest covers valid bundles, rejected private/invalid data, duplicate and retry boundaries, approval and revocation gates, unmerged content and stale publication. The repository's existing preflight and generated-file checks remain required. No test makes a live service call.

The page must restore the current requested fragment after both asynchronous feed lists render. Native fragment targeting and scrolling must work without changing the URL, query, hash, history length or history state. Unknown, empty or malformed fragments must remain safe. Four dependency-free source-contract tests guard the render boundary and native replacement behavior; separate intercepted-HTTP Chromium evidence checks actual targeting and scrolling with immediate and delayed feeds.

## Changelog

1.3: Set docs-only coverage to 30 days while retaining history and unresolved issues. Add feed-commit-derived UTC publication metadata without changing the feed schema or newsletter window.

1.2: Clarify known-issue bug scope and customer-readable status. Allow newer-date human-approved refreshes under one stable issue ID, retain immutable shipped updates, and require explicit issue status in new bundles. Empty issue lists describe publication, not absence of bugs.

1.1: Restore cold/direct fragment navigation after JSON rendering and add source-contract regression tests. Approval, publication and reconciliation boundaries are unchanged.
