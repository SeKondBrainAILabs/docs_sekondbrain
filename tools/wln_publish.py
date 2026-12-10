#!/usr/bin/env python3
"""Approved Notion bundles -> a reviewable docs PR, never a direct main push.

Commands::
    python tools/wln_publish.py prepare --page-id UUID [--dry-run]
    python tools/wln_publish.py verify --page-id UUID --pr 123 --receipt PATH
    python tools/wln_publish.py check-link --url https://docs.sekondbrain.ai/...

Only prepare appends a private evidence paragraph to Notion. No command changes
Status or Tags, sends newsletters, merges a PR, or claims reconciliation happened.
verify emits a private human reconciliation plan under /tmp (or --output PATH).
External commands and HTTP functions are module-level injection points for tests.
"""

import argparse
import base64
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass

try:
    from . import wln_feed
except ImportError:
    import wln_feed

ROOT = Path(__file__).resolve().parents[1]
DATABASE_ID = "d2242bd8a5594b44aba67b5c6fdffd3e"
DEFAULT_REPO = "SeKondBrainAILabs/docs_sekondbrain"
FEED_PATH = "sekondbrain/updates/updates.json"
RECEIPT_DIR = "docs/update-receipts"
PAGE_URL = "https://docs.sekondbrain.ai/sekondbrain/updates/"
FEED_URL = PAGE_URL + "updates.json"
NOTION_API = "https://api.notion.com/v1/"
MAX_BYTES = 4 * 1024 * 1024
MAX_BLOCKS = 2000
HTTP_TIMEOUT = 20
PUBLIC_FIELDS = {"id", "kind", "date", "title", "body", "link", "status"}


class PublishError(ValueError):
    """An operation failed closed; messages must not contain secrets or sources."""


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def page_uuid(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9a-fA-F]{32}|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", value
    ):
        raise PublishError("A strict Notion page UUID is required")
    return str(uuid.UUID(value))


def publication_key(value):
    """Stable opaque identity; raw private page IDs never enter public paths."""
    return hashlib.sha256(("wln:" + page_uuid(value)).encode("ascii")).hexdigest()[:32]


def run(args, cwd=None):
    """Injectable, non-shell command runner; never echo raw stderr or credentials."""
    try:
        result = subprocess.run(
            list(args), cwd=str(cwd or ROOT), text=True, capture_output=True,
            timeout=180, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PublishError("External command could not complete: " + args[0]) from exc
    if result.returncode:
        raise PublishError("External command failed: " + args[0])
    return result.stdout


def command_json(args, root):
    try:
        return json.loads(run(args, cwd=root))
    except (TypeError, json.JSONDecodeError) as exc:
        raise PublishError("External command returned invalid JSON") from exc


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PublishError("HTTP redirects are not accepted")


def http_bytes(url, *, headers=None, method="GET", data=None):
    """Bound responses, timeouts and redirects; callers supply only fixed hosts."""
    request = urllib.request.Request(url, headers=headers or {}, method=method, data=data)
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=HTTP_TIMEOUT) as response:
            if response.status != 200:
                raise PublishError("HTTP request returned an unexpected status")
            result = response.read(MAX_BYTES + 1)
    except (urllib.error.URLError, OSError) as exc:
        raise PublishError("HTTP request failed; no publication was verified") from exc
    if len(result) > MAX_BYTES:
        raise PublishError("HTTP response exceeded the size limit")
    return result


def json_bytes(raw):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise PublishError("JSON contains a duplicate key")
            result[key] = value
        return result
    try:
        return json.loads(raw, object_pairs_hook=unique_pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(PublishError("Non-finite JSON is invalid")))
    except (UnicodeError, ValueError, TypeError) as exc:
        raise PublishError("Invalid JSON document") from exc


