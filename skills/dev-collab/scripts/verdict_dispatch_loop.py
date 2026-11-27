"""
NUC-COORD-002 · Verdict dispatch loop (Jack 23:05 — automated mechanism).

This module is the auto-pump that connects the GitHub-side verdict
inbox to the next DSH session. Per Jack's protocol clarification
(22:00 + 23:05):

  - ChatGPT writes verdict to GitHub Issue #4 / Issue #3 / PR #5
  - scanner cron captures it into the local verdict_inbox
  - This module runs (cron / one-shot) and:
      1. Reads the inbox entries it has not yet classified.
      2. For each new entry, decides whether it is
        ACTIONABLE (REWORK item / OVERALL_PASS / explicit
        next-step instruction / commit-or-escalate directive)
        or INFORMATIONAL (FYI / acknowledgement / plan
        statement that is already done).
      3. Writes a structured action plan to
        `~/.dsh/state/nuc-coord-002-action-plan.json` so the
        next DSH session can pick it up on startup.
      4. Updates verdict_inbox cursor so the same entry is
        not re-classified.

The "automated workflow" the Jack + ChatGPT protocol describe is:
  capture (inbox) -> classify (this module) -> execute (next
  DSH session) -> commit -> post-commit digest to ChatGPT ->
  ChatGPT verdict -> back to capture.

This module only does the classify step. It does NOT itself
implement REWORK items; that still requires a DSH session with
real tool access. What it does do is make the backlog
audit-trail-discoverable so a DSH session doesn't have to re-derive
"what's pending" from raw inbox entries.

CLI usage:
  python3 tools/coordination/verdict_dispatch_loop.py
      --inbox /path/to/verdict-inbox.jsonl
      --state  /path/to/dsh-bsk-session.json       # for cursor
      --action-plan /path/to/action-plan.json
      --allow-known-actions                     # see below
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path


# Heuristic classification — ChatGPT-side terminology
# (see Issue #4 verdicts 6216623576, 6216464537, 6217190023,
# 6216989927, 6216283129, 6228222829, 6228298126, 6228499287).
# Per D3 ruling in 6228499287:
#   1. Use structured `VERDICT: <PASS|REWORK|BLOCKED>` line as the
#      authoritative signal; not body keyword counts.
#   2. If multiple VERDICT lines conflict (PASS+REWORK or REWORK+BLOCKED)
#      OR the body shows contradictory evidence, classify as
#      REVIEW_REQUIRED — never auto-act.
#   3. Head must contain a verdict-like marker; otherwise the entry
#      is not a verdict (could be a task definition / test / discussion).
#   4. match_flags kept for diagnostic only — never as authorization.
_VERDICT_LINE_RE = re.compile(r"(?im)^\s*VERDICT\s*:\s*(\S+)")
_REWORK_TOKENS = {"REWORK", "BLOCKED"}
_PASS_TOKENS = {"PASS"}
# Head-gate markers (case-fold comparison done in classify()).
_VERDICT_HEAD_MARKERS = (
    "## planner", "## 规划席",
    "## chatgpt ruling", "## chatgpt review", "## chatgpt 独立裁决",
    "## chatgpt 独立", "## chatgpt independent",
    "## planner review", "## planner verdict", "## planner ruling",
)


def classify(verdict_entry: dict) -> dict:
    """Classify a single inbox entry per D3 (ChatGPT 6228499287).

    Returns a dict with:
      - action_class: 'actionable_pass' | 'actionable_rework' |
        'actionable_blocked' | 'review_required' | 'informational'
      - priority: 'low' | 'medium' | 'high'
      - structured_verdict: the value of the LAST `VERDICT:` line, or None
      - verdict_line_count: how many `VERDICT:` lines were found
      - conflict: list[str] of contradictions (e.g. both PASS and REWORK)
      - head_is_verdict: bool
      - diagnostic: free-form diagnostic (head + verdict parse + reasoning)

    The classification is the LAST `VERDICT:` value. If the body
    contains multiple `VERDICT:` lines that disagree, the result is
    'review_required' (don't auto-act). If the head does not look
    like a verdict (no head marker matches), the entry is
    'informational' regardless of body content. Body keyword
    matches are kept only as `diagnostic` evidence; they are NOT
    used to compute the action_class directly.
    """
    head = (verdict_entry.get("head") or "").lower()
    body = (verdict_entry.get("body_excerpt") or "")

    # Step 1: head gate. If head doesn't look like a verdict rubric,
    # the entry is informational regardless of body. The head gate
    # uses case-folded markers; head is already .lower()'d.
    head_is_verdict = any(m in head for m in _VERDICT_HEAD_MARKERS)
    if not head_is_verdict:
        return {
            "action_class": "informational",
            "priority": "low",
            "structured_verdict": None,
            "verdict_line_count": 0,
            "conflict": [],
            "head_is_verdict": False,
            "diagnostic": {
                "reason": "head does not match any verdict rubric",
                "head_excerpt": head[:120],
            },
        }

    # Step 2: parse ALL `VERDICT:` lines. The LAST one wins. Multiple
    # distinct values => conflict => REVIEW_REQUIRED.
    verdict_values = [
        m.group(1).upper() for m in _VERDICT_LINE_RE.finditer(body)
    ]
    if not verdict_values:
        # Head is verdict-like but no explicit VERDICT line. Per D3 we
        # must NOT use body keyword count as the verdict — refuse to
        # auto-act.
        return {
            "action_class": "review_required",
            "priority": "high",
            "structured_verdict": None,
            "verdict_line_count": 0,
            "conflict": ["head_is_verdict_but_no_VERDICT_line"],
            "head_is_verdict": True,
            "diagnostic": {
                "reason": "head looks like a verdict but body has no "
                          "structured `VERDICT:` line; per D3 do not "
                          "auto-act on keyword counts alone",
                "head_excerpt": head[:120],
            },
        }

    last_verdict = verdict_values[-1]
    distinct = set(verdict_values)
    conflict: list[str] = []
    if len(distinct) > 1:
        # Multiple distinct verdict values — REVIEW_REQUIRED.
        conflict.append(
            f"multiple VERDICT values in body: {sorted(distinct)}"
        )
    if last_verdict == "PASS" and "REWORK" in distinct:
        conflict.append("PASS verdict co-exists with REWORK in same body")
    if last_verdict == "REWORK" and "PASS" in distinct:
        conflict.append("REWORK verdict co-exists with PASS in same body")
    if conflict:
        return {
            "action_class": "review_required",
            "priority": "high",
            "structured_verdict": last_verdict,
            "verdict_line_count": len(verdict_values),
            "conflict": conflict,
            "head_is_verdict": True,
            "diagnostic": {
                "reason": "structured VERDICT lines conflict",
                "verdict_values": verdict_values,
                "head_excerpt": head[:120],
            },
        }

    # Step 3: single, coherent VERDICT — auto-classify.
    if last_verdict == "PASS":
        return {
            "action_class": "actionable_pass",
            "priority": "low",
            "structured_verdict": "PASS",
            "verdict_line_count": len(verdict_values),
            "conflict": [],
            "head_is_verdict": True,
            "diagnostic": {
                "reason": "single coherent PASS verdict",
                "verdict_values": verdict_values,
            },
        }
    if last_verdict in ("REWORK", "BLOCKED"):
        return {
            "action_class": (
                "actionable_rework" if last_verdict == "REWORK"
                else "actionable_blocked"
            ),
            "priority": "high",
            "structured_verdict": last_verdict,
            "verdict_line_count": len(verdict_values),
            "conflict": [],
            "head_is_verdict": True,
            "diagnostic": {
                "reason": f"single coherent {last_verdict} verdict",
                "verdict_values": verdict_values,
            },
        }
    # Unknown verdict token (e.g. EXECUTE) — do not auto-act; surface
    # the raw value for human review.
    return {
        "action_class": "review_required",
        "priority": "medium",
        "structured_verdict": last_verdict,
        "verdict_line_count": len(verdict_values),
        "conflict": [f"unknown VERDICT value: {last_verdict}"],
        "head_is_verdict": True,
        "diagnostic": {
            "reason": "structured VERDICT line is not PASS/REWORK/BLOCKED",
            "verdict_values": verdict_values,
        },
    }


def _load_inbox_entries(inbox_path: Path) -> list[dict]:
    if not inbox_path.exists():
        return []
    out = []
    with inbox_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


def _load_action_plan(plan_path: Path) -> dict:
    if not plan_path.exists():
        return {"version": 1, "actions": []}
    try:
        return json.loads(plan_path.read_text(encoding="utf-8"))
    except Exception:
        return {"version": 1, "actions": []}


def _atomic_write(plan_path: Path, payload: dict) -> None:
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = plan_path.with_suffix(plan_path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, plan_path)
    # The action list and its cursor are one atomic record. Flush the
    # containing directory so the rename is durable before this run treats
    # the new cursor as acknowledged on a subsequent invocation.
    dir_fd = os.open(str(plan_path.parent), os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def run(
    *,
    inbox_path: Path,
    state_path: Path,
    action_plan_path: Path,
    dry_run: bool = False,
) -> dict:
    """Read inbox entries not yet classified, classify them, and
    append actionable ones to the action plan.

    `state_path` is a side-state file (e.g. dsh-bsk-session.json
    or a dedicated state file) that stores the highest
    `inbox_seq` we've already classified. We refuse to re-classify
    entries with seq <= that cursor.
    """
    state = {}
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            state = {}
    # Cursor precedence: state file's dispatched_inbox_seq > plan
    # file's dispatched_inbox_seq > 0. The plan-file cursor is the
    # primary source of truth (we just rewrote it on the previous
    # run). The state-file cursor exists for the rare case the plan
    # was rotated or lost.
    plan = _load_action_plan(action_plan_path)
    cursor = max(
        int(state.get("dispatched_inbox_seq") or 0),
        int(plan.get("dispatched_inbox_seq") or 0),
    )

    entries = _load_inbox_entries(inbox_path)
    new_entries = [e for e in entries if int(e.get("inbox_seq") or 0) > cursor]
    # Dedup by gh_comment_id against existing actions in the plan.
    existing_ids = {a.get("gh_comment_id") for a in plan["actions"]}
    new_entries = [e for e in new_entries
                  if e.get("gh_comment_id") not in existing_ids]

    new_actions: list[dict] = []
    new_cursor = cursor
    for e in new_entries:
        if e.get("gh_comment_id") in existing_ids:
            continue
        cls = classify(e)
        action = {
            "gh_comment_id": e.get("gh_comment_id"),
            "inbox_seq": e.get("inbox_seq"),
            "source_repo": e.get("source_repo"),
            "source_issue": e.get("source_issue"),
            "created_at": e.get("created_at"),
            "received_at": e.get("received_at"),
            "head": e.get("head"),
            "action_class": cls["action_class"],
            "priority": cls["priority"],
            "match_flags": cls.get("diagnostic", {}),
            "structured_verdict": cls.get("structured_verdict"),
            "verdict_line_count": cls.get("verdict_line_count", 0),
            "conflict": cls.get("conflict", []),
            "head_is_verdict": cls.get("head_is_verdict", False),
            "keywords_matched": e.get("keywords_matched", []),
            "classified_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                          time.gmtime()),
        }
        plan["actions"].append(action)
        new_actions.append(action)
        new_cursor = max(new_cursor, int(e.get("inbox_seq") or 0))

    if not dry_run and new_actions:
        plan["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                            time.gmtime())
        # Persist the cursor IN the plan file itself (single source
        # of truth) so the next dispatch run skips already-classified
        # entries. Re-runs are idempotent.
        plan["dispatched_inbox_seq"] = new_cursor
        _atomic_write(action_plan_path, plan)

    return {
        "scanned": len(entries),
        "new": len(new_entries),
        "classified_actionable": sum(
            1 for a in new_actions
            if a["action_class"].startswith("actionable_")),
        "classified_informational": sum(
            1 for a in new_actions
            if a["action_class"] == "informational"),
        "classified_ambiguous": sum(
            1 for a in new_actions
            if a["action_class"] == "ambiguous"),
        "new_cursor": new_cursor,
        "actions_appended": len(new_actions),
        "plan_path": str(action_plan_path),
        "dry_run": dry_run,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verdict inbox → action plan (auto dispatcher)")
    parser.add_argument("--inbox", required=True,
                        help="verdict_inbox.jsonl path")
    parser.add_argument("--state",
                        default=str(Path.home() / ".dsh" / "state"
                                    / "dsh-bsk-session.json"),
                        help="state file holding dispatched_inbox_seq cursor")
    parser.add_argument("--action-plan",
                        default=str(Path.home() / ".dsh" / "state"
                                    / "nuc-coord-002-action-plan.json"),
                        help="where to write the classified action plan")
    parser.add_argument("--dry-run", action="store_true",
                        help="classify but do not write plan file")
    args = parser.parse_args(argv)

    out = run(
        inbox_path=Path(args.inbox),
        state_path=Path(args.state),
        action_plan_path=Path(args.action_plan),
        dry_run=args.dry_run,
    )
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
