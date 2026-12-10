"""Feed-publication metadata and docs-only coverage contracts; no live services.

Git metadata is mocked; fixture feeds and mirrors live in temporary directories.
No Git mutation or private source bundle is needed by this suite.
"""
from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import gen_kemory_aliases as aliases
from tools import gen_updates_metadata as metadata

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / metadata.PAGE_PATH).read_text(encoding="utf-8")
STAMP = "2026-12-10T14:31:46+00:00"


class PublicationMetadataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.page = self.root / metadata.PAGE_PATH
        self.page.parent.mkdir(parents=True)
        self.page.write_text(HTML, encoding="utf-8")
        self.feed = self.root / metadata.FEED_PATH
        # Deliberately unlike commit metadata: item/status dates are not freshness.
        self.feed.write_text('{"items": [{"date": "2001-01-01"}]}\n', encoding="utf-8")
        self.feed_before = self.feed.read_bytes()
        self.raw = STAMP
        self.shallow = "false"
        self.dirty = False
        self.log_calls = []
        self.patcher = patch.object(metadata, "git", side_effect=self.git)
        self.git_mock = self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def git(self, root, *args):
        self.assertEqual(root, self.root)
        if args == ("rev-parse", "--is-shallow-repository"):
            return self.shallow
        if args == ("diff", "--quiet", "HEAD", "--", metadata.FEED_PATH):
            if self.dirty:
                raise subprocess.CalledProcessError(1, "git")
            return ""
        self.assertEqual(args, ("log", "-1", "--format=%cI", "HEAD", "--", metadata.FEED_PATH))
        self.log_calls.append(args)
        return self.raw

    def test_timestamp_comes_only_from_last_feed_commit_not_item_dates(self):
        result = metadata.generate(self.root)
        self.assertEqual(result, datetime(2026, 12, 10, 14, 31, 46, tzinfo=timezone.utc))
        page = self.page.read_text(encoding="utf-8")
        self.assertIn('<time datetime="2026-12-10T14:31:46Z">2026-12-10 14:31 UTC</time>', page)
        self.assertEqual(self.feed.read_bytes(), self.feed_before)
        self.assertEqual(len(self.log_calls), 1)

    def test_committer_offset_converts_across_day_boundary_to_utc(self):
        self.raw = "2026-12-11T01:15:46+04:00"
        metadata.generate(self.root)
        self.assertIn('<time datetime="2026-12-10T21:15:46Z">2026-12-10 21:15 UTC</time>',
                      self.page.read_text(encoding="utf-8"))

    def test_git_utc_z_format_is_accepted(self):
        self.raw = "2026-12-10T14:31:46Z"
        result = metadata.generate(self.root)
        self.assertEqual(result, datetime(2026, 12, 10, 14, 31, 46, tzinfo=timezone.utc))
        self.assertIn('<time datetime="2026-12-10T14:31:46Z">2026-12-10 14:31 UTC</time>',
                      self.page.read_text(encoding="utf-8"))

    def test_rebuilds_and_unrelated_head_changes_are_byte_stable(self):
        metadata.generate(self.root)
        before = self.page.read_bytes()
        mtime = self.page.stat().st_mtime_ns
        (self.root / "unrelated.html").write_text("Unrelated change", encoding="utf-8")
        with patch.object(Path, "write_text", autospec=True) as write:
            metadata.generate(self.root)
            write.assert_not_called()
        self.assertEqual(self.page.read_bytes(), before)
        self.assertEqual(self.page.stat().st_mtime_ns, mtime)
        self.assertEqual(self.feed.read_bytes(), self.feed_before)

    def test_committed_feed_change_uses_its_new_publication_date(self):
        metadata.generate(self.root)
        self.feed.write_text('{"items": [{"date": "2001-01-01", "title": "Changed"}]}\n', encoding="utf-8")
        feed_before = self.feed.read_bytes()
        # Model the new committed feed version, not a browser/build clock tick.
        self.raw = "2026-12-12T23:45:12-02:00"
        metadata.generate(self.root)
        self.assertIn('<time datetime="2026-12-13T01:45:12Z">2026-12-13 01:45 UTC</time>',
                      self.page.read_text(encoding="utf-8"))
        self.assertEqual(self.feed.read_bytes(), feed_before)

    def test_empty_or_invalid_commit_metadata_fails_without_rewriting(self):
        before = self.page.read_bytes()
        for raw in ("", "private-invalid-value", "2026-12-10", "2026-12-10T14:31:46",
                    "2026-02-30T14:31:46+00:00",
                    "2026-12-10T14:31:46+24:00", "9999-12-31T23:59:59-01:00"):
            with self.subTest(raw=raw):
                self.raw = raw
                with self.assertRaises(ValueError) as caught:
                    metadata.generate(self.root)
                self.assertNotIn("private-invalid-value", str(caught.exception))
                self.assertEqual(self.page.read_bytes(), before)
        self.assertEqual(self.feed.read_bytes(), self.feed_before)

    def test_shallow_history_fails_before_reading_a_timestamp(self):
        self.shallow = "true"
        with self.assertRaisesRegex(ValueError, "full Git history"):
            metadata.generate(self.root)
        self.assertEqual(self.log_calls, [])

    def test_uncommitted_feed_fails_before_stamping(self):
        self.dirty = True
        before = self.page.read_bytes()
        with self.assertRaisesRegex(ValueError, "clean feed"):
            metadata.generate(self.root)
        self.assertEqual(self.page.read_bytes(), before)
        self.assertEqual(self.log_calls, [])

    def test_missing_git_or_history_fails_without_fallback_date(self):
        before = self.page.read_bytes()
        for failure in (OSError("Git missing"), subprocess.CalledProcessError(128, "git")):
            with self.subTest(failure=type(failure).__name__):
                self.git_mock.side_effect = failure
                self.assertRaises(ValueError, metadata.generate, self.root)
                self.assertEqual(self.page.read_bytes(), before)

    def test_missing_or_duplicate_timestamp_region_fails(self):
        date = datetime.fromisoformat(STAMP)
        for html in ("", HTML.replace(metadata.BEGIN, ""), HTML + metadata.BEGIN,
                     HTML + metadata.END, HTML + HTML,
                     metadata.END + metadata.BEGIN):
            with self.subTest(html=html[:40]):
                self.assertRaises(ValueError, metadata.stamp_page, html, date)

    def test_stamp_normalizes_aware_dates_and_rejects_naive_dates(self):
        result = metadata.stamp_page(HTML, datetime.fromisoformat("2026-12-11T01:15:46+04:00"))
        self.assertIn('datetime="2026-12-10T21:15:46Z"', result)
        self.assertRaises(ValueError, metadata.stamp_page, HTML, datetime(2026, 12, 10))

    def test_existing_kemory_alias_redirects_to_same_canonical_page(self):
        metadata.generate(self.root)
        stub = aliases.stub(str(self.page))
        self.assertIn('http-equiv="refresh" content="0; url=/sekondbrain/updates/"', stub)
        self.assertIn('rel="canonical" href="https://docs.sekondbrain.ai/sekondbrain/updates/"', stub)
        self.assertNotIn("Updated at", stub)  # No independently dated alias page.

    def test_generated_kemory_feed_is_byte_identical(self):
        metadata.generate(self.root)
        source = self.root / "sekondbrain"
        destination = self.root / "kemory"
        with patch.object(aliases, "SRC", str(source)), patch.object(aliases, "DST", str(destination)):
            aliases.main()
        self.assertEqual((destination / "updates/updates.json").read_bytes(), self.feed.read_bytes())
        self.assertEqual((destination / "updates/index.html").read_text(encoding="utf-8"),
                         aliases.stub(str(self.page)))


