"""Pure WLN-05/06 publication gates; no files, networking, or mutation.

validate_bundle(bundle) returns a new public ``{"items": [...]}`` feed, never
Notion provenance. merge_feed(existing, bundle) returns the complete public feed.
verify_publication(expected_items, live_feed, page_html) and
check_newsletter_link(url, feed, page_html) return True on success. Every failed
gate raises ValueError without echoing potentially private input values.

Copy screening is deliberately conservative and heuristic. It cannot establish
that prose is accurate, approved, or free of confidential information; explicit
human publication approval remains mandatory. HTML checks inspect the static
page's rendering contract, not execution of JavaScript or a live deployment.
"""

from copy import deepcopy
from datetime import date
from html import unescape
from html.parser import HTMLParser
import ipaddress
import re
import unicodedata
from urllib.parse import parse_qsl, unquote, urlsplit
from uuid import RFC_4122, UUID


CANONICAL_UPDATES_URL = "https://docs.sekondbrain.ai/sekondbrain/updates/"
_REQUIRED_ITEM_FIELDS = frozenset({"id", "date", "kind", "title", "body"})
_ITEM_FIELDS = _REQUIRED_ITEM_FIELDS | {"link", "status"}
_BUNDLE_FIELDS = frozenset({"schema_version", "update_id", "items", "sources"})
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z", re.ASCII)
_UUID_TEXT = re.compile(r"(?:[0-9a-fA-F]{32}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})\Z")
_UUID_IN_COPY = re.compile(r"(?<![0-9a-fA-F])(?:[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|[0-9a-fA-F]{32})(?![0-9a-fA-F])")
_EMAIL = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+\.[a-zA-Z]{2,}")
_TRACKER_ID = re.compile(r"\b[A-Z][A-Z0-9]{1,15}-[0-9]+\b")
_SECRET = re.compile(
    r"(?:\b(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|auth[_ -]?token|"
    r"client[_ -]?secret|password|passwd|secret|token|authorization)\s*[:=]\s*\S+|"
    r"\bBearer\s+\S+|\bBasic\s+[A-Za-z0-9+/=]+|"
    r"\b(?:sk[-_](?:live[_-]|test[_-])?[A-Za-z0-9_-]{8,}|"
    r"gh[pousr]_[A-Za-z0-9_]{8,}|github_pat_[A-Za-z0-9_]{8,}|"
    r"kemory_[A-Za-z0-9_-]{8,}|AKIA[A-Z0-9]{16}|"
    r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+))",
    re.IGNORECASE,
)
_URL_IN_COPY = re.compile(r"(?:[a-zA-Z][a-zA-Z0-9+.-]*://|www\.)[^\s<>\"']+")
_PRIVATE_HOST_SUFFIXES = (
    ".localhost", ".local", ".localdomain", ".internal", ".intranet",
    ".lan", ".home", ".corp", ".test", ".invalid", ".onion",
)
_TRACKER_HOSTS = (
    "notion.so", "notion.site", "notion.com", "linear.app", "atlassian.net",
    "atlassian.com", "jira.com", "clickup.com", "asana.com", "shortcut.com",
    "trello.com",
)
_RESERVED_IDS = frozenset({"updates", "known-issues", "updates-list", "issues-list"})


def _fail(message):
    raise ValueError(message)


def _string(value, label):
    if not isinstance(value, str) or not value.strip():
        _fail(label + " must be a non-empty string")
    if any(unicodedata.category(c).startswith("C") and c not in "\n\t" for c in value):
        _fail(label + " contains control or invisible characters")
    return value


def _decoded(value):
    # Repeated encoding is not a safe way to transport private copy.
    for _ in range(4):
        decoded = unescape(unquote(value))
        if decoded == value:
            return value
        value = decoded
    if unescape(unquote(value)) != value:
        _fail("excessively encoded public value")
    return value


def _uuid(value, label):
    if not isinstance(value, str) or not _UUID_TEXT.fullmatch(value):
        _fail(label + " must be a UUID (hyphenated or compact hex)")
    parsed = UUID(value)
    if parsed.variant != RFC_4122 or parsed.version not in range(1, 9):
        _fail(label + " must be a non-nil RFC UUID with a valid version")
    return str(parsed)


