"""Local Git plumbing smoke tests: bare remote + mock Notion/gh, no live writes."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools import wln_publish as pub

PAGE_ID = "11111111-1111-4111-8111-111111111111"
SOURCE_ID = "22222222-2222-4222-8222-222222222222"
ITEM = {"id": "local-integration-example", "date": "2026-12-10", "kind": "update",
        "title": "An approved example", "body": "Public fixture copy for a local integration check."}


class LocalGitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.remote = self.folder / "remote.git"
        self.root = self.folder / "checkout"
        self.git(self.folder, "init", "--bare", str(self.remote))
        self.git(self.folder, "clone", str(self.remote), str(self.root))
        self.git(self.root, "checkout", "-b", "main")
        self.git(self.root, "config", "user.name", "Local Test")
        self.git(self.root, "config", "user.email", "test@example.invalid")
        feed = self.root / pub.FEED_PATH
        feed.parent.mkdir(parents=True)
        (self.root / ".gitignore").write_text("__pycache__/\n*.pyc\n")
        feed.write_text('{"items": []}\n')
        # Plumbing test only: the real repository validation runs separately.
        for relative, text in {"tools/preflight.py": "raise SystemExit(0)\n",
                               "tests/test_wln_feed.py": "import unittest\nclass Fixture(unittest.TestCase):\n    def test_fixture(self):\n        self.assertTrue(True)\n"}.items():
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git(self.root, "add", ".")
        self.git(self.root, "commit", "-m", "Fixture base")
        self.git(self.root, "push", "origin", "main")
        bundle = {"schema_version": 1, "update_id": PAGE_ID, "items": [ITEM],
                  "sources": {ITEM["id"]: [SOURCE_ID]}}
        self.page = {"object": "page", "id": PAGE_ID, "archived": False,
                     "parent": {"type": "database_id", "database_id": pub.DATABASE_ID},
                     "properties": {"Status": {"type": "status", "status": {"name": "Ready to publish"}}}}
        self.blocks = [{"type": "code", "code": {"language": "json", "rich_text": [
            {"text": {"content": json.dumps(bundle)}}]}}]
        self.notion = Mock(spec=pub.Notion)
        self.notion.page.side_effect = lambda _: deepcopy(self.page)
        self.notion.blocks.side_effect = lambda _: deepcopy(self.blocks)
        self.pr_exists = False
        self.created = 0
        self.real_run = pub.run
        self.runner = patch.object(pub, "run", side_effect=self.external_run)
        self.runner.start()
        self.addCleanup(self.runner.stop)
        # Local transports are fixture-only; production always checks canonical origin.
        self.origin = patch.object(pub, "assert_origin")
        self.origin.start()
        self.addCleanup(self.origin.stop)

    def git(self, root, *args):
        result = subprocess.run(["git", *args], cwd=root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def external_run(self, args, cwd=None):
        if args[:3] == ["gh", "pr", "list"]:
            return json.dumps([{"number": 123, "url": "https://github.com/" + pub.DEFAULT_REPO + "/pull/123",
                                "state": "OPEN", "baseRefName": "main",
                                "headRefName": "wln/docs-" + pub.publication_key(PAGE_ID)}] if self.pr_exists else [])
        if args[:3] == ["gh", "pr", "create"]:
            self.pr_exists = True
            self.created += 1
            return "https://github.com/" + pub.DEFAULT_REPO + "/pull/123\n"
        return self.real_run(args, cwd=cwd)

    def test_real_git_prepare_retries_without_duplicate_commit_or_history_loss(self):
        base = self.git(self.root, "rev-parse", "main")
        first = pub.prepare(PAGE_ID, root=self.root, notion=self.notion)
        commit = self.git(self.root, "rev-parse", "HEAD")
        self.assertNotEqual(base, commit)
        self.assertEqual(self.git(self.root, "rev-parse", "main"), base)
        changed = self.git(self.root, "diff", "--name-only", "main...HEAD").splitlines()
        self.assertEqual(set(changed), {pub.FEED_PATH, first["receipt"]})
        self.assertEqual(json.loads((self.root / pub.FEED_PATH).read_text()), {"items": [ITEM]})
        self.assertNotIn(PAGE_ID.replace("-", ""), first["receipt"])
        second = pub.prepare(PAGE_ID, root=self.root, notion=self.notion)
        self.assertEqual(first["pr_url"], second["pr_url"])
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), commit)
        self.assertEqual(self.created, 1)
        self.assertEqual(self.git(self.root, "status", "--porcelain"), "")

    def test_real_git_revocation_creates_no_remote_publication_branch(self):
        revoked = deepcopy(self.page)
        revoked["properties"]["Status"]["status"]["name"] = "Draft"
        self.notion.page.side_effect = [self.page, revoked]
        with self.assertRaises(ValueError):
            pub.prepare(PAGE_ID, root=self.root, notion=self.notion)
        branch = "wln/docs-" + pub.publication_key(PAGE_ID)
        self.assertEqual(self.git(self.root, "ls-remote", "--heads", "origin", "refs/heads/" + branch), "")
        self.assertEqual(self.created, 0)


if __name__ == "__main__":
    unittest.main()
