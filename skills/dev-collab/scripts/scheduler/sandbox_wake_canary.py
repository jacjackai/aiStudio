#!/usr/bin/env python3
"""Canary entry — runs the REAL sandbox wake chain once, fully isolated.

V2 (per verdict 6281454095 → V3 review): the v1 stub only proved launchd
could invoke *a* process. This version routes to the REAL sandbox chain:

    WakeEventStore (PENDING_SEND → SENT_UNCONFIRMED → READBACK_CONFIRMED)
    + the generation gate against the real session registry (read-only gh)

with the delivery leg stubbed: no bsk session, no message, no nudge
subprocess. Entry and probes are now the same pipeline — evidence
transfers 1:1.

Hard isolation guarantees (unchanged):
  - no bsk invocation (module _bsk replaced by a counting guard)
  - no message leaves the machine
  - isolated store file (never the production wake store)
  - exactly one scheduled execution (RunAtLoad, no StartInterval)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # tools/coordination

from wake_event_store import WakeEventStore  # noqa: E402
import planner_wake_hook as hook  # noqa: E402

DEFAULT_STORE = Path.home() / ".dsh" / "state" / "nue-wake-canary-store.jsonl"
DEFAULT_EVENT_ID = "NUC-COLLAB-SKILL-004-CANARY-ONE-SHOT"
DEFAULT_TARGET = ("https://chatgpt.com/g/g-p-6ad2d08e7d508191afcab47f6468c5d7-noveluni"
                  "/c/6ad6b864-2a88-83e8-a55e-bb00587d6a80")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--store", default=str(DEFAULT_STORE))
    ap.add_argument("--event-id", default=DEFAULT_EVENT_ID)
    ap.add_argument("--target-url", default=DEFAULT_TARGET)
    args = ap.parse_args()

    # 硬性隔离哨兵：真实 bsk 调用在此模式下必须失败（计数留痕）
    calls: list[str] = []

    def guard_bsk(*a, **k):
        calls.append(" ".join(str(x) for x in a))
        raise AssertionError(f"canary must not invoke bsk: {a[:2]}")

    hook._bsk = guard_bsk

    store = WakeEventStore(args.store, resend_window_sec=330.0, max_attempts=1)
    rc, result = hook.run_hook(json.dumps({"event_id": args.event_id}),
                               store, args.target_url, sandbox=True)
    result["bsk_invocations"] = len(calls)
    result["store"] = str(store.path)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return rc


if __name__ == "__main__":
    sys.exit(main())