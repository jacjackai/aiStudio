#!/usr/bin/env python3
"""
NUC-INV-002 · MCODE_EXECUTOR · single-shot ChatGPT wake stage.

Reads from a local wake-stage file (default
~/.mcode/state/novelUni-mcode-002-mcode/wake-queue.jsonl), borrows the
chatgpt.com tab in Jack's Chrome via bsk, navigates the Agent Window
to it, fills the composer with the staged GPT_NUDGE text — **does
not** press Send.

The bsk borrow requires Jack to physically click "Allow" in Chrome.
This script ENDS at the borrow-confirmation step if Jack declines.

Companion to mcode_inbox_watch.py --stage-chatgpt-wake (any new MCode-
targeted GitHub event will produce a queued wake for this script to
consume on its next invocation).

Usage:
    python3 tools/coordination/mcode_stage_chatgpt_wake.py
        [--queue PATH] [--tab-id TAB] [--browser-id BI]
        [--dry-run] [--auto-submit]

Exit codes:
    0  - wake successfully staged into composer (or queue empty + nothing to do)
    1  - borrow denied / timed out
    2  - no chatgpt tab found
    3  - composer not found / DOM unexpected
    4  - bsk error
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

# Reuse the gh-token + redactor helpers
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
from gh_token_resolver import resolve_gh_token_with_source, redact_text  # noqa: E402

DEFAULT_QUEUE = Path.home() / ".mcode" / "state" / "novelUni-mcode-002-mcode" / "wake-queue.jsonl"
DEFAULT_BROWSER_ID = "66a21a28"  # REWORK P0-E identified as user-tab-capable

GPT_NUDGE_RE = re.compile(r"^(?P<key>[A-Z_]+):\s*(?P<val>.*)$", re.MULTILINE)


def _log(*args) -> None:
    safe = [redact_text(a) if isinstance(a, str) else a for a in args]
    print(*safe)


def _bsk(args: list[str], timeout: float = 30.0) -> tuple[int, str, str]:
    try:
        cp = subprocess.run(
            ["bsk"] + args,
            capture_output=True, text=True, check=False, timeout=timeout,
        )
        return cp.returncode, cp.stdout, cp.stderr
    except subprocess.TimeoutExpired:
        return 124, "", f"<bsk timeout after {timeout}s>"
    except FileNotFoundError:
        return 127, "", "<bsk not found>"


def find_chatgpt_tab(session_shortcode: str) -> dict | None:
    """Use `bsk tab list --scope user` to find a chatgpt.com tab.
    Returns dict {tab_id, window_id, url, title} or None.
    """
    rc, out, err = _bsk(["tab", "list", "--session", session_shortcode, "--scope", "user", "--json"])
    if rc != 0:
        return None
    try:
        data = json.loads(out)
    except Exception:
        return None
    # bsk sometimes wraps in {"tabs": [...]} or returns a flat list
    rows = data.get("tabs") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return None
    candidates = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        url = (r.get("url") or "").lower()
        if "chatgpt.com" in url or "openai.com" in url:
            candidates.append({
                "tab_id": r.get("tab_id"),
                "window_id": r.get("window_id"),
                "url": r.get("url"),
                "title": r.get("title"),
            })
    if not candidates:
        return None
    return candidates[0]


def borrow_chatgpt_tab(session_shortcode: str, tab_id: str, *, timeout: int = 60) -> dict:
    """Request bsk to borrow the chatgpt tab into the Agent Window.
    Requires Jack to click "Allow" in Chrome.
    """
    rc, out, err = _bsk(
        ["tab", "borrow", str(tab_id), "--session", session_shortcode, "--timeout", str(timeout)],
        timeout=timeout + 10.0,
    )
    return {"rc": rc, "stdout": out.strip(), "stderr": redact_text(err).strip()}


def find_composer_ref_via_snapshot(session_shortcode: str) -> str | None:
    """Snapshot the tab, find the chatgpt composer ref (@eN)."""
    rc, out, err = _bsk(
        ["snapshot", "--session", session_shortcode, "--quiet"],
        timeout=20.0,
    )
    if rc != 0:
        return None
    # Heuristic: composer is textarea#prompt-textarea or contenteditable=true
    # In the aria tree the composer shows as a 'textbox' or 'text input'
    # Look for the @eN nearest a node whose name contains placeholder-ish text.
    lines = out.splitlines()
    composer_e = None
    for i, ln in enumerate(lines):
        if "textbox" in ln.lower() or "Send a message" in ln or "prompt-textarea" in ln.lower():
            m = re.search(r"@e(\d+)", ln)
            if m:
                composer_e = f"@e{m.group(1)}"
                break
    return composer_e


def fill_composer(session_shortcode: str, ref: str, text: str) -> dict:
    rc, out, err = _bsk(
        ["fill", "--session", session_shortcode, "--ref", ref, "--value", text, "--no-clear"],
        timeout=30.0,
    )
    return {"rc": rc, "stdout": out.strip(), "stderr": redact_text(err).strip()}


def read_next_wake(queue_path: Path) -> dict | None:
    """Pop the next un-staged wake from the JSONL queue.
    Lines are JSON: {"event_id": ..., "queued_at": ..., "payload": ...}.
    """
    if not queue_path.exists():
        return None
    for line in queue_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not r.get("staged_at"):
            r["staged_at"] = None
            return r
    return None


def mark_staged(queue_path: Path, event_id: str, *, destination: str) -> None:
    """Mark a wake as staged: replace its line in the queue with a
    staged copy (staged_at + destination_tab_url).
    """
    if not queue_path.exists():
        return
    out_lines = []
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for line in queue_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except Exception:
            out_lines.append(line)
            continue
        if r.get("event_id") == event_id and not r.get("staged_at"):
            r["staged_at"] = now
            r["destination"] = destination
            out_lines.append(json.dumps(r, ensure_ascii=False))
        else:
            out_lines.append(line)
    queue_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage a queued ChatGPT wake via bsk (requires human borrow approval in Chrome)")
    ap.add_argument("--queue", default=str(DEFAULT_QUEUE))
    ap.add_argument("--browser-id", default=DEFAULT_BROWSER_ID)
    ap.add_argument("--tab-id", default=None, help="Override chatgpt tab id (else auto-detect)")
    ap.add_argument("--dry-run", action="store_true", help="Detect chatgpt tab + show payload, do NOT borrow/fill")
    ap.add_argument("--auto-submit", action="store_true", help="(Disabled by default) Press Enter/Send after fill")
    args = ap.parse_args(argv)

    queue_path = Path(args.queue)

    # Make sure token resolver is available (for any later GH actions)
    resolve_gh_token_with_source(role="MCODE_EXECUTOR")

    wake = read_next_wake(queue_path)
    if not wake:
        _log("[stage-chatgpt-wake] queue empty; nothing to do")
        return 0
    _log(f"[stage-chatgpt-wake] woke from queue: event_id={wake.get('event_id')} role={wake.get('role')}")

    # 1. Discover or use given chatgpt tab
    # We need an active bsk session; try existing or start a new one.
    rc, slist, _ = _bsk(["session", "list", "--json"])
    sid = None
    if rc == 0:
        try:
            rows = json.loads(slist)
            if rows:
                sid = rows[0].get("session_shortcode") or rows[0].get("session_id")
        except Exception:
            pass

    if args.tab_id:
        tab_info = {"tab_id": args.tab_id}
    else:
        if not sid:
            # Try to start one against the configured browser
            rc, out, err = _bsk(["session", "start", "--browser", args.browser_id, "--no-focus"], timeout=30.0)
            if rc != 0:
                _log(f"[stage-chatgpt-wake] bsk session start failed: rc={rc} err={redact_text(err).strip()}")
                return 4
            sid = out.strip().splitlines()[-1].strip()
        tab_info = find_chatgpt_tab(sid) if sid else None

    if not tab_info or not tab_info.get("tab_id"):
        _log("[stage-chatgpt-wake] no chatgpt.com tab in Jack's Chrome. Open chat.openai.com or chatgpt.com in Chrome and rerun.")
        return 2

    # 2. Build the GPT_NUDGE payload (per NUC-GPT-NUDGE-001)
    payload = wake.get("payload") or wake
    nudge = format_gpt_nudge(payload)
    if not nudge.strip():
        _log("[stage-chatgpt-wake] empty wake payload; skipping")
        return 0

    _log(f"[stage-chatgpt-wake] chatgpt tab_id={tab_info['tab_id']} url={tab_info['url']}")
    _log(f"[stage-chatgpt-wake] payload preview (first 200 chars):\n{nudge[:200]}")

    if args.dry_run:
        _log("[stage-chatgpt-wake] --dry-run set; not borrowing or filling")
        return 0

    if not sid:
        _log("[stage-chatgpt-wake] no session id; cannot borrow")
        return 4

    # 3. Borrow the tab (Jack must click Allow in Chrome)
    _log(f"[stage-chatgpt-wake] requesting borrow of tab {tab_info['tab_id']} (Jack: click Allow in Chrome)")
    borrow_res = borrow_chatgpt_tab(sid, tab_info["tab_id"], timeout=60)
    if borrow_res["rc"] != 0:
        _log(f"[stage-chatgpt-wake] borrow failed: rc={borrow_res['rc']} stderr={borrow_res['stderr']}")
        return 1

    # 4. Find composer ref via snapshot
    ref = find_composer_ref_via_snapshot(sid)
    if not ref:
        # Fallback: try common CSS selectors
        for css in ["textarea#prompt-textarea", "textarea[data-id='prompt-textarea']", "[contenteditable='true']"]:
            rc, out, err = _bsk(
                ["fill", "--session", sid, "--selector", css, "--value", nudge, "--no-clear"],
                timeout=20.0,
            )
            if rc == 0:
                _log(f"[stage-chatgpt-wake] filled via selector {css}")
                mark_staged(queue_path, wake.get("event_id"), destination=tab_info.get("url"))
                return 0
        _log("[stage-chatgpt-wake] composer not found (snapshot ref or selector)")
        return 3

    # 5. Fill (do NOT press Enter)
    fill_res = fill_composer(sid, ref, nudge)
    if fill_res["rc"] != 0:
        _log(f"[stage-chatgpt-wake] fill failed: rc={fill_res['rc']} stderr={fill_res['stderr']}")
        return 4
    _log("[stage-chatgpt-wake] OK: text staged into chatgpt.com composer. Jack: review + click Send.")
    mark_staged(queue_path, wake.get("event_id"), destination=tab_info.get("url"))
    return 0


GPT_NUDGE_TEMPLATE = """GPT_NUDGE
EVENT_ID: {event_id}
ROLE: MCODE_EXECUTOR
GENERATION: {generation}
REPO: jacjackai/novelUni
TARGET: {target_issue}
EVIDENCE_URL: {evidence_url}
ACTION: {action}
SEVERITY: {severity}
ATTN: {prompt}

(poller auto-generated; staged by tools/coordination/mcode_stage_chatgpt_wake.py from queue; Jack to review then Send.)
"""


def format_gpt_nudge(payload: dict) -> str:
    """Format a wake payload into the GPT_NUDGE block per NUC-GPT-NUDGE-001 §3."""
    return GPT_NUDGE_TEMPLATE.format(
        event_id=payload.get("event_id") or f"MCODE-WAKE-{int(time.time())}",
        generation=payload.get("generation") or 1,
        target_issue=payload.get("target_issue") or "Issue #16",
        evidence_url=payload.get("evidence_url") or "https://github.com/jacjackai/novelUni",
        action=payload.get("action") or "see NUC-INV-002 audit; verdict requested",
        severity=payload.get("severity") or "DECISION_REQUIRED",
        prompt=payload.get("prompt") or "MCode staged a wake; please read & respond on GitHub",
    )


if __name__ == "__main__":
    sys.exit(main())