class Notion:
    def __init__(self, token=None):
        token = token if token is not None else os.environ.get("NOTION_TOKEN")
        if not token or not token.strip():
            raise PublishError("NOTION_TOKEN is required")
        self._token = token

    def request(self, path, *, method="GET", payload=None):
        if not re.fullmatch(r"(?:pages/[0-9a-f-]+|blocks/[0-9a-f-]+/children)(?:\?[^#]*)?", path):
            raise PublishError("Invalid Notion API path")
        headers = {"Authorization": "Bearer " + self._token,
                   "Notion-Version": "2022-06-28", "Content-Type": "application/json"}
        raw = http_bytes(NOTION_API + path, headers=headers, method=method,
                         data=canonical(payload) if payload is not None else None)
        value = json_bytes(raw)
        if not isinstance(value, dict) or value.get("object") == "error":
            raise PublishError("Notion returned an invalid response")
        return value

    def page(self, page_id):
        return self.request("pages/" + page_id)

    def blocks(self, block_id, depth=0, budget=None):
        if depth > 20:
            raise PublishError("Notion nesting exceeds the safety limit")
        budget = [MAX_BLOCKS] if budget is None else budget
        result, cursor, seen = [], None, set()
        while True:
            query = {"page_size": "100"}
            if cursor:
                query["start_cursor"] = cursor
            batch = self.request("blocks/" + block_id + "/children?" + urllib.parse.urlencode(query))
            children = batch.get("results")
            if batch.get("object") != "list" or not isinstance(children, list):
                raise PublishError("Invalid Notion block list")
            for block in children:
                if not isinstance(block, dict):
                    raise PublishError("Invalid Notion block")
                budget[0] -= 1
                if budget[0] < 0:
                    raise PublishError("Too many Notion blocks")
                result.append(block)
                if block.get("has_children"):
                    result.extend(self.blocks(page_uuid(block.get("id")), depth + 1, budget))
            if batch.get("has_more") is False:
                break
            cursor = batch.get("next_cursor")
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise PublishError("Invalid or repeated Notion pagination cursor")
            seen.add(cursor)
        return result

    def append_evidence(self, page_id, pr_url, source_hash):
        # Original source IDs remain in the approved bundle on this private page.
        text = ("Docs publication evidence (not a status change): " + pr_url
                + " ; approved source SHA-256: " + source_hash
                + ". Source mapping remains in this page's approved JSON bundle. "
                "A human must verify live publication before reconciling exact original Tags.")
        self.request("blocks/" + page_id + "/children", method="PATCH", payload={
            "children": [{"object": "block", "type": "paragraph", "paragraph": {
                "rich_text": [{"type": "text", "text": {"content": text}}]}}]})


@dataclass
class Source:
    page_id: str
    page: dict
    blocks: list
    bundle: dict
    source_hash: str
    state_hash: str


def approved_source(notion, page_id):
    page_id = page_uuid(page_id)
    page = notion.page(page_id)
    if not isinstance(page, dict) or page.get("object") != "page" or page.get("id") is None:
        raise PublishError("Notion did not return a page")
    if page_uuid(page["id"]) != page_id:
        raise PublishError("Notion returned a different page")
    parent = page.get("parent", {})
    if parent.get("type") != "database_id" or page_uuid(parent.get("database_id")).replace("-", "") != DATABASE_ID:
        raise PublishError("Source page is not in the approved publication database")
    if page.get("archived") is not False or page.get("in_trash", False) is not False:
        raise PublishError("Source page is archived or in trash")
    status = page.get("properties", {}).get("Status", {})
    kind = status.get("type")
    if kind not in ("status", "select") or (status.get(kind) or {}).get("name") != "Ready to publish":
        raise PublishError("Source Status must be exactly Ready to publish")
    blocks = notion.blocks(page_id)
    candidates = []
    for block in blocks:
        if block.get("type") != "code":
            continue
        code = block.get("code", {})
        if code.get("language", "").lower() != "json":
            continue
        parts = code.get("rich_text")
        if not isinstance(parts, list):
            raise PublishError("JSON code block is missing rich text")
        text = "".join(part.get("plain_text", part.get("text", {}).get("content", "")) for part in parts)
        value = json_bytes(text)
        if isinstance(value, dict) and ("schema_version" in value or "update_id" in value):
            candidates.append(value)
    if len(candidates) != 1:
        raise PublishError("Exactly one publication bundle JSON code block is required")
    bundle = candidates[0]
    if type(bundle.get("schema_version")) is not int or bundle["schema_version"] != 1:
        raise PublishError("Unsupported publication bundle schema")
    if page_uuid(bundle.get("update_id")) != page_id:
        raise PublishError("Publication bundle belongs to a different page")
    wln_feed.validate_bundle(bundle)  # Return value is deliberately not relied on.
    return Source(page_id, page, blocks, bundle, digest(bundle), digest({"page": page, "blocks": blocks}))


