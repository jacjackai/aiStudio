"""
NUC-COORD-002 · BSK-driven ChatGPT session discovery (P0-E).

REWORK P0-E (Jack + ChatGPT ruling 2026-10-16): the scanner must
automatically discover ChatGPT planner sessions by enumerating user
tabs in a known Chrome browser instance, then post each candidate
URL to Issue #3 as a `[NOVELUNI_SESSION_CANDIDATE]` comment so the
existing challenge / same-`EVENT_ID` readback pipeline can take
over — exactly like a human submission, but automated.

This module owns only the discovery side:

- `is_chatgpt_conversation_url(url)`: regex match for both ChatGPT
  conversation URL shapes — the bare form
  `https://chatgpt.com/c/<UUID>` and the project-scoped form
  `https://chatgpt.com/g/g-p-<hex32>-<slug>/c/<UUID>`.
  The project-scoped form is the real address of a project
  conversation; the bare `/c/<UUID>` form is a redirect alias of the
  same conversation (Issue #3 registry note 2026-10-18T10:01:14Z).
  Matching only the bare form made this discovery path structurally
  blind to project conversations (observed: 2 live ChatGPT tabs, both
  project-scoped, 0 candidates returned — NUC-COLLAB-SKILL-001 D1).
- `discover_chatgpt_candidates(bsk_browser_instance,
   existing_session_handle=...)`: enumerates user tabs on the given
   Chrome instance, filters for chatgpt.com/c/<UUID> URLs, returns a
   list of dicts (tab_id, window_id, title, url, source).
   The caller may pass an existing bsk session short code (preferred
   for repeated discovery calls so we don't churn sessions); if
   absent, the function starts a new short-lived session and stops
   it after enumeration.
- `filter_new_candidates(candidates, state)`: de-dupes by URL
  against `state["discovered_candidate_urls"]`.
- `mark_candidate_seen(state, candidate, path)`: persists the URL
  into state so re-discovery doesn't re-register.

The auto-registration step (posting the Issue #3 candidate comment)
lives in `github_inbox_watch.py` because it shares the live-mode /
dry-mode flag with the main dispatch loop, and because `gh issue
comment` is already imported there.

This module is part of `tools/coordination/` (Issue #4 allowed paths).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import urllib.parse
import time
from pathlib import Path

# Strict conversation-UUID shape (8-4-4-4-12 lowercase-or-uppercase hex).
_CONVERSATION_UUID = (
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
)
# Project-scoped prefix: `/g/g-p-<hex32>[-<slug>]`.
# The slug is the project name (e.g. `noveluni`); it is optional so a
# rename or a slug-less project URL does not silently break discovery
# again. The prefix stays anchored to the `g-p-<hex32>` project id, so
# this is NOT a relaxation to arbitrary paths.
_PROJECT_PREFIX = r"/g/g-p-[0-9a-f]{32}(?:-[A-Za-z0-9._-]+)?"

# Host is anchored to chatgpt.com over https; the conversation path is
# either the bare `/c/<UUID>` or the project-scoped
# `/g/g-p-<hex32>[-<slug>]/c/<UUID>`; an optional query/hash tail is
# allowed. Anything else (share links, other hosts, http, trailing
# path segments, non-UUID ids) is rejected.
_CHATGPT_CONVERSATION_URL_RE = re.compile(
    rf"^https://chatgpt\.com(?:{_PROJECT_PREFIX})?/c/{_CONVERSATION_UUID}(?:[?#][^/\n]*)?$"
    r"(?:[?#][^\s]*)?$",
    re.IGNORECASE,
)


def is_chatgpt_conversation_url(url: str | None) -> bool:
    """Conservative match for a ChatGPT conversation URL.

    Accepts `https://chatgpt.com/c/<UUID>[?query][#hash]` and
    `https://chatgpt.com/g/g-p-<hex32>[-<slug>]/c/<UUID>[?query][#hash]`.
    """
    if not url:
        return False
    return bool(_CHATGPT_CONVERSATION_URL_RE.match(url.strip()))


def _bsk_tab_list_json(*, session: str, scope: str = "user",
                       timeout_seconds: float = 10.0) -> list[dict]:
    """Run `bsk tab list --session <X> --scope <S> --json` and parse.

    Raises subprocess.CalledProcessError on bsk non-zero exit so the
    caller treats a bsk failure as fail-closed (no candidates).
    Returns a list of dicts with at least: tab_id, scope, window_id,
    title, url. Extra keys are preserved.

    Real bsk 0.3.x wraps the rows in a top-level ``{"tabs": [...]}``
    envelope (measured live 2026-10-19 on browser instance 66a21a28:
    13 user tabs). Failing to unwrap that envelope yields ONE pseudo-tab
    with no ``url`` key, so every tab is then dropped by the URL filter
    and discovery silently returns zero candidates even when the URL
    predicate is correct — this was NUC-COLLAB-SKILL-001 defect D1-b.
    ``bsk_gpt_nudge.py`` and ``mcode_stage_chatgpt_wake.py`` already
    unwrap the same envelope; this module now follows the same
    convention. A bare single-tab dict (older/other bsk builds) and a
    bare list keep working.
    """
    cmd = [
        "bsk", "tab", "list",
        "--session", session,
        "--scope", scope,
        "--json",
    ]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, check=True,
        timeout=timeout_seconds,
    )
    stripped = proc.stdout.strip()
    if not stripped:
        return []
    parsed = json.loads(stripped)
    if isinstance(parsed, dict):
        tabs = parsed.get("tabs")
        if isinstance(tabs, list):
            return [t for t in tabs if isinstance(t, dict)]
        # Single-tab form: wrap.
        return [parsed]
    return list(parsed)


def _bsk_session_start_shortcode(
    *, bsk_browser_instance: str, timeout_seconds: float = 15.0,
) -> str:
    """Start a new bsk session against `bsk_browser_instance` (no
    focus) and return the short code parsed from stdout.

    bsk stdout format (when started against a single browser) is
    roughly:
        ! skill auto-update paused for codex: ...
        waiting for browser extension to connect…
        <shortcode>
    We return the LAST non-empty line that looks like a 4-8 char
    alphanumeric shortcode. The previous-iteration happy-path output
    was exactly that.
    """
    proc = subprocess.run(
        ["bsk", "session", "start",
         "--browser", bsk_browser_instance,
         "--no-focus"],
        capture_output=True, text=True, check=True,
        timeout=timeout_seconds,
    )
    for line in reversed(proc.stdout.splitlines()):
        token = line.strip()
        if token and len(token) <= 12 and token.isalnum():
            return token
    raise RuntimeError(
        "could not parse bsk session short code from stdout: "
        f"{proc.stdout!r}"
    )


def _bsk_session_stop(shortcode: str, timeout_seconds: float = 5.0) -> None:
    """Best-effort session stop. Failure is non-fatal (daemon may
    have already cleaned up)."""
    try:
        subprocess.run(
            ["bsk", "session", "stop", shortcode],
            capture_output=True, text=True, check=False,
            timeout=timeout_seconds,
        )
    except Exception:
        pass  # best-effort cleanup


# ── NUC-COLLAB-SKILL-003 Layer 1: registry-aware candidate filter ──
# Require one consistent ACTIVE planner row, reject already-registered
# addresses, and allow unknown ChatGPT URLs through only as CANDIDATE inputs.
# Fail-closed: an unreadable/malformed registry filters EVERYTHING out.
# The task-free challenge/readback pipeline must still prove deliverability;
# this filter never promotes a discovered URL to ACTIVE.
DEFAULT_REGISTRY_REPO = "jacjackai/novelUni"
DEFAULT_REGISTRY_ISSUE = 3
REGISTRY_FETCHER = None  # tests may inject; None => real gh
LAST_FILTER_REPORT: dict = {}


_SESSION_PATH_RE = re.compile(
    r"^/(?:g/g-p-[0-9a-f]{32}(?:-[A-Za-z0-9._-]+)?/)?c/"
    r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$")


def _is_uuid_str(value: str | None) -> bool:
    return bool(value) and bool(re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
        value or ""))
def _conversation_uuid(url: str | None) -> str | None:
    """Strictly parse a ChatGPT session URL and return its conversation
    UUID. https scheme, hostname exactly chatgpt.com, no userinfo, default
    or 443 port, and a path that is exactly a bare or project-scoped
    session path. Optional query/fragment is tolerated (it does not change
    session identity). Evil hosts, forged prefixes, extra path segments,
    other schemes — anything else returns None (fail-closed)."""
    if not url:
        return None
    try:
        parts = urllib.parse.urlsplit(url)
    except Exception:
        return None
    if (parts.scheme or "").lower() != "https":
        return None
    if (parts.hostname or "").lower() != "chatgpt.com":
        return None
    if parts.username or parts.password:
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    if port not in (None, 443):
        return None
    m = _SESSION_PATH_RE.match(parts.path or "")
    return m.group(1) if m else None


def parse_registry_planner_rows(body: str) -> tuple[list[dict], list[str]]:
    """Parse planner rows; any structurally invalid planner row is fail-closed."""
    rows: list[dict] = []
    malformed: list[str] = []
    uuid_re = re.compile(
        r"^(?:chatgpt-thread:)?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
        re.IGNORECASE,
    )
    allowed_statuses = {"ACTIVE", "SUPERSEDED", "CANDIDATE", "UNVERIFIED"}
    for line in (body or "").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cols = [c.strip() for c in stripped.strip("|").split("|")]
        role = cols[0].upper().replace(" ", "") if cols and cols[0] else ""
        if "CHATGPT_PLANNER" not in role:
            continue
        if len(cols) < 5 or not stripped.endswith("|"):
            malformed.append(stripped[:160])
            continue
        session_id, address, generation, status = cols[1:5]
        normalized_status = status.upper()
        # SUPERSEDED rows are historical and cannot authorize dispatch.
        # Preserve them when their address is non-empty even if an old URL
        # no longer matches today's strict URL contract. All live/eligible
        # statuses still require strict address parsing.
        address_valid = bool(address) and (
            normalized_status == "SUPERSEDED"
            or _conversation_uuid(address) is not None
        )
        valid = (
            bool(uuid_re.fullmatch(session_id))
            and address_valid
            and bool(generation)
            and generation.isdigit()
            and bool(status)
            and normalized_status in allowed_statuses
        )
        if not valid:
            malformed.append(stripped[:160])
            continue
        rows.append({
            "session_id": session_id,
            "address": address,
            "generation": generation,
            "status": status.upper(),
        })
    return rows, malformed

def _default_gh_runner(*args: str):
    gh = shutil.which("gh") or "/usr/local/bin/gh"
    return subprocess.run([gh, *args], capture_output=True, text=True, timeout=60)


def fetch_registry_planner_rows(
    repo: str = DEFAULT_REGISTRY_REPO,
    issue: int = DEFAULT_REGISTRY_ISSUE,
    gh_runner=None,
) -> list[dict] | None:
    """Return (rows, malformed), or None on transport failure (fail-closed)."""
    runner = gh_runner or _default_gh_runner
    try:
        p = runner("api", f"repos/{repo}/issues/{issue}", "--jq", ".body")
    except Exception:
        return None
    if getattr(p, "returncode", 1) != 0:
        return None
    return parse_registry_planner_rows(getattr(p, "stdout", "") or "")


def filter_to_active_generation(candidates: list[dict],
                                registry_rows: list[dict] | None):
    """Keep only valid, previously unregistered ChatGPT sessions.

    The registry must be readable and have exactly one internally consistent
    ACTIVE planner row. A discovered URL already present in any registry row
    is not a new candidate: ACTIVE URLs are already registered, and
    SUPERSEDED/CANDIDATE URLs must not be re-posted. Unknown URLs are allowed
    through to the task-free challenge pipeline; they are NOT promoted to
    ACTIVE here. Every filtered entry carries a machine-readable reason.
    """
    kept: list[dict] = []
    filtered: list[dict] = []

    def reject_all(reason: str):
        for candidate in candidates:
            filtered.append({"url": candidate.get("url"), "reason": reason})
        return kept, filtered

    if registry_rows is None:
        return reject_all("registry_unreadable_fail_closed")

    active = [r for r in registry_rows
              if str(r.get("status", "")).upper() == "ACTIVE"]
    if len(active) != 1:
        return reject_all(f"registry_active_row_count_{len(active)}")

    active_uuid = _conversation_uuid(active[0].get("address") or "")
    if not active_uuid:
        return reject_all("registry_active_address_unparsable")

    sid_raw = str(active[0].get("session_id") or "").strip()
    sid_uuid = (sid_raw[len("chatgpt-thread:"):].strip()
                if sid_raw.lower().startswith("chatgpt-thread:") else sid_raw)
    if not _is_uuid_str(sid_uuid) or sid_uuid.lower() != active_uuid.lower():
        return reject_all("registry_active_row_id_address_mismatch")

    known_by_uuid: dict[str, str] = {}
    for row in registry_rows:
        status = str(row.get("status", "UNKNOWN")).upper()
        # Prefer the canonical URL identity, but fall back to the registry
        # SESSION_ID. Historical SUPERSEDED rows may retain a legacy address
        # format that is intentionally no longer accepted as a live URL.
        row_uuid = _conversation_uuid(row.get("address") or "")
        if not row_uuid:
            row_sid = str(row.get("session_id") or "").strip()
            row_uuid = (row_sid[len("chatgpt-thread:"):].strip()
                        if row_sid.lower().startswith("chatgpt-thread:") else row_sid)
            if not _is_uuid_str(row_uuid):
                row_uuid = None
        if row_uuid:
            known_by_uuid[row_uuid.lower()] = status

    for candidate in candidates:
        uuid = _conversation_uuid(candidate.get("url") or "")
        if not uuid:
            filtered.append({"url": candidate.get("url"),
                             "reason": "candidate_address_unparsable"})
        elif uuid == active_uuid:
            filtered.append({"url": candidate.get("url"),
                             "reason": "already_active_session"})
        elif uuid in known_by_uuid:
            filtered.append({"url": candidate.get("url"),
                             "reason": f"already_registered_{known_by_uuid[uuid].lower()}"})
        else:
            kept.append(candidate)
    return kept, filtered

def discover_chatgpt_candidates(
    *,
    bsk_browser_instance: str,
    existing_session_handle: str | None = None,
    scope: str = "user",
    max_candidates: int = 50,
    timeout_seconds: float = 10.0,
    registry_fetcher=None,
    filter_report_out: dict | None = None,
) -> list[dict]:
    """Discover ChatGPT-planner candidate addresses in the user's
    Chrome browser.

    Args:
      bsk_browser_instance: the Chrome instance ID to target
        (e.g. ``66a21a28``). Required.
      existing_session_handle: optional bsk session short code. If
        None, this function manages its own short-lived session and
        cleans it up at the end. If set, the caller owns the
        lifetime.
      scope: ``"user"`` enumerates any window that is not an Agent
        Window; ``"agent"`` enumerates only Agent Window tabs;
        ``"all"`` is the union.
      max_candidates: hard cap to bound the work / prevent runaway.
      timeout_seconds: bsk subprocess timeout.
      registry_fetcher: injectable registry reader (tests); default reads
        the authoritative session registry issue via gh. None result =>
        fail-closed (every candidate filtered with a visible reason).
      filter_report_out: optional dict that receives the filter report
        {kept, filtered, filtered_count, registry_ok}; the module-level
        LAST_FILTER_REPORT always mirrors the last run (nothing silent).

    Returns a list of dicts with: ``url``, ``tab_id``, ``window_id``,
    ``title``, ``source`` (``"bsk-auto-rediscovery"``), and
    ``discovered_at`` (ISO 8601 UTC).

    Raises subprocess.CalledProcessError / subprocess.TimeoutExpired
    on bsk failure so the caller can treat it as fail-closed.
    """
    own_session = existing_session_handle is None
    session_handle = existing_session_handle
    if own_session:
        session_handle = _bsk_session_start_shortcode(
            bsk_browser_instance=bsk_browser_instance,
        )

    try:
        raw_tabs = _bsk_tab_list_json(
            session=session_handle,
            scope=scope,
            timeout_seconds=timeout_seconds,
        )
    finally:
        if own_session and session_handle:
            _bsk_session_stop(session_handle)

    candidates: list[dict] = []
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for t in raw_tabs:
        observed_url = (t.get("url") or "").strip()
        if not is_chatgpt_conversation_url(observed_url):
            continue
        # Query/fragment are tolerated by the discovery predicate because
        # browsers may append UI state, but they are NOT part of a session
        # identity and the registry's anti-injection validator rejects them.
        # Canonicalize to the validated conversation path before deduplication
        # and candidate registration; never widen the registry guard.
        url = re.split(r"[?#]", observed_url, maxsplit=1)[0]
        candidates.append({
            "tab_id": str(t.get("tab_id") or ""),
            "window_id": str(t.get("window_id") or ""),
            "title": (t.get("title") or "").strip(),
            "url": url,
            "scope": t.get("scope") or scope,
            "source": "bsk-auto-rediscovery",
            "discovered_at": now,
        })
        if len(candidates) >= max_candidates:
            break

    # NUC-COLLAB-SKILL-003 Layer 1: validate registry, then admit only
    # previously unregistered addresses as candidates; never promote here.
    fetcher = registry_fetcher or REGISTRY_FETCHER or fetch_registry_planner_rows
    fetched = fetcher()
    if fetched is None:
        registry_rows, malformed = None, []
    else:
        registry_rows, malformed = fetched
    if malformed:
        kept = []
        filtered = [{"url": c.get("url"),
                     "reason": "registry_malformed_planner_row"}
                    for c in candidates]
    else:
        kept, filtered = filter_to_active_generation(candidates, registry_rows)
    report = {"kept": len(kept), "filtered": filtered,
              "filtered_count": len(filtered),
              "registry_ok": registry_rows is not None,
              "malformed_count": len(malformed)}
    LAST_FILTER_REPORT.clear()
    LAST_FILTER_REPORT.update(report)
    if filter_report_out is not None:
        filter_report_out.update(report)
    return kept


def filter_new_candidates(
    candidates: list[dict], state: dict,
) -> list[dict]:
    """Return only candidates whose URL is not in
    ``state["discovered_candidate_urls"]`` (or
    ``state["superseded_addresses"]`` if present — that field is
    updated by the existing SUPERSEDED scan path)."""
    seen: set[str] = set(state.get("discovered_candidate_urls", []))
    seen |= set(state.get("superseded_addresses", []))
    fresh: list[dict] = []
    for c in candidates:
        if c["url"] in seen:
            continue
        fresh.append(c)
    return fresh


def mark_candidates_seen(
    state: dict, candidates: list[dict],
) -> None:
    """In-place: extend ``state["discovered_candidate_urls"]`` with
    each candidate's URL and bump ``last_discovery_at`` to the
    newest discovered_at. Does NOT persist to disk — callers
    persist at the end of the cycle alongside other state writes."""
    seen = set(state.get("discovered_candidate_urls", []))
    newest = state.get("last_discovery_at")
    for c in candidates:
        seen.add(c["url"])
        ts = c.get("discovered_at")
        if ts and (not newest or ts > newest):
            newest = ts
    state["discovered_candidate_urls"] = sorted(seen)
    if newest:
        state["last_discovery_at"] = newest


__all__ = [
    "is_chatgpt_conversation_url",
    "discover_chatgpt_candidates",
    "filter_new_candidates",
    "mark_candidates_seen",
]
