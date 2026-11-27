#!/usr/bin/env python3
"""Paired differential probe for the `register` status-authority chain.

Persistent regression anchor for NUC-COLLAB-SKILL-002 (Issue #8), requested by
verdict 6227980409 item 1: the R2/R3 differential previously lived only in the
volatile /tmp scratch tree.

What it pins, in one run:
  * the five defect inputs that R2 accepted and R3 must reject (fail closed);
  * the four honest inputs that must keep working after the tightening;
  * that the R2 baseline fixture is still byte-identical to its registered
    SHA-256, so the "defect reproduced" side of the comparison cannot rot.

Usage (from anywhere):
    python3 probe_collab_registry_status_authority.py            # human + JSON
    python3 probe_collab_registry_status_authority.py --quiet     # JSON only
    python3 probe_collab_registry_status_authority.py --current-only

Exit codes:
    0  every invariant holds
    1  an invariant broke (a defect input was accepted, or an honest input died)
    2  module/fixture could not be loaded
    3  baseline fixture drifted from its registered SHA-256
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASELINE = HERE / "_fixtures" / "collab_registry_r2_ac693449.py"
BASELINE_SHA256 = "ac693449f6ac5ef57ec187bd610743dbdaeef2938251c4733ae765b3ebaba657"
CURRENT = HERE / "collab_registry.py"

GEN1 = {"role": "QODER_EXECUTOR", "session_id": "sess-gen1", "generation": "1",
        "status": "SUPERSEDED"}
GEN2 = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2", "generation": "2",
        "status": "CANDIDATE"}
PLANNER = {"role": "CHATGPT_PLANNER", "session_id": "plan-uuid", "generation": "1",
           "status": "ACTIVE"}
ROWS = [GEN1, GEN2, PLANNER]
SUP = dict(GEN2, status="SUPERSEDED")
NOSTATUS = dict(GEN2, status="")
ACT = dict(GEN2, status="ACTIVE")
NEWROW = {"role": "QODER_EXECUTOR", "session_id": "sess-gen3", "generation": "3",
          "status": "CANDIDATE"}

# kind="defect": current must raise, baseline must have returned.
# kind="guard": both must return the same value.
CASES = [
    ("defect", "F-R2-1 forged candidate revives a SUPERSEDED row",
     lambda m: m.transition("candidate", "register", row=SUP, rows=[GEN1, SUP, PLANNER])),
    ("defect", "row without status still registers",
     lambda m: m.transition("candidate", "register", row=NOSTATUS, rows=ROWS)),
    ("defect", "argument contradicts row status (row ACTIVE, arg candidate)",
     lambda m: m.transition("candidate", "register", row=ACT, rows=[GEN1, ACT, PLANNER])),
    ("defect", "forged row contradicts the registry record (record SUPERSEDED)",
     lambda m: m.transition("candidate", "register", row=dict(GEN2),
                            rows=[GEN1, SUP, PLANNER])),
    ("defect", "ACTIVE minted out of thin air (no target row)",
     lambda m: m.transition("active", "register")),
    ("guard", "initial registration without a row",
     lambda m: m.transition("unverified", "register"), "candidate"),
    ("guard", "brand-new role with rows present",
     lambda m: m.transition("candidate", "register",
                            row={"role": "CLAUDE_EXECUTOR", "session_id": "cl-gen1",
                                 "generation": "1", "status": "CANDIDATE"}, rows=ROWS),
     "candidate"),
    ("guard", "register_replacement generation hop",
     lambda m: m.register_replacement(ROWS, NEWROW), "candidate"),
    ("guard", "honest ACTIVE row registers honestly",
     lambda m: m.transition("active", "register", row=ACT, rows=[GEN1, ACT, PLANNER]),
     "active"),
]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def run(fn, mod):
    try:
        return ("returned", repr(fn(mod)))
    except Exception as exc:  # noqa: BLE001 - the probe classifies, it does not handle
        if type(exc).__name__ == "RegistryError":
            return ("raised", str(exc))
        return ("raised-other", f"{type(exc).__name__}: {exc}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quiet", action="store_true", help="print JSON only")
    ap.add_argument("--current-only", action="store_true",
                    help="skip the baseline half (no drift check)")
    args = ap.parse_args()

    try:
        current = load("reg_current", CURRENT)
    except Exception as exc:  # noqa: BLE001
        print(f"LOAD_ERROR current: {exc}", file=sys.stderr)
        return 2

    baseline = None
    if not args.current_only:
        if not BASELINE.exists():
            print(f"BASELINE_MISSING {BASELINE}", file=sys.stderr)
            return 2
        raw = BASELINE.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != BASELINE_SHA256:
            print(f"BASELINE_DRIFT sha256={digest} expected={BASELINE_SHA256}",
                  file=sys.stderr)
            return 3
        try:
            baseline = load("reg_baseline", BASELINE)
        except Exception as exc:  # noqa: BLE001
            print(f"LOAD_ERROR baseline: {exc}", file=sys.stderr)
            return 2

    rows, failures = [], []
    for kind, label, fn, *rest in CASES:
        expected = rest[0] if rest else None
        cur = run(fn, current)
        base = run(fn, baseline) if baseline else None
        rows.append({"kind": kind, "case": label, "current": cur, "baseline": base})

        if kind == "defect":
            if cur[0] == "returned":
                failures.append(f"{label}: current accepted the forged input")
            elif cur[0] == "raised-other":
                failures.append(f"{label}: current raised a non-RegistryError ({cur[1]})")
            if base is not None and base[0] != "returned":
                failures.append(f"{label}: baseline no longer reproduces the defect")
        else:
            want = repr(expected)
            if cur != ("returned", want):
                failures.append(f"{label}: current gave {cur}, expected returned {want}")
            if base is not None and base != cur:
                failures.append(f"{label}: tightening changed an honest path "
                                f"(baseline {base} vs current {cur})")

    payload = {
        "anchor": "NUC-COLLAB-SKILL-002 register status authority",
        "current_sha256": hashlib.sha256(CURRENT.read_bytes()).hexdigest(),
        "baseline_sha256": BASELINE_SHA256 if baseline else None,
        "cases": len(rows),
        "defects_rejected": sum(1 for r in rows if r["kind"] == "defect"
                                and r["current"][0] == "raised"),
        "guards_alive": sum(1 for r in rows if r["kind"] == "guard"
                            and r["current"][0] == "returned"),
        "failures": failures,
        "results": rows,
    }
    if not args.quiet:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
        print(f"SUMMARY defects_rejected={payload['defects_rejected']}/5 "
              f"guards_alive={payload['guards_alive']}/4 "
              f"failures={len(failures)}", file=sys.stderr)
    else:
        print(json.dumps(payload, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
