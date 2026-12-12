#!/usr/bin/env python3
"""wake_seats.py — the missing "wake a seat" hop for NUC-COORD-002.

WHY THIS EXISTS
---------------
Measured 2026-10-18: the coordination chain had *collection* automation
(cron pollers every 2/5 min, cursor advancing, failures=0) but **no
actuator**. `verdict_dispatch_loop.py` only classifies inbox -> action plan
(141 rows, 0 with a status); the DSH scanner runs with `--dispatch dry-run`,
which writes the payload to `~/.dsh/state/nue-nudges-dsh/` and then calls
`mark_processed()` — i.e. the work is dropped while the ledger records it as
done. Nothing anywhere could start an agent turn. Qoder measured the same
wall from its side ("233 scheduler runs, 0 Qoder turns started") and MCode
too ("poller ran 9h, session silent 9h").

This script is that actuator: when new events need a seat to act, it
delivers a brief to that seat's DSH session, which starts a turn.

CONTRACT
--------
  - **Dry-run by default.** `--live` is required to actually deliver.
    (The BSK/dry-run gate stays untouched; this hop is independent.)
  - **Dedupe by construction** (§26-L1): each action's inbox_seq wakes at
    most once; re-running over the same event set must add ZERO new
    deliveries. Verified by the paired dry/live self-test.
  - **`accepted:true` != delivered** (dsh-control §3.5): every live wake
    records its `delivery_id` and reconciles it with
    `session prompt-status` (spliced + consumed = delivered).
  - **Three-state separation** (§27-E5): a delivery is recorded as one of
    `delivered` / `spliced-not-consumed` / `delivery_unverified` /
    `delivery_failed`. A failed channel is never recorded as "0 items".
    (Independent verifier 2026-10-18: the docstring said "three-state"
    while the code emits FOUR outcomes — `deliver()` returns
    `delivery_unverified` when `prompt-status` itself cannot be read.
    Corrected here; the classification of *why nothing was woken* is a
    separate breakdown, see `classify_skips`.)
  - **Attempt vs confirmation are named differently**: the log/state use
    `attempted_inbox_seqs` (every attempt, for the retry window) and
    `confirmed_inbox_seqs` / `woken_inbox_seqs` (delivered only). The old
    log wrote `woke_inbox_seqs` on EVERY attempt, so a delivery the
    verifier proved was consumed showed up in the log as
    `status=spliced-not-consumed, woke_inbox_seqs=[14]` — the field name
    said "woke" while the status said otherwise.
  - **Anti-runaway** (dsh-control §7): max wakes per run, per-seat
    cooldown, and a stop after N consecutive failures.

EXIT CODES
  0 nothing to do / dry-run report emitted
  1 usage
  2 wake state file unreadable
  3 seat session not resolvable
  4 a live delivery failed
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

STATE_DIR = Path.home() / ".dsh" / "state"
DEFAULT_PLAN = STATE_DIR / "nuc-coord-002-action-plan.json"
DEFAULT_WAKE_STATE = STATE_DIR / "nuc-coord-002-wake-state.json"
DEFAULT_SEAT_STATE = STATE_DIR / "novelUni-coord-002-dsh.json"
WAKE_LOG = STATE_DIR / "nue-wake-log.jsonl"
BRIEF_DIR = STATE_DIR / "nue-wake-briefs"

# Only these classes justify interrupting a seat.
ACTIONABLE_CLASSES = {
    "review_required",
    "actionable_pass",
    "actionable_rework",
    "actionable_blocked",
    "actionable_new",
}

_EVENT_ID_RE = re.compile(r"EVENT_ID:\s*([A-Za-z0-9_.:-]+)")


def norm_id(v) -> str:
    """Normalise a GitHub comment id / event id for set comparison.

    Seat ledgers store ids as ints in some versions and strings in others
    (measured: `processed_comment_ids` holds ints, the action plan holds
    `gh_comment_id` as a string), so both sides go through `str()`.
    """
    if v is None:
        return ""
    return str(v).strip()


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def log_wake(record: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with WAKE_LOG.open("a") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def save_wake_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2))


def build_wake_record(*, seat: str, session_id: str, running: bool,
                      batch: list[dict], verdict: str, detail: str,
                      suppressed: int, baseline: int, skips: dict,
                      ledger_ok: bool) -> dict:
    """The audit record for one live attempt.

    `attempted_inbox_seqs` and `confirmed_inbox_seqs` are DELIBERATELY
    different fields. The first version wrote a single `woke_inbox_seqs`
    on every attempt, so the delivery an independent verifier later proved
    had been consumed appeared in the log as
    `status=spliced-not-consumed, woke_inbox_seqs=[14]` — the field name
    asserted "woke" while the status said otherwise, which is exactly the
    kind of ledger drift §26-L5 exists to prevent.
    """
    seqs = [a.get("inbox_seq") for a in batch]
    return {
        "seat": seat,
        "session_id": session_id,
        "session_was_running": running,
        "mode": "queue" if running else "direct",
        "attempted_inbox_seqs": seqs,
        "confirmed_inbox_seqs": seqs if verdict == "delivered" else [],
        "suppressed": suppressed,
        "baseline_inbox_seq": baseline,
        "skips": skips,
        "seat_ledger_available": ledger_ok,
        "status": verdict,
        "detail": detail,
        "ts": now_iso(),
    }


def dshctl_path() -> str:
    p = os.environ.get("DSHCTL")
    if p and Path(p).exists():
        return p
    cand = Path.home() / ".agents" / "skills" / "dsh-control" / "scripts" / "dshctl.py"
    if cand.exists():
        return str(cand)
    found = shutil.which("dshctl")
    if found:
        return found
    sys.stderr.write("[wake] dshctl not found (set DSHCTL)\n")
    sys.exit(3)


def run_dshctl(args: list[str], *, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["python3", dshctl_path(), *args],
        capture_output=True, text=True, timeout=timeout,
    )


def load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top-level JSON value must be an object")
        return data
    except Exception as exc:
        sys.stderr.write(f"[wake] cannot read {path}: {exc}\n")
        sys.exit(2)


def load_seat_ledger(path: Path) -> tuple[set[str], set[str], bool]:
    """Read the *seat's own* processed ledger.

    Returns (processed_comment_ids, processed_event_ids, available).

    WHY THIS EXISTS (found by the woken seat itself, 2026-10-18, and
    confirmed against the live files): the first version of this script
    selected work purely from the action-plan cursor, so it re-woke
    `inbox_seq=14` — an event the seat had already answered two days
    earlier (comment 6205930399, present in
    `processed_comment_ids`). The plan carries **0 status fields** on
    141 rows, so "already closed" and "brand new" look identical to a
    cursor-only selector; 22 rows were actionable and every one of them
    would have been re-woken as the cursor advanced. A wake hop that
    re-delivers settled work is worse than no wake hop.

    `available=False` means the ledger could not be read: the caller
    still runs, but reports the fact instead of pretending the
    suppression filter was applied (three-state separation, §27-E5).
    """
    try:
        d = json.loads(path.read_text())
    except Exception:
        return set(), set(), False
    cmts = {norm_id(x) for x in (d.get("processed_comment_ids") or [])}
    evts = {norm_id(x) for x in (d.get("processed_event_ids") or [])}
    return {c for c in cmts if c}, {e for e in evts if e}, True


def action_event_id(a: dict) -> str:
    """Best-effort EVENT_ID for a plan row (rows have no event_id field)."""
    for key in ("event_id", "source_event_id"):
        if a.get(key):
            return norm_id(a[key])
    m = _EVENT_ID_RE.search(a.get("head") or "")
    return norm_id(m.group(1)) if m else ""


def pending_actions(plan: dict, wake_state: dict,
                    processed_comments: set[str] | None = None,
                    processed_events: set[str] | None = None,
                    retry_after_min: int = 60, now: float | None = None,
                    baseline_inbox_seq: int | None = None,
                    ) -> list[dict]:
    """Actionable rows that justify waking a seat right now.

    Four suppression layers, in order of authority:
      1. the seat's own ledger (`processed_comment_ids` /
         `processed_event_ids`) — the work is already DONE;
      2. the **install baseline** (`baseline_inbox_seq`) — the actuator
         does not replay the historical backlog. Measured 2026-10-18
         against the live plan: 22 actionable rows existed on install,
         20 of them still unsuppressed, i.e. a cursor-only actuator
         would have started ~20 seat turns of old work, one per tick.
         A wake hop exists to notify a seat about NEW events, not to
         re-litigate the archive;
      3. confirmed wakes (`woken_inbox_seqs`) and the wake cursor;
      4. recent unconfirmed attempts (`attempted_inbox_seqs`), which are
         re-attempted only after `retry_after_min` minutes so a single
         un-consumed delivery cannot loop every cron tick.

    Note layers 2-4 are *reported* by the caller, never silently dropped:
    the skipped-backlog count is part of every run's output.
    """
    cursor = int(wake_state.get("wake_cursor_inbox_seq") or 0)
    if baseline_inbox_seq is None:
        baseline_inbox_seq = int(wake_state.get("baseline_inbox_seq") or 0)
    floor = max(cursor, int(baseline_inbox_seq or 0))
    woken = {int(x) for x in (wake_state.get("woken_inbox_seqs") or [])}
    attempted = wake_state.get("attempted_inbox_seqs") or {}
    now = time.time() if now is None else now
    # Normalise BOTH sides: ledger files have carried ids as ints in some
    # versions and as strings in others (the live seat ledger stores ints
    # while the plan stores strings).
    processed_comments = {norm_id(x) for x in (processed_comments or set())}
    processed_events = {norm_id(x) for x in (processed_events or set())}

    out = []
    for a in plan.get("actions", []):
        seq = int(a.get("inbox_seq") or 0)
        if seq <= floor or seq in woken:
            continue
        if a.get("action_class") not in ACTIONABLE_CLASSES:
            continue
        # (1) already handled by the seat itself → never re-wake
        if processed_comments and norm_id(a.get("gh_comment_id")) in processed_comments:
            continue
        eid = action_event_id(a)
        if eid and processed_events and eid in processed_events:
            continue
        # (4) recent unconfirmed attempt → wait out the retry window
        prev = attempted.get(str(seq))
        if prev:
            try:
                if now - float(prev) < retry_after_min * 60:
                    continue
            except (TypeError, ValueError):
                pass
        out.append(a)
    out.sort(key=lambda a: int(a.get("inbox_seq") or 0))
    return out


def classify_skips(plan: dict, wake_state: dict,
                   processed_comments: set[str] | None = None,
                   processed_events: set[str] | None = None,
                   baseline_inbox_seq: int | None = None,
                   retry_after_min: int = 60, now: float | None = None) -> dict:
    """Explain why actionable rows are NOT being woken (three-state, §27-E5).

    A run that wakes nothing must be able to say *why*, and must not
    report "0 actionable" when the truth is "20 actionable, 20 suppressed".
    """
    if baseline_inbox_seq is None:
        baseline_inbox_seq = int(wake_state.get("baseline_inbox_seq") or 0)
    floor = max(int(wake_state.get("wake_cursor_inbox_seq") or 0),
                int(baseline_inbox_seq or 0))
    now = time.time() if now is None else now
    processed_comments = {norm_id(x) for x in (processed_comments or set())}
    processed_events = {norm_id(x) for x in (processed_events or set())}
    woken = {int(x) for x in (wake_state.get("woken_inbox_seqs") or [])}
    attempted = wake_state.get("attempted_inbox_seqs") or {}
    counts = {"actionable_total": 0, "pre_baseline": 0,
              "already_woken": 0, "seat_ledger_processed": 0,
              "retry_window": 0, "wakeable": 0}
    for a in plan.get("actions", []):
        if a.get("action_class") not in ACTIONABLE_CLASSES:
            continue
        counts["actionable_total"] += 1
        seq = int(a.get("inbox_seq") or 0)
        if seq <= floor:
            counts["pre_baseline"] += 1
            continue
        if seq in woken:
            counts["already_woken"] += 1
            continue
        if (processed_comments
                and norm_id(a.get("gh_comment_id")) in processed_comments) or (
                processed_events
                and action_event_id(a) in processed_events):
            counts["seat_ledger_processed"] += 1
            continue
        prev = attempted.get(str(seq))
        if prev:
            try:
                if now - float(prev) < retry_after_min * 60:
                    counts["retry_window"] += 1
                    continue
            except (TypeError, ValueError):
                pass
        counts["wakeable"] += 1
    return counts


def resolve_seat_session(args) -> str:
    if args.seat_session:
        return args.seat_session
    if not args.seat_title or not args.workspace:
        sys.stderr.write(
            "[wake] need --seat-session, or (--seat-title + --workspace)\n")
        sys.exit(3)
    p = run_dshctl(["session", "find", args.seat_title,
                    "--workspace", args.workspace, "--create"])
    if p.returncode != 0:
        sys.stderr.write(f"[wake] session find failed: {p.stderr[:200]}\n")
        sys.exit(3)
    try:
        d = json.loads(p.stdout)
    except json.JSONDecodeError:
        sys.stderr.write(f"[wake] session find non-json: {p.stdout[:200]}\n")
        sys.exit(3)
    sid = d.get("sessionId") or (d.get("session") or {}).get("sessionId")
    if not sid:
        sys.stderr.write(f"[wake] no sessionId in find result: {p.stdout[:200]}\n")
        sys.exit(3)
    return sid


def session_running(sid: str) -> bool | None:
    """Return True/False only when the session list was read successfully.

    None means the state is unknown. Treating a failed or malformed
    `dshctl session list` as False can select direct delivery when queue
    mode is required, so callers must fail closed on None.
    """
    p = run_dshctl(["session", "list"])
    if p.returncode != 0:
        return None
    try:
        d = json.loads(p.stdout)
    except json.JSONDecodeError:
        return None
    items = d.get("items")
    if not isinstance(items, list):
        return None
    for s in items:
        if isinstance(s, dict) and s.get("sessionId") == sid:
            if not isinstance(s.get("running"), bool):
                return None
            return s["running"]
    # A successful list that omits the resolved session is not proof that
    # the session is stopped; its identity/state may have changed meanwhile.
    return None


def build_brief(actions: list[dict], seat: str, plan_path: Path) -> str:
    lines = [
        f"[NUC-COORD-002 WAKE] 席位 {seat} 有 {len(actions)} 件待处理事项",
        "",
        "这是协调链的唤醒投递(不是普通聊天)。请按事项逐条处理,"
        "处理结果写回对应 GitHub 评论,并在回复里给出证据链接。",
        "",
        f"来源: {plan_path}",
        "",
    ]
    for a in actions:
        lines.append(f"--- inbox_seq={a.get('inbox_seq')} "
                     f"class={a.get('action_class')} "
                     f"priority={a.get('priority')} ---")
        cid = a.get("gh_comment_id")
        if cid:
            lines.append(f"GitHub 评论: https://github.com/jacjackai/novelUni/"
                         f"issues/{a.get('source_issue', 4)}#issuecomment-{cid}")
        lines.append(f"标题: {a.get('head', '')}")
        body = (a.get("body_excerpt") or "").strip()
        if body:
            lines.append("摘录:")
            lines.append(body[:1200])
        lines.append("")
    lines.extend([
        "---",
        "纪律:无副作用优先;不确定就标注 UNCERTAIN/BLOCKED,不要伪报成功;",
        "禁止 live dispatch / --apply / 会话轮换,除非另获授权。",
    ])
    return "\n".join(lines)


def deliver(sid: str, brief: str, *, running: bool,
            poll_s: int = 90) -> tuple[str, str]:
    """Returns (verdict, detail). Never raises for a channel failure."""
    BRIEF_DIR.mkdir(parents=True, exist_ok=True)
    brief_path = BRIEF_DIR / f"wake-{int(time.time())}.md"
    brief_path.write_text(brief, encoding="utf-8")

    args = ["session", "prompt", sid, "-f", str(brief_path), "--yes"]
    if running:
        # dsh-control §3: a running session requires an explicit mode,
        # and --queue is the default preference.
        args.insert(3, "--queue")
    p = run_dshctl(args, timeout=180)
    if p.returncode != 0:
        return "delivery_failed", f"rc={p.returncode} {p.stderr[:200]}"

    m = re.search(r"delivery_id:\s*(\S+)", p.stderr or "")
    if not m:
        return "delivery_failed", f"no delivery_id in output: {p.stderr[:200]}"
    did = m.group(1)

    # Consumption is ASYNCHRONOUS: an immediate prompt-status read returns
    # "spliced-not-consumed" for a delivery the seat simply has not picked
    # up yet (measured 2026-10-18: first read said spliced-not-consumed,
    # the seat then ran the turn). Poll until consumed or the window ends;
    # never classify a slow seat as a failed channel.
    deadline = time.time() + max(0, poll_s)
    sd = {}
    while True:
        st = run_dshctl(["session", "prompt-status", did], timeout=120)
        if st.returncode != 0:
            return ("delivery_unverified",
                    f"delivery_id={did} status rc={st.returncode} {st.stderr[:120]}")
        try:
            sd = json.loads(st.stdout)
        except json.JSONDecodeError:
            return "delivery_unverified", f"delivery_id={did} status non-json"
        verdict = sd.get("verdict") or "unknown"
        if verdict == "delivered" or time.time() >= deadline:
            break
        time.sleep(3)
    verdict = sd.get("verdict") or "unknown"
    if verdict == "delivered":
        return ("delivered",
                f"delivery_id={did} spliced={sd.get('spliced')} "
                f"consumed={sd.get('consumed')}")
    return ("spliced-not-consumed",
            f"delivery_id={did} verdict={verdict} after {poll_s}s "
            f"(seat slow, not a channel failure)")


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Wake a coordination seat when new actionable events land")
    ap.add_argument("--plan", default=str(DEFAULT_PLAN))
    ap.add_argument("--wake-state", default=str(DEFAULT_WAKE_STATE))
    ap.add_argument("--seat-state", default=str(DEFAULT_SEAT_STATE),
                    help="the seat's own runtime ledger (processed_comment_ids "
                         "/ processed_event_ids) used to suppress re-waking "
                         "work the seat already closed")
    ap.add_argument("--retry-after-min", type=int, default=60,
                    help="minutes before an UNCONFIRMED wake attempt is retried "
                         "(keeps one spliced-but-slow delivery from looping "
                         "every cron tick)")
    ap.add_argument("--seat", default="DSH_EXECUTOR")
    ap.add_argument("--seat-session", default=None,
                    help="explicit DSH session id for the seat")
    ap.add_argument("--seat-title", default=None,
                    help="seat 工位 title (resolved/created via dshctl session find)")
    ap.add_argument("--workspace", default=None,
                    help="workspace id, required with --seat-title")
    ap.add_argument("--live", action="store_true",
                    help="actually deliver (default: dry-run report only)")
    ap.add_argument("--max-wakes", type=int, default=1,
                    help="max deliveries per run (anti-runaway)")
    ap.add_argument("--cooldown-min", type=int, default=15,
                    help="min minutes between live wakes to the same seat")
    ap.add_argument("--max-consecutive-failures", type=int, default=2)
    ap.add_argument("--consume-timeout", type=int, default=90,
                    help="seconds to wait for the seat to CONSUME the "
                         "delivery (prompt-status 'delivered')")
    ap.add_argument("--baseline-inbox-seq", type=int, default=None,
                    help="explicit install baseline: events with a smaller "
                         "inbox_seq are treated as archive, never woken")
    ap.add_argument("--no-baseline", action="store_true",
                    help="disable the install baseline (deliberate backlog "
                         "replay only; NOT the default)")
    args = ap.parse_args()

    plan_path = Path(args.plan)
    wake_state_path = Path(args.wake_state)
    plan = load_json(plan_path) if plan_path.exists() else {"actions": []}
    wake_state = load_json(wake_state_path) if wake_state_path.exists() else {}

    p_comments, p_events, ledger_ok = load_seat_ledger(Path(args.seat_state))
    all_actionable = [
        a for a in plan.get("actions", [])
        if a.get("action_class") in ACTIONABLE_CLASSES
    ]

    # --- install baseline -------------------------------------------------
    # A wake hop notifies a seat about NEW events; it must not replay the
    # archive (measured: 22 actionable rows on install, 20 unsuppressed).
    # Like a log tailer, the actuator starts at "now" unless told otherwise.
    max_seq = max([int(a.get("inbox_seq") or 0)
                   for a in plan.get("actions", [])] or [0])
    if args.no_baseline:
        baseline, baseline_note = 0, "disabled_by_flag"
    elif args.baseline_inbox_seq is not None:
        baseline, baseline_note = int(args.baseline_inbox_seq), "explicit_flag"
    elif wake_state.get("baseline_inbox_seq") is not None:
        baseline, baseline_note = int(wake_state["baseline_inbox_seq"]), "persisted"
    else:
        baseline, baseline_note = max_seq, "established_now"
    wake_state["baseline_inbox_seq"] = baseline
    if baseline_note == "established_now":
        wake_state["baseline_established_at"] = now_iso()

    skips = classify_skips(plan, wake_state, p_comments, p_events,
                           baseline_inbox_seq=baseline,
                           retry_after_min=args.retry_after_min)
    pending = pending_actions(plan, wake_state, p_comments, p_events,
                              retry_after_min=args.retry_after_min,
                              baseline_inbox_seq=baseline)
    suppressed = len(all_actionable) - len(pending)
    common = {
        "seat": args.seat,
        "baseline_inbox_seq": baseline,
        "baseline_note": baseline_note,
        "baseline_max_inbox_seq_in_plan": max_seq,
        "seat_ledger_available": ledger_ok,
        "seat_ledger_processed_comments": len(p_comments),
        "wake_cursor_inbox_seq": wake_state.get("wake_cursor_inbox_seq"),
        "skips": skips,
        "ts": now_iso(),
    }

    if not pending:
        # live mode must still persist the baseline it just established
        if args.live and baseline_note in ("established_now", "explicit_flag"):
            save_wake_state(wake_state_path, wake_state)
        print(json.dumps(dict({"status": "nothing_to_wake",
                              "suppressed": suppressed}, **common),
                        ensure_ascii=False))
        return

    if not args.live:
        print(json.dumps(dict({
            "status": "dry_run_would_wake",
            "count": len(pending),
            "inbox_seqs": [a.get("inbox_seq") for a in pending],
            "classes": sorted({a.get("action_class") for a in pending}),
            "suppressed": suppressed,
        }, **common), ensure_ascii=False))
        return

    # anti-runaway: cooldown
    last = wake_state.get("last_wake_at_epoch") or 0
    if time.time() - float(last) < args.cooldown_min * 60:
        print(json.dumps({
            "status": "cooldown",
            "seat": args.seat,
            "seconds_remaining": int(args.cooldown_min * 60 -
                                     (time.time() - float(last))),
            "ts": now_iso(),
        }, ensure_ascii=False))
        return
    if int(wake_state.get("consecutive_failures") or 0) >= args.max_consecutive_failures:
        print(json.dumps({
            "status": "halted_after_failures",
            "seat": args.seat,
            "consecutive_failures": wake_state.get("consecutive_failures"),
            "ts": now_iso(),
        }, ensure_ascii=False))
        return

    sid = resolve_seat_session(args)
    batch = pending[: max(1, args.max_wakes)]
    running = session_running(sid)
    if running is None:
        # Do not turn an unavailable session-state read into direct delivery.
        # Persist the baseline decision, but leave the candidate unattempted
        # so a later healthy tick can safely retry it.
        save_wake_state(wake_state_path, wake_state)
        print(json.dumps({
            "status": "session_state_unavailable",
            "seat": args.seat,
            "session_id": sid,
            "delivery_attempted": False,
            "ts": now_iso(),
        }, ensure_ascii=False))
        sys.exit(4)

    brief = build_brief(batch, args.seat, plan_path)
    verdict, detail = deliver(sid, brief, running=running,
                              poll_s=args.consume_timeout)

    record = build_wake_record(
        seat=args.seat, session_id=sid, running=running, batch=batch,
        verdict=verdict, detail=detail, suppressed=suppressed,
        baseline=baseline, skips=skips, ledger_ok=ledger_ok)
    log_wake(record)

    # Every live attempt is stamped (not just the successful ones) so a
    # delivery that was spliced-but-not-yet-consumed cannot be re-sent on
    # the next tick. `woken_inbox_seqs` still means "confirmed delivered"
    # only — a failed wake must not silently consume the event.
    attempted = dict(wake_state.get("attempted_inbox_seqs") or {})
    for a in batch:
        attempted[str(a.get("inbox_seq"))] = time.time()
    # keep the map bounded (anti-runaway: the state file must not grow forever)
    if len(attempted) > 500:
        for k in sorted(attempted, key=lambda k: attempted[k])[:len(attempted) - 500]:
            attempted.pop(k, None)
    wake_state["attempted_inbox_seqs"] = attempted

    # advance state ONLY on a confirmed delivery — a failed wake must not
    # silently consume the event (that was the dry-run bug all over again)
    if verdict == "delivered":
        wake_state["woken_inbox_seqs"] = sorted(
            set(wake_state.get("woken_inbox_seqs") or [])
            | {a.get("inbox_seq") for a in batch}
        )
        wake_state["wake_cursor_inbox_seq"] = max(
            [int(wake_state.get("wake_cursor_inbox_seq") or 0)]
            + [int(a.get("inbox_seq") or 0) for a in batch]
        )
        wake_state["last_wake_at_epoch"] = time.time()
        wake_state["consecutive_failures"] = 0
    else:
        wake_state["consecutive_failures"] = int(
            wake_state.get("consecutive_failures") or 0) + 1
    save_wake_state(wake_state_path, wake_state)

    print(json.dumps(record, ensure_ascii=False))
    if verdict != "delivered":
        sys.exit(4)


if __name__ == "__main__":
    main()