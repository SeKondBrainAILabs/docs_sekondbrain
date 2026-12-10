"""Run with: python3 -m unittest discover -s tests -p 'test_wln_feed.py' -v."""

from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest


_SPEC = importlib.util.spec_from_file_location(
    "wln_feed", Path(__file__).resolve().parents[1] / "tools" / "wln_feed.py"
)
wln_feed = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(wln_feed)
validate_bundle = wln_feed.validate_bundle
merge_feed = wln_feed.merge_feed
verify_publication = wln_feed.verify_publication
check_newsletter_link = wln_feed.check_newsletter_link

UPDATE_ID = "ad6f74e0-a2fc-4bec-a147-18da02af6ea0"
SOURCE_ID = "f260e15a-cf37-4172-95f0-7887c31facde"
OTHER_SOURCE_ID = "887dd694-cc70-482d-b02e-e513a25af1ab"
CANONICAL = "https://docs.sekondbrain.ai/sekondbrain/updates/"
PAGE = """<!doctype html><html><body>
<section id="updates"><div id="updates-list"></div></section>
<section id="known-issues"><div id="issues-list"></div></section>
<script>
function render(list, items, kind) {
  var box = document.getElementById(list);
  items.filter(function (i) { return i.kind === kind; }).forEach(function (i) {
    var row = document.createElement("article");
    row.id = i.id;
    row.textContent = i.title;
    box.appendChild(row);
  });
}
fetch("updates.json", { cache: "no-cache" }).then(function (r) { return r.json(); })
  .then(function (feed) {
    render("updates-list", feed.items, "update");
    render("issues-list", feed.items, "known_issue");
  });
</script></body></html>"""


def item(item_id="faster-search", kind="update", **overrides):
    result = {
        "id": item_id,
        "date": "2026-12-10",
        "kind": kind,
        "title": "Faster search",
        "body": "Search now returns results more quickly.",
    }
    result.update(overrides)
    return result


def bundle(*items):
    entries = list(items) if items else [item()]
    return {
        "schema_version": 1,
        "update_id": UPDATE_ID,
        "items": entries,
        "sources": {entry["id"]: [SOURCE_ID] for entry in entries},
    }


class BundlePositiveTests(unittest.TestCase):
    def test_returns_only_detached_public_feed(self):
        private = bundle(item(link="https://docs.sekondbrain.ai/sekondbrain/"))
        before = deepcopy(private)
        public = validate_bundle(private)
        self.assertEqual(public, {"items": private["items"]})
        self.assertNotIn("sources", public)
        self.assertNotIn(UPDATE_ID, repr(public))
        self.assertNotIn(SOURCE_ID, repr(public))
        public["items"][0]["title"] = "Different copy"
        self.assertEqual(private, before)

    def test_update_and_open_resolved_issues(self):
        private = bundle(
            item(),
            item("sync-delay", "known_issue", status="open"),
            item("sync-recovered", "known_issue", status="resolved"),
        )
        self.assertEqual(len(validate_bundle(private)["items"]), 3)

    def test_update_status_and_issue_link_remain_optional(self):
        self.assertEqual(validate_bundle(bundle())["items"], [item()])
        issue = item("sync-delay", "known_issue", status="open")
        self.assertEqual(validate_bundle(bundle(issue))["items"], [issue])

    def test_compact_notion_ids_and_uppercase_uuid_identity(self):
        private = bundle()
        private["update_id"] = UPDATE_ID.replace("-", "").upper()
        private["sources"]["faster-search"] = [SOURCE_ID.upper(), OTHER_SOURCE_ID.replace("-", "")]
        self.assertEqual(validate_bundle(private), {"items": [item()]})

    def test_leap_day_and_date_boundaries(self):
        for valid in ("2024-02-29", "0001-01-01", "9999-12-31"):
            with self.subTest(date=valid):
                self.assertEqual(validate_bundle(bundle(item(date=valid)))["items"][0]["date"], valid)

    def test_plain_unicode_multiline_copy(self):
        copy = item(title="Recherche améliorée", body="Faster search.\n検索の改善も含まれます。")
        self.assertEqual(validate_bundle(bundle(copy))["items"][0], copy)

    def test_public_https_links_and_embedded_links(self):
        for url in (
            "https://docs.sekondbrain.ai/sekondbrain/",
            "https://example.com/help?topic=search#details",
            "https://8.8.8.8/help",
            "https://[2606:4700:4700::1111]/help",
        ):
            with self.subTest(url=url):
                validate_bundle(bundle(item(link=url)))
        validate_bundle(bundle(item(body="Read https://docs.sekondbrain.ai/sekondbrain/ for more.")))


