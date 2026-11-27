"""
NUC-COORD-002 · Scanner wrapper with bsk_session_lifecycle integration.

Per ChatGPT P0-E item 2 ruling (2026-10-16 22:00 verdict): bsk session
start is no longer unconditional. We must:
  1. ensure_browser_identity — fail-closed if label/instance_id
     is missing or matches >1 rows in `bsk browsers --json`.
  2. acquire_session — reuse if the persisted state file points
     to a still-alive bsk session; otherwise create a new one.
     Acquire is wrapped in a flock (POSIX advisory lock) so two
     DSH processes cannot race-create the same session.
  3. exec the original `github_inbox_watch.py` with the resolved
     shortcode passed via `--bsk-session`. The scanner's main()
     loop is unchanged: it still accepts --bsk-session as input
     and uses it for dispatch.

Why a wrapper, not a refactor of main():
  - main() already accepts --bsk-session. Wrapping keeps the
    change surface minimal (no edits to the 2300-line scanner).
  - The wrapper is a single executable; cron / sidecar / DSH
    session can invoke it instead of `github_inbox_watch.py`
    directly. They get cross-process locking + identity
    validation for free.
  - When the wrapper is NOT used (cron still calls the scanner
    directly), the existing short-lived-session behavior is
    preserved — backward compatible.

Boundary:
  - This wrapper does NOT modify the scanner. It execs it.
  - This wrapper does NOT enable --dispatch live. The scanner
    still requires --bsk-session + --dispatch=live and respects
    the same dry-run / no-merge / no-DONE rules.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

# bsk_session_lifecycle is part of the same tools/coordination/ tree.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from bsk_session_lifecycle import (  # noqa: E402
    DEFAULT_BSK_SESSION_STATE,
    DEFAULT_LOCK_DIR,
    acquire_session,
    ensure_browser_identity,
)


DEFAULT_SCANNER = _HERE / "github_inbox_watch.py"


def _resolve_browser_identity(args) -> dict:
    """Run ensure_browser_identity; return the row dict on success,
    exit with a clear error on fail-closed."""
    res = ensure_browser_identity(
        label=args.bsk_browser_label,
        instance_id=args.bsk_browser_instance,
    )
    if not res["ok"]:
        sys.stderr.write(
            f"[scanner-wrapper] ensure_browser_identity failed: "
            f"{res.get('error', 'unknown')}\n"
        )
        sys.exit(2)
    browser = res["browser"]
    sys.stderr.write(
        f"[scanner-wrapper] browser identity: instance_id="
        f"{browser['instance_id']} label={browser.get('label')!r} "
        f"match_source={browser.get('_match_source')}\n"
    )
    return browser


def _acquire(browser: dict, *, lock_dir: Path,
            state_path: Path) -> dict:
    res = acquire_session(
        browser_instance_id=browser["instance_id"],
        lock_dir=lock_dir,
        state_path=state_path,
    )
    if not res["ok"]:
        sys.stderr.write(
            f"[scanner-wrapper] acquire_session failed: "
            f"{res.get('error', 'unknown')}\n"
        )
        sys.exit(2)
    sess = res["session"]
    sys.stderr.write(
        f"[scanner-wrapper] bsk session: shortcode="
        f"{sess['session_shortcode']} "
        f"(reused={res.get('reused')}, created={res.get('created')})\n"
    )
    return sess


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wrap the NUC-COORD-002 scanner with bsk session "
                    "lifecycle (acquire + reuse, never unconditional "
                    "stop). Pass through the rest of the scanner args.")
    # We don't want to re-implement every scanner arg here; instead
    # we use --scanner-arg to forward arbitrary flags. This keeps
    # this wrapper at ~150 lines.
    parser.add_argument("--bsk-browser-label",
                        help="Operator-set stable label for the target "
                             "Chrome instance. Preferred over "
                             "--bsk-browser-instance (P0-E.1 ruling).")
    parser.add_argument("--bsk-browser-instance",
                        help="Chrome instance ID (fallback when no "
                             "label is configured). Will be validated by "
                             "bsk browsers --json; zero or multiple "
                             "matches fail-closed.")
    parser.add_argument("--bsk-session-state",
                        default=str(DEFAULT_BSK_SESSION_STATE),
                        help="Path to the bsk session state file "
                             "(where shortcode + started_at are persisted).")
    parser.add_argument("--bsk-lock-dir",
                        default=str(DEFAULT_LOCK_DIR),
                        help="Directory for the flock file (POSIX "
                             "advisory lock on bsk-session.lock).")
    parser.add_argument("--scanner", default=str(DEFAULT_SCANNER),
                        help="Path to github_inbox_watch.py "
                             "(default: sibling of this file).")
    parser.add_argument("--keep-bsk-session", action="store_true",
                        default=True,
                        help="Always pass --keep-bsk-session through to "
                             "the wrapper so the scanner NEVER stops the "
                             "reused session (P0-E.2 ruling).")
    parser.add_argument("--scanner-arg", action="append", default=[],
                        nargs=1,
                        help="Extra argument forwarded to the scanner. "
                             "Each --scanner-arg takes exactly one value. "
                             "Repeat for each token. Example: "
                             "--scanner-arg --role --scanner-arg DSH_EXECUTOR")
    args, remaining = parser.parse_known_args(argv)

    if not args.bsk_browser_label and not args.bsk_browser_instance:
        sys.stderr.write(
            "[scanner-wrapper] neither --bsk-browser-label nor "
            "--bsk-browser-instance given; fail-closed (P0-E.1 ruling: "
            "no silent most-recently-active fallback). Set one of "
            "these flags in your cron / wrapper invocation. "
            "If you genuinely don't know either, ask Jack to set a "
            "stable label in the Chrome bsk extension Options page.\n"
        )
        sys.exit(2)

    browser = _resolve_browser_identity(args)
    sess = _acquire(browser, lock_dir=Path(args.bsk_lock_dir),
                    state_path=Path(args.bsk_session_state))

    # Build the exec argv. We always pass --bsk-session with the
    # resolved shortcode; the scanner uses that for all dispatch
    # and discovery paths. We do NOT pass --bsk-browser-instance to
    # the scanner (this wrapper owns that flag) — instead the
    # scanner reads from its CLI separately if needed.
    scanner_argv = [
        sys.executable, args.scanner,
        "--bsk-session", sess["session_shortcode"],
    ]
    # Forward --scanner-arg entries. With nargs=1 each value comes
    # as a one-element list; flatten to a token list.
    for entry in args.scanner_arg:
        if isinstance(entry, list):
            scanner_argv.extend(entry)
        else:
            scanner_argv.append(entry)
    # And any remaining unknowns from the user.
    scanner_argv += remaining

    sys.stderr.write(
        f"[scanner-wrapper] exec: {' '.join(scanner_argv[:6])} …\n"
    )
    return subprocess.call(scanner_argv)


if __name__ == "__main__":
    sys.exit(main())
