#!/usr/bin/env python3
"""Task-pool wake hook with R5 persistent idempotency (NUC-COLLAB-SKILL-004).

Called by the watchdog (hook_command adapter) as::

    python3 planner_wake_hook.py '{event_json}'

Before delivering anything it consults the persistent wake-event store:

  - READBACK_CONFIRMED for this EVENT_ID      -> skip (already delivered)
  - SENT_UNCONFIRMED within the resend window -> skip (a retry may loop)
  - GAVE_UP / max attempts                    -> skip (never blind-retry)

Otherwise it starts its own bsk session, delivers via ``bsk_gpt_nudge``
(which owns the strict generation gate and the same-EVENT_ID readback),
records SENT_UNCONFIRMED / READBACK_CONFIRMED / FAILED in the store, and
stops its session.

Exit codes: 0 delivered-or-legitimately-skipped; 3 sent-unconfirmed;
4/5/8 forwarded nudge failures; 2 channel error. Delivery-state reporting
follows R5 vocabulary: a state is only claimed when its evidence exists —
otherwise it is reported UNVERIFIED/UNCERTAIN.
"""
from __future__ import annotations

import argparse
import json
import sys
import subprocess
from pathlib import Path

from wake_event_store import WakeEventStore

DEFAULT_STORE = Path.home() / ".dsh" / "state" / "nue-wake-events.jsonl"
BROWSER = "66a21a28"
REPO_ROOT = Path(__file__).resolve().parents[2]
_COMMITTED_CONFIG = REPO_ROOT / "docs" / "coordination" / "GPT_PLANNER_BSK_TARGET.json"
_LOCAL_CONFIG = REPO_ROOT / ".local" / "nuc" / "gpt_planner_bsk_target.json"
CONFIG = _COMMITTED_CONFIG if _COMMITTED_CONFIG.exists() or not _LOCAL_CONFIG.exists() else _LOCAL_CONFIG
NUDGE = Path(__file__).resolve().parent / "bsk_gpt_nudge_with_migration.py"
POOL_ISSUE = "https://github.com/jacjackai/novelUni/issues/21"


def get_target_url(config_path: Path = CONFIG) -> str:
    """Read the current target URL from the canonical target config."""
    try:
        data = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"planner target config unreadable: {type(exc).__name__}") from exc
    target = data.get("GPT_PLANNER_BSK_TARGET")
    if not isinstance(target, dict):
        raise ValueError("planner target config lacks GPT_PLANNER_BSK_TARGET object")
    url = target.get("url") or target.get("canonical_url")
    if not url:
        raise ValueError("planner target config lacks url")
    return str(url)


def _bsk(*args, timeout=120):
    import subprocess
    return subprocess.run(["bsk", *args], capture_output=True, text=True,
                          timeout=timeout)


def active_target_generation(config_path: Path = CONFIG) -> str:
    """Read the current ACTIVE planner generation from the canonical target config."""
    try:
        data = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"planner target config unreadable: {type(exc).__name__}") from exc
    target = data.get("GPT_PLANNER_BSK_TARGET")
    if not isinstance(target, dict):
        raise ValueError("planner target config lacks GPT_PLANNER_BSK_TARGET object")
    generation = target.get("generation")
    status = str(target.get("status") or "").upper()
    if status != "ACTIVE" or isinstance(generation, bool) or not isinstance(generation, int) or generation < 1:
        raise ValueError("planner target must declare a positive integer generation and status ACTIVE")
    return str(generation)


