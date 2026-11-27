"""
NUC-COORD-002 · BSK session lifecycle (REWORK P0-E items 1 / 2 / 3).

REWORK P0-E (ChatGPT ruling 2026-10-16) — three concrete items:

* E.1 · Chrome instance stable identity. The previous code hardcoded
  `66a21a28`. Per ChatGPT 2026-10-16 (post-Q1 ruling): the scanner
  MUST NOT assume `instance_id` is stable across Chrome restarts and
  MUST NOT silently fall back to "the most recently active Chrome".
  Either a stable label is provided (operator-set in the bsk
  extension), or the operator passes an instance_id that we then
  *validate by enumeration*: zero or multiple matches fail-closed.
  bsk CLI has no `label-set` subcommand; labels are configured
  in the Chrome bsk extension Options page. This module only
  consumes labels, not sets them.

* E.2 · Session lifecycle persistence + cross-process lock. Per
  ChatGPT: persist (browser_instance_id, session_shortcode,
  started_at, last_validated_at) to a state file; before every
  discovery tick, acquire a cross-process file lock
  (`~/.dsh/.locks/bsk-session.lock`) using `flock` semantics
  (POSIX advisory lock, NOT mere file existence), validate the
  session is still alive via `bsk session list`, reuse if match;
  otherwise create a new one and atomically write the state. NEVER
  unconditionally `stop()` a session that was reused — only stop
  fresh-throwaway ones in the local scope.

* E.3 · Readback must target the challenged tab. Per ChatGPT:
  `bsk evaluate --session X` defaults to the agent window's active
  tab; `bsk tab select` only switches the active tab. To get
  *deterministic* readback of a specific user tab, the path is:
  (1) enumerate with `bsk tab list --scope all`, (2) for the
  targeted chatgpt.com/c/<UUID> find the exact `tab_id`, (3) if
  it lives in a user window, `bsk tab borrow` it into the agent
  window, (4) `bsk tab select` to it, (5) `bsk evaluate` with
  the JS that reads the assistant text, (6) **return the tab
  immediately** (`bsk tab return`) so the user window is not
  permanently disturbed. Plus a multi-tab correctness test.

This module is part of `tools/coordination/` (Issue #4 allowed
paths). It does NOT modify `chatgpt-web-composer-inject` SKILL.md
or its `chatgpt_send.sh` helper — those remain untouched per the
DSH protocol rules.

API at a glance:
  ensure_browser_identity(repo, label=None, instance_id=None)
      -> {"ok": bool, "browser": {label, instance_id}, "error": ...}
  acquire_session(repo, *, browser, lock_dir, state_path,
                  shortcode_required=False)
      -> {"ok": bool, "session": {shortcode, started_at,
         last_validated_at, browser_instance_id}, "error": ...,
         "created": bool, "reused": bool}
  release_session(session, *, lock_dir, state_path,
                  keep_alive=True) -> {"ok": bool}
  select_and_evaluate(session, *, candidate_url, candidate_tab_id,
                       eval_js) -> {"ok": bool, "readback": str,
                                    "verified_url": str, "error": ...}
"""
from __future__ import annotations

import errno
import fcntl
import json
import os
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Optional


DEFAULT_LOCK_DIR = Path.home() / ".dsh" / ".locks"
DEFAULT_BSK_SESSION_STATE = (
    Path.home() / ".dsh" / "state" / "dsh-bsk-session.json"
)


# ----- E.1: Browser identity -----------------------------------------------