class BundleNegativeTests(unittest.TestCase):
    def test_bundle_shape_and_schema(self):
        cases = [None, [], {}, {**bundle(), "private_notes": "private"}]
        for missing in bundle():
            broken = bundle()
            del broken[missing]
            cases.append(broken)
        for version in (True, False, 0, 2, "1", 1.0, None):
            cases.append({**bundle(), "schema_version": version})
        for broken in cases:
            with self.subTest(bundle=broken):
                self.assertRaises(ValueError, validate_bundle, broken)

    def test_bad_uuid_metadata(self):
        for value in (
            "not-a-uuid", "", None, 123,
            "00000000-0000-0000-0000-000000000000",
            "00000000-0000-4000-0000-000000000000",
            "ad6f74e0-a2fc-0bec-a147-18da02af6ea0",
            "urn:uuid:" + UPDATE_ID, "{" + UPDATE_ID + "}",
            " " + UPDATE_ID, UPDATE_ID + "\n",
        ):
            for field in ("update_id", "source"):
                with self.subTest(value=value, field=field):
                    private = bundle()
                    if field == "update_id":
                        private["update_id"] = value
                    else:
                        private["sources"]["faster-search"] = [value]
                    self.assertRaises(ValueError, validate_bundle, private)

    def test_source_map_exact_coverage_and_nonempty_uuid_lists(self):
        for sources in (
            None, [], {}, {"wrong-id": [SOURCE_ID]},
            {"faster-search": [SOURCE_ID], "extra": [OTHER_SOURCE_ID]},
            {"faster-search": []}, {"faster-search": SOURCE_ID},
            {"faster-search": [SOURCE_ID, SOURCE_ID.upper().replace("-", "")]},
        ):
            with self.subTest(sources=sources):
                self.assertRaises(ValueError, validate_bundle, {**bundle(), "sources": sources})

    def test_unknown_item_fields_fail_not_silently_stripped(self):
        for field in ("sources", "source_ids", "notion_id", "private_notes", "approved_by", "html", "update_id"):
            with self.subTest(field=field):
                self.assertRaises(ValueError, validate_bundle, bundle(item(**{field: "private"})))

    def test_required_item_fields_and_explicit_kind(self):
        for field in ("id", "date", "kind", "title", "body"):
            broken = item()
            del broken[field]
            private = bundle()
            private["items"] = [broken]
            with self.subTest(field=field):
                self.assertRaises(ValueError, validate_bundle, private)
        for kind in (None, "", "Update", "known-issue", [], 0):
            with self.subTest(kind=kind):
                self.assertRaises(ValueError, validate_bundle, bundle(item(kind=kind)))

    def test_no_blank_or_nonstring_public_values(self):
        for field in ("title", "body", "link"):
            for value in (None, "", " \n\t", 123, [], {}, True):
                with self.subTest(field=field, value=value):
                    self.assertRaises(ValueError, validate_bundle, bundle(item(**{field: value})))

    def test_bad_dates_and_status(self):
        for invalid in ("2026-02-29", "2026-13-01", "2026-04-31", "0000-01-01", "2026-1-01", "20261210", "2026-12-10T00:00:00Z", " 2026-12-10", None, 1):
            with self.subTest(date=invalid):
                self.assertRaises(ValueError, validate_bundle, bundle(item(date=invalid)))
        for invalid in (None, "", "closed", "OPEN", [], False):
            with self.subTest(status=invalid):
                self.assertRaises(ValueError, validate_bundle, bundle(item(status=invalid)))

    def test_known_issues_require_explicit_valid_status_in_approved_bundles(self):
        missing = item("sync-delay", "known_issue")
        self.assertRaises(ValueError, validate_bundle, bundle(missing))
        for invalid in (None, "", "closed", "OPEN", "investigating", "in_testing", [], False):
            with self.subTest(status=invalid):
                self.assertRaises(ValueError, validate_bundle, bundle({**missing, "status": invalid}))

    def test_item_ids_are_unique_safe_and_not_reserved(self):
        for invalid in ("", "A-slug", "one_two", "has space", "../escape", "a/b", "-slug", "slug-", "a--b", "#fragment", "é", "updates", "known-issues", "updates-list", "issues-list", UPDATE_ID, UPDATE_ID.replace("-", "")):
            with self.subTest(id=invalid):
                self.assertRaises(ValueError, validate_bundle, bundle(item(invalid)))
        self.assertRaises(ValueError, validate_bundle, bundle(item(), item()))

    def test_item_collection_must_be_nonempty_list_of_objects(self):
        for entries in ([], None, {}, (), [None], ["copy"]):
            with self.subTest(items=entries):
                self.assertRaises(ValueError, validate_bundle, {**bundle(), "items": entries})

    def test_public_copy_cannot_contain_html_contact_tracker_or_secrets(self):
        for copy in (
            "<script>alert(1)</script>", "Hello <b>world</b>",
            "&lt;img src=x onerror=alert(1)&gt;", "%253Cscript%253E",
            "Contact person@example.com", "Contact person%40example.com",
            "Source " + SOURCE_ID, "Source " + SOURCE_ID.replace("-", ""),
            "Tracked under WLN-05", "See PROJ-1234",
            "See https://notion.so/private", "notion.so/private",
            "See https://linear.app/team/issue", "See team.atlassian.net/browse",
            "API_KEY=super-secret-value", "password: private-value",
            "Authorization: Bearer private-value", "Bearer private-value",
            "Basic dXNlcjpwYXNz", "sk-live-secret1234567890",
            "sk_live_secret1234567890", "ghp_abcdefghijklmnop",
            "kemory_" + "abcdefghijklmnop", "AKIAABCDEFGHIJKLMNOP",
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.signature",
            "Text\x00hidden", "Text\u202ehidden", "Text\u200bhidden",
        ):
            for field in ("title", "body"):
                with self.subTest(copy=copy, field=field):
                    self.assertRaises(ValueError, validate_bundle, bundle(item(**{field: copy})))

    def test_links_require_unambiguous_public_https(self):
        bad_urls = (
            "http://example.com", "ftp://example.com", "javascript:alert(1)",
            "//example.com", "/relative", "https:///path", "https://",
            "https://user:password@example.com", "https://user@example.com", "https://@example.com",
            "https://localhost", "https://localhost.example.com", "https://docs.localhost",
            "https://service.internal", "https://docs.local", "https://docs.corp",
            "https://intranet.example.com", "https://private.example.com",
            "https://127.0.0.1", "https://127.1", "https://2130706433",
            "https://0x7f000001", "https://0.0.0.0", "https://10.0.0.1",
            "https://192.168.1.1", "https://172.16.0.1", "https://169.254.169.254",
            "https://100.64.0.1", "https://192.0.2.1", "https://224.0.0.1",
            "https://[::1]", "https://[::]", "https://[fc00::1]",
            "https://[fe80::1]", "https://[::ffff:127.0.0.1]",
            "https://[bad", "https://example.com:wrong", "https://example.com:0", "https://example.com:65536",
            " https://example.com", "https://example.com ", "https://exam\nple.com",
            "https://example.com\\@localhost/path", "https://%6cocalhost.example.com",
            "https://example.com.", "https://exämple.com", "https://bad-.example.com",
            "https://notion.so/private", "https://team.notion.site/private", "https://app.linear.app/private",
            "https://example.com/?token=private", "https://example.com/?email=person%40example.com",
            "https://example.com/" + SOURCE_ID,
        )
        for url in bad_urls:
            with self.subTest(url=url):
                self.assertRaises(ValueError, validate_bundle, bundle(item(link=url)))

    def test_unsafe_urls_inside_prose_also_rejected(self):
        for url in ("http://example.com/help", "https://127.0.0.1/admin", "https://user:pass@example.com", "https://service.internal/path", "www.example.com/help"):
            with self.subTest(url=url):
                self.assertRaises(ValueError, validate_bundle, bundle(item(body="More: " + url)))

    def test_validation_failure_does_not_echo_private_values(self):
        secret = "PRIVATE_PASSWORD_VALUE_123"
        with self.assertRaises(ValueError) as caught:
            validate_bundle(bundle(item(body="password: " + secret)))
        self.assertNotIn(secret, str(caught.exception))