class CoverageSourceContracts(unittest.TestCase):
    def test_visible_scope_and_semantic_timestamp_are_near_top(self):
        self.assertIn("Updates and known issues · Last 30 days", HTML)
        self.assertIn("Earlier updates and unresolved issues stay visible.", HTML)
        self.assertLess(HTML.index("Last 30 days"), HTML.index("<main>"))
        self.assertLess(HTML.index("Updated at <time"), HTML.index("<main>"))
        self.assertEqual(HTML.count(metadata.BEGIN), 1)
        self.assertEqual(HTML.count(metadata.END), 1)
        self.assertRegex(HTML, r'Updated at <time datetime="\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z">')

    def test_browser_keeps_history_without_clock_based_filtering(self):
        script = re.search(r"<script>(.*?)</script>", HTML, re.S).group(1)
        self.assertNotRegex(script, r"\bDate\b|\b(?:cutoff|last30days|setDate|getTime)\b")
        self.assertIn('items.filter(function (i) { return (i.kind || "update") === kind; });', script)
        self.assertIn('render("updates-list", items, "update");', script)
        self.assertIn('render("issues-list", items, "known_issue");', script)
        self.assertNotIn(".slice(", script.split("function render", 1)[1].split('fetch("updates.json"', 1)[0])
        self.assertIn('i.status === "resolved" ? "Resolved" : "Open"', script)

    def test_workflows_stamp_before_all_derived_files_with_full_history(self):
        for filename in ("pages.yml", "pr-checks.yml"):
            with self.subTest(workflow=filename):
                workflow = (ROOT / ".github/workflows" / filename).read_text(encoding="utf-8")
                self.assertIn("fetch-depth: 0", workflow)
                stamp = workflow.index("run: python tools/gen_updates_metadata.py")
                for generator in ("gen_llms.py", "gen_sitemap.py", "gen_kemory_aliases.py"):
                    self.assertLess(stamp, workflow.index("run: python tools/" + generator))

    def test_generator_has_no_clock_filesystem_or_feed_date_fallback(self):
        source = (ROOT / "tools/gen_updates_metadata.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"datetime\.(?:now|utcnow)|date\.today|time\.time|st_mtime|json\.loads?")
        self.assertNotIn("write_text", source.split("def generate", 1)[0])


if __name__ == "__main__":
    unittest.main()