def _public_url(value):
    _string(value, "link")
    if value != value.strip() or any(c.isspace() for c in value) or "\\" in value:
        _fail("link contains whitespace or ambiguous separators")
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        _fail("link is malformed")
    if parsed.scheme != "https" or not host or parsed.username is not None or parsed.password is not None:
        _fail("link must be HTTPS with a hostname and no credentials")
    if port is not None and not 1 <= port <= 65535:
        _fail("link has an invalid port")
    if not host.isascii() or "%" in host or host.endswith("."):
        _fail("link hostname is ambiguous")
    host = host.lower()
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if ":" in host or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host):
            _fail("link needs a public fully qualified hostname")
        labels = host.split(".")
        if any(label.startswith("-") or label.endswith("-") or len(label) > 63 for label in labels):
            _fail("link hostname is invalid")
        # Reject alternative numeric IP spellings such as 127.1 and 2130706433.
        if not re.fullmatch(r"[a-z]{2,63}", labels[-1]) and not labels[-1].startswith("xn--"):
            _fail("link hostname is not public DNS")
        if host.endswith(_PRIVATE_HOST_SUFFIXES) or any(label in {"localhost", "internal", "intranet", "private"} for label in labels):
            _fail("link points to an internal host")
        if host in {"localhost", "local", "metadata.google.internal"}:
            _fail("link points to an internal host")
    else:
        if (not address.is_global or address.is_multicast or address.is_reserved
                or (getattr(address, "ipv4_mapped", None) is not None
                    and (not address.ipv4_mapped.is_global
                         or address.ipv4_mapped.is_multicast
                         or address.ipv4_mapped.is_reserved))):
            _fail("link points to a non-public IP address")
    if any(host == tracker or host.endswith("." + tracker) for tracker in _TRACKER_HOSTS):
        _fail("link points to a private tracker service")
    return parsed


def _public_copy(value, label):
    text = _decoded(_string(value, label))
    if "<" in text or ">" in text:
        _fail(label + " must be plain text, not HTML")
    if _EMAIL.search(text) or _UUID_IN_COPY.search(text) or _TRACKER_ID.search(text):
        _fail(label + " may contain private contact or tracker identifiers")
    if _SECRET.search(text):
        _fail(label + " may contain credentials")
    if re.search(r"\b(?:notion\.(?:so|site|com)|linear\.app|[\w.-]+\.atlassian\.net)(?:\b|/)", text, re.I):
        _fail(label + " may contain private tracker references")
    for match in _URL_IN_COPY.finditer(text):
        _public_url(match.group().rstrip(".,;!?)"))
    return value


def _items(items, *, nonempty=False, require_issue_status=False):
    if not isinstance(items, list) or (nonempty and not items):
        _fail("items must be a list" + (" with at least one item" if nonempty else ""))
    result = []
    seen = set()
    for item in items:
        if not isinstance(item, dict) or not _REQUIRED_ITEM_FIELDS <= item.keys() or item.keys() - _ITEM_FIELDS:
            _fail("item has missing or unknown public fields")
        item_id = _string(item["id"], "item id")
        if not _SLUG.fullmatch(item_id) or item_id in _RESERVED_IDS:
            _fail("item id must be a safe, non-reserved lowercase slug")
        _public_copy(item_id, "item id")
        if item_id in seen:
            _fail("duplicate item id")
        seen.add(item_id)
        value = item["date"]
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            _fail("item date must be YYYY-MM-DD")
        try:
            date.fromisoformat(value)
        except ValueError:
            _fail("item date is not a valid calendar date")
        if not isinstance(item["kind"], str) or item["kind"] not in ("update", "known_issue"):
            _fail("item kind must be explicit: update or known_issue")
        _public_copy(item["title"], "item title")
        _public_copy(item["body"], "item body")
        if require_issue_status and item["kind"] == "known_issue" and "status" not in item:
            _fail("approved known issue requires an explicit status")
        if "status" in item and (not isinstance(item["status"], str) or item["status"] not in ("open", "resolved")):
            _fail("item status must be open or resolved")
        if "link" in item:
            _public_url(item["link"])
            _public_copy(item["link"], "item link")
        result.append(deepcopy(item))
    return result


def _feed(feed):
    if not isinstance(feed, dict) or set(feed) != {"items"}:
        _fail("public feed must contain only items")
    return {"items": _items(feed["items"])}


def validate_bundle(bundle):
    """Validate a private approval bundle; return a detached public feed only.

    UUIDs may be standard hyphenated or compact Notion hex identities. Alternate
    case/format spellings denote the same identity and cannot duplicate a source.
    Unknown fields are rejected at every boundary, not silently stripped.
    Approved known issues require explicit status; legacy feed reads do not.
    """
    if not isinstance(bundle, dict) or set(bundle) != _BUNDLE_FIELDS:
        _fail("bundle has missing or unknown fields")
    if type(bundle["schema_version"]) is not int or bundle["schema_version"] != 1:
        _fail("unsupported bundle schema version")
    _uuid(bundle["update_id"], "update_id")
    public_items = _items(bundle["items"], nonempty=True, require_issue_status=True)
    sources = bundle["sources"]
    if not isinstance(sources, dict) or set(sources) != {item["id"] for item in public_items}:
        _fail("sources must cover every item with no extra item ids")
    for references in sources.values():
        if not isinstance(references, list) or not references:
            _fail("each item requires at least one source UUID")
        normalized = [_uuid(reference, "source") for reference in references]
        if len(set(normalized)) != len(normalized):
            _fail("duplicate source UUID identity")
    return {"items": public_items}