class MergeTests(unittest.TestCase):
    def test_keeps_history_and_appends_in_bundle_order(self):
        old = item("older-change", date="2026-01-01")
        new = [item(), item("sync-delay", "known_issue", status="open")]
        existing = {"items": [old]}
        private = bundle(*new)
        before = deepcopy((existing, private))
        merged = merge_feed(existing, private)
        self.assertEqual(merged, {"items": [old] + new})
        self.assertEqual((existing, private), before)
        merged["items"][0]["body"] = "Detached"
        self.assertEqual((existing, private), before)

    def test_idempotent_reruns_no_duplicates(self):
        private = bundle()
        first = merge_feed({"items": []}, private)
        self.assertEqual(merge_feed(first, private), first)
        private["update_id"] = OTHER_SOURCE_ID
        private["sources"]["faster-search"] = [OTHER_SOURCE_ID]
        self.assertEqual(merge_feed(first, private), first)

    def test_update_conflict_in_any_public_field_is_rejected(self):
        existing = {"items": [item()]}
        for change in ({"title": "Changed"}, {"body": "Changed"}, {"date": "2026-12-11"}, {"kind": "known_issue", "status": "open"}, {"status": "resolved"}, {"link": "https://example.com/help"}):
            with self.subTest(change=change):
                changed = {**existing["items"][0], "date": "2026-12-11", **change}
                self.assertRaises(ValueError, merge_feed, existing, bundle(changed))

    def test_known_issue_resolves_in_place_with_stable_id_and_single_row(self):
        issue = item("sync-delay", "known_issue", status="open", date="2026-12-08")
        resolved = {**issue, "date": "2026-12-09", "status": "resolved",
                    "body": "The sync delay is fixed. Memories now sync normally."}
        merged = merge_feed({"items": [issue]}, bundle(resolved))
        self.assertEqual(merged, {"items": [resolved]})
        self.assertEqual([entry["id"] for entry in merged["items"]], [issue["id"]])

    def test_known_issue_date_only_change_cannot_create_freshness(self):
        for status in ("open", "resolved"):
            with self.subTest(status=status):
                issue = item("sync-delay", "known_issue", status=status, date="2026-12-08")
                existing = {"items": [issue]}
                private = bundle({**issue, "date": "2026-12-09"})
                before = deepcopy((existing, private))
                self.assertRaises(ValueError, merge_feed, existing, private)
                self.assertEqual((existing, private), before)

    def test_resolved_known_issue_can_reopen_with_newer_verified_date(self):
        issue = item("sync-delay", "known_issue", status="resolved", date="2026-12-08")
        reopened = {**issue, "date": "2026-12-09", "status": "open",
                    "body": "Some memories are delayed again. We are investigating."}
        self.assertEqual(merge_feed({"items": [issue]}, bundle(reopened)), {"items": [reopened]})

    def test_known_issue_current_body_refresh_replaces_whole_record(self):
        for status in ("open", "resolved"):
            with self.subTest(status=status):
                issue = item("sync-delay", "known_issue", status=status,
                             date="2026-12-08", link="https://example.com/help")
                refreshed = {**issue, "date": "2026-12-09", "title": "Memory sync delay",
                             "body": "The latest verified sync information is available here."}
                del refreshed["link"]
                self.assertEqual(merge_feed({"items": [issue]}, bundle(refreshed)), {"items": [refreshed]})

    def test_known_issue_exact_retry_is_noop_at_same_date(self):
        issue = item("sync-delay", "known_issue", status="open", date="2026-12-08")
        resolved = {**issue, "date": "2026-12-09", "status": "resolved"}
        for current in (issue, resolved):
            with self.subTest(status=current["status"]):
                existing = {"items": [current]}
                private = bundle(current)
                before = deepcopy((existing, private))
                self.assertEqual(merge_feed(existing, private), existing)
                self.assertEqual((existing, private), before)

    def test_known_issue_refresh_preserves_history_order_and_detached_inputs(self):
        old = item("older-change", date="2026-01-01")
        issue = item("sync-delay", "known_issue", status="open", date="2026-12-08")
        other_issue = item("other-issue", "known_issue", status="resolved", date="2026-12-07")
        shipped = item("later-change", date="2026-12-09")
        refreshed = {**issue, "date": "2026-12-09", "status": "resolved", "body": "Memory sync is fixed."}
        new_update = item()
        new_issue = item("new-issue", "known_issue", status="open")
        existing = {"items": [old, issue, other_issue, shipped]}
        private = bundle(new_update, refreshed, new_issue)
        before = deepcopy((existing, private))
        merged = merge_feed(existing, private)
        self.assertEqual(merged, {"items": [old, refreshed, other_issue, shipped, new_update, new_issue]})
        self.assertEqual(merge_feed(merged, private), merged)
        self.assertEqual((existing, private), before)
        for entry in merged["items"]:
            entry["body"] = "Detached"
        self.assertEqual((existing, private), before)

    def test_cross_kind_changes_are_rejected_even_with_newer_date(self):
        for previous_kind, next_kind in (("update", "known_issue"), ("known_issue", "update")):
            with self.subTest(previous_kind=previous_kind):
                previous = item(kind=previous_kind, status="open", date="2026-12-08")
                changed = {**previous, "kind": next_kind, "date": "2026-12-09"}
                self.assertRaises(ValueError, merge_feed, {"items": [previous]}, bundle(changed))

    def test_known_issue_changes_require_strictly_newer_date(self):
        for previous_status, next_status in (("open", "resolved"), ("resolved", "open")):
            issue = item("sync-delay", "known_issue", status=previous_status)
            for stale_date in ("2026-12-09", "2026-12-10"):
                for change in ({"title": "Changed"}, {"body": "Changed"}, {"status": next_status},
                               {"link": "https://example.com/help"}):
                    with self.subTest(status=previous_status, date=stale_date, change=change):
                        private = bundle({**issue, "date": stale_date, **change})
                        existing = {"items": [issue]}
                        before = deepcopy((existing, private))
                        self.assertRaises(ValueError, merge_feed, existing, private)
                        self.assertEqual((existing, private), before)
        self.assertRaises(ValueError, merge_feed, {"items": [issue]}, bundle({**issue, "date": "2026-12-09"}))

    def test_stale_approved_bundle_cannot_roll_back_resolved_issue(self):
        issue = item("sync-delay", "known_issue", status="open", date="2026-12-08")
        stale = bundle(issue)
        resolved = {**issue, "status": "resolved", "date": "2026-12-09"}
        current = merge_feed({"items": [issue]}, bundle(resolved))
        self.assertRaises(ValueError, merge_feed, current, stale)
        self.assertEqual(current, {"items": [resolved]})

    def test_known_issue_refresh_rejects_missing_or_unknown_status(self):
        issue = item("sync-delay", "known_issue", status="open", date="2026-12-08")
        missing = {**issue, "date": "2026-12-09"}
        del missing["status"]
        for changed in (missing, {**missing, "status": "investigating"}):
            with self.subTest(changed=changed):
                self.assertRaises(ValueError, merge_feed, {"items": [issue]}, bundle(changed))

    def test_legacy_statusless_issue_is_preserved_without_inference(self):
        legacy = item("sync-delay", "known_issue", date="2026-12-08")
        existing = {"items": [legacy]}
        merged = merge_feed(existing, bundle())
        self.assertEqual(merged, {"items": [legacy, item()]})
        self.assertNotIn("status", merged["items"][0])
        self.assertTrue(verify_publication([legacy], merged, PAGE))
        self.assertTrue(check_newsletter_link(CANONICAL + "#known-issues", merged, PAGE))
        self.assertRaises(ValueError, merge_feed, existing, bundle(legacy))

    def test_legacy_issue_refresh_needs_explicit_status_and_newer_date(self):
        legacy = item("sync-delay", "known_issue", date="2026-12-08")
        for status in ("open", "resolved"):
            with self.subTest(status=status):
                explicit = {**legacy, "status": status}
                self.assertRaises(ValueError, merge_feed, {"items": [legacy]}, bundle(explicit))
                refreshed = {**explicit, "date": "2026-12-09"}
                self.assertEqual(merge_feed({"items": [legacy]}, bundle(refreshed)), {"items": [refreshed]})

    def test_known_issue_refresh_still_enforces_public_privacy_guards(self):
        issue = item("sync-delay", "known_issue", status="open", date="2026-12-08")
        for change in ({"title": "Contact person@example.com"}, {"body": "password: private-value"},
                       {"link": "https://notion.so/private"}, {"private_notes": "Private"}):
            with self.subTest(change=change):
                changed = {**issue, "date": "2026-12-09", **change}
                self.assertRaises(ValueError, merge_feed, {"items": [issue]}, bundle(changed))

    def test_conflict_after_valid_issue_refresh_leaves_both_inputs_unchanged(self):
        issue = item("sync-delay", "known_issue", status="open", date="2026-12-08")
        existing = {"items": [issue, item()]}
        private = bundle({**issue, "date": "2026-12-09", "status": "resolved"}, item(body="Changed"))
        before = deepcopy((existing, private))
        self.assertRaises(ValueError, merge_feed, existing, private)
        self.assertEqual((existing, private), before)

    def test_rejects_invalid_existing_history_not_silently_sanitized(self):
        for existing in (None, [], {}, {"items": [], "sources": {}}, {"items": [item(), item()]}, {"items": [item(private_note="Private")]}, {"items": [item(body="Contact person@example.com")]}):
            with self.subTest(existing=existing):
                self.assertRaises(ValueError, merge_feed, existing, bundle())

    def test_conflicting_merge_leaves_both_inputs_unchanged(self):
        existing = {"items": [item()]}
        private = bundle(item(body="Changed approved copy"))
        before = deepcopy((existing, private))
        self.assertRaises(ValueError, merge_feed, existing, private)
        self.assertEqual((existing, private), before)


