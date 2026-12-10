# WLN publishing contract

Version 1.1. Existing work items: WLN-05/S9N-11698 and WLN-06/S9N-11699. This is an additive CLI integration for the existing static docs repository, not a new editorial system or sender.

## Inputs and trust boundaries

Only a current, unarchived customer-update record in the configured Notion database with Status exactly Ready to publish can drive preparation. An event carries only its page identity. It cannot supply approval or public copy. The builder reads the current page and its exact JSON bundle and repeats that check before the external write. The private source map must cover every public item.

The public feed is a strict projection of allowed item fields. Validation catches common private identifiers, credentials, internal links and markup but does not replace the upstream sensitive-data audit or human editorial decision. Input sizes and network requests must be bounded. Unknown fields fail closed.

## External systems

Notion REST uses a token from NOTION_TOKEN and the existing editorial properties; no schema additions. GitHub operations use authenticated gh and the fixed documentation repository by default. Each update has one deterministic branch and review PR; default-branch pushes and automatic merges are forbidden. Production publication continues through the existing human merge and Pages workflow.

Public HTTP verification reads only the canonical docs origin. A successful status code alone does not establish publication. It must match the exact expected approved items and the merged receipt. Publication status and source tagging remain human-operated in this version.

## Outputs

Tracked output consists of the canonical public feed and a receipt containing only public item data and its hash. Source IDs and private bundles remain in Notion or private local temporary files. They must not enter committed receipts, PR bodies, logs or uploaded workflow artifacts. There is no email, recipient, account-activity or SendGrid access.

## Retry and revocation

An identical event reuses the review PR and does not duplicate feed items. Reusing an existing item ID with changed content is rejected for a fresh human-reviewed correction. Revoked approval, changed content, wrong database, archived source, malformed source map, unmerged PR or stale public deployment must fail before reconciliation. Existing historical feed entries and unrelated tracker tags are preserved.

## Test gate

Standard-library unittest covers valid bundles, rejected private/invalid data, duplicate and retry boundaries, approval and revocation gates, unmerged content and stale publication. The repository's existing preflight and generated-file checks remain required. No test makes a live service call.

The page must restore the current requested fragment after both asynchronous feed lists render. Native fragment targeting and scrolling must work without changing the URL, query, hash, history length or history state. Unknown, empty or malformed fragments must remain safe. Four dependency-free source-contract tests guard the render boundary and native replacement behavior; separate intercepted-HTTP Chromium evidence checks actual targeting and scrolling with immediate and delayed feeds.

## Changelog

1.1: Restore cold/direct fragment navigation after JSON rendering and add source-contract regression tests. Approval, publication and reconciliation boundaries are unchanged.