def public_items(bundle):
    """Use the feed module's projection rather than leaking private source fields."""
    projected = wln_feed.merge_feed({"items": []}, bundle)
    items = projected.get("items") if isinstance(projected, dict) else None
    if not isinstance(items, list) or not items:
        raise PublishError("Approved bundle has no public items")
    ids = set()
    for item in items:
        if not isinstance(item, dict) or set(item) - PUBLIC_FIELDS or not isinstance(item.get("id"), str):
            raise PublishError("Feed projection contains non-public fields")
        if item["id"] in ids:
            raise PublishError("Duplicate public item identity")
        ids.add(item["id"])
    return items


def receipt_for(source):
    return {"schema_version": 1, "source_hash": source.source_hash,
            "expected_items": public_items(source.bundle), "feed_path": FEED_PATH}


def encoded_document(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def check_repo(repo, base):
    if repo != DEFAULT_REPO or base != "main":
        raise PublishError("Only the canonical docs repository and main base are supported")


def git(root, *args):
    return run(["git", *args], cwd=root).rstrip("\n")


@contextlib.contextmanager
def operation_lock(root):
    common = Path(git(root, "rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = root / common
    path = common.resolve() / "wln-publish.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        os.close(fd)
        raise PublishError("Another local publishing operation holds the lock") from exc
    try:
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def safe_path(root, relative):
    root = root.resolve()
    candidate = root / relative
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root):
        raise PublishError("Repository path escapes the worktree")
    # Refuse symlinks even if their target remains inside the worktree.
    for part in (candidate, *candidate.parents):
        if part == root:
            break
        if part.is_symlink():
            raise PublishError("Publishing paths may not contain symlinks")
    return candidate


def read_document(path):
    if path.stat().st_size > MAX_BYTES:
        raise PublishError("JSON file exceeds the size limit")
    return json_bytes(path.read_bytes())


def existing_pr(root, repo, branch):
    rows = command_json(["gh", "pr", "list", "--repo", repo, "--head", branch,
                         "--state", "all", "--limit", "100", "--json",
                         "number,url,state,baseRefName,headRefName"], root)
    if not isinstance(rows, list) or len(rows) > 1:
        raise PublishError("Ambiguous existing publication PRs")
    if not rows:
        return None
    pr = rows[0]
    if pr.get("state") != "OPEN" or pr.get("baseRefName") != "main" or pr.get("headRefName") != branch:
        raise PublishError("Existing publication PR is not an open main-targeting PR; use verify for a merged PR")
    validate_pr_url(pr.get("url"), repo, pr.get("number"))
    return pr


def validate_pr_url(url, repo, number=None):
    match = re.fullmatch(r"https://github\.com/" + re.escape(repo) + r"/pull/([1-9][0-9]*)", url or "")
    if not match or (number is not None and str(number) != match.group(1)):
        raise PublishError("Unexpected publication PR URL")
    return int(match.group(1))


def assert_clean(root):
    if git(root, "status", "--porcelain", "--untracked-files=all"):
        raise PublishError("Use a clean, dedicated worktree; existing edits will not be overwritten")


def assert_origin(root, repo):
    expected = {"https://github.com/" + repo + ".git", "https://github.com/" + repo,
                "git@github.com:" + repo + ".git"}
    if git(root, "remote", "get-url", "origin") not in expected:
        raise PublishError("origin is not the canonical docs repository")
    if git(root, "remote", "get-url", "--push", "origin") not in expected:
        raise PublishError("origin push URL is not the canonical docs repository")


def check_private_ids(source, public_value):
    # Protect known private identities, including hyphenless representations.
    private_ids = {source.page_id.replace("-", "").lower()}
    def collect(value, private=False):
        if isinstance(value, dict):
            for key, child in value.items():
                collect(child, private or key in {"update_id", "source_ids", "source_record_ids", "source_records", "sources", "source_page_ids"})
        elif isinstance(value, list):
            for child in value:
                collect(child, private)
        elif private and isinstance(value, str):
            try:
                private_ids.add(page_uuid(value).replace("-", "").lower())
            except ValueError:
                pass
    collect(source.bundle)
    rendered = canonical(public_value).decode("utf-8").lower().replace("-", "")
    if any(value in rendered for value in private_ids):
        raise PublishError("Private Notion identities must not appear in public output")


def prepare(page_id, *, repo=DEFAULT_REPO, base="main", dry_run=False, root=ROOT, notion=None):
    root = Path(root).resolve()
    check_repo(repo, base)
    notion = notion or Notion()
    source = approved_source(notion, page_id)  # All source validation precedes any git mutation.
    receipt = receipt_for(source)
    check_private_ids(source, receipt)
    # Contents and public path both omit the private approval page identity.
    receipt_path = RECEIPT_DIR + "/" + publication_key(source.page_id) + ".json"
    branch = "wln/docs-" + publication_key(source.page_id)
    local_feed = safe_path(root, FEED_PATH)
    preview = wln_feed.merge_feed(read_document(local_feed), source.bundle)
    check_private_ids(source, preview)
    if dry_run:
        return {"dry_run": True, "source_hash": source.source_hash,
                "receipt": receipt_path, "expected_items": receipt["expected_items"]}
    with operation_lock(root):
        assert_clean(root)
        assert_origin(root, repo)
        pr = existing_pr(root, repo, branch)
        git(root, "fetch", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main")
        base_feed = json_bytes(git(root, "show", "origin/main:" + FEED_PATH))
        desired = wln_feed.merge_feed(base_feed, source.bundle)
        check_private_ids(source, desired)
        remote_line = git(root, "ls-remote", "--heads", "origin", "refs/heads/" + branch)
        remote_sha = remote_line.split()[0] if remote_line else None
        if remote_sha and not re.fullmatch(r"[0-9a-f]{40}", remote_sha):
            raise PublishError("Unexpected remote branch identity")
        if bool(pr) != bool(remote_sha):
            raise PublishError("Publication branch and open PR disagree; manual review is required")
        target = "origin/main"
        if pr:
            git(root, "fetch", "--no-tags", "origin", "+refs/heads/" + branch + ":refs/remotes/origin/" + branch)
            target = "origin/" + branch
            if git(root, "rev-parse", target) != remote_sha:
                raise PublishError("Remote publication branch changed during preparation")
            allowed = {FEED_PATH, receipt_path}
            changed = set(git(root, "diff", "--name-only", "origin/main..." + target).splitlines())
            if changed - allowed:
                raise PublishError("Existing publication branch contains unrelated edits")
            prior_receipt = json_bytes(git(root, "show", target + ":" + receipt_path))
            prior_feed = json_bytes(git(root, "show", target + ":" + FEED_PATH))
            if prior_receipt != receipt or prior_feed != desired:
                raise PublishError("Existing PR differs from the approved projection or current base; do not overwrite it")
        local_refs = git(root, "for-each-ref", "--format=%(refname)", "refs/heads/" + branch).splitlines()
        if "refs/heads/" + branch in local_refs:
            if git(root, "rev-parse", branch) != git(root, "rev-parse", target):
                raise PublishError("Existing local publication branch has unpublished edits")
            git(root, "checkout", branch)
        else:
            git(root, "checkout", "-b", branch, target)
        if git(root, "branch", "--show-current") != branch:
            raise PublishError("Refusing to modify a non-publication branch")
        assert_clean(root)
        feed_file = safe_path(root, FEED_PATH)
        receipt_file = safe_path(root, receipt_path)
        if receipt_file.exists() and receipt_file.read_bytes() != encoded_document(receipt):
            raise PublishError("Existing receipt will not be overwritten")
        feed_file.write_bytes(encoded_document(desired))
        receipt_file.parent.mkdir(parents=True, exist_ok=True)
        receipt_file.write_bytes(encoded_document(receipt))
        run([sys.executable, "tools/preflight.py"], cwd=root)
        # No recursive discovery: publishing tests would recursively invoke prepare.
        run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_wln_feed.py"], cwd=root)
        actual = set(git(root, "status", "--porcelain", "--untracked-files=all").splitlines())
        # Re-check files immediately before staging; reject concurrent unrelated edits.
        for line in actual:
            if len(line) < 4 or line[3:] not in {FEED_PATH, receipt_path}:
                raise PublishError("Worktree changed concurrently; refusing to stage")
        if feed_file.read_bytes() != encoded_document(desired) or receipt_file.read_bytes() != encoded_document(receipt):
            raise PublishError("Generated files changed concurrently; refusing to stage")
        git(root, "add", "--", FEED_PATH, receipt_path)
        staged = set(git(root, "diff", "--cached", "--name-only").splitlines())
        if staged - {FEED_PATH, receipt_path}:
            raise PublishError("Unrelated staged files detected")
        if staged:
            git(root, "commit", "-m", "Publish approved documentation updates")
        # No external call or repository mutation may intervene between gate and push.
        refreshed = approved_source(notion, source.page_id)
        if refreshed.source_hash != source.source_hash or refreshed.state_hash != source.state_hash:
            raise PublishError("Approval or source content changed; nothing was pushed")
        git(root, "push", "origin", "HEAD:refs/heads/" + branch)
        if pr:
            pr_url = pr["url"]
        else:
            body = ("Publishes the approved public documentation update projection.\n\n"
                    "Approved source SHA-256: `" + source.source_hash + "`\n\n"
                    "This PR does not change source statuses or newsletter tags. "
                    "After merge, run the manual live verification command before human reconciliation.")
            pr_url = run(["gh", "pr", "create", "--repo", repo, "--base", base,
                          "--head", branch, "--title", "Publish approved documentation updates",
                          "--body", body], cwd=root).strip()
        number = validate_pr_url(pr_url, repo)
        evidence_written = True
        try:
            notion.append_evidence(source.page_id, pr_url, source.source_hash)
        except (ValueError, OSError):
            # PR already exists. Report the missing private evidence, never hide success.
            evidence_written = False
        return {"dry_run": False, "pr_url": pr_url, "pr": number, "receipt": receipt_path,
                "source_hash": source.source_hash, "private_evidence_written": evidence_written}


def live_publication():
    headers = {"Cache-Control": "no-cache", "Accept": "application/json", "User-Agent": "wln-publish/1"}
    feed = json_bytes(http_bytes(FEED_URL, headers=headers))
    headers = dict(headers, Accept="text/html")
    try:
        html = http_bytes(PAGE_URL, headers=headers).decode("utf-8")
    except UnicodeError as exc:
        raise PublishError("Live page is not UTF-8") from exc
    return feed, html


def load_receipt(root, receipt_path):
    root = root.resolve()
    path = Path(receipt_path)
    if path.is_absolute():
        try:
            relative = path.relative_to(root).as_posix()
        except ValueError as exc:
            raise PublishError("Receipt must be inside this worktree") from exc
    else:
        relative = path.as_posix()
    if not re.fullmatch(re.escape(RECEIPT_DIR) + r"/[0-9a-f]{32}\.json", relative):
        raise PublishError("Expected the workflow public receipt path")
    path = safe_path(root, relative)
    receipt = read_document(path)
    if not isinstance(receipt, dict) or set(receipt) != {"schema_version", "source_hash", "expected_items", "feed_path"}:
        raise PublishError("Unexpected public receipt fields")
    if type(receipt["schema_version"]) is not int or receipt["schema_version"] != 1 or receipt["feed_path"] != FEED_PATH:
        raise PublishError("Unsupported public receipt schema")
    if not isinstance(receipt["source_hash"], str) or not re.fullmatch(r"[0-9a-f]{64}", receipt["source_hash"]):
        raise PublishError("Invalid receipt source hash")
    return relative, path.read_bytes(), receipt


def write_private_plan(plan, output, root):
    if output:
        path = Path(output).absolute()
        resolved = path.resolve()
        if not resolved.is_relative_to(Path("/tmp")) or resolved.is_relative_to(root.resolve()):
            raise PublishError("Private reconciliation output must be under /tmp, outside the repository")
        if path.is_symlink():
            raise PublishError("Private output may not be a symlink")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    else:
        fd, name = tempfile.mkstemp(prefix="wln-reconciliation-", suffix=".json", dir="/tmp")
        path = Path(name)
    with os.fdopen(fd, "wb") as handle:
        handle.write(encoded_document(plan))
    return str(path)


def verify(page_id, pr, receipt_path, *, repo=DEFAULT_REPO, root=ROOT, notion=None, output=None):
    root = Path(root).resolve()
    check_repo(repo, "main")
    if type(pr) is not int or pr < 1:
        raise PublishError("A positive PR number is required")
    notion = notion or Notion()
    source = approved_source(notion, page_id)
    relative, raw_receipt, receipt = load_receipt(root, receipt_path)
    if Path(relative).stem != publication_key(source.page_id):
        raise PublishError("Receipt path belongs to a different approval page")
    if receipt != receipt_for(source):
        raise PublishError("Receipt does not match the current approved source")
    check_private_ids(source, receipt)
    info = command_json(["gh", "api", "repos/" + repo + "/pulls/" + str(pr)], root)
    if not isinstance(info, dict) or info.get("merged") is not True or not info.get("merged_at"):
        raise PublishError("Publication PR is not merged")
    merger = info.get("merged_by") or {}
    if (merger.get("type") != "User" or not isinstance(merger.get("login"), str)
            or not merger["login"] or merger["login"].endswith("[bot]")):
        raise PublishError("Publication PR needs an identifiable human merger")
    base = info.get("base", {})
    branch = "wln/docs-" + publication_key(source.page_id)
    if base.get("ref") != "main" or base.get("repo", {}).get("full_name") != repo:
        raise PublishError("Publication PR did not merge into canonical main")
    if info.get("head", {}).get("ref") != branch:
        raise PublishError("Publication PR belongs to a different approved update")
    pr_url = info.get("html_url")
    validate_pr_url(pr_url, repo, pr)
    commit = info.get("merge_commit_sha")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise PublishError("Merged PR has no valid immutable commit")
    blob = command_json(["gh", "api", "--method", "GET", "repos/" + repo + "/contents/" + relative,
                         "-f", "ref=" + commit], root)
    try:
        if not isinstance(blob, dict) or blob.get("type") != "file" or blob.get("encoding") != "base64":
            raise ValueError("not a file")
        content = blob["content"]
        if not isinstance(content, str) or len(content) > 2 * MAX_BYTES:
            raise ValueError("oversized content")
        merged_receipt = base64.b64decode("".join(content.split()), validate=True)
    except (KeyError, ValueError, TypeError) as exc:
        raise PublishError("Cannot read receipt from immutable merged commit") from exc
    if merged_receipt != raw_receipt:
        raise PublishError("Local receipt is not byte-identical to the merged receipt")
    live_feed, page_html = live_publication()
    wln_feed.verify_publication(receipt["expected_items"], live_feed, page_html)
    refreshed = approved_source(notion, source.page_id)
    if refreshed.source_hash != source.source_hash or refreshed.state_hash != source.state_hash:
        raise PublishError("Approved source changed while verification ran")
    plan = {"schema_version": 1, "kind": "private-human-reconciliation-plan",
            "verified": True, "pr_url": pr_url, "merge_commit_sha": commit,
            "source_hash": source.source_hash, "page_id": source.page_id,
            "approved_bundle": source.bundle,
            "original_page_properties": source.page.get("properties", {}),
            "feed_url": FEED_URL, "page_url": PAGE_URL,
            "instructions": [
                "Evidence only: no Status or Tags have been changed.",
                "A human must inspect each exact original source record from approved_bundle.",
                "Read each source record's current Tags before reconciling; preserve every unrelated tag.",
                "Do not replace a source record's Tags with the update page's Tags.",
                "Only after reviewing this evidence may a human apply Published/Already included as appropriate."
            ]}
    private_path = write_private_plan(plan, output, root)
    return {"verified": True, "pr_url": pr_url, "source_hash": source.source_hash,
            "private_plan": private_path, "statuses_changed": False, "tags_changed": False}


def check_link(url):
    if not isinstance(url, str) or len(url) > 4096:
        raise PublishError("Invalid newsletter link")
    # Fetch only fixed canonical endpoints, never the caller-supplied URL.
    feed, html = live_publication()
    wln_feed.check_newsletter_link(url, feed, html)
    return {"valid": True, "url": url}


def parser():
    result = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = result.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare", help="Create/reuse an approved docs PR; never change statuses")
    prep.add_argument("--page-id", required=True, type=page_uuid)
    prep.add_argument("--repo", default=DEFAULT_REPO)
    prep.add_argument("--base", default="main")
    prep.add_argument("--dry-run", action="store_true")
    check = commands.add_parser("verify", help="Verify a merged PR and live feed; emit private human evidence")
    check.add_argument("--page-id", required=True, type=page_uuid)
    check.add_argument("--pr", required=True, type=int)
    check.add_argument("--receipt", required=True)
    check.add_argument("--repo", default=DEFAULT_REPO)
    check.add_argument("--output", help="New private JSON file under /tmp, never inside the repository")
    link = commands.add_parser("check-link", help="Check a newsletter URL against the live canonical site")
    link.add_argument("--url", required=True)
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "prepare":
            result = prepare(args.page_id, repo=args.repo, base=args.base, dry_run=args.dry_run)
        elif args.command == "verify":
            result = verify(args.page_id, args.pr, args.receipt, repo=args.repo, output=args.output)
        else:
            result = check_link(args.url)
        # Receipt paths carry the workflow page identifier; source projections
        # belong in reviewed files, not public action logs.
        public_result = {key: value for key, value in result.items()
                         if key not in {"receipt", "expected_items", "url"}}
        if "expected_items" in result:
            public_result["item_count"] = len(result["expected_items"])
        print(json.dumps(public_result, ensure_ascii=False, sort_keys=True))
        return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        # Exceptions from validators can contain private source text. Do not print them.
        print("Publication check failed closed (" + type(exc).__name__ + "). No status or tag writes were performed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
