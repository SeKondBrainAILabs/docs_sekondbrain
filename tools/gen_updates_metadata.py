"""Stamp the updates page from the last commit that changed its public feed.

    python tools/gen_updates_metadata.py

Run with full Git history, before gen_llms.py, gen_sitemap.py and the /kemory/
compatibility mirror. Rebuilds and unrelated commits keep the same UTC timestamp.
Missing history, invalid metadata or an uncommitted feed fail rather than guessing
from the build clock, filesystem time or individual item/status dates. The feed and
its in-product schema are never modified. Standard library only.
"""
from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess

FEED_PATH = "sekondbrain/updates/updates.json"
PAGE_PATH = "sekondbrain/updates/index.html"
BEGIN = "<!-- UPDATES:UPDATED:BEGIN -->"
END = "<!-- UPDATES:UPDATED:END -->"
STAMP = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.S)


def git(root, *args):
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    ).stdout.strip()


def publication_time(root):
    """Return the feed's committed publication metadata, normalized to UTC."""
    try:
        if git(root, "rev-parse", "--is-shallow-repository") != "false":
            raise ValueError("full Git history is required")
        # Includes staged and unstaged changes, without reading or logging copy.
        git(root, "diff", "--quiet", "HEAD", "--", FEED_PATH)
        raw = git(root, "log", "-1", "--format=%cI", "HEAD", "--", FEED_PATH)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError("cannot read committed feed metadata; require a clean feed and Git history") from exc
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})", raw):
        raise ValueError("feed commit timestamp is missing or invalid")
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ValueError("feed commit timestamp is invalid") from exc


def stamp_page(html, published):
    """Replace exactly one generated region, leaving the page script untouched."""
    if html.count(BEGIN) != 1 or html.count(END) != 1 or not STAMP.search(html):
        raise ValueError("updates page must contain exactly one publication timestamp region")
    if published.tzinfo is None or published.utcoffset() is None:
        raise ValueError("publication timestamp must include a timezone")
    published = published.astimezone(timezone.utc)
    machine = published.isoformat(timespec="seconds").replace("+00:00", "Z")
    visible = published.date().isoformat() + published.strftime(" %H:%M UTC")
    replacement = f'{BEGIN}Updated at <time datetime="{machine}">{visible}</time>{END}'
    return STAMP.sub(lambda _: replacement, html)


def generate(root=Path(".")):
    root = Path(root)
    page = root / PAGE_PATH
    published = publication_time(root)
    before = page.read_text(encoding="utf-8")
    after = stamp_page(before, published)
    if before != after:
        page.write_text(after, encoding="utf-8")
    return published


def main():
    try:
        published = generate()
    except (ValueError, OSError) as exc:
        raise SystemExit(f"gen_updates_metadata: {exc}")
    print(f"stamped {PAGE_PATH} from feed commit: {published.isoformat()}")


if __name__ == "__main__":
    main()