class PublicationTests(unittest.TestCase):
    def test_expected_exact_presence_allows_history(self):
        expected = [item(), item("sync-delay", "known_issue")]
        live = {"items": [item("older-change")] + list(reversed(expected))}
        before = deepcopy((expected, live))
        self.assertTrue(verify_publication(expected, live, PAGE))
        self.assertEqual((expected, live), before)

    def test_dynamic_item_anchor_not_required_in_raw_html(self):
        self.assertNotIn('id="faster-search"', PAGE)
        self.assertTrue(verify_publication([item()], {"items": [item()]}, PAGE))

    def test_missing_modified_extra_optional_field_and_wrong_kind_rejected(self):
        for live in (
            {"items": []}, {"items": [item("other")]},
            {"items": [item(title="Wrong")]}, {"items": [item(kind="known_issue")]},
            {"items": [item(status="open")]},
        ):
            with self.subTest(live=live):
                self.assertRaises(ValueError, verify_publication, [item()], live, PAGE)

    def test_expected_must_be_nonempty_valid_public_items(self):
        for expected in ([], None, {"items": [item()]}, [item(), item()], [item(private_notes="Private")]):
            with self.subTest(expected=expected):
                self.assertRaises(ValueError, verify_publication, expected, {"items": [item()]}, PAGE)

    def test_invalid_or_duplicate_live_history_fails(self):
        for live in ({"items": [item(), item()]}, {"items": [item(), item("old", body="WLN-06")]}, {"items": [item()], "sources": {}}):
            with self.subTest(live=live):
                self.assertRaises(ValueError, verify_publication, [item()], live, PAGE)

    def test_page_requires_actual_script_fetch_lists_and_dynamic_row_ids(self):
        broken_pages = (
            "", None, "<p>updates.json updates-list issues-list</p>",
            PAGE.replace('fetch("updates.json"', 'fetch("other.json"'),
            PAGE.replace('fetch("updates.json"', 'fetch("https://evil.example.com/updates.json"'),
            PAGE.replace('<div id="updates-list">', '<div id="missing">'),
            PAGE.replace('<div id="issues-list">', '<div id="missing">'),
            PAGE.replace('<section id="known-issues">', '<section id="missing">'),
            PAGE.replace('render("issues-list"', 'render("missing"'),
            PAGE.replace("row.id = i.id;", "row.id = 'fixed';"),
            PAGE.replace("<script>", '<script type="application/json">'),
            PAGE.replace("<script>", '<script src="external.js">'),
            PAGE.replace("<script>", "<noscript><script>").replace("</script>", "</script></noscript>"),
            PAGE.replace("<script>", "<template><script>").replace("</script>", "</script></template>"),
            PAGE.replace("<script>", "<!-- <script>").replace("</script>", "</script> -->"),
            PAGE.replace("<script>", "<script> /* ").replace("</script>", " */ </script>"),
            PAGE.replace('<section id="updates">', '<div id="updates"></div><section id="updates">'),
        )
        for html in broken_pages:
            with self.subTest(html=html):
                self.assertRaises(ValueError, verify_publication, [item()], {"items": [item()]}, html)

    def test_all_canonical_feed_fetch_paths(self):
        for path in ("updates.json", "./updates.json", "/sekondbrain/updates/updates.json", CANONICAL + "updates.json"):
            with self.subTest(path=path):
                self.assertTrue(verify_publication([item()], {"items": [item()]}, PAGE.replace('fetch("updates.json"', 'fetch("' + path + '"')))


