"""Dependency-free fragment-restoration contracts; browser semantics use check_wln.py.

Run with: python3 -m unittest discover -s tests -p 'test_wln_page.py' -v
"""

from html.parser import HTMLParser
from pathlib import Path
import re
import unittest


class InlineScripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inline = False
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.inline = "src" not in dict(attrs)

    def handle_endtag(self, tag):
        if tag == "script":
            self.inline = False

    def handle_data(self, data):
        if self.inline:
            self.scripts.append(data)


class FragmentRestorationContracts(unittest.TestCase):
    """Keep the native-navigation fix at the async render boundary.

    These are intentionally static contracts, not a substitute for the standalone
    Chromium checks of :target, visibility, URL/history and pending hash changes.
    """

    @classmethod
    def setUpClass(cls):
        parser = InlineScripts()
        page = Path(__file__).resolve().parents[1] / "sekondbrain/updates/index.html"
        parser.feed(page.read_text(encoding="utf-8"))
        cls.script = "\n".join(parser.scripts)
        match = re.search(r"\.then\(function \(feed\) \{(.*?)\n    \}\)", cls.script, re.S)
        if match is None:
            raise AssertionError("Feed completion callback missing")
        cls.callback = match.group(1)

    def test_current_hash_is_read_only_after_both_lists_render(self):
        updates = self.callback.index('render("updates-list", items, "update")')
        issues = self.callback.index('render("issues-list", items, "known_issue")')
        current_hash = self.callback.index("location.hash.slice(1)")
        self.assertLess(updates, issues)
        self.assertLess(issues, current_hash)
        self.assertEqual(self.script.count("location.hash"), 1)

    def test_invalid_percent_encoding_returns_before_navigation(self):
        self.assertRegex(
            self.callback,
            r"try\s*\{\s*fragment = decodeURIComponent\(location\.hash\.slice\(1\)\);\s*\}"
            r"\s*catch\s*\([^)]*\)\s*\{\s*return;\s*\}",
        )
        self.assertLess(self.callback.index("decodeURIComponent"), self.callback.index("location.replace"))

    def test_empty_or_missing_fragment_does_not_navigate(self):
        self.assertRegex(
            self.callback,
            r"if\s*\(fragment && document\.getElementById\(fragment\)\)\s*\{"
            r"\s*(?://[^\n]*\n\s*)?location\.replace\(location\.href\);\s*\}",
        )

    def test_native_navigation_uses_exact_current_url_without_new_history(self):
        self.assertIn("location.replace(location.href);", self.callback)
        self.assertEqual(self.callback.count("location.replace"), 1)
        self.assertNotRegex(self.script, r"history\.(pushState|replaceState)|location\.(hash|href)\s*=")
        self.assertNotIn("scrollIntoView", self.script)


if __name__ == "__main__":
    unittest.main()
