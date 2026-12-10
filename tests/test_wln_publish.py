"""No network, credentials, git mutations or real subprocesses in this suite."""
import base64
import contextlib
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools import wln_publish as pub

PAGE = "67a7bd51-9fc3-4dcf-b362-b76078256521"
SOURCE = "850c7f37-ae37-4b0c-8124-e1586cc4f2bf"
BRANCH = "wln/docs-" + pub.publication_key(PAGE)
PR_URL = "https://github.com/" + pub.DEFAULT_REPO + "/pull/42"
SHA = "a" * 40
ITEM = {"id": "improved-search", "date": "2026-12-10", "kind": "update",
        "title": "Improved search", "body": "Find your saved notes more easily."}


def bundle():
    return {"schema_version": 1, "update_id": PAGE, "items": [deepcopy(ITEM)],
            "sources": {ITEM["id"]: [SOURCE]}}


def page():
    return {"object": "page", "id": PAGE, "archived": False,
            "parent": {"type": "database_id", "database_id": pub.DATABASE_ID},
            "last_edited_time": "2026-12-10T12:00:00.000Z",
            "properties": {"Status": {"type": "status", "status": {"name": "Ready to publish"}},
                           "Tags": {"type": "multi_select", "multi_select": [{"name": "keep-me"}]}}}


def blocks(value=None):
    text = json.dumps(value if value is not None else bundle())
    return [{"object": "block", "id": "4e70c6ca-69ab-437d-b139-5d226797b810", "type": "code",
             "has_children": False, "code": {"language": "json", "rich_text": [
                 {"type": "text", "text": {"content": text}, "plain_text": text}]}}]