def run_hook(event_json: str, store: WakeEventStore, target_url: str,
             session_factory=None, dry_run: bool = False,
             nudge_timeout: int = 1200, browser: str = "66a21a28",
             sandbox: bool = False) -> tuple[int, dict]:
    """Deliver-or-skip one wake. Returns (exit_code, result_dict)."""
    try:
        ev = json.loads(event_json)
    except json.JSONDecodeError as exc:
        return 6, {"status": "USAGE", "detail": f"bad event_json: {exc}"}
    if not isinstance(ev, dict):
        return 6, {"status": "USAGE", "detail": "event_json must be a JSON object"}
    raw_event_id = ev.get("event_id") or ev.get("EVENT_ID")
    event_id = str(raw_event_id).strip() if raw_event_id is not None else ""
    if not event_id:
        return 6, {"status": "USAGE", "detail": "missing EVENT_ID"}
    issues = ev.get("claimable_issue_numbers") or []

    if dry_run:
        return 0, {"status": "DRY_RUN", "event_id": event_id,
                   "target": target_url,
                   "note": "would consult store and deliver now; nothing sent, nothing recorded"}
    snap = store.begin(event_id, {"claimable": issues})
    if snap.get("skip"):
        result = {"status": "DEDUP_SKIPPED", "event_id": event_id,
                  "skip_reason": snap.get("skip_reason"),
                  "state": snap.get("state"), "attempts": snap.get("attempts"),
                  "delivered": False}
        if snap.get("skip_reason") == "store_corrupted_lines":
            result["corrupted_lines"] = snap.get("corrupted_lines", 0)
        return 0, result
    if sandbox:
        # Exercise durable event bookkeeping without starting BSK or sending a
        # message. This is explicitly NOT delivery evidence and remains retryable.
        store.transition(event_id, "FAILED",
                         {"why": "sandbox_delivery_stubbed", "delivered": False})
        return 3, {"status": "SANDBOX_NOT_DELIVERED", "event_id": event_id,
                   "delivered": False}
    try:
        generation = active_target_generation()
    except ValueError as exc:
        store.transition(event_id, "FAILED",
                         {"why": "planner_target_config_invalid", "detail": str(exc)})
        return 2, {"status": "CONFIG_ERROR", "event_id": event_id,
                   "delivered": False, "detail": str(exc)}
    session_factory = session_factory or (lambda: _bsk("session", "start",
                                                       "--browser", browser,
                                                       "--no-focus"))
    p = session_factory()
    code = (p.stdout.strip().splitlines() or [""])[-1].strip()
    if p.returncode != 0 or not code:
        store.transition(event_id, "FAILED", {"why": "session_start_failed"})
        return 2, {"status": "CHANNEL_ERROR", "detail": (p.stderr or p.stdout)[:200]}

    extra = (f"claimable_issue_numbers={issues}; claimable_count={ev.get('claimable_count')}; "
             f"threshold={ev.get('threshold')}; 任务池低于阈值，请规划下一批任务"
             "（label qoder-plan，含 SCOPE/ACCEPTANCE/EVIDENCE 段与 STATUS: CLAIMABLE 机读标记）")
    try:
        r = subprocess.run(
            [sys.executable, str(NUDGE), "--config", str(CONFIG),
             "--target-url", target_url, "--session", code,
             "--event-id", event_id, "--role", "DSH_EXECUTOR",
             "--generation", generation, "--target", str(ev.get("target") or "task pool"),
             "--evidence-url", str(ev.get("evidence_url") or POOL_ISSUE), "--action", "TASK_POOL_LOW_WAKE",
             "--severity", "INFO", "--extra", extra, "--wait", "300"],
            capture_output=True, text=True, timeout=nudge_timeout)
    except subprocess.TimeoutExpired:
        store.transition(event_id, "SENT_UNCONFIRMED",
                         {"why": "nudge_timeout", "unverified": True})
        return 3, {"status": "SENT_UNCONFIRMED", "event_id": event_id,
                   "unverified": True, "detail": "nudge subprocess timed out"}
    finally:
        _bsk("session", "stop", code)

    out = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else (r.stderr or "")[:200]
    try:
        parsed = json.loads(out)
    except json.JSONDecodeError:
        parsed = {"raw": out[:200]}
    status = parsed.get("status")
    if r.returncode == 0 and status == "READBACK_CONFIRMED":
        store.transition(event_id, "SENT_UNCONFIRMED", {"why": "sent"})
        store.transition(event_id, "READBACK_CONFIRMED",
                         {"evidence": "planner echoed the same EVENT_ID"})
        return 0, {"status": "READBACK_CONFIRMED", "event_id": event_id,
                   "delivered": True, "nudge": parsed}
    if status == "CHANNEL_ERROR_THREAD_EXHAUSTED":
        store.transition(event_id, "FAILED",
                         {"why": "thread_exhausted", "detail": out[:200]})
        return 7, {"status": "FAILED_THREAD_EXHAUSTED", "event_id": event_id}
    if r.returncode == 3 or status == "SENT_UNCONFIRMED":
        store.transition(event_id, "SENT_UNCONFIRMED",
                         {"why": "no echo within window", "unverified": True})
        return 3, {"status": "SENT_UNCONFIRMED", "event_id": event_id,
                   "unverified": True}
    store.transition(event_id, "FAILED", {"why": f"nudge rc={r.returncode}",
                                          "detail": out[:200]})
    return (r.returncode if r.returncode in (4, 5, 8) else 2), {
        "status": "FAILED", "event_id": event_id, "nudge_status": status,
        "rc": r.returncode}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("event_json", nargs="?", default="")
    ap.add_argument("--store", default=str(DEFAULT_STORE))
    ap.add_argument("--target-url", default=None)
    ap.add_argument("--browser", default=BROWSER)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--sandbox", action="store_true",
                    help="canary 隔离通道：store+代次门全真，投递段桩化（零 bsk 零消息）")
    ap.add_argument("--resend-window", type=float, default=330.0)
    ap.add_argument("--max-attempts", type=int, default=2)
    args = ap.parse_args()
    if not args.event_json:
        print(json.dumps({"status": "USAGE", "detail": "need event_json"}))
        return 6
    if args.target_url is None:
        try:
            args.target_url = get_target_url()
        except ValueError as exc:
            print(json.dumps({"status": "CONFIG_ERROR", "detail": str(exc)}))
            return 2
    store = WakeEventStore(args.store, resend_window_sec=args.resend_window,
                           max_attempts=args.max_attempts)
    rc, result = run_hook(args.event_json, store, args.target_url,
                          dry_run=args.dry_run, browser=args.browser,
                          sandbox=args.sandbox)
    print(json.dumps(result, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())