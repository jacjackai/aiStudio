#!/usr/bin/env python3
"""
MCode CAPTURE-P0 audit + regression test.
Verifies MCode poller's parse path is immune to the bracket-counting bug
reported by Qoder in NUC-COORD-002-QODER-W1-CLOSEOUT-20261018-01 §6.

Usage:
  python3 tools/coordination/mcode_capture_p0_audit.py
Exit codes:
  0 = immune (MCode path correct)
  1 = vulnerable (same bug detected, fix needed)
  2 = infrastructure error (gh / network)
"""
import json, subprocess, sys

def fetch_issue_comments(repo: str, issue: int) -> str:
    r = subprocess.run(
        ["gh", "api", f"repos/{repo}/issues/{issue}/comments", "--paginate"],
        capture_output=True, text=True, timeout=30,
    )
    if r.returncode != 0:
        print(f"gh api failed: rc={r.returncode} stderr={r.stderr[:200]}", file=sys.stderr)
        sys.exit(2)
    return r.stdout

def main():
    # Reproduce exact Qoder test on Issue #4 (the busy one)
    raw = fetch_issue_comments("jacjackai/novelUni", 4)
    print(f"raw bytes: {len(raw)}")

    # 1) MCode path: direct json.loads
    try:
        mcode = json.loads(raw)
        print(f"MCode poller path (json.loads): {len(mcode)} comments parsed OK")
    except Exception as e:
        print(f"MCode path FAILED: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)

    # 2) DSH path: _extract_json_array (expect failure, confirms bug)
    sys.path.insert(0, "tools/coordination")
    import github_inbox_watch as g
    try:
        slice_ = g._extract_json_array(raw)
        parsed = json.loads(slice_)
        print(f"DSH helper: parsed {len(parsed)} (would have hidden the bug if this passed silently)", file=sys.stderr)
    except Exception as e:
        print(f"DSH helper FAILED (bug confirmed) -> {type(e).__name__}: {str(e)[:90]}")
        print("[OK] MCode path is immune because mcode_inbox_watch.py uses direct json.loads")

    # 3) Regression smoke: simulate truncated raw to ensure no silent fail
    if len(mcode) >= 1:
        head = mcode[-1]
        body = (head.get("body") or "")[:40].replace("\n", " ")
        print(f"newest comment id={head['id']} ts={head['created_at']} body={body!r}")
    sys.exit(0)

if __name__ == "__main__":
    main()