def notion():
    result = Mock(spec=pub.Notion)
    result.page.side_effect = lambda _: deepcopy(page())
    result.blocks.side_effect = lambda _: deepcopy(blocks())
    return result


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        path = self.root / pub.FEED_PATH
        path.parent.mkdir(parents=True)
        path.write_text('{"items": []}\n')
        self.notion = notion()
        self.commands = []
        self.pr = None
        self.remote_sha = ""
        self.checked_out = False
        self.base_feed = {"items": []}
        self.runner = patch.object(pub, "run", side_effect=self.fake_run)
        self.runner.start()
        self.addCleanup(self.runner.stop)
        self.lock = patch.object(pub, "operation_lock", side_effect=lambda _: contextlib.nullcontext())
        self.lock.start()
        self.addCleanup(self.lock.stop)

    def fake_run(self, args, cwd=None):
        self.commands.append(list(args))
        if args[:3] == ["gh", "pr", "list"]:
            return json.dumps([self.pr] if self.pr else [])
        if args[:3] == ["gh", "pr", "create"]:
            return PR_URL + "\n"
        if args[0] != "git":
            return ""
        cmd = args[1:]
        if cmd[:2] == ["remote", "get-url"]:
            return "https://github.com/" + pub.DEFAULT_REPO + ".git\n"
        if cmd[:2] == ["show", "origin/main:" + pub.FEED_PATH]:
            return json.dumps(self.base_feed)
        if cmd[0] == "ls-remote":
            return self.remote_sha + "\trefs/heads/" + BRANCH if self.remote_sha else ""
        if cmd[0] == "show":
            if cmd[1].endswith(pub.FEED_PATH):
                return json.dumps(pub.wln_feed.merge_feed(self.base_feed, bundle()))
            return json.dumps(pub.receipt_for(pub.approved_source(self.notion, PAGE)))
        if cmd[0] == "for-each-ref":
            return ""
        if cmd[0] == "checkout":
            self.checked_out = True
            return ""
        if cmd[:2] == ["branch", "--show-current"]:
            return BRANCH + "\n"
        if cmd[0] == "rev-parse":
            return SHA
        if cmd[:3] == ["diff", "--cached", "--name-only"]:
            return pub.FEED_PATH + "\n" + pub.RECEIPT_DIR + "/" + pub.publication_key(PAGE) + ".json\n"
        return ""

    def prepare(self, **kwargs):
        return pub.prepare(PAGE, root=self.root, notion=self.notion, **kwargs)

    def pushed(self):
        return any(command[:2] == ["git", "push"] for command in self.commands)

    def assert_no_git_mutation(self):
        mutations = {"fetch", "checkout", "add", "commit", "push", "reset", "merge"}
        self.assertFalse(any(command[0] == "git" and command[1] in mutations for command in self.commands))

    def test_missing_secret_fails_before_commands(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(pub.PublishError, "NOTION_TOKEN"):
                pub.prepare(PAGE, root=self.root)
        self.assertEqual(self.commands, [])

    def test_published_legacy_page_is_rejected(self):
        value = page()
        value["properties"]["Status"]["status"]["name"] = "Published"
        self.notion.page.side_effect = None
        self.notion.page.return_value = value
        with self.assertRaisesRegex(pub.PublishError, "Ready to publish"):
            self.prepare()
        self.assert_no_git_mutation()
        self.notion.blocks.assert_not_called()

    def test_wrong_database_archived_and_wrong_page_rejected(self):
        cases = []
        wrong_db = page()
        wrong_db["parent"]["database_id"] = SOURCE
        cases.append(wrong_db)
        archived = page()
        archived["archived"] = True
        cases.append(archived)
        wrong_id = page()
        wrong_id["id"] = SOURCE
        cases.append(wrong_id)
        for value in cases:
            with self.subTest(value=value):
                self.notion.page.side_effect = None
                self.notion.page.return_value = value
                with self.assertRaises(ValueError):
                    self.prepare()
                self.assert_no_git_mutation()

    def test_duplicate_json_bundles_rejected_before_git(self):
        self.notion.blocks.side_effect = None
        self.notion.blocks.return_value = blocks() + blocks()
        with self.assertRaisesRegex(pub.PublishError, "Exactly one"):
            self.prepare()
        self.assert_no_git_mutation()

    def test_duplicate_source_uuid_identity_rejected_before_git(self):
        value = bundle()
        value["sources"][ITEM["id"]].append(SOURCE.replace("-", "").upper())
        self.notion.blocks.side_effect = None
        self.notion.blocks.return_value = blocks(value)
        with self.assertRaises(ValueError):
            self.prepare()
        self.assert_no_git_mutation()

    def test_duplicate_public_identity_rejected_before_git(self):
        value = bundle()
        value["items"].append(deepcopy(ITEM))
        self.notion.blocks.side_effect = None
        self.notion.blocks.return_value = blocks(value)
        with self.assertRaises(ValueError):
            self.prepare()
        self.assert_no_git_mutation()

    def test_mismatched_update_id_rejected_before_git(self):
        value = bundle()
        value["update_id"] = SOURCE
        self.notion.blocks.side_effect = None
        self.notion.blocks.return_value = blocks(value)
        with self.assertRaisesRegex(pub.PublishError, "different page"):
            self.prepare()
        self.assert_no_git_mutation()

    def test_dry_run_has_no_commands_or_notion_writes(self):
        result = self.prepare(dry_run=True)
        self.assertTrue(result["dry_run"])
        self.assertEqual(self.commands, [])
        self.notion.append_evidence.assert_not_called()
        self.assertFalse((self.root / pub.RECEIPT_DIR).exists())

    def test_validate_bundle_return_value_not_used(self):
        original = pub.wln_feed.validate_bundle
        def validate_without_result(value):
            original(value)
        # merge_feed owns its own implementation; approved_source ignores result.
        with patch.object(pub.wln_feed, "validate_bundle", side_effect=validate_without_result):
            source = pub.approved_source(self.notion, PAGE)
        self.assertEqual(source.bundle, bundle())

    def test_prepare_stages_only_public_files_and_preserves_history(self):
        historical = dict(ITEM, id="older-search", date="2026-12-01", title="Earlier search")
        self.base_feed = {"items": [historical]}
        result = self.prepare()
        self.assertEqual(result["pr"], 42)
        self.assertTrue(self.pushed())
        feed = json.loads((self.root / pub.FEED_PATH).read_text())
        self.assertEqual(feed["items"], [historical, ITEM])
        receipt_file = self.root / result["receipt"]
        receipt = json.loads(receipt_file.read_text())
        self.assertEqual(set(receipt), {"schema_version", "source_hash", "expected_items", "feed_path"})
        for private in (PAGE, PAGE.replace("-", ""), SOURCE, SOURCE.replace("-", "")):
            self.assertNotIn(private, receipt_file.read_text())
            self.assertNotIn(private, result["receipt"])
            self.assertNotIn(private, BRANCH)
        self.assertIn(["git", "add", "--", pub.FEED_PATH, result["receipt"]], self.commands)
        self.assertIn(["git", "push", "origin", "HEAD:refs/heads/" + BRANCH], self.commands)
        self.assertFalse(any("--force" in arg for cmd in self.commands for arg in cmd))
        unittest_cmd = next(cmd for cmd in self.commands if "unittest" in cmd)
        self.assertEqual(unittest_cmd[-1], "test_wln_feed.py")
        self.notion.append_evidence.assert_called_once()
        pr_body = next(cmd for cmd in self.commands if cmd[:3] == ["gh", "pr", "create"])[-1]
        self.assertNotIn(PAGE.replace("-", ""), pr_body)
        self.assertNotIn(SOURCE, pr_body)

    def test_ready_gate_revoked_before_push(self):
        revoked = page()
        revoked["properties"]["Status"]["status"]["name"] = "Draft"
        self.notion.page.side_effect = [page(), revoked]
        with self.assertRaisesRegex(pub.PublishError, "Ready to publish"):
            self.prepare()
        self.assertFalse(self.pushed())
        self.notion.append_evidence.assert_not_called()

    def test_block_content_changed_before_push(self):
        altered = bundle()
        altered["items"][0]["body"] = "Different copy after approval."
        self.notion.blocks.side_effect = [blocks(), blocks(altered)]
        with self.assertRaisesRegex(pub.PublishError, "changed"):
            self.prepare()
        self.assertFalse(self.pushed())

    def test_page_properties_changed_before_push(self):
        altered = page()
        altered["properties"]["Tags"]["multi_select"].append({"name": "new-tag"})
        self.notion.page.side_effect = [page(), altered]
        with self.assertRaisesRegex(pub.PublishError, "changed"):
            self.prepare()
        self.assertFalse(self.pushed())

    def test_dirty_worktree_is_not_overwritten(self):
        with patch.object(pub, "assert_clean", side_effect=pub.PublishError("dirty")):
            with self.assertRaises(pub.PublishError):
                self.prepare()
        self.assert_no_git_mutation()

    def test_existing_open_pr_is_reused(self):
        self.pr = {"number": 42, "url": PR_URL, "state": "OPEN", "baseRefName": "main", "headRefName": BRANCH}
        self.remote_sha = SHA
        result = self.prepare()
        self.assertEqual(result["pr_url"], PR_URL)
        self.assertFalse(any(command[:3] == ["gh", "pr", "create"] for command in self.commands))

    def test_merged_or_closed_pr_is_not_republished(self):
        self.pr = {"number": 42, "url": PR_URL, "state": "MERGED", "baseRefName": "main", "headRefName": BRANCH}
        with self.assertRaisesRegex(pub.PublishError, "use verify"):
            self.prepare()
        self.assert_no_git_mutation()

    def test_remote_branch_without_pr_not_overwritten(self):
        self.remote_sha = SHA
        with self.assertRaisesRegex(pub.PublishError, "disagree"):
            self.prepare()
        self.assertFalse(self.checked_out)
        self.assertFalse(self.pushed())

    def test_preflight_failure_prevents_commit_and_push(self):
        original = self.fake_run
        def fail_preflight(args, cwd=None):
            if "tools/preflight.py" in args:
                raise pub.PublishError("preflight failed")
            return original(args, cwd)
        with patch.object(pub, "run", side_effect=fail_preflight):
            with self.assertRaises(pub.PublishError):
                self.prepare()
        self.assertFalse(any(cmd[:2] == ["git", "commit"] for cmd in self.commands))
        self.assertFalse(self.pushed())

    def test_evidence_append_failure_reports_existing_pr(self):
        self.notion.append_evidence.side_effect = ValueError("redacted")
        result = self.prepare()
        self.assertEqual(result["pr"], 42)
        self.assertFalse(result["private_evidence_written"])
        self.assertTrue(self.pushed())

    def test_invalid_uuid_and_noncanonical_repo_rejected(self):
        for value in ("not-a-uuid", "urn:uuid:" + PAGE, "{" + PAGE + "}", PAGE + "\n"):
            with self.assertRaises(ValueError):
                pub.page_uuid(value)
        with self.assertRaises(ValueError):
            self.prepare(repo="attacker/docs")
        with self.assertRaises(ValueError):
            self.prepare(base="other")
        self.assert_no_git_mutation()


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.notion = notion()
        self.source = pub.approved_source(self.notion, PAGE)
        self.receipt = pub.receipt_for(self.source)
        self.relative = pub.RECEIPT_DIR + "/" + pub.publication_key(PAGE) + ".json"
        self.path = self.root / self.relative
        self.path.parent.mkdir(parents=True)
        self.raw = pub.encoded_document(self.receipt)
        self.path.write_bytes(self.raw)
        self.info = {"merged": True, "merged_at": "2026-12-10T12:00:00Z", "html_url": PR_URL,
                     "merged_by": {"type": "User", "login": "human-reviewer"},
                     "merge_commit_sha": SHA, "base": {"ref": "main", "repo": {"full_name": pub.DEFAULT_REPO}},
                     "head": {"ref": BRANCH}}
        self.blob = {"type": "file", "encoding": "base64", "content": base64.b64encode(self.raw).decode()}
        self.commands = []
        self.run_patch = patch.object(pub, "run", side_effect=self.fake_run)
        self.run_patch.start()
        self.addCleanup(self.run_patch.stop)
        self.live_patch = patch.object(pub, "live_publication", return_value=({"items": [ITEM]}, "<html>fixture</html>"))
        self.live = self.live_patch.start()
        self.addCleanup(self.live_patch.stop)
        self.validate_patch = patch.object(pub.wln_feed, "verify_publication", return_value=None)
        self.validate = self.validate_patch.start()
        self.addCleanup(self.validate_patch.stop)
        self.plan_patch = patch.object(pub, "write_private_plan", return_value="/tmp/private-plan.json")
        self.plan = self.plan_patch.start()
        self.addCleanup(self.plan_patch.stop)

    def fake_run(self, args, cwd=None):
        self.commands.append(args)
        return json.dumps(self.blob if "/contents/" in " ".join(args) else self.info)

    def verify(self, **kwargs):
        return pub.verify(PAGE, 42, self.relative, root=self.root, notion=self.notion, **kwargs)

    def test_verified_merge_emits_private_evidence_only(self):
        result = self.verify()
        self.assertTrue(result["verified"])
        self.assertFalse(result["statuses_changed"])
        self.assertFalse(result["tags_changed"])
        self.validate.assert_called_once_with([ITEM], {"items": [ITEM]}, "<html>fixture</html>")
        plan = self.plan.call_args.args[0]
        self.assertEqual(plan["approved_bundle"]["sources"], bundle()["sources"])
        self.assertEqual(plan["original_page_properties"]["Tags"], page()["properties"]["Tags"])
        self.notion.append_evidence.assert_not_called()
        self.assertTrue(any("ref=" + SHA in cmd for cmd in self.commands))

    def test_unmerged_pr_fails_before_live_fetch(self):
        self.info["merged"] = False
        with self.assertRaisesRegex(pub.PublishError, "not merged"):
            self.verify()
        self.live.assert_not_called()
        self.plan.assert_not_called()

    def test_bot_or_unknown_merger_is_not_human_publication(self):
        for merger in (None, {}, {"type": "Bot", "login": "automation[bot]"},
                       {"type": "User", "login": "automation[bot]"}):
            with self.subTest(merger=merger):
                self.info["merged_by"] = merger
                with self.assertRaisesRegex(pub.PublishError, "human merger"):
                    self.verify()
        self.live.assert_not_called()
        self.plan.assert_not_called()

    def test_wrong_base_or_page_pr_rejected(self):
        self.info["base"]["ref"] = "develop"
        with self.assertRaisesRegex(pub.PublishError, "canonical main"):
            self.verify()
        self.info["base"]["ref"] = "main"
        self.info["head"]["ref"] = "unrelated"
        with self.assertRaisesRegex(pub.PublishError, "different approved"):
            self.verify()
        self.live.assert_not_called()

    def test_merged_receipt_must_be_byte_identical(self):
        self.blob["content"] = base64.b64encode(self.raw + b"\n").decode()
        with self.assertRaisesRegex(pub.PublishError, "byte-identical"):
            self.verify()
        self.live.assert_not_called()
        self.plan.assert_not_called()

    def test_stale_live_feed_does_not_emit_plan(self):
        self.validate.side_effect = ValueError("stale live feed")
        with self.assertRaises(ValueError):
            self.verify()
        self.plan.assert_not_called()
        self.notion.append_evidence.assert_not_called()

    def test_revoked_approval_rejected_before_github(self):
        value = page()
        value["properties"]["Status"]["status"]["name"] = "Draft"
        self.notion.page.side_effect = None
        self.notion.page.return_value = value
        with self.assertRaises(ValueError):
            self.verify()
        self.assertEqual(self.commands, [])

    def test_changed_approved_bundle_cannot_reconcile_old_receipt(self):
        changed = bundle()
        changed["items"][0]["title"] = "A new title"
        self.notion.blocks.side_effect = None
        self.notion.blocks.return_value = blocks(changed)
        with self.assertRaisesRegex(pub.PublishError, "current approved source"):
            self.verify()
        self.assertEqual(self.commands, [])

    def test_private_fields_in_public_receipt_rejected(self):
        self.receipt["update_id"] = PAGE
        self.path.write_bytes(pub.encoded_document(self.receipt))
        with self.assertRaisesRegex(pub.PublishError, "receipt fields"):
            self.verify()
        self.assertEqual(self.commands, [])

    def test_private_plan_writer_rejects_repository_path(self):
        self.plan_patch.stop()
        with self.assertRaises(pub.PublishError):
            pub.write_private_plan({"secret": "mapping"}, self.root / "plan.json", self.root)

    def test_private_plan_mode_and_exclusive_creation(self):
        self.plan_patch.stop()
        path = pub.write_private_plan({"private": True}, None, self.root)
        self.addCleanup(lambda: Path(path).unlink(missing_ok=True))
        self.assertEqual(Path(path).stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            pub.write_private_plan({}, path, self.root)


class NotionAndCliTests(unittest.TestCase):
    def test_paginated_nested_blocks_and_cursor_loop_rejection(self):
        client = pub.Notion(token="test-only")
        first = {"object": "list", "results": blocks(), "has_more": True, "next_cursor": "next"}
        last = {"object": "list", "results": [], "has_more": False, "next_cursor": None}
        with patch.object(client, "request", side_effect=[first, last]) as request:
            self.assertEqual(len(client.blocks(PAGE)), 1)
            self.assertIn("start_cursor=next", request.call_args_list[1].args[0])
        with patch.object(client, "request", return_value=first):
            with self.assertRaisesRegex(pub.PublishError, "cursor"):
                client.blocks(PAGE)

    def test_notion_headers_pin_version_without_logging_token(self):
        client = pub.Notion(token="test-only")
        with patch.object(pub, "http_bytes", return_value=b'{"object":"page"}') as http:
            client.page(PAGE)
        self.assertEqual(http.call_args.kwargs["headers"]["Notion-Version"], "2022-06-28")
        self.assertEqual(http.call_args.kwargs["headers"]["Authorization"], "Bearer test-only")

    def test_evidence_only_appends_blocks_never_properties(self):
        client = pub.Notion(token="test-only")
        with patch.object(client, "request", return_value={}) as request:
            client.append_evidence(PAGE, PR_URL, "a" * 64)
        self.assertEqual(request.call_args.args[0], "blocks/" + PAGE + "/children")
        self.assertEqual(request.call_args.kwargs["method"], "PATCH")
        self.assertEqual(set(request.call_args.kwargs["payload"]), {"children"})
        self.assertNotIn(SOURCE, json.dumps(request.call_args.kwargs))

    def test_check_link_fetches_fixed_endpoints_only(self):
        with patch.object(pub, "live_publication", return_value=({"items": []}, "page")), \
                patch.object(pub.wln_feed, "check_newsletter_link", side_effect=ValueError("invalid")) as check:
            with self.assertRaises(ValueError):
                pub.check_link("https://attacker.example/private")
        check.assert_called_once_with("https://attacker.example/private", {"items": []}, "page")

    def test_cli_output_does_not_print_uuid_or_source_map(self):
        result = {"dry_run": True, "receipt": pub.RECEIPT_DIR + "/" + pub.publication_key(PAGE) + ".json",
                  "source_hash": "a" * 64, "expected_items": [ITEM]}
        output = io.StringIO()
        with patch.object(pub, "prepare", return_value=result), contextlib.redirect_stdout(output):
            self.assertEqual(pub.main(["prepare", "--page-id", PAGE, "--dry-run"]), 0)
        self.assertNotIn(PAGE.replace("-", ""), output.getvalue())
        self.assertNotIn("expected_items", output.getvalue())
        self.assertEqual(json.loads(output.getvalue())["item_count"], 1)

    def test_cli_redacts_private_validation_errors(self):
        errors = io.StringIO()
        with patch.object(pub, "prepare", side_effect=ValueError("private " + SOURCE)), contextlib.redirect_stderr(errors):
            self.assertEqual(pub.main(["prepare", "--page-id", PAGE]), 1)
        self.assertNotIn(SOURCE, errors.getvalue())

    def test_json_duplicate_keys_and_nonfinite_numbers_rejected(self):
        for value in ('{"a":1,"a":2}', '{"a":NaN}', '{"a":Infinity}'):
            with self.assertRaises(pub.PublishError):
                pub.json_bytes(value)

    def test_verify_cli_requires_page_and_pr(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                pub.parser().parse_args(["verify", "--receipt", "receipt.json"])


if __name__ == "__main__":
    unittest.main()