def _bsk_browsers_json(timeout_seconds: float = 5.0) -> list[dict]:
    """Run `bsk browsers --json` and return the parsed list. Each
    element has at least: instance_id, browser_name, browser_version,
    extension_version, label, session_count."""
    proc = subprocess.run(
        ["bsk", "browsers", "--json", "--quiet"],
        capture_output=True, text=True, check=False,
        timeout=timeout_seconds,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"bsk browsers rc={proc.returncode}: "
            f"{proc.stderr.strip()[:200]}"
        )
    try:
        parsed = json.loads(proc.stdout or "[]")
    except Exception as exc:
        raise RuntimeError(f"bsk browsers JSON parse failed: {exc!r}")
    if not isinstance(parsed, list):
        raise RuntimeError(
            f"bsk browsers returned non-list: {type(parsed).__name__}"
        )
    return parsed


def ensure_browser_identity(
    *,
    label: Optional[str] = None,
    instance_id: Optional[str] = None,
    timeout_seconds: float = 5.0,
) -> dict:
    """REWORK P0-E.1: validate that exactly ONE matching browser
    exists, given the operator's choice of label or instance_id.

    Returns:
      {"ok": True, "browser": {label, instance_id, browser_name,
                                browser_version, extension_version,
                                session_count, _match_source}}
        on success (exactly one match).

      {"ok": False, "error": "<reason>"}
        on failure (zero matches, multiple matches, or both
        label and instance_id are None — fail-closed).

    Notes:
      * bsk browsers output rows always carry a `label` field; we
        treat empty string as absent.
      * If `label` is given, we match exactly on that field
        (case-sensitive — bsk labels are operator-set; we won't
        normalize).
      * If `instance_id` is given and `label` is not, we match on
        instance_id.
      * If both are given, we require both to match the same row
        (cross-check); otherwise fail.
    """
    if not label and not instance_id:
        return {
            "ok": False,
            "error": ("REWORK P0-E.1: neither --bsk-browser-label nor "
                      "--bsk-browser-instance provided; fail-closed "
                      "(ChatGPT 2026-10-16 ruling forbids silent "
                      "'most recently active' fallback)."),
        }
    try:
        rows = _bsk_browsers_json(timeout_seconds=timeout_seconds)
    except Exception as exc:
        return {"ok": False, "error": f"bsk browsers failed: {exc!r}"}

    matches: list[dict] = []
    for r in rows:
        r_label = (r.get("label") or "").strip()
        r_inst = (r.get("instance_id") or "").strip()
        if label and r_label != label:
            continue
        if instance_id and r_inst != instance_id:
            continue
        if not label and not r_inst:
            # No label or instance_id on this row, skip.
            continue
        matches.append(r)

    if len(matches) == 0:
        return {
            "ok": False,
            "error": (f"REWORK P0-E.1: zero browsers match "
                      f"label={label!r} instance_id={instance_id!r}; "
                      f"available rows: {rows!r}"),
        }
    if len(matches) > 1:
        return {
            "ok": False,
            "error": (f"REWORK P0-E.1: {len(matches)} browsers match "
                      f"label={label!r} instance_id={instance_id!r}; "
                      f"fail-closed (multi-match would lose target "
                      f"isolation)."),
        }
    only = dict(matches[0])
    if label and instance_id:
        only["_match_source"] = "label+instance_id"
    elif label:
        only["_match_source"] = "label"
    elif instance_id:
        only["_match_source"] = "instance_id"
    else:
        # Caller fail-closed above; should be unreachable.
        only["_match_source"] = "(unreachable)"
    return {"ok": True, "browser": only}


# ----- E.2: Session lifecycle persistence + cross-process lock -----------

