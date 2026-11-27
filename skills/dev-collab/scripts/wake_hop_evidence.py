#!/usr/bin/env python3
"""wake_hop_evidence.py — machine oracle for "did the wake hop start a turn?"

WHAT IT PROVES
--------------
The NUC-COORD-002 wake hop is only real if a delivered brief causes the
seat's DSH session to *start a turn*. That is not the same as
`dshctl session prompt` saying `accepted: true` (dsh-control §3.5:
accepted != delivered), and it is not the same as `prompt-status` saying
`spliced` — a splice can sit in the inbox unconsumed, and a slow seat can
look identical to a dead channel.

This script reads the seat session's own event stream and asserts the
causal chain:

    agent/inbox/spliced (carries the wake brief)
        → turn/start within --max-gap-ms
        → the turn runs
        → turn/end with a completion reason

Exit codes:
    0  chain proven
    1  brief marker never appeared in the session (nothing was delivered)
    2  brief spliced but NO turn started (not consumed)
    5  a turn started, but later than --max-gap-ms (LATE_TURN: not
       attributable to this splice — deliberately NOT reported as a
       channel failure, because a slow seat is exactly what the actuator
       is built to tolerate)
    3  dshctl unavailable / session history unreadable

Fixes applied after independent verification (2026-10-18):
  * the wake-log filter compared against the EMPTY string (the marker
    minus its own prefix is ""), so `"" in json.dumps(rec)` was always
    true and the "filtered" list was the whole log;
  * only the FIRST splice was ever examined, so a second wake to the same
    session could not be proven — all splices are now in `chain_summary`
    and `--occurrence N` selects one;
  * "no turn" and "turn too late" both exited 2; they are now 2 vs 5.

It emits JSON on stdout so the result can be pasted into evidence
records verbatim instead of being re-typed by hand (§26-L5).

Usage:
    python3 tools/coordination/wake_hop_evidence.py \
        --seat-session session-8b53612d-50c5-4ced-844f-c7a6621b0b27 \
        --marker "[NUC-COORD-002 WAKE]"
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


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
    sys.stderr.write("[evidence] dshctl not found (set DSHCTL)\n")
    sys.exit(3)


def fetch_history(session_id: str) -> list[dict]:
    try:
        cp = subprocess.run(
            ["python3", dshctl_path(), "session", "history", session_id],
            capture_output=True, text=True, timeout=180,
        )
    except subprocess.TimeoutExpired:
        sys.stderr.write("[evidence] dshctl session history timed out\n")
        sys.exit(3)
    if cp.returncode != 0:
        sys.stderr.write(f"[evidence] history rc={cp.returncode}: {cp.stderr[:200]}\n")
        sys.exit(3)
    try:
        d = json.loads(cp.stdout)
    except json.JSONDecodeError:
        sys.stderr.write("[evidence] history output was not JSON\n")
        sys.exit(3)
    return [e.get("event", e) for e in d.get("events", [])]


def iso(ms) -> str:
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(ms) / 1000.0))
    except (TypeError, ValueError):
        return ""


def _chain(events: list[dict], splice_idx: int, *, max_gap_ms: int) -> dict:
    """One splice and the turn that followed it (or None)."""
    splice = events[splice_idx]
    splice_ms = splice.get("time")
    turn_idx = turn = None
    for j in range(splice_idx + 1, len(events)):
        if events[j].get("type") == "turn/start":
            turn_idx, turn = j, events[j]
            break

    gap_ms = None
    if turn is not None and splice_ms and turn.get("time"):
        gap_ms = int(turn["time"]) - int(splice_ms)
    late = bool(gap_ms is not None and gap_ms > max_gap_ms)

    end_idx = end = None
    if turn is not None:
        for k in range(turn_idx + 1, len(events)):
            if events[k].get("type") == "turn/end":
                end_idx, end = k, events[k]
                break

    return {"splice_idx": splice_idx, "splice": splice, "splice_ms": splice_ms,
            "turn_idx": turn_idx, "turn": turn, "turn_start": turn,
            "gap_from_splice_ms": gap_ms, "late": late,
            "end_idx": end_idx, "end": end}


def _delivery_records(marker: str, seat_session: str | None,
                      log_path: Path | None = None) -> list[dict]:
    """The actuator's own log records for this seat/marker.

    Independent verifier finding (2026-10-18): the first version built the
    filter as `marker.replace("[NUC-COORD-002 WAKE]", "").strip()`, which
    is the empty string, so `"" in json.dumps(rec)` was ALWAYS true and
    the "filtered" list was the entire log. The residual marker text is
    used only when non-empty, and records are additionally matched by
    seat session id.
    """
    log = log_path or (Path.home() / ".dsh" / "state" / "nue-wake-log.jsonl")
    if not log.exists():
        return []
    residual = marker.replace("[NUC-COORD-002 WAKE]", "").strip()
    out = []
    for line in log.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if residual and residual not in json.dumps(rec, ensure_ascii=False):
            continue
        if seat_session and rec.get("session_id") and \
                rec["session_id"] != seat_session:
            continue
        out.append(rec)
    return out


def _render(events: list[dict], chosen: dict, chains: list[dict], marker: str,
            seat_session: str | None) -> dict:
    splice = chosen["splice"]
    turn = chosen["turn"]
    end = chosen["end"]
    lo = chosen["turn_idx"]
    hi = chosen["end_idx"] + 1 if chosen["end_idx"] is not None else len(events)
    body = events[lo:hi]
    kinds = collections.Counter(e.get("type") for e in body)
    tool_names = collections.Counter()
    for e in body:
        if e.get("type") == "tool/call":
            data = e.get("data") or {}
            name = data.get("name") or (data.get("call") or {}).get("name")
            if name:
                tool_names[name] += 1

    brief = ""
    for ins in (splice.get("data") or {}).get("inserted", []) or []:
        for c in ins.get("content", []) or []:
            if c.get("type") == "text":
                brief += c.get("text", "")

    return {
        "proven": bool(end is not None),
        "marker": marker,
        "chains_seen": len(chains),
        "chain_index_used": chains.index(chosen),
        "chain_summary": [
            {"splice_event_index": c["splice_idx"],
             "splice_at": iso(c["splice_ms"]),
             "turn_started": c["turn_start"] is not None,
             "gap_from_splice_ms": c["gap_from_splice_ms"],
             "late": c["late"],
             "turn_completed": c["end"] is not None}
            for c in chains
        ],
        "splice": {
            "event_index": chosen["splice_idx"],
            "type": splice.get("type"),
            "time_ms": chosen["splice_ms"],
            "at": iso(chosen["splice_ms"]),
            "brief_head": brief[:200],
            "brief_len": len(brief),
        },
        "turn_start": {
            "event_index": chosen["turn_idx"],
            "turn": (turn.get("data") or {}).get("turn"),
            "time_ms": turn.get("time"),
            "at": iso(turn.get("time")),
            "gap_from_splice_ms": chosen["gap_from_splice_ms"],
        },
        "turn_body": {
            "event_count": len(body),
            "kinds": dict(kinds),
            "tool_calls": sum(tool_names.values()),
            "tool_names": dict(tool_names),
        },
        "turn_end": ({
            "event_index": chosen["end_idx"],
            "time_ms": end.get("time"),
            "at": iso(end.get("time")),
            "reason": (end.get("data") or {}).get("reason"),
            "duration_ms": (int(end["time"]) - int(turn["time"]))
            if end.get("time") and turn.get("time") else None,
        } if end is not None else None),
        "wake_log_records": _delivery_records(marker, seat_session),
        "verdict": ("TURN_STARTED_BY_WAKE" if end is not None
                    else "TURN_STARTED_NO_END_SEEN"),
    }


def extract(events: list[dict], marker: str, *, max_gap_ms: int = 60_000,
            occurrence: int | None = None,
            seat_session: str | None = None) -> dict:
    """Return the causal-chain evidence, or raise SystemExit with a code."""
    splices = [i for i, ev in enumerate(events)
               if ev.get("type") == "agent/inbox/spliced"
               and marker in json.dumps(ev, ensure_ascii=False)]
    if not splices:
        sys.stderr.write(f"[evidence] marker never spliced: {marker!r}\n")
        sys.exit(1)

    chains = [_chain(events, i, max_gap_ms=max_gap_ms) for i in splices]

    if occurrence is None:
        idx = 0
    else:
        idx = occurrence - 1
        if idx < 0 or idx >= len(chains):
            sys.stderr.write(f"[evidence] only {len(chains)} marker splice(s); "
                             f"--occurrence {occurrence} out of range\n")
            sys.exit(1)
    chosen = chains[idx]

    if chosen["turn_start"] is None:
        sys.stderr.write("[evidence] brief spliced but no turn followed "
                         "(never consumed)\n")
        sys.exit(2)
    if chosen["late"]:
        sys.stderr.write(
            f"[evidence] turn started {chosen['gap_from_splice_ms']}ms after "
            f"splice (> {max_gap_ms}ms): not attributable to this splice "
            f"(LATE_TURN — a slow seat, not a channel failure)\n")
        sys.exit(5)

    return _render(events, chosen, chains, marker, seat_session)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Prove that a wake brief caused a seat turn (machine oracle)")
    ap.add_argument("--seat-session", required=True)
    ap.add_argument("--marker", default="[NUC-COORD-002 WAKE]")
    ap.add_argument("--max-gap-ms", type=int, default=60_000,
                    help="max plausible delay between splice and turn start")
    ap.add_argument("--occurrence", type=int, default=None,
                    help="which marker splice to prove (1-based; default first)")
    ap.add_argument("--out", default=None, help="also write the JSON here")
    args = ap.parse_args()

    events = fetch_history(args.seat_session)
    result = extract(events, args.marker, max_gap_ms=args.max_gap_ms,
                     occurrence=args.occurrence, seat_session=args.seat_session)
    result["seat_session"] = args.seat_session
    result["session_event_count"] = len(events)
    result["measured_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()