class NewsletterTests(unittest.TestCase):
    def setUp(self):
        self.feed = {"items": [item(), item("sync-delay", "known_issue", status="open")]}

    def test_canonical_sections_and_dynamic_item_links(self):
        for fragment in ("updates", "known-issues", "faster-search", "sync-delay"):
            with self.subTest(fragment=fragment):
                self.assertTrue(check_newsletter_link(CANONICAL + "#" + fragment, self.feed, PAGE))

    def test_root_and_tracked_newsletter_links_remain_compatible(self):
        for url in (CANONICAL, CANONICAL + "?utm_source=email#updates",
                    CANONICAL + "?utm_source=email&utm_medium=email&utm_campaign=weekly&utm_content=shipped#faster-search"):
            with self.subTest(url=url):
                self.assertTrue(check_newsletter_link(url, self.feed, PAGE))
        for query in ("redirect=https://evil.example.com", "utm_source=", "utm_source=email&utm_source=other",
                      "utm_content=person%40example.com", "utm_source"):
            with self.subTest(query=query):
                self.assertRaises(ValueError, check_newsletter_link, CANONICAL + "?" + query + "#updates", self.feed, PAGE)

    def test_relevant_section_must_have_content(self):
        for url, feed in (
            (CANONICAL + "#updates", {"items": [item("sync-delay", "known_issue")]}),
            (CANONICAL + "#known-issues", {"items": [item()]}),
            (CANONICAL + "#updates", {"items": []}),
            (CANONICAL + "#known-issues", {"items": []}),
            (CANONICAL + "#faster-search", {"items": []}),
        ):
            with self.subTest(url=url, feed=feed):
                self.assertRaises(ValueError, check_newsletter_link, url, feed, PAGE)

    def test_rejects_noncanonical_or_missing_unknown_anchors(self):
        for url in (
            CANONICAL + "#", CANONICAL + "#missing", CANONICAL + "#source",
            CANONICAL + "#updates-list", CANONICAL + "#nav-toggle", CANONICAL + "#UPDATES",
            CANONICAL + "#%75pdates", CANONICAL + "#updates#known-issues",
            CANONICAL + "?redirect=elsewhere#updates", CANONICAL + "?#updates",
            CANONICAL.replace("https:", "http:") + "#updates",
            CANONICAL.replace("docs.sekondbrain.ai", "evil.example.com") + "#updates",
            CANONICAL.replace("docs.sekondbrain.ai", "docs.sekondbrain.ai.evil.example.com") + "#updates",
            CANONICAL.replace("docs.sekondbrain.ai", "docs.sekondbrain.ai:443") + "#updates",
            CANONICAL.replace("docs.sekondbrain.ai", "user@docs.sekondbrain.ai") + "#updates",
            CANONICAL.replace("docs.sekondbrain.ai", "DOCS.sekondbrain.ai") + "#updates",
            CANONICAL.rstrip("/") + "#updates", CANONICAL + "index.html#updates",
            CANONICAL.replace("/updates/", "/%75pdates/") + "#updates",
            CANONICAL.replace("/updates/", "/other/../updates/") + "#updates",
            " " + CANONICAL + "#updates", CANONICAL + "#updates\n",
        ):
            with self.subTest(url=url):
                self.assertRaises(ValueError, check_newsletter_link, url, self.feed, PAGE)

    def test_static_html_anchor_is_not_a_feed_item(self):
        html = PAGE.replace("<body>", '<body><a id="invented">Not a published item</a>')
        self.assertRaises(ValueError, check_newsletter_link, CANONICAL + "#invented", self.feed, html)

    def test_requires_valid_feed_and_page_without_mutating_them(self):
        before = deepcopy(self.feed)
        self.assertTrue(check_newsletter_link(CANONICAL + "#updates", self.feed, PAGE))
        self.assertEqual(self.feed, before)
        self.assertRaises(ValueError, check_newsletter_link, CANONICAL + "#updates", {"items": [item(), item()]}, PAGE)
        self.assertRaises(ValueError, check_newsletter_link, CANONICAL + "#updates", self.feed, "<p>No feed renderer</p>")


if __name__ == "__main__":
    unittest.main()