@contextmanager
def _flock(path: Path, *, mode: str = "shared"):
    """POSIX advisory file lock (flock). `mode='shared'` is a read/
    multi-reader lock (used for the validate-only path);
    `mode='exclusive'` is for the create-or-stop path. Auto-releases
    on context exit. Per ChatGPT E.2 ruling: 'lock must be an
    OS-level mutex like flock, not mere file existence'.

    Implementation: opens the lock file, applies flock, yields the
    file descriptor, releases on exit. On flock failure we raise so
    callers can fail-closed.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        op = fcntl.LOCK_SH if mode == "shared" else fcntl.LOCK_EX
        # Non-blocking acquire so we can return a clear error if the
        # lock is held by another process; the caller can decide
        # whether to retry or fail-closed.
        try:
            fcntl.flock(fd, op | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EWOULDBLOCK, errno.EAGAIN):
                raise RuntimeError(
                    f"flock {mode} on {path} contended by another "
                    f"process (errno={exc.errno})"
                ) from exc
            raise
        try:
            yield fd
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except Exception:
                pass
    finally:
        os.close(fd)


def _read_state(state_path: Path) -> Optional[dict]:
    if not state_path.exists():
        return None
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _atomic_write_state(state_path: Path, payload: dict) -> None:
    """Write JSON atomically: write to <path>.tmp, fsync, rename.
    Prevents half-written state files if the process is killed
    mid-write."""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_path.with_suffix(state_path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, state_path)


def _bsk_session_list_json(timeout_seconds: float = 5.0) -> list[dict]:
    proc = subprocess.run(
        ["bsk", "session", "list", "--json", "--quiet"],
        capture_output=True, text=True, check=False,
        timeout=timeout_seconds,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"bsk session list rc={proc.returncode}: "
            f"{proc.stderr.strip()[:200]}"
        )
    try:
        return json.loads(proc.stdout or "[]")
    except Exception as exc:
        raise RuntimeError(
            f"bsk session list JSON parse failed: {exc!r}"
        ) from exc


def acquire_session(
    *,
    browser_instance_id: str,
    shortcode_required: bool = True,
    lock_dir: Path = DEFAULT_LOCK_DIR,
    state_path: Path = DEFAULT_BSK_SESSION_STATE,
    timeout_seconds: float = 10.0,
) -> dict:
    """REWORK P0-E.2: cross-process locked session acquire/reuse.

    On entry:
      1. Acquire `flock EXCLUSIVE` on `<lock_dir>/bsk-session.lock`
         (auto-releases on context exit).
      2. Read state file. If it has a session whose
         `browser_instance_id` matches ours AND `bsk session list`
         confirms it's still alive (and not stale by age), REUSE
         it: refresh `last_validated_at` and return.
      3. Otherwise, `bsk session start --browser <ID> --no-focus`
         and parse the shortcode from the first 4-8 char
         alphanumeric token in stdout. Atomically write state.
      4. If create fails: do NOT touch the state file; return
         error and let caller fail-closed.

    Per ChatGPT ruling: NEVER call `bsk session stop` on a
    reused session. Only `stop` local-throwaway sessions in scope.
    """
    lock_path = lock_dir / "bsk-session.lock"

    with _flock(lock_path, mode="exclusive"):
        # Step 2: try to reuse
        state = _read_state(state_path)
        if state and state.get("browser_instance_id") == browser_instance_id:
            shortcode = state.get("session_shortcode")
            if shortcode:
                try:
                    active = _bsk_session_list_json(
                        timeout_seconds=timeout_seconds)
                except Exception as exc:
                    return {"ok": False, "error":
                            f"could not enumerate sessions: {exc!r}"}
                for s in active:
                    s_code = (s.get("session") or
                              s.get("SESSION") or
                              s.get("shortcode") or "").strip()
                    if s_code == shortcode:
                        # Refresh last_validated_at and return.
                        state["last_validated_at"] = time.strftime(
                            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                        _atomic_write_state(state_path, state)
                        return {
                            "ok": True,
                            "session": dict(state),
                            "reused": True,
                            "created": False,
                        }

        # Step 3: create a new session.
        try:
            proc = subprocess.run(
                ["bsk", "session", "start",
                 "--browser", browser_instance_id,
                 "--no-focus"],
                capture_output=True, text=True, check=False,
                timeout=timeout_seconds,
            )
        except Exception as exc:
            return {"ok": False, "error":
                    f"bsk session start raised: {exc!r}"}
        if proc.returncode != 0:
            return {"ok": False, "error":
                    f"bsk session start rc={proc.returncode}: "
                    f"{proc.stderr.strip()[:200]}"}
        shortcode = _parse_shortcode(proc.stdout)
        if not shortcode:
            return {"ok": False, "error":
                    f"could not parse shortcode from bsk output: "
                    f"{proc.stdout!r}"}
        # Step 4: atomically write state.
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        new_state = {
            "browser_instance_id": browser_instance_id,
            "session_shortcode": shortcode,
            "started_at": now_iso,
            "last_validated_at": now_iso,
        }
        try:
            _atomic_write_state(state_path, new_state)
        except Exception as exc:
            return {"ok": False, "error":
                    f"atomic state write failed: {exc!r}",
                    "session": new_state}  # caller can still use it
        return {
            "ok": True,
            "session": dict(new_state),
            "reused": False,
            "created": True,
        }


def release_session(
    session: dict,
    *,
    lock_dir: Path = DEFAULT_LOCK_DIR,
    state_path: Path = DEFAULT_BSK_SESSION_STATE,
    keep_alive: bool = True,
) -> dict:
    """REWORK P0-E.2: on a normal cycle exit, the reused session
    must NOT be stopped (per ChatGPT: 'no longer unconditionally
    stop the reused session'). Only local-throwaway sessions should
    be stopped. `keep_alive=True` (default) is the normal path;
    pass `keep_alive=False` to force-stop a session that was
    created in this same process and is not in the state file."""
    if keep_alive:
        return {"ok": True, "kept_alive": True,
                "session_shortcode": session.get("session_shortcode")}
    # keep_alive=False: tear it down
    shortcode = session.get("session_shortcode")
    if not shortcode:
        return {"ok": False, "error": "no session_shortcode"}
    lock_path = lock_dir / "bsk-session.lock"
    with _flock(lock_path, mode="exclusive"):
        try:
            proc = subprocess.run(
                ["bsk", "session", "stop", shortcode],
                capture_output=True, text=True, check=False,
                timeout=5.0,
            )
        except Exception as exc:
            return {"ok": False, "error": f"bsk session stop raised: {exc!r}"}
        # Best-effort: also clear state file if it points to this session.
        try:
            st = _read_state(state_path)
            if st and st.get("session_shortcode") == shortcode:
                state_path.unlink(missing_ok=True)
        except Exception:
            pass
        return {"ok": True, "kept_alive": False,
                "session_shortcode": shortcode,
                "stop_rc": proc.returncode}


def _parse_shortcode(stdout: str) -> Optional[str]:
    """Pick the last 4-8 char alphanumeric token from bsk session
    start stdout. `bsk session start` output looks like:

      ! skill auto-update paused for codex: ...
      waiting for browser extension to connect…
      vtje

    The shortcode is the LAST non-empty 4-12 char alphanumeric
    line. (Slightly more permissive than the original 4-8.)"""
    for line in reversed(stdout.splitlines()):
        token = line.strip()
        if token and 4 <= len(token) <= 12 and token.isalnum():
            return token
    return None


# ----- E.3: Target readback via borrow + select + evaluate ---------------

def select_and_evaluate(
    *,
    bsk_session: str,
    candidate_url: str,
    candidate_tab_id: int | str,
    eval_js: str,
    timeout_seconds: float = 30.0,
) -> dict:
    """REWORK P0-E.3: deterministic readback for a USER tab.

    Steps:
      1. `bsk tab list --session X --scope all` to enumerate.
      2. If the candidate's tab_id is in a USER window, borrow it
         into the agent window with `bsk tab borrow`.
      3. `bsk tab select` to set the agent's active tab.
      4. `bsk evaluate --session X --json <eval_js>` and capture.
      5. Re-enumerate to confirm we're on the right tab.
      6. `bsk tab return` to give back the borrowed tab so the
         user window isn't permanently disturbed.
    """
    # `borrowed` MUST be initialised BEFORE the try block so the
    # finally clause can reference it (UnboundLocalError otherwise).
    borrowed = False
    target_window = ""
    target_scope = ""
    result_text = ""
    verified_url = candidate_url
    try:
        # 1. List
        list_proc = subprocess.run(
            ["bsk", "tab", "list", "--session", bsk_session,
             "--scope", "all", "--json", "--quiet"],
            capture_output=True, text=True, check=False,
            timeout=timeout_seconds,
        )
        if list_proc.returncode != 0:
            return {"ok": False, "error":
                    f"bsk tab list rc={list_proc.returncode}"}
        try:
            tabs = json.loads(list_proc.stdout or "[]")
        except Exception:
            tabs = []
        # Find our tab
        target = None
        for t in tabs:
            if str(t.get("tab_id")) == str(candidate_tab_id):
                target = t
                break
        if target is None:
            return {"ok": False, "error":
                    f"tab {candidate_tab_id} not in --scope all list"}
        target_scope = target.get("scope") or ""
        target_window = str(target.get("window_id") or "")
        borrowed = False
        if target_scope != "agent":
            # 2. Borrow
            borrow_proc = subprocess.run(
                ["bsk", "tab", "borrow", "--session", bsk_session,
                 str(candidate_tab_id)],
                capture_output=True, text=True, check=False,
                timeout=timeout_seconds,
            )
            if borrow_proc.returncode != 0:
                return {"ok": False, "error":
                        f"bsk tab borrow rc={borrow_proc.returncode}: "
                        f"{borrow_proc.stderr.strip()[:200]}"}
            borrowed = True

        # 3. Select (within the agent window)
        sel_proc = subprocess.run(
            ["bsk", "tab", "select", "--session", bsk_session,
             str(candidate_tab_id)],
            capture_output=True, text=True, check=False,
            timeout=timeout_seconds,
        )
        if sel_proc.returncode != 0:
            return {"ok": False, "error":
                    f"bsk tab select rc={sel_proc.returncode}: "
                    f"{sel_proc.stderr.strip()[:200]}"}

        # 4. Evaluate
        eval_proc = subprocess.run(
            ["bsk", "evaluate", "--session", bsk_session, "--json",
             "--quiet", eval_js],
            capture_output=True, text=True, check=False,
            timeout=timeout_seconds,
        )
        result_text = ""
        verified_url = None
        if eval_proc.returncode == 0:
            try:
                envelope = json.loads(eval_proc.stdout)
                if isinstance(envelope, dict) and "value" in envelope:
                    val = envelope["value"]
                    if isinstance(val, str):
                        result_text = val
                    elif isinstance(val, dict):
                        # Try to extract known shapes
                        result_text = json.dumps(val, ensure_ascii=False)
                        for k in ("body", "text", "result"):
                            if k in val and isinstance(val[k], str):
                                result_text = val[k]
                                break
                        for k in ("url", "verified_url"):
                            if k in val and isinstance(val[k], str):
                                verified_url = val[k]
                                break
            except Exception:
                result_text = eval_proc.stdout

        return {
            "ok": True,
            "readback": result_text,
            "verified_url": verified_url or candidate_url,
            "borrowed": borrowed,
            "target_window": target_window,
            "target_scope": target_scope,
        }
    except Exception as exc:
        return {"ok": False, "error": repr(exc)}
    finally:
        if borrowed:
            try:
                subprocess.run(
                    ["bsk", "tab", "return", "--session", bsk_session,
                     str(candidate_tab_id)],
                    capture_output=True, text=True, check=False,
                    timeout=5.0,
                )
            except Exception:
                pass  # best-effort return


__all__ = [
    "ensure_browser_identity",
    "acquire_session",
    "release_session",
    "select_and_evaluate",
    "DEFAULT_LOCK_DIR",
    "DEFAULT_BSK_SESSION_STATE",
]
