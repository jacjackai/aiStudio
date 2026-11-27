"""
NUC-COORD-002 · Cross-session GitHub verdict inbox.

The problem: GitHub comments written by the ChatGPT planner seat are
delivered to the repository asynchronously. The scanner cron tick reads
them, but no active DSH session may be running to "see" them. Without a
durable handoff, a verdict that arrives between two DSH session
invocations can be lost.

This module owns one job: persist ChatGPT-style verdict comments to a
local append-only inbox file so that the next DSH session — no matter
how it is woken (Jack prompt, scheduled task, future self-bootstrap) —
has a single place to read the latest unreviewed verdicts.

It does NOT replace the scanner's normal event-detection pipeline
(which handles `[NOVELUNI_GITHUB_EVENT]` blocks). It is purely an
*advisory* layer for verbose narrative comments that don't carry the
event-block delimiter but DO carry verdict semantics (OVERALL_PASS,
REWORK, BLOCKED, "总判", "判词", etc.).

Per the project rules:
- This module writes only to `~/.dsh/state/nue-verdict-inbox.jsonl` —
  the scanner's allowed scope (`tools/coordination/`) does NOT include
  arbitrary writes elsewhere, and the inbox path is the single
  exception granted for cross-session handoff.
- The JSONL format is append-only; each entry carries
  `inbox_seq` (monotonic), `gh_comment_id`, `source_issue`,
  `created_at`, `head` (first ~200 chars), `body_excerpt`
  (up to 1000 chars), and `keywords_matched` (the substrings that
  triggered capture).
- `read_inbox_since(seq)` lets a fresh DSH session pull only entries
  it has not yet consumed; consumers MUST persist the highest seq
  they've seen in `state["verdict_inbox_seq"]`.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_INBOX_PATH = Path.home() / ".dsh" / "state" / "nue-verdict-inbox.jsonl"


# Conservative heuristic for verdict-style comments. Substrings are
# matched case-insensitively (re.IGNORECASE). Keeping it conservative so
# trivia comments do not pollute the inbox; a stricter fallback
# (long-body + at least one keyword) is also enforced below.
_VERDICT_KEYWORDS = (
    # English verdict markers (specific identifiers, not single words)
    "OVERALL_PASS", "OVERALL_REWORK", "OVERALL BLOCKED",
    "REWORK", "PASS", "BLOCKED",
    # Chinese verdict markers (planning席 source-of-truth phrasing)
    "判词", "裁决", "总判", "接线", "起动", "施工指令",
    "全权", "定序", "修正", "评估", "收尾",
    "决议", "复核", "撤回", "否决",
    "禁止", "严禁", "驳回", "授权",
    # Imperative-only forms that are tightly bound to verdicts (kept
    # here to avoid false matches in chatter like "must handle this bug")
    "do not merge", "do not切 live", "不得 merge",
)

# Precompile once. Use OR-group with word-boundary-friendly matches
# for English identifiers and substring matches for prose markers.
_VERDICT_RE = re.compile(
    "|".join(re.escape(k) for k in _VERDICT_KEYWORDS),
    re.IGNORECASE,
)
# Long-body verdict signals: a short "ok" / "thanks" would never count.
# We pair at least one keyword with a body length floor of 200 chars OR
# a body that *opens* with a verdict marker (so short but unambiguous
# comments like "OVERALL PASS" still count).
_LONG_BODY_THRESHOLD = 200
_SHORT_OPENERS = (
    "OVERALL_PASS", "OVERALL_REWORK", "OVERALL BLOCKED",
    "## Planner verdict", "## ChatGPT", "## 规划席",
    "## Planner review", "## 规划席判定", "## Planner follow-up",
)


def looks_like_verdict(
    body: str | None,
    *,
    long_body_threshold: int = _LONG_BODY_THRESHOLD,
) -> bool:
    """Return True if `body` looks like a planner verdict.

    Heuristic: at least one verdict keyword is present AND the body
    is either (a) >=long_body_threshold chars OR (b) opens with one of
    the short-opener markers.
    """
    if not body:
        return False
    if not _VERDICT_RE.search(body):
        return False
    if len(body) >= long_body_threshold:
        return True
    head = body.lstrip().splitlines()[0] if body.strip() else ""
    return any(head.startswith(opener) for opener in _SHORT_OPENERS)


def _next_seq(path: Path) -> int:
    """Return the next monotonic seq for the inbox file. If the file
    doesn't exist or is empty, returns 1. Reads the LAST valid entry
    and increments its `inbox_seq` (linear scan — the inbox is small
    and only ever appended to)."""
    if not path.exists():
        return 1
    last_seq = 0
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                seq = rec.get("inbox_seq")
                if isinstance(seq, int) and seq > last_seq:
                    last_seq = seq
    except Exception:
        return 1
    return last_seq + 1


def record_verdict(
    *,
    source_issue: int,
    source_repo: str,
    comment_id: int | str,
    created_at: str,
    head: str,
    body_excerpt: str = "",
    inbox_path: Path = DEFAULT_INBOX_PATH,
    extra_keywords_matched: list[str] | None = None,
) -> dict | None:
    """Append a verdict entry to the inbox. Returns the entry dict or
    None if a duplicate (same comment_id) was already captured.

    Duplicate detection: we do an O(n) scan — the inbox is small
    (dozens of entries at most between Jack prompts), so this is
    acceptable and keeps the file append-only.
    """
    # Quick dedupe by comment_id.
    if inbox_path.exists():
        cid_str = str(comment_id)
        with inbox_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if str(rec.get("gh_comment_id")) == cid_str:
                    return None

    seq = _next_seq(inbox_path)
    keywords_matched = list(extra_keywords_matched or [])
    if not keywords_matched:
        keywords_matched = sorted({
            m.group(0) for m in _VERDICT_RE.finditer(body_excerpt or head)
        })
    entry = {
        "inbox_seq": seq,
        "gh_comment_id": str(comment_id),
        "source_repo": source_repo,
        "source_issue": int(source_issue),
        "created_at": created_at,
        "received_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "head": head.strip()[:240],
        "body_excerpt": (body_excerpt or "")[:8000],
        "keywords_matched": keywords_matched,
    }
    inbox_path.parent.mkdir(parents=True, exist_ok=True)
    with inbox_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def read_inbox_since(
    seq: int | None = None,
    *,
    inbox_path: Path = DEFAULT_INBOX_PATH,
) -> list[dict]:
    """Return inbox entries with `inbox_seq` strictly greater than
    `seq` (or all entries if seq is None)."""
    if not inbox_path.exists():
        return []
    out: list[dict] = []
    with inbox_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if seq is None or rec.get("inbox_seq", 0) > seq:
                out.append(rec)
    return out


def latest_seq(inbox_path: Path = DEFAULT_INBOX_PATH) -> int:
    """Return the highest seq currently in the inbox (0 if empty)."""
    if not inbox_path.exists():
        return 0
    last = 0
    with inbox_path.open("r", encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line.strip())
            except Exception:
                continue
            if rec.get("inbox_seq", 0) > last:
                last = rec["inbox_seq"]
    return last


__all__ = [
    "DEFAULT_INBOX_PATH",
    "looks_like_verdict",
    "record_verdict",
    "read_inbox_since",
    "latest_seq",
]
