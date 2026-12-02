#!/usr/bin/env python3
"""
NUC-COORD-002 · Role-aware GitHub inbox scanner (minimal scaffold, first cut).

Polls GitHub Issues + comments for `[NOVELUNI_GITHUB_EVENT]` blocks targeted
at this executor's role, deduplicates by stable numeric comment `id` (never
`databaseId`, which is observed null in the current toolchain), and persists
per-role cursor + processed event IDs to a JSON state file.

Implements the bulk of Issue #4's required behavior:

1.  Polls the current repo for open tasks and comments.
2.  First-run catch-up: on a fresh state file, all currently open
    `AUTHORIZED`/`ACTION_REQUIRED` events for the role are picked up.
3.  Role filter: events must declare `RECIPIENT_ROLE == <role>`.
4.  Numeric comment `id` and `EVENT_ID` are used for deduplication.
5.  Per-role cursor + processed event IDs persist on disk (outside the
    repository), with atomic writes and an overlap timestamp window.
6.  `--once` (single cycle), configurable `--interval`, clean shutdown,
    and actionable stderr error reporting.
7.  Dispatch modes: `dry-run` (writes nudge files) and `live` (calls the
    `chatgpt-web-composer-inject/scripts/chatgpt_send.sh` BSK helper).
8.  macOS system notification fallback: 3 consecutive failed scan/dispatch
    cycles trigger one notification pointing to Issue #3, with a
    configurable cooldown so we never spam Jack.

Not implemented in this first cut:

- The "candidate comment intake" from Issue #3 (`[NOVELUNI_SESSION_CANDIDATE]`
  parsing + same-EVENT_ID challenge handshake) is deferred to a follow-up
  commit so that this scaffold is small enough to be reviewed end-to-end.
- The BSK global session enumeration is documented as `BLOCKED`; the
  scanner relies on a manually registered `--chatgpt-url` until the
  enumeration capability is verified.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# REWORK P (PAT credential safety, 2026-10-16): the cron wrapper is
# being migrated away from inline `export GH_TOKEN=...`. The scanner
# must still authenticate, so it consults the resolver (env → `gh auth
# token` → per-role `.token` file) before the first scan. The resolver
# itself lives in `gh_token_resolver.py` (part of the allowed
# `tools/coordination/` tree per Issue #4 spec). The redaction helper
# guarantees that any recognizable GitHub/GitLab/Slack token reaching
# stderr is replaced with `<REDACTED:TOKEN>` before it can land in
# `debug.log`, `mail`, or syslog.
from gh_token_resolver import resolve_gh_token, resolve_gh_token_with_source, redact_text

# REWORK P0-E (Jack + ChatGPT ruling 2026-10-16): the scanner must
# also be able to *find* the ChatGPT planner session on its own.
# `bsk_session_discovery.discover_chatgpt_candidates` enumerates the
# user tabs of a known Chrome instance and yields every chatgpt.com
# /c/<UUID> URL it finds. The main loop, on each cycle, calls it
# (gated by `--bsk-browser-instance` and `--discovery-interval`),
# de-dups against `state["discovered_candidate_urls"]`, and posts
# each new candidate as a `[NOVELUNI_SESSION_CANDIDATE]` comment to
# Issue #3 — same shape as a human submission, so the existing
# challenge / same-`EVENT_ID` readback pipeline takes over.
from bsk_session_discovery import (
    discover_chatgpt_candidates,
    filter_new_candidates,
    mark_candidates_seen,
    is_chatgpt_conversation_url,
)

# Cross-session verdict catcher (DSH chat-handoff gap, Jack
# 2026-10-16 22:24 prompt): every GitHub comment that looks like a
# verdict (OVERALL_PASS / OVERALL_REWORK / 规划席判词 / etc.) is
# appended to `~/.dsh/state/nue-verdict-inbox.jsonl` so a *future*
# DSH session — the next time Jack wakes one up — has a single
# place to read the unreviewed verdicts and won't lose any in the
# async gap. See verdict_inbox.py for the heuristic.
import verdict_inbox

# Auto-enable ChatGPT composer "思考 / Reason" toggle (Jack 2026-10-16
# 22:55 prompt): without this, the free-tier model answers with
# shallow defaults and complex technical verdicts lose quality.
# `enable_thinking_mode` is fail-soft and idempotent.
from bsk_thinking_mode import enable_thinking_mode

NOVELUNI_EVENT_RE = re.compile(
    r"\[NOVELUNI_GITHUB_EVENT\]\s*(?P<body>.*?)\s*\[/NOVELUNI_GITHUB_EVENT\]",
    re.DOTALL,
)


def _safe_print(*args, **kwargs) -> None:
    """Print wrapper that scrubs token-shaped strings from the output.

    REWORK P: subprocess `exec` errors and gh stderr occasionally echo
    the active token (e.g. when gh prints a 401 with the offending
    Authorization header in the body). Without this guard, a cron
    tick that fails would write the PAT into `debug.log` and from
    there into `/var/mail/jack`. Replaces any ghp_/ghs_/gho_/ghu_/
    ghr_/ghe_/glpat-/xox[a,b,p,r,s]- prefix token-like string in
    each positional arg with `<REDACTED:TOKEN>` before passing to
    stdlib `print`.
    """
    safe_args = [redact_text(a) if isinstance(a, str) else a for a in args]
    print(*safe_args, **kwargs)
NOVELUNI_CANDIDATE_RE = re.compile(
    r"\[NOVELUNI_SESSION_CANDIDATE\]\s*(?P<body>.*?)\s*\[/NOVELUNI_SESSION_CANDIDATE\]",
    re.DOTALL,
)
NOVELUNI_REGISTRY_UPDATE_RE = re.compile(
    r"\[NOVELUNI_REGISTRY_UPDATE\]\s*(?P<body>.*?)\s*\[/NOVELUNI_REGISTRY_UPDATE\]",
    re.DOTALL,
)
FIELD_RE = re.compile(r"^([A-Z_]+)\s*:\s*(.*)$")

# Conservative pattern for ChatGPT planner conversation URLs. The UUID
# portion matches ChatGPT's `c/<uuid>` format we have seen empirically.
#
# TWO FORMS ARE LEGAL (measured 2026-10-18 with bsk, browser 66a21a28):
#   * bare            https://chatgpt.com/c/<uuid>
#   * project-scoped  https://chatgpt.com/g/g-p-<hex32>-<slug>/c/<uuid>
# A conversation created inside a ChatGPT *project* is displayed under the
# project-scoped path, and the bare form is an alias that REDIRECTS to it
# (navigating an Agent Window tab to the bare form for the migrated novelUni
# planner thread ended with location.href == the project-scoped URL, so the
# two forms address the same conversation). Before this change the validator
# rejected the project-scoped form, which is the form ChatGPT's own address
# bar shows — i.e. the only URL a seat could actually read off the page was
# unregisterable. The pattern stays anchored/credential-free/query-free so
# the anti-injection guard (protocol §3 item 14) is unchanged.
_CHATGPT_PLANNER_URL_RE = re.compile(
    r"^https://chatgpt\.com/"
    r"(?:g/g-p-[0-9a-f]{32}(?:-[A-Za-z0-9_-]{1,64})?/)?"
    r"c/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)


def run_gh(args: list[str], repo: str | None = None, *, endpoint_repo: bool = False) -> str:
    """Run a `gh` command.

    `endpoint_repo=True` is for `gh api <repos/OWNER/NAME/...>` calls where the
    repository is already part of the endpoint path and `--repo` would error
    with "unknown flag".
    """
    cmd = ["gh", *args]
    if repo and not endpoint_repo:
        cmd += ["--repo", repo]
    out = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if out.returncode != 0:
        raise RuntimeError(f"gh command failed: {' '.join(cmd)}\nstderr={out.stderr}")
    return out.stdout


def parse_event_block(body: str | None) -> dict[str, str] | None:
    """Parse a [NOVELUNI_GITHUB_EVENT] block using the shared parser.
    
    Returns a dict of fields if parsing succeeds, None otherwise.
    Fail-closed: rejects malformed, ambiguous, or incomplete events per
    upstream dev-collab coordination/UNIFIED_TASK_EVENT_CONTRACT.md v1.
    """
    if not body:
        return None
    # Import here to avoid circular dependency at module load time
    from tools.coordination.event_parser import parse_event as shared_parse
    
    event, err = shared_parse(body)
    if err is not None or event is None:
        return None
    # Convert ParsedEvent to dict for backward compatibility
    return event.to_dict()


def parse_candidate_comment(body: str | None) -> dict[str, str] | None:
    """Parse a `[NOVELUNI_SESSION_CANDIDATE]` block from a comment body.

    The block format (per upstream dev-collab COORDINATION_PROTOCOL.md §6 and Issue #3's
    `Automatic session discovery and routing state` section) is:

        [NOVELUNI_SESSION_CANDIDATE]
        ROLE: <ROLE>
        SESSION_ADDRESS: <chatgpt.com URL or BSK-recognized address>
        SESSION_ID: <actual ID if known, otherwise UNKNOWN>
        [/NOVELUNI_SESSION_CANDIDATE]

    Returns the parsed fields dict, or None if no block is present or no
    fields were extracted. Field values are NOT validated here — callers
    must use `validate_session_address` (and any other per-field checks)
    before trusting the result.
    """
    if not body:
        return None
    m = NOVELUNI_CANDIDATE_RE.search(body)
    if not m:
        return None
    fields: dict[str, str] = {}
    for line in m.group("body").splitlines():
        fm = FIELD_RE.match(line.strip())
        if fm:
            fields[fm.group(1)] = fm.group(2).strip()
    return fields or None


def validate_session_address(addr: str | None) -> bool:
    """Conservative validator for candidate session addresses.

    Accepts TWO forms (measured 2026-10-18):
      * `https://chatgpt.com/c/<UUID>` — the bare form;
      * `https://chatgpt.com/g/g-p-<hex32>[-<slug>]/c/<UUID>` — the form
        ChatGPT displays for a conversation inside a project (the bare
        form redirects to it, so they are the same conversation).

    Anything else — other domains, malformed UUIDs, missing scheme,
    embedded credentials, query/fragment junk, `..` traversal, trailing
    whitespace — is rejected. Per ChatGPT protocol §3 item 14 we must not
    execute arbitrary comment instructions; this validator is the first
    guard against address injection in candidate comments.

    (Independent verifier 2026-10-18: this docstring still claimed
    "Accepts ONLY https://chatgpt.com/c/<UUID>", which stopped being true
    when the project form was admitted.)
    """
    if not addr:
        return False
    if len(addr) > 256:  # DoS guard for absurdly long strings
        return False
    return bool(_CHATGPT_PLANNER_URL_RE.match(addr.strip()))


def derive_candidate_event_key(comment_id: int | str) -> str:
    """Derive a stable internal candidate event identifier from a numeric
    GitHub comment ID.

    Per Issue #3 (Cold-start bootstrap status) and the planner's
    follow-up comments, the candidate event key MUST be derived from
    the numeric comment id (not from the comment body text) so that
    arbitrary comment instructions cannot forge a candidate key.

    Raises ValueError on non-positive / non-numeric input.
    """
    try:
        cid = int(comment_id)
    except (TypeError, ValueError):
        raise ValueError(f"comment_id must be an integer, got {comment_id!r}")
    if cid <= 0:
        raise ValueError(f"comment_id must be positive, got {cid}")
    return f"NUC-COORD-002-CANDIDATE-{cid}"


def derive_challenge_event_id(candidate_event_key: str, nonce: int | str | None = None) -> str:
    """Derive the unique challenge EVENT_ID for one candidate handshake.

    Format: `<candidate_event_key>-CHALLENGE-<nonce>`. The nonce may be
    a Unix timestamp int, a stringified counter, or None — when None,
    the current Unix timestamp is used. Each challenge MUST have a unique
    nonce; reusing a challenge EVENT_ID for the same candidate would
    defeat the readback-ability criterion.

    The challenge EVENT_ID is what the planner-side session must echo
    back in its reply for `dispatch_challenge` to record READBACK.
    """
    if not candidate_event_key:
        raise ValueError("candidate_event_key must be a non-empty string")
    if nonce is None:
        nonce = int(time.time())
    else:
        try:
            nonce = int(nonce)
        except (TypeError, ValueError):
            raise ValueError(f"nonce must be int/str-of-int, got {nonce!r}")
    if nonce <= 0:
        raise ValueError(f"nonce must be positive, got {nonce}")
    return f"{candidate_event_key}-CHALLENGE-{nonce}"


def build_challenge_payload(challenge_event_id: str,
                            candidate_event_key: str,
                            issue_url: str = "https://github.com/jacjackai/novelUni/issues/4") -> str:
    """Render the task-free challenge payload to inject into the candidate chat.

    Contains ONLY the sender role, the challenge EVENT_ID and a pointer
    to the controlling issue. Per ChatGPT protocol §3 item 14 this
    challenge must NOT carry any task body or session internal state.
    """
    return (
        "[NOVELUNI_CHALLENGE]\n"
        "SENDER: DSH_EXECUTOR\n"
        f"RECIPIENT: CHATGPT_PLANNER\n"
        f"EVENT_ID: {challenge_event_id}\n"
        f"CANDIDATE_KEY: {candidate_event_key}\n"
        f"ISSUE_URL: {issue_url}\n"
        "ACTION_NEEDED: Reply with a short message whose body contains the "
        "EVENT_ID line above verbatim. No task content is included in this "
        "challenge; the only goal is to confirm same-EVENT_ID readback.\n"
        "[/NOVELUNI_CHALLENGE]"
    )


def _validate_challenge_payload(payload: str) -> bool:
    """Guard against accidentally short-form/empty challenge payloads."""
    if not payload or len(payload) < 32 or len(payload) > 8192:
        return False
    if "[NOVELUNI_CHALLENGE]" not in payload or "[/NOVELUNI_CHALLENGE]" not in payload:
        return False
    return True


# --- D3: registry read/write for Issue #3 ---

_REGISTRY_TABLE_HEADER_RE = re.compile(
    r"\|\s*ROLE\s*\|\s*SESSION_ID\s*\|\s*SESSION_ADDRESS\s*\|"
    r"\s*GENERATION\s*\|\s*STATUS\s*\|\s*LAST_PROBE_EVENT_ID\s*\|\s*EVIDENCE\s*\|"
)


def parse_registry_table(issue_body: str | None) -> list[dict]:
    """Parse the role registry table from Issue #3's body.

    The expected schema (per upstream dev-collab COORDINATION_PROTOCOL.md §6) is:

        | ROLE | SESSION_ID | SESSION_ADDRESS | GENERATION | STATUS | LAST_PROBE_EVENT_ID | EVIDENCE |

    REWORK P0-A.3 (ChatGPT ruling 2026-10-16): this parser MUST only
    consume the FIRST table that matches the registry header schema,
    and stop at the first non-pipe line after the header+separator.

    Issue #3 historically carries at least TWO markdown tables (the
    Session Registry above and a Jack owner-decision queue with a
    different column set). Earlier versions of this parser iterated
    every `|`-starting line in the entire body, which let
    decision-queue rows masquerade as registry rows — i.e. a row like
    `| NONE | — | No pending explicit owner decision | — | — | — |`
    would be returned as a "registry row" with role="NONE" status="—".
    That bug made find_active_chatgpt_planner / count_active_chatgpt_
    planner_rows / validate_active_route silently produce wrong answers
    for any Issue #3 body that has more than one table.

    Returns a list of row dicts from the matched table only. Rows
    whose `STATUS` is UNVERIFIED are preserved verbatim — UNVERIFIED is
    a valid state, not an error.
    """
    if not issue_body:
        return []
    lines = issue_body.splitlines()

    # 1. Locate the FIRST line that matches the registry header.
    header_idx = None
    for i, raw in enumerate(lines):
        if _REGISTRY_TABLE_HEADER_RE.search(raw):
            header_idx = i
            break
    if header_idx is None:
        return []

    # 2. Skip the header line and the separator line ("|---|---|...").
    rows: list[dict] = []
    expect_separator_at = header_idx + 1
    i = header_idx + 1
    if i < len(lines) and re.match(r"^\s*\|[-:\s|]+\|\s*$", lines[i]):
        i += 1

    # 3. Consume contiguous pipe-rows until the first non-pipe line.
    while i < len(lines):
        raw_line = lines[i]
        line = raw_line.strip()
        if not line.startswith("|"):
            break
        # A separator inside the table ends the table; treat anything else
        # as a row. `:` is included because Issue #3's real header uses
        # column alignment (`|---:|`) — without it the separator fell
        # through to the row branch and surfaced as a junk row with
        # role="---", status="---" (measured 2026-10-18: the live registry
        # parse returned exactly that phantom row).
        if re.match(r"^\|[-:\s|]+\|$", line):
            break
        # Strip leading/trailing pipes, split on `|`.
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) >= 7:
            rows.append({
                "role": cells[0],
                "session_id": cells[1],
                "session_address": cells[2],
                # GENERATION rendered as `1` or `UNVERIFIED`. Keep as str.
                "generation": cells[3],
                "status": cells[4],
                "last_probe_event_id": cells[5],
                "evidence": cells[6],
            })
        # else: row doesn't match the column-count schema; skip silently.
        i += 1
    return rows


def find_active_chatgpt_planner(issue_body: str | None) -> dict | None:
    """Return the first registry row for CHATGPT_PLANNER with STATUS=ACTIVE.

    Returns None if no such row exists. If the registry has multiple
    CHATGPT_PLANNER rows (e.g. ACTIVE + SUPERSEDED), only the first ACTIVE
    is returned; callers should validate uniqueness themselves.
    """
    for row in parse_registry_table(issue_body):
        if row["role"] == "CHATGPT_PLANNER" and row["status"] == "ACTIVE":
            return row
    return None


def collect_superseded_addresses(issue_comments: list[dict]) -> set[str]:
    """Scan Issue #3 comments for `[NOVELUNI_REGISTRY_UPDATE]` blocks and
    return the set of SESSION_ADDRESS values that have been marked
    SUPERSEDED. Used by the dispatch loop to refuse stale routes.

    Per COORDINATION_PROTOCOL.md §6: when a new generation is verified
    and promoted to ACTIVE, the prior generation is marked SUPERSEDED.
    Dispatching to a SUPERSEDED target would bypass that lifecycle.
    """
    superseded: set[str] = set()
    for c in issue_comments or []:
        upd = parse_registry_update(c.get("body", ""))
        if not upd:
            continue
        if upd.get("NEW_STATUS", "").upper() != "SUPERSEDED":
            continue
        addr = upd.get("SESSION_ADDRESS", "").strip()
        if validate_session_address(addr):
            superseded.add(addr)
    return superseded


def count_active_chatgpt_planner_rows(issue_body: str | None) -> int:
    """Return how many CHATGPT_PLANNER rows in the registry body are
    marked ACTIVE. ChatGPT protocol §6 mandates a unique ACTIVE planner
    row at any given time; >1 is a registry inconsistency we refuse
    to dispatch to. Returns 0 when no CHATGPT_PLANNER row is ACTIVE."""
    count = 0
    for row in parse_registry_table(issue_body):
        if row["role"] == "CHATGPT_PLANNER" and row["status"] == "ACTIVE":
            count += 1
    return count


def validate_active_route(active_route: dict | None,
                        registry_issue: int,
                        issue_comments: list[dict] | None = None) -> tuple[bool, str]:
    """Strict ACTIVE-route gate for the dispatch loop.

    Returns (ok, reason). ok=True iff:
      - exactly one CHATGPT_PLANNER row is ACTIVE (uniqueness)
      - the row's SESSION_ADDRESS passes validate_session_address
      - the row's SESSION_ADDRESS is NOT in any SUPERSEDED comment
        (stale-route refusal)

    REWORK #3 (planner item 3): implement unique ACTIVE routing and
    reject SUPERSEDED / stale routes before sending task content.
    """
    if active_route is None:
        return False, "no ACTIVE CHATGPT_PLANNER row in registry"
    addr = (active_route.get("session_address") or "").strip()
    if not validate_session_address(addr):
        return False, f"ACTIVE row has invalid SESSION_ADDRESS: {addr!r}"
    # Caller may pre-pass comments for the SUPERSEDED check; if absent
    # we skip that check but still emit a warning (so the dispatcher
    # can decide whether to fall through).
    if issue_comments is not None:
        superseded = collect_superseded_addresses(issue_comments)
        if addr in superseded:
            return False, f"ACTIVE row was marked SUPERSEDED: {addr[:60]}…"
    return True, "ok"


def validate_route_for_dispatch(
    *,
    repo: str,
    registry_issue: int,
    dispatch_mode: str,
) -> tuple[dict | None, str | None]:
    """Single shared entry point for route validation, used by BOTH the
    pending-retry branch AND the new-tasks branch in main().

    REWORK P0-A.2 (ChatGPT ruling 2026-10-16): the previous code
    re-read the registry twice per cycle, which let the two branches
    disagree on whether live dispatch was safe (e.g. a transient
    registry-fetch error caught by the retry path but not the new-task
    path). This helper collapses them.

    For dispatch_mode != "live" we skip the strict checks (no risk of
    actually delivering; dry-run writes nudges for later inspection
    only). For "live" we apply the full gate from validate_active_route
    PLUS the additional fail-closed behaviors ChatGPT ruled:
      * `fetch_issue_body` returns None  →  return (None, "registry
        body unreadable; fail-closed").
      * `list_issue_comments` raises     →  if we can't read comments
        we cannot determine the SUPERSEDED set, and that uncertainty
        is treated as a block (not a soft warn). ChatGPT was explicit
        that we must NOT pretend an empty string means "no SUPERSEDED
        rows" — we must fail-closed.
      * 0 or >1 CHATGPT_PLANNER rows in ACTIVE status  →  block.

    Returns:
        (active_route, None) on success;
        (None, "scan-blocked: <reason>") on failure;
        For non-live modes, returns whatever active_route the registry
        yields (or None if none), with reason=None unless the body
        itself couldn't be read at all (in which case both are None).
    """
    if dispatch_mode != "live":
        # Dry-run / off: return the candidate route without strict
        # SUPERSEDED / fetch-error gating; we won't actually deliver.
        try:
            body = fetch_issue_body(repo, registry_issue)
        except Exception:
            return None, None
        if body is None:
            return None, None
        return find_active_chatgpt_planner(body), None

    # === Live mode: strict fail-closed ===
    # (a) Read the registry body; if it fails we have no evidence and
    #     must NOT dispatch.
    try:
        body = fetch_issue_body(repo, registry_issue)
    except Exception:
        return None, "registry body fetch raised an exception"
    if body is None:
        return None, "registry body unreadable (fail-closed)"

    # (b) Read the registry comments for the SUPERSEDED set; if it
    #     fails we cannot verify the active route isn't stale and must
    #     also fail-closed.
    try:
        registry_comments = list_issue_comments(repo, registry_issue)
    except Exception:
        return None, "registry comments fetch raised an exception (fail-closed)"

    # (c) Check for exactly one ACTIVE CHATGPT_PLANNER row.
    n_active = count_active_chatgpt_planner_rows(body)
    if n_active == 0:
        return None, "registry has zero CHATGPT_PLANNER ACTIVE rows"
    if n_active > 1:
        return None, (
            f"registry has {n_active} CHATGPT_PLANNER ACTIVE rows "
            f"(exactly one required)"
        )

    # (d) Validate the candidate row against the SUPERSEDED set and
    #     address format.
    active_route = find_active_chatgpt_planner(body)
    if active_route is None:
        # Defensive: count said >0 but find returns None means the row
        # parse was just-in-time inconsistent.
        return None, "find_active_chatgpt_planner returned None under >0 count"
    ok, reason = validate_active_route(
        active_route, registry_issue,
        issue_comments=registry_comments,
    )
    if not ok:
        return None, reason
    return active_route, None


def parse_registry_update(comment_body: str | None) -> dict | None:
    """Parse a `[NOVELUNI_REGISTRY_UPDATE]` block from an Issue #3 comment.

    Expected schema:
        [NOVELUNI_REGISTRY_UPDATE]
        ROLE: CHATGPT_PLANNER | DSH_EXECUTOR
        GENERATION: <int or UNVERIFIED>
        OLD_STATUS: ACTIVE | CANDIDATE | SUSPECTED_STALE | SUPERSEDED | UNVERIFIED
        NEW_STATUS: ACTIVE | CANDIDATE | SUSPECTED_STALE | SUPERSEDED | UNVERIFIED
        SESSION_ADDRESS: <chatgpt.com URL or UNVERIFIED>
        EVIDENCE_URL: <https://github.com/... link to the comment or run>
        [/NOVELUNI_REGISTRY_UPDATE]
    """
    if not comment_body:
        return None
    m = NOVELUNI_REGISTRY_UPDATE_RE.search(comment_body)
    if not m:
        return None
    fields: dict[str, str] = {}
    for line in m.group("body").splitlines():
        fm = FIELD_RE.match(line.strip())
        if fm:
            fields[fm.group(1)] = fm.group(2).strip()
    if not fields:
        return None
    return fields


def format_registry_update(*, role: str, generation: str | int,
                           old_status: str, new_status: str,
                           session_address: str = "UNVERIFIED",
                           evidence_url: str = "") -> str:
    """Render a `[NOVELUNI_REGISTRY_UPDATE]` block for posting.

    Per COORDINATION_PROTOCOL.md §6 only `ACTIVE`, `CANDIDATE`,
    `SUSPECTED_STALE`, `SUPERSEDED`, and `UNVERIFIED` are valid status
    values; this helper validates them and raises ValueError on
    anything else, to prevent a malformed transition from being
    silently written into the registry.
    """
    valid_statuses = {"ACTIVE", "CANDIDATE", "SUSPECTED_STALE",
                      "SUPERSEDED", "UNVERIFIED"}
    for s in (old_status, new_status):
        if s not in valid_statuses:
            raise ValueError(f"invalid status: {s!r} (must be one of "
                             f"{sorted(valid_statuses)})")
    if role not in {"CHATGPT_PLANNER", "DSH_EXECUTOR"}:
        raise ValueError(f"invalid role: {role!r}")
    if session_address != "UNVERIFIED" and not validate_session_address(
            session_address):
        raise ValueError(f"invalid session_address: {session_address!r}")
    return (
        "[NOVELUNI_REGISTRY_UPDATE]\n"
        f"ROLE: {role}\n"
        f"GENERATION: {generation}\n"
        f"OLD_STATUS: {old_status}\n"
        f"NEW_STATUS: {new_status}\n"
        f"SESSION_ADDRESS: {session_address}\n"
        f"EVIDENCE_URL: {evidence_url}\n"
        "[/NOVELUNI_REGISTRY_UPDATE]"
    )


# Pre-declare the helper that format_registry_update references
# (validate_session_address is defined above).


# --- D3b: dispatch_challenge (real BSK call, but pure orchestration) ---

def dispatch_challenge(
    *,
    payload: str,
    candidate_addr: str,
    bsk_session: str,
    inject_script: str | Path,
    push_payload_path: Path,
    readback_wait_seconds: float = 5.0,
    readback_attempts: int = 6,
) -> dict:
    """Send a challenge payload to a candidate chat and read back the reply.

    Returns a dict with keys:
      - sent_ok: True if the challenge was actually injected into the
        candidate chat (chatgpt_send.sh reported composerLen=0 AND
        did not hit send_disabled/banner). Note: this is a process
        outcome, NOT ChatGPT-side receipt — that's the readback step.
      - readback_event_id: the EVENT_ID that appears in the latest
        assistant reply, or None if no readback within the wait window.
      - readback_attempts: how many snapshot polls were made.
      - error: human-readable error string if anything failed; None
        on success.

    `readback_wait_seconds * readback_attempts` is the total wait. The
    default (5s * 6 = 30s) covers ChatGPT's typical "思考了 1-30s"
    response time without blocking the scanner cycle forever.
    """
    if not _validate_challenge_payload(payload):
        return {"sent_ok": False, "readback_event_id": None,
                "readback_attempts": 0,
                "error": "invalid challenge payload"}
    if not validate_session_address(candidate_addr):
        return {"sent_ok": False, "readback_event_id": None,
                "readback_attempts": 0,
                "error": f"invalid candidate_addr: {candidate_addr!r}"}

    # Jack 2026-10-16 22:55 — auto-enable ChatGPT composer "思考"
    # (Reason) toggle before every send. Without this, the free-tier
    # model answers with shallow defaults; complex technical
    # questions get back shallow verdicts. Idempotent + fail-soft:
    # if the toggle isn't present (non-ChatGPT page, or bsk down),
    # we log a warn and proceed.
    try:
        toggle_result = enable_thinking_mode(bsk_session=bsk_session)
        if not toggle_result.get("found"):
            print(
                f"[warn] enable_thinking_mode: toggle not found on "
                f"session={bsk_session}; proceeding without reasoning "
                f"boost ({toggle_result.get('error') or 'unknown'})",
                file=sys.stderr,
            )
        elif not toggle_result.get("alreadyOn"):
            print(
                f"[dispatch] thinking-mode enabled: "
                f"btn='{toggle_result.get('btnText','')[:20]}' "
                f"before→pressed; after→{toggle_result.get('after','?')}",
                file=sys.stderr,
            )
    except Exception as exc:
        # enable_thinking_mode is itself fail-soft; this belt-and-
        # braces guards against a bug in the helper breaking dispatch.
        print(
            f"[warn] enable_thinking_mode raised {exc!r}; "
            f"proceeding without reasoning boost",
            file=sys.stderr,
        )

    push_payload_path.parent.mkdir(parents=True, exist_ok=True)
    push_payload_path.write_text(payload)

    cmd = [
        str(inject_script),
        "--session", bsk_session,
        "--file", str(push_payload_path),
        "--url", candidate_addr,
        "--begin", "[NOVELUNI_CHALLENGE]",
        "--end", "[/NOVELUNI_CHALLENGE]",
        "--send",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    sent_ok = proc.returncode == 0 and "sent" in proc.stdout
    if not sent_ok:
        return {"sent_ok": False, "readback_event_id": None,
                "readback_attempts": 0,
                "error": f"chatgpt_send.sh rc={proc.returncode}: {proc.stderr.strip() or proc.stdout.strip()[:200]}"}

    # Readback loop: poll the candidate chat for an assistant message
    # containing the challenge EVENT_ID.
    challenge_eid_match = re.search(r"EVENT_ID:\s*(\S+)", payload)
    if not challenge_eid_match:
        return {"sent_ok": True, "readback_event_id": None,
                "readback_attempts": 0,
                "error": "no EVENT_ID in payload"}
    challenge_eid = challenge_eid_match.group(1)

    for attempt in range(1, readback_attempts + 1):
        time.sleep(readback_wait_seconds)
        try:
            out = subprocess.run(
                ["bsk", "evaluate", "--session", bsk_session,
                 "--json", "--quiet",
                 "(() => { const asst = document.querySelectorAll("
                 "'[data-message-author-role=assistant]'); "
                 "if (!asst.length) return null; "
                 "return asst[asst.length-1].innerText.slice(0, 2000); })()"],
                capture_output=True, text=True, check=False,
            )
        except FileNotFoundError:
            return {"sent_ok": True, "readback_event_id": None,
                    "readback_attempts": attempt,
                    "error": "bsk CLI not on PATH"}
        if out.returncode != 0 or not out.stdout.strip():
            continue
        # bsk evaluate wraps the JS return in {"value": "..."}
        text = out.stdout
        # Strip the JSON envelope
        m = re.search(r'"value"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
        if m:
            # crude unescape (the bsk wrapper double-escapes)
            try:
                inner = m.group(1).encode().decode("unicode_escape")
            except Exception:
                inner = m.group(1)
            if challenge_eid in inner:
                return {"sent_ok": True, "readback_event_id": challenge_eid,
                        "readback_attempts": attempt, "error": None}
    return {"sent_ok": True, "readback_event_id": None,
            "readback_attempts": readback_attempts,
            "error": f"no readback after {readback_attempts} polls"}


def post_registry_update(issue_number: int, payload: str,
                        gh_repo: str = "jacjackai/novelUni") -> dict:
    """Post a [NOVELUNI_REGISTRY_UPDATE] block as Issue #3 comment.

    Returns {"ok": bool, "comment_id": int | None, "error": str | None}.
    """
    if "[NOVELUNI_REGISTRY_UPDATE]" not in payload:
        return {"ok": False, "comment_id": None,
                "error": "payload missing [NOVELUNI_REGISTRY_UPDATE] delimiters"}
    tmp = Path("/tmp") / f"registry-update-{issue_number}-{int(time.time())}.md"
    tmp.write_text(payload)
    proc = subprocess.run(
        ["gh", "issue", "comment", str(issue_number),
         "--repo", gh_repo, "-F", str(tmp)],
        capture_output=True, text=True, check=False,
    )
    tmp.unlink(missing_ok=True)
    if proc.returncode != 0:
        return {"ok": False, "comment_id": None,
                "error": f"gh issue comment rc={proc.returncode}: {proc.stderr.strip()[:200]}"}
    # gh prints the comment URL to stdout; the comment ID is the last
    # path segment of the URL.
    m = re.search(r"#issuecomment-(\d+)", proc.stdout)
    cid = int(m.group(1)) if m else None
    return {"ok": True, "comment_id": cid, "error": None}


# --- P0-E: auto-rediscovery -> Issue #3 [NOVELUNI_SESSION_CANDIDATE] --------

# --- Cross-session verdict catcher (DSH chat-handoff) -------------------

def capture_recent_verdicts(
    *,
    repo: str,
    state: dict,
    state_path: Path,
    registry_issue: int,
    pr_number: int = 5,
    poll_comments_per_source: int | None = 80,
    inbox_path: Path | None = None,
) -> list[dict]:
    """Poll Issue #4 / Issue #3 / PR #5 for comments, capture the
    ones that look like verdicts to the local inbox.

    Strictly idempotent: `record_verdict` short-circuits on
    duplicate `gh_comment_id`. We persist the highest consumed
    `inbox_seq` into `state["verdict_inbox_seq"]` so a restart never
    replays the same verdict — and so a future DSH session can
    decide whether to fetch the inbox in full or just the delta
    from the last seq it has seen.

    Returns the list of newly-captured entries.
    """
    if inbox_path is None:
        inbox_path = Path.home() / ".dsh" / "state" / "nue-verdict-inbox.jsonl"
    sources: list[tuple[str, int]] = [
        ("issue", registry_issue),  # registry issue
        ("issue", 4),                # coordination inbox
    ]
    if pr_number:
        sources.append(("pr", pr_number))  # historical coordination PR

    pool_failures: list[dict] = []
    task_issue_numbers: set[int] = set()
    # Full history is read for active task-pool cards and their linked PRs.
    # Static coordination sources retain the bounded recent-window behavior.
    complete_history_sources: set[tuple[str, int]] = set()
    try:
        task_issues = _list_open_task_pool_issues(repo)
    except Exception as exc:
        pool_failures.append({
            "source": "task-pool-issues",
            "error": f"{type(exc).__name__}: {exc}",
        })
        # Keep the existing health-regex interface consumed by Qoder.
        _safe_print(
            f"[inbox] gh api for issues#0 raised {exc!r}; skipping this source",
            file=sys.stderr,
        )
        task_issues = []
    for task_issue in task_issues:
        number = task_issue["number"]
        task_issue_numbers.add(number)
        sources.append(("issue", number))
        complete_history_sources.add(("issue", number))
        for linked_pr in _extract_linked_pr_numbers(task_issue.get("body", ""), repo):
            sources.append(("pr", linked_pr))
            complete_history_sources.add(("pr", linked_pr))
    last_high = state.get("verdict_inbox_seq") or 0
    new_high = 0
    captured: list[dict] = []
    source_failures: list[dict] = list(pool_failures)

    visited_sources: set[tuple[str, int]] = set()
    for kind, number in sources:
        source_key = (kind, number)
        if source_key in visited_sources:
            continue
        visited_sources.add(source_key)
        try:
            source_limit = (
                None if source_key in complete_history_sources
                else poll_comments_per_source
            )
            comments = _list_recent_comments(repo, kind, number, limit=source_limit)
        except Exception as exc:
            # CAPTURE-P0: the stderr wording below is an INTERFACE, not
            # cosmetic. Qoder's poller derives `all_sources_ok` with
            #   re.findall(r"\[inbox\] gh api for (\w+)#(\d+) raised", ...)
            # so this line is the only thing that turns the health bit red
            # when a source cannot be read. Do not reword it. The source is
            # also recorded structurally so a caller never has to parse text.
            source_failures.append({
                "source": f"{kind}#{number}",
                "error": f"{type(exc).__name__}: {exc}",
            })
            _safe_print(
                f"[inbox] gh api for {kind}#{number} raised {exc!r}; "
                f"skipping this source",
                file=sys.stderr,
            )
            continue
        if kind == "issue" and number in task_issue_numbers:
            for comment in comments:
                for linked_pr in _extract_linked_pr_numbers(
                    comment.get("body") or "", repo
                ):
                    if ("pr", linked_pr) not in visited_sources:
                        sources.append(("pr", linked_pr))
                        complete_history_sources.add(("pr", linked_pr))
        for c in comments:
            cid = c.get("id")
            body = c.get("body") or ""
            created_at = c.get("created_at") or ""
            if not cid:
                continue
            if not verdict_inbox.looks_like_verdict(body):
                continue
            head = body.strip().splitlines()[0] if body.strip() else ""
            entry = verdict_inbox.record_verdict(
                inbox_path=inbox_path,
                source_issue=number,
                source_repo=repo,
                comment_id=cid,
                created_at=created_at,
                head=head,
                body_excerpt=body,
            )
            if entry is None:
                continue
            captured.append(entry)
            new_high = max(new_high, entry["inbox_seq"])
            _safe_print(
                f"[inbox] + seq={entry['inbox_seq']} "
                f"{kind}#{number} comment {cid} '{head[:60]}…'",
                file=sys.stderr,
            )

    # Health: `read_ok` is False whenever any source failed to read/parse.
    # This is persisted even when the cursor does not move, so a green
    # "no new verdicts" can never be produced by a blind source.
    read_ok = not source_failures
    previous_ok = state.get("verdict_inbox_read_ok")
    state["verdict_inbox_read_ok"] = read_ok
    if source_failures:
        state["verdict_inbox_source_failures"] = source_failures
    else:
        state.pop("verdict_inbox_source_failures", None)

    # Cursor: advance ONLY on captured entries. A failed source yields no
    # entries, so the cursor stays where it was and the next cycle re-reads
    # the same window — a failed read must never consume an event.
    cursor_moved = new_high > last_high
    if cursor_moved:
        state["verdict_inbox_seq"] = new_high

    # Persist when something changed that a reader must see: the cursor, a
    # source failure, or a health transition. A healthy no-op cycle does not
    # rewrite the state file (keeps the audit trail signal-rich instead of
    # one mtime change per poll).
    if cursor_moved or source_failures or previous_ok is not read_ok:
        state["verdict_inbox_read_checked_at"] = time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        save_state(state_path, state)
    return captured


def _active_address_from_registry(
    repo: str, registry_issue: int,
) -> str | None:
    """Read Issue #3 registry body and return the SESSION_ADDRESS of
    the current CHATGPT_PLANNER ACTIVE row (if any). None when no row
    is ACTIVE (zero, multiple, or fetch error).

    P0-E item 4 helper: used by run_discovery_phase to skip URLs that
    would just re-emit as a duplicate candidate comment for the
    ACTIVE planner.
    """
    try:
        body = fetch_issue_body(repo, registry_issue)
    except Exception:
        return None
    if not body:
        return None
    try:
        n = count_active_chatgpt_planner_rows(body)
    except Exception:
        return None
    if n != 1:
        return None
    try:
        active = find_active_chatgpt_planner(body)
    except Exception:
        return None
    if not active:
        return None
    return (active.get("session_address") or "").strip() or None


class InboxReadError(RuntimeError):
    r"""A source read or parse failed.

    CAPTURE-P0 (planner verdict 6248624592 §3, evidence 6248892866): this
    class exists so that a failed read can never be confused with a
    successful read that found nothing. Callers must treat it as a
    failure — not as `[]`. Qoder's poller derives `all_sources_ok` from
    the scanner's stderr regex
    `\[inbox\] gh api for (\\w+)#(\\d+) raised`, which only fires when
    this exception escapes, so raising is load-bearing for the health bit.
    """


def _parse_gh_json(stdout: str) -> list[dict]:
    """Parse `gh api --paginate` stdout into a list of comment dicts.

    Primary path is `json.loads(stdout)` (planner verdict 6248624592 §3).
    Measured 2026-10-18 against the live Issue #4 endpoint: modern `gh`
    merges every page into ONE valid JSON array — 741,560 bytes / 148
    comments — so the direct parse is correct for the real CLI, not just
    in theory.

    Fallback (only reached when the direct parse fails) is a
    *string-aware* sequential decoder for the legacy concatenated form
    `[...][...]`. The previous implementation bracket-counted characters
    with no awareness of string literals, so a `[` or `]` inside a comment
    body broke it: on live Issue #4 it truncated 741,560 bytes to 612,293
    at a shell snippet ending in `scanner-wrapper]`, and that
    JSONDecodeError was then swallowed into `[]` — 148 comments silently
    became 0 while `all_sources_ok` stayed green.

    Empty stdout with rc=0 is a failure, not "0 comments": a genuinely
    empty issue renders `[]`, never nothing, so nothing cannot be
    distinguished from a broken read and must fail closed.
    """
    text = stdout or ""
    if not text.strip():
        raise InboxReadError("empty stdout from gh api (expected a JSON array)")
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as direct_err:
        docs = _decode_json_documents(text)
        if not docs:
            raise InboxReadError(
                f"gh api stdout is not parseable JSON: {direct_err}"
            ) from direct_err
        return docs
    if not isinstance(doc, list):
        raise InboxReadError(
            f"gh api stdout parsed to {type(doc).__name__}, expected a JSON array"
        )
    if any(not isinstance(item, dict) for item in doc):
        raise InboxReadError("gh api JSON array contains a non-object item")
    return doc


def _decode_json_documents(text: str) -> list[dict]:
    """Decode one-or-more concatenated JSON values without bracket slicing.

    `json.JSONDecoder.raw_decode` consumes exactly one complete value and
    reports where it stopped, so string literals (brackets, escaped
    quotes, backslashes) can never be misread as structure.
    """
    decoder = json.JSONDecoder()
    items: list[dict] = []
    i, n = 0, len(text)
    while i < n:
        while i < n and text[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        try:
            value, i = decoder.raw_decode(text, i)
        except json.JSONDecodeError:
            # A malformed or truncated document anywhere in the stream
            # invalidates the whole read: fail closed rather than silently
            # keeping a prefix (that is how the P0 blind spot happened).
            return []
        if isinstance(value, list):
            if any(not isinstance(v, dict) for v in value):
                return []
            items.extend(value)
        else:
            return []
    return items


def _extract_json_array(text: str) -> str:
    """DEPRECATED — kept only for callers that still want JSON *text*.

    The old bracket-matching implementation is deliberately gone: it was
    string-blind and silently truncated real payloads (see
    `_parse_gh_json`). This shim now round-trips through the string-aware
    parser and raises `InboxReadError` when the text cannot be read, so a
    caller can no longer receive a plausible-looking `"[]"` for a broken
    read. New code should call `_parse_gh_json`.
    """
    return json.dumps(_parse_gh_json(text), ensure_ascii=False)


def _list_recent_comments(
    repo: str, kind: str, number: int, *, limit: int | None = 80,
) -> list[dict]:
    """gh API wrapper — list the most recent N comments on either
    an issue or a PR. Returns a list of normalized dicts with
    `id`/`body`/`created_at`/`user.login`. Issues and PRs share the
    same `repos/<owner>/<repo>/issues/<N>/comments` endpoint, so we
    don't need to branch on `kind`.

    Raises `InboxReadError` (or RuntimeError for a failed `gh` process)
    when the source cannot be read or parsed. It NEVER returns `[]` to
    represent a failure — an empty list means "the source read fine and
    genuinely holds no comments in the window". That distinction is the
    CAPTURE-P0 requirement and is asserted by tests.
    """
    if kind not in ("issue", "pr"):
        raise ValueError(f"unknown source kind {kind!r}")
    endpoint = f"repos/{repo}/issues/{number}/comments"
    try:
        out = subprocess.run(
            ["gh", "api", endpoint, "--paginate"],
            capture_output=True, text=True, check=False,
            timeout=30.0,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"gh api failed: {exc!r}") from exc
    if out.returncode != 0:
        raise RuntimeError(
            f"gh api rc={out.returncode}: "
            f"stderr={out.stderr.strip()[:200]}"
        )
    parsed = _parse_gh_json(out.stdout)
    if limit is None:
        return parsed
    if limit < 0:
        raise ValueError("limit must be non-negative or None")
    return parsed[-limit:] if limit else []


def build_auto_candidate_block(candidate: dict, *,
                               role: str = "CHATGPT_PLANNER",
                               sender_role: str | None = None,
                               event_id: str | None = None) -> str:
    """Render an auto-discovered ChatGPT tab into a candidate-comment
    block, identical in shape to the one a human would post.

    REWORK P0-E: the scanner is the "user submitting a candidate" in
    the registry's eyes — same block, same role, same source flow. We
    tag the EVENT_ID with the discriminator `BSK-AUTO-` so audit logs
    can tell apart human submissions from automated ones without a
    schema change.
    """
    if not is_chatgpt_conversation_url(candidate.get("url")):
        raise ValueError("candidate.url is not a valid chatgpt "
                         "conversation URL")
    # Stable EVENT_ID: numeric? Use origin of candidate source.
    if event_id is None:
        ts = candidate.get("discovered_at") or time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        event_id = (
            f"NUC-COORD-002-BSK-AUTO-{int(time.time())}"
            f"-{abs(hash(candidate['url'])) % 10000:04d}"
        )
    sender = sender_role or "DSH_EXECUTOR_AUTO"
    return (
        f"[NOVELUNI_SESSION_CANDIDATE]\n"
        f"ROLE: {role}\n"
        f"SESSION_ADDRESS: {candidate['url']}\n"
        f"SESSION_ID: UNKNOWN\n"
        f"SOURCE: bsk-auto-rediscovery\n"
        f"DISCOVERED_AT: {candidate.get('discovered_at', '')}\n"
        f"BSK_TAB_ID: {candidate.get('tab_id', '')}\n"
        f"BSK_WINDOW_ID: {candidate.get('window_id', '')}\n"
        f"[/NOVELUNI_SESSION_CANDIDATE]\n"
        f"\n"
        f"# Auto-discovered ChatGPT candidate (P0-E)\n"
        f"This candidate was identified by the DSH scanner running\n"
        f"`bsk_session_discovery.discover_chatgpt_candidates` against\n"
        f"the configured Chrome instance. The block above is identical\n"
        f"in shape to a human-submitted candidate so the existing\n"
        f"challenge / readback / promotion pipeline takes over\n"
        f"uniformly.\n"
    )


def post_candidate_block(issue_number: int, block: str,
                         gh_repo: str = "jacjackai/novelUni") -> dict:
    """Post a `[NOVELUNI_SESSION_CANDIDATE]` block as a regular
    Issue #3 comment (NOT as a registry update). Identical mechanics
    to `post_registry_update` but uses a different temp-file naming
    convention so audit logs can separate the two streams."""
    if "[NOVELUNI_SESSION_CANDIDATE]" not in block:
        return {"ok": False, "comment_id": None,
                "error": "block missing [NOVELUNI_SESSION_CANDIDATE] "
                         "delimiters"}
    tmp = Path("/tmp") / f"auto-candidate-{issue_number}-{int(time.time())}.md"
    tmp.write_text(block)
    proc = subprocess.run(
        ["gh", "issue", "comment", str(issue_number),
         "--repo", gh_repo, "-F", str(tmp)],
        capture_output=True, text=True, check=False,
    )
    tmp.unlink(missing_ok=True)
    if proc.returncode != 0:
        return {"ok": False, "comment_id": None,
                "error": f"gh issue comment rc={proc.returncode}: "
                         f"{proc.stderr.strip()[:200]}"}
    m = re.search(r"#issuecomment-(\d+)", proc.stdout)
    cid = int(m.group(1)) if m else None
    return {"ok": True, "comment_id": cid, "error": None}


def run_discovery_phase(
    *, args, state, state_path: Path,
) -> list[dict]:
    """P0-E: enumerate chatgpt.com/c/<UUID> tabs on the configured
    Chrome instance, de-dup against state, post each as a candidate
    comment to Issue #3, and persist the discovery timestamp. Returns
    the list of newly auto-registered candidates.

    Failures at any step are logged via `_safe_print` and returned as
    an empty list — discovery is best-effort and never breaks the
    main dispatch loop. The next cycle re-tries.
    """
    if not args.bsk_browser_instance:
        return []
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    interval = max(args.discovery_interval_seconds, 1)
    last = state.get("last_discovery_at")
    if last:
        try:
            from datetime import datetime
            ts = last.replace("Z", "+00:00")
            elapsed = time.time() - datetime.fromisoformat(ts).timestamp()
            if elapsed < interval:
                _safe_print(
                    f"[discovery] skipped (last_discovery_at={last}; "
                    f"interval={interval}s; elapsed={int(elapsed)}s)",
                    file=sys.stderr,
                )
                return []
        except Exception:
            pass  # last_discovery_at parse failed -> run a fresh discovery

    _safe_print(
        f"[discovery] enumerating user tabs on browser="
        f"{args.bsk_browser_instance} (scope=user)",
        file=sys.stderr,
    )
    try:
        candidates = discover_chatgpt_candidates(
            bsk_browser_instance=args.bsk_browser_instance,
            scope="user",
        )
    except subprocess.CalledProcessError as exc:
        _safe_print(
            f"[discovery] bsk tab list failed: rc={exc.returncode} "
            f"stderr={exc.stderr.strip()[:200]!r} "
            f"(fail-closed: no candidates this cycle)",
            file=sys.stderr,
        )
        state["last_discovery_at"] = now_iso
        save_state(state_path, state)
        return []
    except subprocess.TimeoutExpired:
        _safe_print(
            f"[discovery] bsk tab list timed out after "
            f"{args.discovery_interval_seconds}s (fail-closed)",
            file=sys.stderr,
        )
        state["last_discovery_at"] = now_iso
        save_state(state_path, state)
        return []
    except Exception as exc:
        _safe_print(
            f"[discovery] unexpected error: {exc!r} (fail-closed)",
            file=sys.stderr,
        )
        state["last_discovery_at"] = now_iso
        save_state(state_path, state)
        return []

    fresh = filter_new_candidates(candidates, state)

    # P0-E item 4 (ChatGPT verdict 6216623576, 2026-10-16): the
    # current parser URL filter catches every chatgpt.com/c/<UUID>, but
    # multiple ChatGPT tabs may be open at once (e.g. the active
    # planner AND stale archived chats). Re-posting the SAME URL again
    # a later cycle creates noise; re-posting a URL already known to
    # be ACTIVE never succeeds and just clutters Issue #3. Drop any
    # URL that matches the registry's current ACTIVE row before the
    # auto-register loop.
    active_url = _active_address_from_registry(
        repo=args.repo, registry_issue=args.registry_issue)
    if active_url:
        before = len(fresh)
        fresh = [c for c in fresh if c["url"] != active_url]
        dropped = before - len(fresh)
        if dropped:
            _safe_print(
                f"[discovery] dropped {dropped} candidate(s) matching "
                f"the registry ACTIVE address; not re-posting.",
                file=sys.stderr,
            )
    if not fresh:
        _safe_print(
            f"[discovery] {len(candidates)} candidate(s) on browser; "
            f"0 new (all already discovered or SUPERSEDED)",
            file=sys.stderr,
        )
        state["last_discovery_at"] = now_iso
        save_state(state_path, state)
        return []

    _safe_print(
        f"[discovery] {len(fresh)} NEW candidate(s) on browser; "
        f"auto-registering to Issue #{args.registry_issue}",
        file=sys.stderr,
    )
    # P0 Blocker 1 (ChatGPT verdict 6217190023, 2026-10-16): dry-run
    # MUST NOT touch GitHub. Wrap the auto-post in the dispatch gate
    # so only `--dispatch live` actually issues the gh issue comment.
    # In dry-run we just write a `.would-post.md` file alongside the
    # existing nudge dir so the operator can inspect exactly what would
    # have gone to Issue #3 without polluting the comment timeline.
    if args.dispatch == "dry-run":
        _safe_print(
            f"[discovery] dry-run active — NOT posting to "
            f"Issue #{args.registry_issue}; would have registered "
            f"{len(fresh)} candidate(s).",
            file=sys.stderr,
        )
        if args.nudge_dir:
            preview_dir = Path(args.nudge_dir)
            preview_dir.mkdir(parents=True, exist_ok=True)
        for cand in fresh:
            block = build_auto_candidate_block(cand)
            if args.nudge_dir:
                preview_path = preview_dir / (
                    f"would-post-{cand['url'].rsplit('/', 1)[-1]}.md"
                )
                preview_path.write_text(block, encoding="utf-8")
                _safe_print(
                    f"[discovery]   ~ {cand['url'][:60]}… "
                    f"-> preview {preview_path}",
                    file=sys.stderr,
                )
        # A preview is not a durable handoff or registry submission.
        # Do not mark candidates seen: a later enabled run must be able
        # to register the same candidate after review.
        state["last_discovery_at"] = now_iso
        save_state(state_path, state)
        return []
    if args.dispatch == "off":
        _safe_print(
            f"[discovery] dispatch=off — NOT posting to "
            f"Issue #{args.registry_issue}.",
            file=sys.stderr,
        )
        # Observation-only means no candidate consumption either.
        # Leave discovered_candidate_urls unchanged so a later enabled
        # run can still submit these candidates.
        state["last_discovery_at"] = now_iso
        save_state(state_path, state)
        return []

    # P0 Blocker 2 (ChatGPT verdict 6217190023, 2026-10-16): only
    # mark_seen AFTER a successful post. Failed posts must retry on
    # the next cycle. We segregate into "posted" (eligible for mark)
    # vs "failed" (must retry).
    posted: list[dict] = []
    failed: list[dict] = []
    for cand in fresh:
        block = build_auto_candidate_block(cand)
        result = post_candidate_block(args.registry_issue, block,
                                       gh_repo=args.repo)
        if result["ok"] and result["comment_id"]:
            cand_with_id = {**cand, "auto_comment_id": result["comment_id"]}
            posted.append(cand_with_id)
            _safe_print(
                f"[discovery]   + {cand['url'][:60]}… "
                f"-> issue#{args.registry_issue} comment "
                f"{result['comment_id']}",
                file=sys.stderr,
            )
        else:
            # Record the candidate URL in state.last_failed_post_urls
            # (with timestamp) so it can be inspected / retried later
            # without losing audit. Don't dedupe via discovered_*.
            failed.append({**cand, "post_error": result.get("error")})
            _safe_print(
                f"[discovery]   ! {cand['url'][:60]}… "
                f"-> post failed: {result.get('error')}; will retry next cycle",
                file=sys.stderr,
            )

    if posted:
        mark_candidates_seen(state, posted)
    if failed:
        existing = state.setdefault("last_failed_post_urls", [])
        for c in failed:
            existing.append({
                "url": c["url"],
                "tab_id": c.get("tab_id"),
                "ts": now_iso,
                "error": c.get("post_error"),
            })
        # Keep the failed list bounded.
        state["last_failed_post_urls"] = existing[-50:]
    state["last_discovery_at"] = now_iso
    save_state(state_path, state)
    return posted


# --- D3c: scanner integration with Issue #3 candidate discovery ---

def find_candidates_in_registry_comments(
    registry_comments: list[dict],
    processed_candidate_comment_ids: set[int] | list[int],
    *,
    authorized_author_logins: list[str] | tuple[str, ...] = ("jacjackai",),
    allowed_roles: list[str] | tuple[str, ...] = (
        "CHATGPT_PLANNER",
    ),
) -> list[dict]:
    """From an Issue #3 comments listing, extract valid candidate submissions.

    A comment is treated as a candidate only if:
    - its id has NOT been processed already (idempotency)
    - its comment author is in `authorized_author_logins` (default: jacjackai)
    - its body contains a `[NOVELUNI_SESSION_CANDIDATE]` block
    - the block's `ROLE` is in `allowed_roles`
    - the block's `SESSION_ADDRESS` validates against the conservative
      ChatGPT planner URL pattern

    Returns a list of dicts, each:
      {
        "comment_id": int,
        "candidate_event_key": str,
        "session_address": str,
        "role": str,
        "session_id": str,
        "raw_fields": dict,
        "author_login": str,
      }
    """
    seen = set(processed_candidate_comment_ids)
    allowed_authors = set(authorized_author_logins)
    allowed_role_set = set(allowed_roles)
    candidates: list[dict] = []
    for c in registry_comments:
        cid = c.get("id")
        if cid is None or cid in seen:
            continue
        # ChatGPT protocol item 14: comment author must be the authorized
        # GitHub account. Reject anything not on the whitelist BEFORE we
        # parse the block — defense against prompt-injected candidates
        # from a compromised / non-jacjackai account.
        author = c.get("user") or ""
        if author not in allowed_authors:
            continue
        fields = parse_candidate_comment(c.get("body", ""))
        if not fields:
            continue
        role = fields.get("ROLE", "")
        if role not in allowed_role_set:
            # Wrong role — skip (a CHATGPT_PLANNER candidate accidentally
            # submitted for DSH_EXECUTOR would never be promoted here).
            continue
        addr = fields.get("SESSION_ADDRESS", "")
        if not validate_session_address(addr):
            continue
        try:
            key = derive_candidate_event_key(cid)
        except ValueError:
            continue
        candidates.append({
            "comment_id": cid,
            "candidate_event_key": key,
            "session_address": addr,
            "role": role,
            "session_id": fields.get("SESSION_ID", ""),
            "raw_fields": fields,
            "author_login": author,
        })
    return candidates


EVENT_SCAN_FAILURES_KEY = "event_scan_source_failures"
EVENT_SCAN_READ_OK_KEY = "event_scan_read_ok"


def _event_scan_failure(state: dict, failures: list[dict], *,
                        source: str, exc: BaseException) -> None:
    """Record an EVENT-channel read failure and announce it out loud.

    Why this exists (independent reviewer R-1, 2026-10-18): `scan_once`
    caught a failed `list_issue_comments` and printed only
    `[warn] could not list comments for issue #N: ...` — which no health
    regex matches. Measured consequence: Qoder's poller stayed green
    (`all_sources_ok=true`) while a source was unreadable, and because
    the issue-BODY path shares the same cycle, the cycle still returned
    events, so it also *looked* productive. Same failure shape as
    CAPTURE-P0 (failure disguised as quiet), sibling channel.

    The fix is visibility, not a cursor change:
      * the failure goes into `state[EVENT_SCAN_FAILURES_KEY]` so DSH can
        see which sources were skipped; and
      * it is announced on the SAME stderr line family the verdict-inbox
        channel already uses — `[inbox] gh api for {kind}#{n} raised ...`
        — so Qoder's existing regex (`\\[inbox\\] gh api for (\\w+)#(\\d+)
        raised`) covers the event channel with ZERO change on their side
        (the option they offered to implement themselves).

    Deliberately NOT gated: `cursor_updated_at`. That stamp is a
    liveness heartbeat whose per-cycle advance was an explicit earlier
    requirement (planner 6236282496 flagged the poller as UNVERIFIED
    without it); it is not a consume cursor. Event-channel failures do
    not consume an event either: `processed_comment_ids` only grows for
    comments actually processed, so a skipped source is re-read whole on
    the next cycle. Pinned by
    `test_event_channel_failure_does_not_consume_events`.
    """
    failures.append({
        "source": source,
        "channel": "events",
        "error": f"{type(exc).__name__}: {exc}",
    })
    _safe_print(
        f"[inbox] gh api for {source} raised {exc!r}; skipping this source",
        file=sys.stderr,
    )


def _finalize_event_scan_health(state: dict, failures: list[dict]) -> None:
    """Persist the event-channel health bit for this cycle.

    `read_ok` is True only when EVERY source in the cycle was readable.
    A healthy cycle drops the failure list entirely so a stale list can
    never keep the bit red (or green) after recovery.
    """
    if failures:
        state[EVENT_SCAN_FAILURES_KEY] = failures
        state[EVENT_SCAN_READ_OK_KEY] = False
    else:
        state.pop(EVENT_SCAN_FAILURES_KEY, None)
        state[EVENT_SCAN_READ_OK_KEY] = True
    state["event_scan_read_checked_at"] = time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def scan_once_with_registry(
    repo: str,
    role: str,
    state: dict,
    *,
    registry_issue: int = 3,
) -> list[dict]:
    """Wrap scan_once and additionally scan Issue #3 for candidates.

    Existing Issue + comment scanning is preserved. New candidates are
    surfaced alongside task events; the dispatch loop decides what to
    do with each (task content for [NOVELUNI_GITHUB_EVENT], challenge
    for [NOVELUNI_SESSION_CANDIDATE]).
    """
    events = scan_once(repo, role, state)
    try:
        registry_comments = list_issue_comments(repo, registry_issue)
    except Exception as exc:
        _safe_print(f"[warn] could not list registry issue #{registry_issue}: {exc}",
              file=sys.stderr)
        # R-1: a registry read failure is an EVENT-channel source failure
        # too; merge it with whatever scan_once already recorded so the
        # health bit cannot stay green because only one of the two read
        # paths complained.
        failures = list(state.get(EVENT_SCAN_FAILURES_KEY) or [])
        _event_scan_failure(state, failures,
                            source=f"registry#{registry_issue}", exc=exc)
        _finalize_event_scan_health(state, failures)
        return events

    seen_candidate_ids = set(state.get("processed_candidate_comment_ids", []))
    candidates = find_candidates_in_registry_comments(
        registry_comments, seen_candidate_ids,
    )
    seen_candidate_eids = set(state.get("processed_candidate_event_ids", []))
    for cand in candidates:
        if cand["candidate_event_key"] in seen_candidate_eids:
            continue
        events.append({
            "source": f"registry#{registry_issue}/comment/{cand['comment_id']}",
            "comment_id": cand["comment_id"],
            "event_id": cand["candidate_event_key"],
            "fields": {
                "TASK_ID": "NUC-COORD-002",
                "EVENT_ID": cand["candidate_event_key"],
                "RECIPIENT_ROLE": "DSH_EXECUTOR",
                "EVENT": "CANDIDATE_DISCOVERED",
                "STATUS": "CANDIDATE",
                "ROLE": cand["role"],
                "SESSION_ADDRESS": cand["session_address"],
                "SESSION_ID": cand["session_id"],
                "__kind": "candidate",
            },
        })
    return events


def mark_candidate_processed(state: dict, path: Path, candidate: dict) -> None:
    """Mark a candidate as processed (id + event_key)."""
    cid = candidate["comment_id"]
    eid = candidate["candidate_event_key"]
    if cid is not None:
        state.setdefault("processed_candidate_comment_ids", []).append(cid)
    if eid:
        state.setdefault("processed_candidate_event_ids", []).append(eid)
    state["cursor_updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                time.gmtime())
    save_state(path, state)


def list_open_issues(repo: str) -> list[dict]:
    """Return all open GitHub issues via paginated REST; never cap at 200.

    GitHub's /issues endpoint also returns pull requests; those are excluded
    here. Read, parse, or shape errors raise rather than becoming an empty pool.
    """
    endpoint = f"repos/{repo}/issues?state=open&per_page=100"
    out = run_gh(["api", "--paginate", endpoint], endpoint_repo=True)
    records = _parse_gh_json(out)
    if not isinstance(records, list):
        raise InboxReadError("open-issues endpoint did not return a JSON array")
    issues: list[dict] = []
    for item in records:
        if not isinstance(item, dict):
            raise InboxReadError("open-issues response contained a non-object item")
        if item.get("pull_request"):
            continue
        if not isinstance(item.get("number"), int):
            raise InboxReadError("open-issues response item has no numeric issue number")
        if not isinstance(item.get("body"), (str, type(None))):
            raise InboxReadError(f"issue #{item['number']} has an invalid body field")
        issues.append(item)
    return issues


def _extract_linked_pr_numbers(text: str | None, repo: str) -> list[int]:
    """Extract same-repository PR references, not negative diagnostic mentions."""
    value = text or ""
    found: list[int] = []
    patterns = (
        (rf"https?://github\.com/{re.escape(repo)}/pull/(\d+)\b", True),
        (r"\bPR\s*#\s*(\d+)\b", False),
        (r"\bPull\s+Request\s*#\s*(\d+)\b", False),
    )
    negative_reference = re.compile(
        r"\b(?:404(?:\s+not\s+found)?|not\s+found|does\s+not\s+exist|"
        r"doesn't\s+exist|nonexistent|deleted|invalid|no\s+such)\b",
        flags=re.IGNORECASE,
    )

    for pattern, is_url in patterns:
        for match in re.finditer(pattern, value, flags=re.IGNORECASE):
            number = int(match.group(1))
            if number <= 0 or number in found:
                continue
            if not is_url:
                # A task report can mention a broken PR reference while explaining
                # a 404. Do not recursively turn that diagnostic into a new source.
                left_candidates = [
                    value.rfind(char, 0, match.start())
                    for char in ".!?;\n"
                ]
                left = max(left_candidates, default=-1) + 1
                right_candidates = [
                    pos for char in ".!?;\n"
                    if (pos := value.find(char, match.end())) >= 0
                ]
                right = min(right_candidates, default=len(value))
                if negative_reference.search(value[left:right]):
                    continue
            found.append(number)
    return found

def _list_open_task_pool_issues(repo: str) -> list[dict]:
    """Discover open task-pool issues with pagination and strict validation."""
    endpoint = f"repos/{repo}/issues?state=open&labels=task-pool&per_page=100"
    out = run_gh(["api", "--paginate", endpoint], endpoint_repo=True)
    records = _parse_gh_json(out)
    if not isinstance(records, list):
        raise InboxReadError("task-pool endpoint did not return a JSON array")
    issues: list[dict] = []
    for item in records:
        if not isinstance(item, dict):
            raise InboxReadError("task-pool response contained a non-object item")
        if item.get("pull_request"):
            continue
        number = item.get("number")
        if not isinstance(number, int):
            raise InboxReadError("task-pool response item has no numeric issue number")
        labels = item.get("labels")
        if not isinstance(labels, list):
            raise InboxReadError(f"issue #{number} is missing the labels array")
        if not any(
            isinstance(label, dict) and label.get("name") == "task-pool"
            for label in labels
        ):
            continue
        body = item.get("body")
        if not isinstance(body, (str, type(None))):
            raise InboxReadError(f"issue #{number} has an invalid body field")
        issues.append({"number": number, "body": body or ""})
    return issues

def fetch_issue_body(repo: str, issue_number: int) -> str | None:
    """Fetch the markdown body of an issue (used to read the registry table
    on Issue #3).

    REWORK #5 (planner item 5): return None on error rather than an empty
    string — the caller must distinguish "registry really has no ACTIVE
    row" from "we failed to read the registry". An empty string would
    make find_active_chatgpt_planner silently fall through to 'no ACTIVE
    row' and dispatch nothing — i.e. fail-open disguised as fail-closed.
    """
    try:
        out = run_gh(
            ["issue", "view", str(issue_number),
             "--json", "body", "--jq", ".body"],
            repo,
        )
        return out if out else None
    except Exception as exc:
        _safe_print(f"[warn] could not fetch Issue #{issue_number} body: {exc}",
              file=sys.stderr)
        return None


def list_issue_comments(repo: str, issue_number: int) -> list[dict]:
    # gh api: repo is in the endpoint, so no --repo flag here.
    # P0 blind-spot fix (Qoder measured evidence 2026-10-18, issue #4
    # comment 6244588471 §3): without `--paginate` gh only returns the
    # first page (30 comments, descending), so the scanner went blind to
    # every comment on any issue that grew past 30 replies.
    # CAPTURE-P0 (planner verdict 6248624592 §3): parsing now goes through
    # `_parse_gh_json`, which is string-aware and raises `InboxReadError`
    # instead of degrading a broken read into `[]`. The old path here
    # (`json.loads(_extract_json_array(out) or "[]")`) turned an empty
    # stdout into a valid-looking empty list, i.e. a silent blind scan.
    # Order is normalized ascending by `created_at` so callers that keep
    # `[-1]` or compare windows behave identically to the pre-fix single
    # page, which was already ascending.
    cmd = [
        "api", f"repos/{repo}/issues/{issue_number}/comments",
        "--paginate",
    ]
    out = run_gh(cmd, endpoint_repo=True)
    parsed = _parse_gh_json(out)
    normalized = []
    for c in parsed:
        if not isinstance(c, dict):
            continue
        normalized.append({
            "id": c.get("id"),
            "body": c.get("body"),
            "created_at": c.get("created_at"),
            "updated_at": c.get("updated_at"),
            "user": (c.get("user") or {}).get("login"),
        })
    normalized.sort(key=lambda c: c.get("created_at") or "")
    return normalized


def load_state(path: Path) -> dict:
    if path.exists():
        with path.open() as f:
            return json.load(f)
    return {
        "role": None,
        "cursor_updated_at": None,
        "processed_comment_ids": [],
        "processed_event_ids": [],
        "pending_dispatch_events": [],  # REWORK #2: events that failed
                                         # to dispatch are parked here and
                                         # retried on the next scan cycle.
        "consecutive_failures": 0,
        "last_dispatch": None,
        "last_dispatch_error": None,
        "last_pending_retry": None,
    }


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(state, f, sort_keys=True, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    # Persist the directory entry as well as file contents. This matters
    # when processed IDs are the consume/ack record after a successful
    # handoff: atomic rename alone does not guarantee crash durability.
    dir_fd = os.open(str(path.parent), os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def scan_once(repo: str, role: str, state: dict) -> list[dict]:
    """Return list of new events targeted at `role`.

    R-1 (independent reviewer 2026-10-18): a source whose comments cannot
    be read is recorded in `state[EVENT_SCAN_FAILURES_KEY]` and announced
    on the health stderr line — see `_event_scan_failure` for why this is
    a visibility fix and not a cursor change.
    """
    # R-1 residual (Qoder 6251912330, reproduced): the bit used to be
    # written only at the END of the scan, so any early exit carried the
    # PREVIOUS cycle's `true` forward and the cycle looked green without
    # ever having measured anything. Pre-setting it red makes "not
    # measured" indistinguishable from "measured and failed" — which is
    # the safe direction — and the finalize below is what can turn it
    # green.
    state[EVENT_SCAN_READ_OK_KEY] = False
    state.pop(EVENT_SCAN_FAILURES_KEY, None)
    new_events: list[dict] = []
    failures: list[dict] = []
    try:
        issues = list_open_issues(repo)
    except Exception as exc:
        # Residual A: this read had no try, so it used to escape scan_once
        # entirely (finalize never ran, stale green survived, and the
        # wrapper's cycle reported success).
        _event_scan_failure(state, failures, source="issues", exc=exc)
        _finalize_event_scan_health(state, failures)
        return []
    seen_cids = set(state.get("processed_comment_ids", []))
    seen_eids = set(state.get("processed_event_ids", []))
    for iss in issues:
        # Issue body (no numeric comment id, key as `issue-body-N`).
        body_event = parse_event_block(iss.get("body", ""))
        if (
            body_event
            and body_event.get("RECIPIENT_ROLE") == role
            and body_event.get("STATUS") in ("DISCOVERED", "CLAIMED", "PENDING", "URGENT", "READY_FOR_REVIEW", "OPEN")
        ):
            eid = body_event.get("EVENT_ID") or body_event.get("event_id")
            cid_key = f"issue-body-{iss['number']}"
            if eid and eid not in seen_eids and cid_key not in seen_cids:
                new_events.append({
                    "source": f"issue#{iss['number']}",
                    "comment_id": cid_key,
                    "event_id": eid,
                    "fields": body_event,
                })
        # Comments
        try:
            comments = list_issue_comments(repo, iss["number"])
        except Exception as exc:
            _safe_print(f"[warn] could not list comments for issue #{iss['number']}: {exc}",
                  file=sys.stderr)
            _event_scan_failure(state, failures,
                                source=f"issue#{iss['number']}", exc=exc)
            continue
        for c in comments:
            cid = c.get("id")
            if cid is None:
                continue
            if cid in seen_cids:
                continue
            ce = parse_event_block(c.get("body", ""))
            if not ce:
                continue
            if ce.get("RECIPIENT_ROLE") != role:
                continue
            if ce.get("STATUS") not in ("DISCOVERED", "CLAIMED", "PENDING", "URGENT", "READY_FOR_REVIEW", "OPEN"):
                continue
            eid = ce.get("EVENT_ID") or ce.get("event_id")
            if not eid or eid in seen_eids:
                continue
            new_events.append({
                "source": f"issue#{iss['number']}/comment/{cid}",
                "comment_id": cid,
                "event_id": eid,
                "fields": ce,
            })
    _finalize_event_scan_health(state, failures)
    return new_events


def mark_processed(state: dict, path: Path, new_events: list[dict]) -> None:
    for ev in new_events:
        cid = ev["comment_id"]
        eid = ev["event_id"]
        if cid and cid not in state["processed_comment_ids"]:
            state["processed_comment_ids"].append(cid)
        if eid and eid not in state["processed_event_ids"]:
            state["processed_event_ids"].append(eid)
    # `cursor_updated_at` is a LIVENESS heartbeat, not a consume cursor,
    # and is stamped even on a degraded cycle. That is deliberate:
    # planner 6236282496 flagged the poller UNVERIFIED because the stamp
    # did not advance every cycle. Event-channel read failures do not
    # consume anything — `processed_comment_ids` above only grows for
    # comments actually processed, so a skipped source is re-read whole
    # next cycle. Health is carried separately by
    # `state[EVENT_SCAN_READ_OK_KEY]` / `state[EVENT_SCAN_FAILURES_KEY]`.
    state["cursor_updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    save_state(path, state)


def park_pending_dispatch(state: dict, path: Path, events: list[dict],
                          error: str) -> None:
    """Park events that failed to dispatch so the next cycle retries them.

    REWORK #2: events whose dispatch failed (live chatgpt_send.sh rc != 0
    OR no ACTIVE route available) are persisted to
    `pending_dispatch_events` so a future scan can retry them once the
    route recovers. We intentionally DO NOT mark them processed here —
    that would lose the work. If an event_id is already in the pending
    list we update its `last_error` (and bump `parked_at`) but do not
    add a duplicate row.
    """
    pending = state.setdefault("pending_dispatch_events", [])
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for ev in events:
        existing = next(
            (p for p in pending if p.get("event_id") == ev.get("event_id")),
            None,
        )
        if existing is not None:
            existing["last_error"] = error
            existing["parked_at"] = now
            continue
        pending.append({
            "event_id": ev.get("event_id"),
            "comment_id": ev.get("comment_id"),
            "source": ev.get("source"),
            "fields": ev.get("fields", {}),
            "parked_at": now,
            "last_error": error,
        })
    state["last_dispatch_error"] = error
    save_state(path, state)


def consume_pending_on_success(state: dict, path: Path,
                               retried_event_ids: set[str]) -> None:
    """After a successful retry, remove the event IDs from the pending list."""
    if not retried_event_ids:
        return
    state["pending_dispatch_events"] = [
        p for p in state.get("pending_dispatch_events", [])
        if p.get("event_id") not in retried_event_ids
    ]
    state["last_pending_retry"] = time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime(),
    )
    save_state(path, state)


# --- REWORK #4 (incremental): pending dispatch actually retried on each cycle ---

def retry_pending_dispatch(state: dict, path: Path, *,
                         active_route: dict | None,
                         bsk_session: str,
                         inject_script: Path,
                         nudge_dir: Path,
                         dry_run: bool,
                         renew_threshold_seconds: int = 1800) -> int:
    """Attempt to re-dispatch every parked pending event.

    REWORK #4 (planner item 4): failed events must be re-attempted on
    each scan cycle (and after a process restart, since pending events
    are persisted to disk). On retry success we mark the event processed
    and remove it from pending; on retry failure we keep it parked
    (and update its parked_at unless it was parked within the
    renew_threshold, in which case the macOS alert has already fired
    and the cooldown suppresses re-firing).

    Returns the list of event_ids that were re-dispatched successfully
    (so the caller can pop them from pending). Returns an empty list if
    no pending events exist or all retries failed.
    """
    pending = state.get("pending_dispatch_events", [])
    if not pending:
        return []
    if active_route is None and not dry_run:
        # Live mode without an ACTIVE route — no point retrying.
        return []

    success_eids: list[str] = []
    now = time.time()
    for p in list(pending):
        # Backoff: do not refresh parked_at within renew_threshold so
        # we don't reset the macOS cooldown prematurely.
        parked_at_str = p.get("parked_at", "")
        try:
            # Use datetime.fromisoformat so the trailing 'Z' is parsed
            # as UTC (Python's time.strptime('#%Z') would treat the
            # literal 'Z' as a local timezone marker, off by hours).
            from datetime import datetime
            ts = parked_at_str.replace("Z", "+00:00")
            parked_at = datetime.fromisoformat(ts).timestamp()
        except (ValueError, TypeError):
            parked_at = 0
        if parked_at and (now - parked_at) < renew_threshold_seconds:
            continue

        # Wrap each parked entry back into the event-dict shape so we
        # can re-use the existing dispatch_challenge / dispatch_live
        # machinery.
        ev = {
            "source": p.get("source"),
            "comment_id": p.get("comment_id"),
            "event_id": p.get("event_id"),
            "fields": p.get("fields", {}),
        }

        if ev["fields"].get("__kind") == "candidate":
            result = dispatch_candidate_event(
                ev,
                state=state,
                state_path=path,
                bsk_session=bsk_session,
                inject_script=inject_script,
                push_payload_dir=nudge_dir,
            )
            if result["promoted_to_active"]:
                mark_processed(state, path, [ev])
                success_eids.append(p["event_id"])
            # If still parked or sent_ok is False, leave the entry in
            # pending for the next cycle.
        else:
            # Plain task event — retry through dispatch_live/dry-run path.
            if dry_run:
                written = dispatch_dry_run([ev], nudge_dir)
                if written:
                    mark_processed(state, path, [ev])
                    success_eids.append(p["event_id"])
            elif active_route is not None:
                rc, _ = dispatch_live(
                    [ev],
                    bsk_session=bsk_session,
                    chatgpt_url=active_route["session_address"],
                    inject_script=inject_script,
                    nudge_dir=nudge_dir,
                )
                if rc == 0:
                    mark_processed(state, path, [ev])
                    success_eids.append(p["event_id"])
    if success_eids:
        consume_pending_on_success(state, path, set(success_eids))
    return success_eids


# --- REWORK #3: candidate handshake integration ---

def promote_candidate_to_active(state: dict, path: Path,
                                candidate_event_key: str,
                                session_address: str,
                                generation: int,
                                evidence_url: str = "") -> dict:
    """Write a [NOVELUNI_REGISTRY_UPDATE] block to Issue #3 promoting a
    verified candidate from CANDIDATE to ACTIVE. REWORK #3 (planner
    item 3): ACTIVE promotion only happens after a real challenge
    readback — this function is the single place that flip the registry.
    """
    payload = format_registry_update(
        role="CHATGPT_PLANNER",
        generation=str(generation),
        old_status="CANDIDATE",
        new_status="ACTIVE",
        session_address=session_address,
        evidence_url=evidence_url,
    )
    result = post_registry_update(
        issue_number=int(state.get("registry_issue", 3)),
        payload=payload,
    )
    if result["ok"]:
        # Reset the macOS alert cooldown — this is a real recovery.
        state["last_macos_notify_at"] = 0
        state["promoted_event_keys"] = state.get("promoted_event_keys", []) + [
            candidate_event_key
        ]
        save_state(path, state)
    return result


def dispatch_candidate_event(
    candidate: dict,
    *,
    state: dict,
    state_path: Path,
    bsk_session: str,
    inject_script: Path,
    push_payload_dir: Path,
) -> dict:
    """Run the full candidate handshake for one candidate event.

    Returns a dict with:
      - sent_ok: bool (chatgpt_send.sh result)
      - readback_event_id: str | None
      - promoted_to_active: bool (post_registry_update succeeded)
      - parked: bool (failure led to a pending entry)
      - error: str | None

    REWORK #3: this is the single end-to-end candidate path. Each step
    is enforced:
      1. Validate the candidate's SESSION_ADDRESS
      2. Build a task-free challenge payload
      3. Send via chatgpt_send.sh
      4. Poll for a same-EVENT_ID readback in the candidate chat
      5. If readback matches, post a [NOVELUNI_REGISTRY_UPDATE]
         CANDIDATE -> ACTIVE block to Issue #3
      6. If anything fails, park for retry on the next scan cycle
    """
    fields = candidate.get("fields", {})
    addr = fields.get("SESSION_ADDRESS", "")
    role = fields.get("ROLE", "")
    sid = fields.get("SESSION_ID", "UNKNOWN")
    cid = candidate.get("comment_id")
    eid = candidate.get("event_id")

    if not validate_session_address(addr):
        # Park with the same payload so the next cycle retries once
        # Jack posts a corrected candidate comment.
        err = f"invalid SESSION_ADDRESS: {addr!r}"
        park_pending_dispatch(
            state, state_path,
            [{
                "source": candidate.get("source"),
                "comment_id": cid,
                "event_id": eid,
                "fields": fields,
            }],
            err,
        )
        return {"sent_ok": False, "readback_event_id": None,
                "promoted_to_active": False, "parked": True,
                "error": err}

    # Build a task-free challenge payload — no task body per protocol.
    challenge_eid = derive_challenge_event_id(eid)
    payload = build_challenge_payload(
        challenge_event_id=challenge_eid,
        candidate_event_key=eid,
    )
    push_payload_dir.mkdir(parents=True, exist_ok=True)
    push_path = push_payload_dir / f"challenge-{eid}.md"

    # Step 3+4: send + readback loop via chatgpt_send.sh + bsk evaluate
    result = dispatch_challenge(
        payload=payload,
        candidate_addr=addr,
        bsk_session=bsk_session,
        inject_script=inject_script,
        push_payload_path=push_path,
    )

    if not result["sent_ok"] or result["readback_event_id"] != challenge_eid:
        # Step 6: failed — park for retry
        err = result.get("error") or "challenge readback did not match"
        park_pending_dispatch(
            state, state_path,
            [{
                "source": candidate.get("source"),
                "comment_id": cid,
                "event_id": eid,
                "fields": fields,
            }],
            err,
        )
        return {"sent_ok": result["sent_ok"], "readback_event_id":
                result["readback_event_id"],
                "promoted_to_active": False, "parked": True,
                "error": err}

    # Step 5: same-EVENT_ID readback succeeded — promote to ACTIVE.
    # Use the event-id hash to derive a stable generation counter.
    generation = sum(int(c) for c in str(cid)) or 1
    evidence = (
        f"https://github.com/jacjackai/novelUni/issues/4"
        f"#issuecomment-{cid}"
    )
    promote_result = promote_candidate_to_active(
        state, state_path,
        candidate_event_key=eid,
        session_address=addr,
        generation=generation,
        evidence_url=evidence,
    )
    return {
        "sent_ok": True,
        "readback_event_id": challenge_eid,
        "promoted_to_active": promote_result["ok"],
        "parked": False,
        "error": None if promote_result["ok"]
                  else promote_result.get("error"),
    }


def dispatch_dry_run(new_events: list[dict], nudge_dir: Path) -> list[Path]:
    nudge_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for ev in new_events:
        path = nudge_dir / f"nudge-{ev['event_id']}.md"
        path.write_text(
            "[NOVELUNI_NUDGE]\n"
            + "\n".join(f"{k}: {v}" for k, v in ev["fields"].items())
            + "\n[/NOVELUNI_NUDGE]\n"
        )
        written.append(path)
    return written


def dispatch_live(
    new_events: list[dict],
    *,
    bsk_session: str,
    chatgpt_url: str,
    inject_script: Path,
    nudge_dir: Path,
) -> tuple[int, list[str]]:
    """Live BSK dispatch via chatgpt-web-composer-inject helper.

    Returns (exit_code, list_of_log_lines).
    """
    nudge_dir.mkdir(parents=True, exist_ok=True)
    log: list[str] = []
    rc = 0
    for ev in new_events:
        path = dispatch_dry_run([ev], nudge_dir)[0]
        cmd = [
            str(inject_script),
            "--session", bsk_session,
            "--file", str(path),
            "--url", chatgpt_url,
            "--begin", "[NOVELUNI_NUDGE]",
            "--end", "[/NOVELUNI_NUDGE]",
            "--send",
        ]
        out = subprocess.run(cmd, capture_output=True, text=True, check=False)
        log.append(f"[live] event={ev['event_id']} rc={out.returncode}")
        log.append(out.stdout.strip())
        if out.stderr.strip():
            log.append(f"stderr: {out.stderr.strip()}")
        if out.returncode != 0:
            rc = out.returncode
    return rc, log


def maybe_notify_macos(state: dict, path: Path, threshold: int, cooldown_seconds: int,
                       last_notify_iso: str | None = None) -> bool:
    """Trigger one macOS notification when consecutive failures cross threshold.

    Returns True if a notification was fired this round. Stores the fire time
    as an int Unix timestamp (avoids strptime '...Z' parsing pitfalls).

    Recovery semantics: when an episode ends (consecutive_failures drops
    back below threshold because the scanner starts succeeding), the next
    call that observes `fails >= threshold` again MUST re-arm the
    cooldown — otherwise the operator would be left with no signal for
    a fresh outage. The cooldown key is `last_macos_notify_at`, so
    clearing that key on recovery (or letting it age past cooldown) is
    enough; this function relies on time-based expiry rather than
    explicit reset.
    """
    fails = state.get("consecutive_failures", 0)
    last_ts = state.get("last_macos_notify_at")
    if isinstance(last_ts, str):
        # Backward-compat: previous runs stored an ISO string.
        try:
            from datetime import datetime
            ts = last_ts.replace("Z", "+00:00")
            last_ts = int(datetime.fromisoformat(ts).timestamp())
        except ValueError:
            last_ts = 0
    if fails < threshold:
        return False
    if last_ts and (time.time() - int(last_ts)) < cooldown_seconds:
        return False
    msg = (f"novelUni NUC-COORD-002 {state.get('role')} "
           f"连续 {fails} 轮 scan/dispatch 失败。请到 Issue #3 添加 "
           f"[NOVELUNI_SESSION_CANDIDATE] 地址评论。")
    cmd = [
        "osascript", "-e",
        f'display notification "{msg}" with title "novelUni coordination alert" '
        f'subtitle "DSH scanner fallback"'
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if out.returncode != 0:
        _safe_print(f"[warn] macOS notify failed: {out.stderr.strip()}", file=sys.stderr)
        return False
    state["last_macos_notify_at"] = int(time.time())
    save_state(path, state)
    return True


def clear_macos_alert_state(state: dict, path: Path) -> None:
    """Clear the macOS alert cooldown on a confirmed recovery.

    Call this when the scanner has just observed `consecutive_failures`
    drop back to 0 after a real recovery (e.g. a new ACTIVE candidate
    was promoted via dispatch_challenge readback). This is the
    "episode reset" required by ChatGPT protocol — without it, the
    next outage episode wouldn't fire its first alert until the
    cooldown expired naturally, which could be 30 minutes by default.
    """
    state["last_macos_notify_at"] = 0
    save_state(path, state)


def maybe_notify_token_failure(
    state: dict,
    path: Path,
    threshold: int = 3,
    cooldown_seconds: int = 1800,
) -> bool:
    """Fire a non-secret macOS notification when token resolution fails
    repeatedly.

    REWORK P3 (2026-10-16): silently letting resolve_gh_token return
    None would create a "quiet fail" mode where the scanner appears to
    run but every gh call returns 401. The fix is twofold: (a) write
    `token_resolution_failures` and `last_token_resolution_failure_at`
    to state so the operator can grep for it, and (b) escalate to a
    macOS notification after `threshold` consecutive fail cycles.

    The notification text intentionally contains only:
      - the role name (so the operator knows which scanner body is
        affected)
      - the current failure count
      - a pointer to Issue #4 (where to file the diagnostic / where to
        coordinate the wrapper migration)

    It MUST NOT contain:
      - any token value or prefix
      - any absolute path under $HOME
      - the failure stack trace

    `threshold` and `cooldown_seconds` mirror the existing
    maybe_notify_macos so a single --macos-fail-threshold /
    --macos-cooldown-seconds argument pair controls both escalation
    policies.
    """
    fails = state.get("token_resolution_failures", 0)
    last_ts = state.get("last_token_fail_notify_at") or 0
    if isinstance(last_ts, str):
        # Backward-compat: previous runs may store an ISO string.
        try:
            from datetime import datetime
            ts = last_ts.replace("Z", "+00:00")
            last_ts = int(datetime.fromisoformat(ts).timestamp())
        except (ValueError, AttributeError):
            last_ts = 0
    if fails < threshold:
        return False
    if last_ts and (time.time() - int(last_ts)) < cooldown_seconds:
        return False
    role = state.get("role") or "executor"
    msg = (
        f"novelUni NUC-COORD-002 {role} GH_TOKEN unreachable for "
        f"{fails} consecutive cycles; check wrapper / .token file / "
        f"gh auth. See Issue #4."
    )
    cmd = [
        "osascript", "-e",
        f'display notification "{msg}" with title '
        f'"novelUni coordination alert" subtitle "GH_TOKEN fallback"',
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if out.returncode != 0:
        print(f"[warn] token-fail macOS notify failed: {out.stderr.strip()}",
              file=sys.stderr)
        return False
    state["last_token_fail_notify_at"] = int(time.time())
    save_state(path, state)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="NUC-COORD-002 GitHub inbox scanner")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--role", required=True, choices=["DSH_EXECUTOR"])
    parser.add_argument("--state-path", required=True)
    parser.add_argument("--once", action="store_true", help="single cycle, then exit")
    parser.add_argument("--interval", type=int, default=120,
                        help="poll interval seconds (default 120)")
    parser.add_argument("--dispatch", choices=["off", "dry-run", "live"], default="off")
    parser.add_argument("--nudge-dir", help="directory to write nudge payloads")
    parser.add_argument("--bsk-session",
                        help="bsk session code (required only for --dispatch=live; "
                             "the ACTIVE route's URL is read from Issue #3, not the CLI)")
    parser.add_argument("--chatgpt-url",
                        help=argparse.SUPPRESS)  # deprecated: ACTIVE route is read
                                                    # from Issue #3 registry now
    parser.add_argument("--registry-issue", type=int, default=3,
                        help="Issue number that hosts the session registry "
                             "(default 3, per COORDINATION_PROTOCOL §6)")
    parser.add_argument("--inject-script",
                        default=str(Path.home() /
                                    ".agents/skills/chatgpt-web-composer-inject/scripts/"
                                    "chatgpt_send.sh"),
                        help="path to chatgpt_send.sh helper")
    parser.add_argument("--macos-fail-threshold", type=int, default=3)
    parser.add_argument("--macos-cooldown-seconds", type=int, default=1800)
    # P0-E: auto-rediscovery. --bsk-browser-instance is the Chrome
    # instance ID to enumerate (e.g. "66a21a28"). When unset the
    # scanner runs without auto-discovery — manual candidate intake
    # via Issue #3 comments remains the only path.
    parser.add_argument("--bsk-browser-instance",
                        help="Chrome instance ID for BSK auto-rediscovery "
                             "(P0-E). When set, the scanner enumerates user "
                             "tabs and auto-registers any new "
                             "chatgpt.com/c/<UUID> it finds.")
    parser.add_argument("--discovery-interval-seconds", type=int, default=600,
                        help="Minimum seconds between auto-discovery runs "
                             "(default 600 = 10 minutes).")
    parser.add_argument("--nuc-coord-002-pr", type=int, default=5,
                        help="PR number where NUC-COORD-002 review "
                             "comments land (default 5). Used by "
                             "capture_recent_verdicts to also pull "
                             "PR-side verdicts into the local inbox.")
    parser.add_argument("--verdict-inbox-poll-comments", type=int, default=80,
                        help="How many of the most recent comments on "
                             "each source (Issue #4 / Issue #3 / PR #5) "
                             "to scan per cycle (default 80). Larger = "
                             "more gh CLI traffic per tick.")
    parser.add_argument("--verdict-inbox-path",
                        default=str(Path.home() / ".dsh" / "state"
                                    / "nue-verdict-inbox.jsonl"),
                        help="Override the default cross-session "
                             "verdict inbox location.")
    args = parser.parse_args()

    if args.dispatch == "live":
        # REWORK #2 + #3: the CHATGPT_PLANNER URL is read from Issue #3
        # registry, NOT from --chatgpt-url on the CLI. Only --bsk-session
        # is required at the CLI; --chatgpt-url is retained (hidden) for
        # emergency override when no ACTIVE row exists yet.
        if not args.bsk_session:
            _safe_print("[error] --dispatch=live requires --bsk-session "
                  "(ChatGPT URL is read from Issue #3 ACTIVE registry)",
                  file=sys.stderr)
            return 2
    if args.dispatch != "off" and not args.nudge_dir:
        _safe_print("[error] --nudge-dir required when --dispatch is not 'off'", file=sys.stderr)
        return 2

    state_path = Path(args.state_path)
    state = load_state(state_path)
    state["role"] = args.role

    nudge_dir = Path(args.nudge_dir) if args.nudge_dir else None
    inject_script = Path(args.inject_script)

    # Resolve authentication on every poll cycle. If this process injected a
    # fallback token into GH_TOKEN, remove it before re-resolving so a recovered
    # gh-auth session or per-role token file is not masked by a stale value.
    # An externally supplied GH_TOKEN is left untouched.
    original_gh_token = os.environ.get("GH_TOKEN")
    scanner_managed_token = False

    while True:
        try:
            # Restore the process's original environment before resolving the
            # next cycle. For DSH_EXECUTOR the resolver's protected per-role
            # token file is authoritative; a stale inherited GH_TOKEN must
            # not mask a rotated token-file value in the gh CLI subprocess.
            if scanner_managed_token:
                if original_gh_token is None:
                    os.environ.pop("GH_TOKEN", None)
                else:
                    os.environ["GH_TOKEN"] = original_gh_token
                scanner_managed_token = False
            resolved_tok, resolved_source = resolve_gh_token_with_source(role=args.role)
            if resolved_tok:
                os.environ["GH_TOKEN"] = resolved_tok
                scanner_managed_token = True
                state["token_resolved_via"] = resolved_source
                if state.get("token_resolution_failures"):
                    state["token_resolution_failures"] = 0
                save_state(state_path, state)
            else:
                # The original environment was restored before resolution;
                # no scanner-managed token remains active for this skipped
                # cycle, so no authenticated GitHub command will run.
                state["token_resolved_via"] = "none"
                state["token_resolution_failures"] = (
                    state.get("token_resolution_failures", 0) + 1
                )
                state["last_token_resolution_failure_at"] = time.strftime(
                    "%Y-%m-%dT%H:%M:%SZ", time.gmtime(),
                )
                save_state(state_path, state)
                _safe_print(
                    "[warn] no GH_TOKEN reachable (env / `gh auth token` / "
                    "~/.dsh/state/<role>/.token all absent); scan skipped; "
                    "token value is never logged. "
                    f"consecutive_token_failures={state['token_resolution_failures']}",
                    file=sys.stderr,
                )
                maybe_notify_token_failure(
                    state, state_path,
                    threshold=args.macos_fail_threshold,
                    cooldown_seconds=args.macos_cooldown_seconds,
                )

            # REWORK P0-B (ChatGPT ruling 2026-10-16): when the token
            # resolver returned None at startup, the scanner MUST NOT
            # advance cursor, MUST NOT mark events processed, and MUST
            # NOT dispatch — even in dry-run mode. Skipping the
            # entire cycle (rather than partial dispatch) is the only
            # way to keep an empty output from masquerading as a
            # successful scan.
            if state.get("token_resolved_via") == "none":
                _safe_print(
                    "[skip-cycle] GH_TOKEN unreachable; cursor and "
                    "processed lists frozen this cycle "
                    f"(consecutive_token_failures="
                    f"{state.get('token_resolution_failures', 0)})",
                    file=sys.stderr,
                )
                # Don't touch `state["cursor_updated_at"]`; only the
                # token-fail counter ticks. Sleep and try again.
                if args.once:
                    return 0
                time.sleep(args.interval)
                continue

            # REWORK P0-E: auto-rediscovery runs alongside the normal
            # scan cycle. Best-effort: any failure (bsk unavailable,
            # gh post failed, etc.) is logged but does NOT break the
            # dispatch path. Subsequent cycles will retry.
            run_discovery_phase(
                args=args, state=state, state_path=state_path,
            )

            # Cross-session verdict catcher (Jack 2026-10-16 22:24
            # prompt): GitHub comments written by the ChatGPT planner
            # between two DSH session invocations would otherwise be
            # invisible. We poll Issue #4 + Issue #3 + PR #5, capture
            # comments that look like verdicts to a local JSONL inbox,
            # and persist the highest seq we've consumed in state.
            # The next DSH session reads that inbox on startup.
            try:
                captured = capture_recent_verdicts(
                    repo=args.repo,
                    state=state,
                    state_path=state_path,
                    registry_issue=args.registry_issue,
                    pr_number=args.nuc_coord_002_pr,
                    poll_comments_per_source=args.verdict_inbox_poll_comments,
                    inbox_path=Path(args.verdict_inbox_path),
                )
                if captured:
                    _safe_print(
                        f"[inbox] captured {len(captured)} "
                        f"verdict entry(ies) to "
                        f"{args.verdict_inbox_path}",
                        file=sys.stderr,
                    )
            except Exception as exc:
                # Fail-closed: inbox write must NEVER break the main
                # dispatch path. Log + continue.
                _safe_print(
                    f"[inbox] capture_recent_verdicts raised "
                    f"{exc!r}; cycle continues (fail-closed)",
                    file=sys.stderr,
                )

            # REWORK P0-A.2: route validation now runs ONCE per cycle
            # via `validate_route_for_dispatch` and is shared between
            # the pending-retry branch and the new-tasks branch. This
            # ensures both paths agree on whether live dispatch is
            # safe — ChatGPT ruled that separate validation is a
            # fail-open risk because the two paths can drift.
            active_route, route_err = validate_route_for_dispatch(
                repo=args.repo,
                registry_issue=args.registry_issue,
                dispatch_mode=args.dispatch,
            )
            if route_err and args.dispatch == "live":
                _safe_print(f"[scan-blocked] {route_err}", file=sys.stderr)

            if state.get("pending_dispatch_events"):
                # Use the SAME active_route as the new-tasks branch.
                # Per P0-A.2, the two paths MUST use the same
                # validation. In live mode, if the route is None
                # (fail-closed), the pending branch retried nothing.
                retried = retry_pending_dispatch(
                    state, state_path,
                    active_route=active_route,
                    bsk_session=args.bsk_session,
                    inject_script=inject_script,
                    nudge_dir=nudge_dir,
                    dry_run=(args.dispatch == "dry-run"),
                )
                if retried:
                    _safe_print(
                        f"[retry] pending dispatch re-succeeded for "
                        f"{len(retried)} event(s): {retried}",
                        file=sys.stderr,
                    )

            # REWORK #2 (planner item 2): use scan_once_with_registry so
            # the scanner actually scans Issue #3 for candidates. The
            # previous scanner only called scan_once and missed the
            # registry entirely.
            new_events = scan_once_with_registry(
                args.repo, args.role, state,
                registry_issue=args.registry_issue,
            )
            if new_events:
                # REWORK #3: separate candidate events from task events.
                # Candidate events go through the handshake pipeline
                # (challenge → same-EVENT_ID readback → register promotion).
                # Task events go through the existing dispatch path.
                candidates = [ev for ev in new_events
                              if ev["fields"].get("__kind") == "candidate"]
                tasks = [ev for ev in new_events
                         if ev["fields"].get("__kind") != "candidate"]
                for ev in new_events:
                    kind = "candidate" if ev in candidates else "task"
                    _safe_print(
                        f"[scan] new event: kind={kind} source={ev['source']} "
                        f"event_id={ev['event_id']} "
                        f"role={ev['fields'].get('RECIPIENT_ROLE')}",
                        file=sys.stderr,
                    )

                # REWORK #3: candidate path — only in live mode.
                # Dry-run / off modes just mark candidates processed
                # without challenging (we don't want to spam test users
                # during automated dry-runs).
                successful_eids: set[str] = set()
                if args.dispatch == "live" and candidates:
                    for cand in candidates:
                        result = dispatch_candidate_event(
                            cand,
                            state=state,
                            state_path=state_path,
                            bsk_session=args.bsk_session,
                            inject_script=inject_script,
                            push_payload_dir=nudge_dir,
                        )
                        _safe_print(
                            f"[candidate] {cand['event_id']} "
                            f"sent_ok={result['sent_ok']} "
                            f"readback={result['readback_event_id']} "
                            f"promoted={result['promoted_to_active']} "
                            f"parked={result['parked']} "
                            f"error={result.get('error')}",
                            file=sys.stderr,
                        )
                        if result["promoted_to_active"]:
                            successful_eids.add(cand["event_id"])
                            mark_processed(state, state_path, [cand])
                        # If parked or failed, do NOT mark processed — it
                        # stays in pending_dispatch_events for retry.

                # REWORK #2 (planner item 5): do NOT mark processed
                # before successful dispatch. The previous flow did
                # mark_processed() unconditionally which made any
                # dispatch failure look like the work was done — i.e.
                # the work was silently dropped.
                if tasks:
                    if args.dispatch == "off":
                        # Observation-only mode must never consume work.
                        # Leave comment/event IDs unprocessed so an explicitly
                        # enabled later run can still dispatch the same events.
                        _safe_print(
                            f"[observe-only] {len(tasks)} task event(s) detected; "
                            "not consumed because dispatch=off",
                            file=sys.stderr,
                        )
                    elif args.dispatch == "dry-run":
                        written = dispatch_dry_run(tasks, nudge_dir)
                        for p in written:
                            _safe_print(f"[dry-run] wrote {p}", file=sys.stderr)
                        # A preview file is not a confirmed handoff to DSH.
                        # Keep event IDs retryable so a later live run can
                        # deliver them; stable event filenames make repeated
                        # previews idempotent rather than creating duplicates.
                    else:  # live
                        if active_route is None:
                            err = "no ACTIVE CHATGPT_PLANNER row in Issue #3 registry"
                            _safe_print(f"[scan-blocked] {err}; parking {len(tasks)} tasks",
                                  file=sys.stderr)
                            park_pending_dispatch(state, state_path, tasks, err)
                        else:
                            target_addr = active_route["session_address"]
                            rc, log = dispatch_live(
                                tasks,
                                bsk_session=args.bsk_session,
                                chatgpt_url=target_addr,
                                inject_script=inject_script,
                                nudge_dir=nudge_dir,
                            )
                            for line in log:
                                _safe_print(line, file=sys.stderr)
                            if rc != 0:
                                err = f"live dispatch rc={rc}"
                                _safe_print(f"[scan-blocked] {err}; parking events",
                                      file=sys.stderr)
                                park_pending_dispatch(state, state_path,
                                                      tasks, err)
                            else:
                                mark_processed(state, state_path, tasks)
                                successful_eids = {ev["event_id"]
                                                  for ev in tasks}
                # REWORK #2 (planner item 5): consume previously
                # parked events that share an event_id with this cycle's
                # success — they have been delivered by the same
                # dispatch.
                if successful_eids:
                    consume_pending_on_success(state, state_path,
                                              successful_eids)
                state["last_dispatch"] = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                       time.gmtime())
                save_state(state_path, state)
            # REWORK #5: reset failure counter and persist on every
            # successful cycle (previously in-memory only).
            state["consecutive_failures"] = 0
            save_state(state_path, state)
            maybe_notify_macos(
                state, state_path,
                threshold=args.macos_fail_threshold,
                cooldown_seconds=args.macos_cooldown_seconds,
            )
        except Exception as exc:
            state["consecutive_failures"] = state.get("consecutive_failures", 0) + 1
            _safe_print(
                f"[error] cycle failed ({state['consecutive_failures']} total): {exc}",
                file=sys.stderr,
            )
            save_state(state_path, state)
            notified = maybe_notify_macos(
                state, state_path,
                threshold=args.macos_fail_threshold,
                cooldown_seconds=args.macos_cooldown_seconds,
            )
            if notified:
                _safe_print("[notify] macOS notification fired (failure cooldown)", file=sys.stderr)

        # R-1 (independent reviewer 2026-10-18): make a degraded event
        # scan visible at the end of the cycle, so "the poller is alive"
        # and "every source was readable" can never be mistaken for each
        # other. Additive line only; the per-source `[inbox] gh api for
        # ... raised` lines above are what Qoder's health regex keys on.
        # R-1 residual B (Qoder 6251912330): `is False` let a MISSING bit
        # pass as green — "not measured" and "measured and healthy" were
        # indistinguishable. `is not True` closes that, and a bit that was
        # never written says so in words instead of posing as healthy.
        scan_ok = state.get(EVENT_SCAN_READ_OK_KEY)
        if scan_ok is not True:
            skipped = ",".join(
                f["source"]
                for f in state.get(EVENT_SCAN_FAILURES_KEY, [])
            )
            verdict = "false" if scan_ok is False else "unknown"
            _safe_print(
                f"[inbox] event-scan health: read_ok={verdict} "
                f"sources_skipped={skipped or 'unknown'}",
                file=sys.stderr,
            )

        # Persistent polling: cursor MUST advance every cycle, even
        # when no new events are found. Without this, cursor_updated_at
        # stays stale and the operator cannot tell if the poller is
        # alive. This was flagged as UNVERIFIED in ChatGPT 6236282496.
        state["cursor_updated_at"] = time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        save_state(state_path, state)

        if args.once:
            break
        time.sleep(args.interval)

    return 0


if __name__ == "__main__":
    sys.exit(main())