def merge_feed(existing, bundle):
    """Append approved items or refresh known issues without changing row order.

    Exact retries are no-ops. Updates and item kinds are immutable. A changed
    known issue requires a strictly newer substantive verified status date;
    equal-date conflicts require manual correction, never an invented date.
    The caller must verify current human approval of the exact bundle.
    """
    merged = _feed(existing)
    approved = validate_bundle(bundle)
    by_id = {item["id"]: index for index, item in enumerate(merged["items"])}
    for item in approved["items"]:
        index = by_id.get(item["id"])
        if index is not None:
            previous = merged["items"][index]
            if previous == item:
                continue
            if previous["kind"] != "known_issue" or item["kind"] != "known_issue":
                _fail("existing item id conflicts with approved content")
            if item["date"] <= previous["date"]:
                _fail("changed known issue requires a strictly newer verified date")
            if {key: value for key, value in item.items() if key != "date"} == {
                key: value for key, value in previous.items() if key != "date"
            }:
                _fail("known issue refresh requires more than a date-only change")
            merged["items"][index] = item
        else:
            by_id[item["id"]] = len(merged["items"])
            merged["items"].append(item)
    return merged


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = {}
        self.scripts = []
        self._script = None
        self._ignored = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"template", "noscript"}:
            self._ignored += 1
        if self._ignored:
            return
        if "id" in attrs:
            self.ids[attrs["id"]] = self.ids.get(attrs["id"], 0) + 1
        if tag == "script":
            script_type = attrs.get("type", "").lower()
            self._script = [] if "src" not in attrs and script_type in ("", "module", "text/javascript", "application/javascript") else None

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in {"template", "noscript"} and self._ignored:
            self._ignored -= 1
        elif tag == "script" and self._script is not None:
            self.scripts.append("".join(self._script))
            self._script = None

    def handle_data(self, data):
        if self._script is not None:
            self._script.append(data)


def _without_js_comments(script):
    # Preserve quoted strings (including https://) while dropping comment-only
    # claims about fetching/rendering. This is a contract check, not a JS parser.
    pattern = r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|`(?:\\.|[^`\\])*`|/\*[\s\S]*?\*/|//[^\r\n]*"
    return re.sub(pattern, lambda match: " " if match.group().startswith(("//", "/*")) else match.group(), script)


def _page_contract(page_html):
    _string(page_html, "page_html")
    page = _Page()
    try:
        page.feed(page_html)
        page.close()
    except (ValueError, AssertionError):
        _fail("page HTML could not be parsed")
    for item_id in ("updates", "known-issues", "updates-list", "issues-list"):
        if page.ids.get(item_id) != 1:
            _fail("page must have unique update and issue sections and lists")
    scripts = "\n".join(_without_js_comments(script) for script in page.scripts)
    feed_urls = ("updates.json", "./updates.json", "/sekondbrain/updates/updates.json", CANONICAL_UPDATES_URL + "updates.json")
    found_fetch = any(re.search(r"\bfetch\s*\(\s*([\"'])" + re.escape(url) + r"\1", scripts) for url in feed_urls)
    if not found_fetch:
        _fail("page script must fetch the canonical updates feed")
    for list_id in ("updates-list", "issues-list"):
        if not re.search(r"([\"'])" + re.escape(list_id) + r"\1", scripts):
            _fail("page script must render both feed lists")
    if not re.search(r"\.id\s*=\s*[A-Za-z_$][\w$]*\.id\b", scripts):
        _fail("page script must assign item ids to dynamically rendered rows")
    return page


def verify_publication(expected_items, live_feed, page_html):
    """Require exact expected item objects, allowing additional live history.

    expected_items is a non-empty list of public item dictionaries. Item anchors
    are derived from validated feed ids, not required in unrendered page HTML.
    """
    expected = _items(expected_items, nonempty=True)
    live = _feed(live_feed)
    _page_contract(page_html)
    by_id = {item["id"]: item for item in live["items"]}
    for item in expected:
        if by_id.get(item["id"]) != item:
            _fail("live feed is missing an exact expected item")
    return True


def check_newsletter_link(url, feed, page_html):
    """Gate canonical HTTPS newsletter links against real feed content.

    Root links select Updates. Explicit fragments select a section or item.
    Only standard UTM attribution parameters are permitted in the query.
    """
    _public_url(url)
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != "docs.sekondbrain.ai" or parsed.path != "/sekondbrain/updates/":
        _fail("newsletter link must use the exact canonical updates URL")
    if ("#" in url and not parsed.fragment) or url.count("#") > 1 or ("?" in url and not parsed.query):
        _fail("newsletter link contains an empty or ambiguous component")
    allowed_query = {"utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"}
    try:
        query = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        _fail("newsletter attribution query is malformed")
    if len(query) != len({key for key, value in query}) or any(
        key not in allowed_query or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,256}", value)
        for key, value in query
    ):
        _fail("newsletter query must contain only safe UTM attribution")
    public = _feed(feed)
    _page_contract(page_html)
    if not public["items"]:
        _fail("newsletter link requires a non-empty feed")
    fragment = parsed.fragment or "updates"
    if fragment in ("updates", "known-issues"):
        kind = "update" if fragment == "updates" else "known_issue"
        if not any(item["kind"] == kind for item in public["items"]):
            _fail("newsletter section has no relevant items")
    elif not any(item["id"] == fragment for item in public["items"]):
        _fail("newsletter anchor does not identify a feed item")
    return True
