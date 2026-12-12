#!/usr/bin/env python3
"""LEGACY NUC-COORD-ONLY BSK delivery adapter.

STATUS:
  - Scope: NUC-COORD task-pool wake delivery only.
  - Lifecycle: legacy compatibility path; migration required.
  - NOT a general-purpose ChatGPT composer injection implementation.
  - NOT the current standard delivery implementation.
  - The current standard composer delivery implementation is
    novel-chapter-collab/scripts/nudge.sh.

IMPORTANT SAFETY NOTICE:
  This file still contains the legacy document.execCommand('insertText')
  injection path. That path was retired for normal ChatGPT delivery because
  bsk 0.4.2 may classify it as human input and revoke automation control.

  Do not copy this injection implementation into new scripts.
  Do not use this script for ordinary ChatGPT message delivery.
  Do not describe this script as retired while planner_wake_hook.py still
  invokes it in the NUC-COORD task-pool wake chain.

CALLER:
  dev-collab/scripts/planner_wake_hook.py
    -> bsk_gpt_nudge_with_migration.py
      -> bsk_gpt_nudge.py

MIGRATION REQUIREMENT:
  Before this adapter can be removed or marked fully retired, migrate the
  NUC-COORD wake delivery path to a supported native composer transport,
  preserve its EVENT_ID/readback/idempotency semantics, and verify the
  replacement end to end. Until then this file is a restricted legacy
  dependency, not an approved general-purpose injection recipe.

The implementation below is retained temporarily for that existing caller.

"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

from bsk_thinking_mode import enable_thinking_mode

REPO_ROOT = Path(__file__).resolve().parents[2]
# Canonical target lives on a COMMITTED path so every seat's worktree can
# read it (Qoder runs from a separate worktree; `.local/` is git-excluded
# by .git/info/exclude and would be invisible to them). Falls back to the
# local scratch copy when someone is mid-edit.
DEFAULT_CONFIG = REPO_ROOT / "docs" / "coordination" / "GPT_PLANNER_BSK_TARGET.json"
LOCAL_CONFIG = REPO_ROOT / ".local" / "nuc" / "gpt_planner_bsk_target.json"
if not DEFAULT_CONFIG.exists() and LOCAL_CONFIG.exists():
    DEFAULT_CONFIG = LOCAL_CONFIG
STATE_DIR = Path.home() / ".dsh" / "state"
NUDGE_LOG = STATE_DIR / "nue-gpt-nudge-log.jsonl"

CONVERSATION_UUID_RE = re.compile(r"chatgpt\.com/(?:g/[^/]+/)?c/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")


def log_nudge(record: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with NUDGE_LOG.open("a") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


# ── NUC-COLLAB-SKILL-003 Layer 2: target validity gate ──
# The canonical target must declare ACTIVE and contain a strictly parsed
# ChatGPT conversation URL before navigation/injection/click. Issue #3
# registry membership and generation are diagnostic only so legitimate
# session migration is not blocked by a stale registry row. This gate does
# NOT establish task authorization or prove that the remote page is healthy;
# those remain separate authorization and delivery/readback responsibilities.

GH_RUNNER = None  # tests may inject a stub; None => real gh CLI


def _gh_child_env(env: dict[str, str] | None = None) -> tuple[dict[str, str] | None, str | None]:
    """Build a child-only gh environment; GH_TOKEN_FILE is never logged or passed in argv."""
    child_env = dict(os.environ if env is None else env)
    if (child_env.get("GH_TOKEN") or "").strip():
        return child_env, None
    configured = (child_env.get("GH_TOKEN_FILE") or "").strip()
    if not configured:
        return child_env, None
    path = Path(configured).expanduser()
    if not path.is_absolute():
        return None, "GH_TOKEN_FILE must resolve to an absolute path"
    try:
        if path.is_symlink() or not path.is_file():
            return None, "GH_TOKEN_FILE must point to a regular non-symlink file"
        info = path.stat()
        if os.name == "posix" and stat.S_IMODE(info.st_mode) & 0o077:
            return None, "GH_TOKEN_FILE permissions are too broad; use chmod 600"
        token = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        return None, f"GH_TOKEN_FILE cannot be read ({type(exc).__name__})"
    if not token:
        return None, "GH_TOKEN_FILE is empty"
    if any(ch.isspace() for ch in token):
        return None, "GH_TOKEN_FILE must contain one token on one line"
    child_env["GH_TOKEN"] = token
    return child_env, None


def _default_gh_runner(*args: str):
    gh = shutil.which("gh") or "/usr/local/bin/gh"
    cmd = [gh, *args]
    child_env, error = _gh_child_env()
    if error:
        # Return a failed process shape so the existing generation gate stays
        # fail-closed without exposing any credential material.
        return subprocess.CompletedProcess(cmd, 1, "", error)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                          env=child_env)


def parse_registry_planner_rows(body: str) -> tuple[list[dict], list[str]]:
    """Parse planner rows; any structurally invalid planner row is fail-closed."""
    rows: list[dict] = []
    malformed: list[str] = []
    uuid_re = re.compile(
        r"^(?:chatgpt-thread:)?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
        re.IGNORECASE,
    )
    allowed_statuses = {"ACTIVE", "SUPERSEDED", "CANDIDATE", "UNVERIFIED"}
    for line in (body or "").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cols = [c.strip() for c in stripped.strip("|").split("|")]
        role = cols[0].upper().replace(" ", "") if cols and cols[0] else ""
        if "CHATGPT_PLANNER" not in role:
            continue
        if len(cols) < 5 or not stripped.endswith("|"):
            malformed.append(stripped[:160])
            continue
        session_id, address, generation, status = cols[1:5]
        normalized_status = status.upper()
        # SUPERSEDED rows are historical and cannot authorize dispatch.
        # Preserve them when their address is non-empty even if an old URL
        # no longer matches today's strict URL contract. All live/eligible
        # statuses still require strict address parsing.
        address_valid = bool(address) and (
            normalized_status == "SUPERSEDED"
            or _conversation_uuid(address) is not None
        )
        valid = (
            bool(uuid_re.fullmatch(session_id))
            and address_valid
            and bool(generation)
            and generation.isdigit()
            and bool(status)
            and normalized_status in allowed_statuses
        )
        if not valid:
            malformed.append(stripped[:160])
            continue
        rows.append({
            "session_id": session_id,
            "address": address,
            "generation": generation,
            "status": status.upper(),
        })
    return rows, malformed

def _fetch_rows_with(gh_runner, repo: str, issue: int) -> tuple[list[dict], list[str]] | None:
    """None only on transport failure; (rows, malformed) on a successful read."""
    try:
        p = gh_runner("api", f"repos/{repo}/issues/{issue}", "--jq", ".body")
    except Exception:
        return None
    if getattr(p, "returncode", 1) != 0:
        return None
    return parse_registry_planner_rows(getattr(p, "stdout", "") or "")


def fetch_registry_planner_rows(repo: str, issue: int) -> list[dict] | None:
    return _fetch_rows_with(GH_RUNNER or _default_gh_runner, repo, issue)


_SESSION_PATH_RE = re.compile(
    r"^/(?:g/g-p-[0-9a-f]{32}(?:-[A-Za-z0-9._-]+)?/)?c/"
    r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$")


def _is_uuid_str(value: str | None) -> bool:
    return bool(value) and bool(re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
        value or ""))

def _conversation_uuid(url: str | None) -> str | None:
    """Strictly parse a ChatGPT session URL and return its conversation
    UUID. https scheme, hostname exactly chatgpt.com, no userinfo, default
    or 443 port, and a path that is exactly a bare or project-scoped
    session path. Optional query/fragment is tolerated (it does not change
    session identity). Evil hosts, forged prefixes, extra path segments,
    other schemes — anything else returns None (fail-closed)."""
    if not url:
        return None
    try:
        parts = urllib.parse.urlsplit(url)
    except Exception:
        return None
    if (parts.scheme or "").lower() != "https":
        return None
    if (parts.hostname or "").lower() != "chatgpt.com":
        return None
    if parts.username or parts.password:
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    if port not in (None, 443):
        return None
    m = _SESSION_PATH_RE.match(parts.path or "")
    return m.group(1) if m else None


def verify_generation_gate(target: dict, repo: str, registry_issue: int,
                           gh_runner=None) -> tuple[bool, dict]:
    """Validate the configured target; registry data is diagnostic, not a
    delivery prerequisite. Task authorization and EVENT_ID deduplication are
    enforced by their own layers and are not replaced by this URL/status gate.

    Issue #75: A valid ChatGPT conversation URL is sufficient for delivery.
    The config status=ACTIVE check is retained for observability, but a valid
    conversation UUID in the target URL allows delivery even if the config
    status is not ACTIVE (e.g., newly created session not yet registered).
    """
    detail = {"gate": "generation", "target_url": (target.get("url") or "")[:100]}
    t_status = str(target.get("status") or "").strip().upper()
    t_uuid = _conversation_uuid(target.get("url") or "")

    # Issue #75: valid conversation UUID is sufficient for delivery.
    # Config status=ACTIVE is no longer a hard prerequisite.
    if not t_uuid:
        detail["reason"] = "target_url_missing_conversation_uuid"
        return False, detail

    # Config status is retained for observability but no longer blocks delivery
    detail["config_status"] = t_status or None
    detail["target_conversation_uuid"] = t_uuid

    # Issue #3 is retained for observability during session migration, but
    # registry transport/shape, UUID membership, and generation drift do not
    # block a target with a valid conversation UUID. Do not log row contents
    # or URLs here.
    runner = gh_runner if gh_runner is not None else (GH_RUNNER or _default_gh_runner)
    fetched = _fetch_rows_with(runner, repo, registry_issue)
    if fetched is None:
        detail["registry_diagnostic"] = {"readable": False}
    else:
        rows, malformed = fetched
        detail["registry_diagnostic"] = {
            "readable": True,
            "active_count": sum(1 for row in rows if row.get("status") == "ACTIVE"),
            "malformed": len(malformed) if malformed else 0,
        }

    detail["reason"] = "ok"
    return True, detail

def load_target(config_path: Path) -> dict:
    if not config_path.exists():
        sys.stderr.write(f"[bsk-gpt-nudge] config not found: {config_path}\n")
        sys.exit(6)
    cfg = json.loads(config_path.read_text())
    target = cfg.get("GPT_PLANNER_BSK_TARGET") or {}
    if not target.get("browser_instance_id") or not target.get("url"):
        sys.stderr.write("[bsk-gpt-nudge] config missing browser_instance_id/url\n")
        sys.exit(6)
    return target


def bsk(*args: str, json_out: bool = True) -> subprocess.CompletedProcess:
    bsk_bin = shutil.which("bsk") or "/Users/jack/.local/bin/bsk"
    cmd = [bsk_bin, *args, "--json"] if json_out else [bsk_bin, *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120)


def _agent_tabs(session: str, scope: str) -> list[dict]:
    """Return tab rows for a scope. `bsk()` appends --json, so parse the
    structured payload (the table format is not available on this path)."""
    p = bsk("tab", "list", "--session", session, "--scope", scope)
    if p.returncode != 0:
        return []
    try:
        data = json.loads(p.stdout.strip() or "{}")
    except json.JSONDecodeError:
        return []
    tabs = data.get("tabs") if isinstance(data, dict) else data
    return tabs if isinstance(tabs, list) else []


def _tab_by_uuid(session: str, scope: str, uuid: str) -> int | None:
    for t in _agent_tabs(session, scope):
        url = t.get("url") or ""
        if uuid in url:
            tid = t.get("tab_id")
            if isinstance(tid, int):
                return tid
    return None


def resolve_own_agent_tab(session: str, target_url: str) -> int | None:
    """§12 discipline: by default we DRIVE OUR OWN Agent Window tab (the
    create-route), never Jack's tab. Returns the agent tab id, navigating
    it to the canonical conversation URL first."""
    m = CONVERSATION_UUID_RE.search(target_url)
    uuid = m.group(1) if m else target_url
    tab = _tab_by_uuid(session, "agent", uuid)
    if tab is None:
        # agent tab may still be about:blank; take the first agent tab
        # and navigate it to the canonical target.
        tabs = _agent_tabs(session, "agent")
        tab = None
        for t in tabs:
            tid = t.get("tab_id")
            if isinstance(tid, int):
                tab = tid
                break
        if tab is None:
            return None
        nav = bsk("navigate", "--session", session, "--tab-id", str(tab),
                  target_url)
        if nav.returncode != 0:
            sys.stderr.write(f"[bsk-gpt-nudge] navigate failed: "
                             f"{nav.stderr[:200]}\n")
            return None
        time.sleep(3)
    return tab


def find_user_planner_tab(session: str, target_url: str) -> int | None:
    """Opt-in (`--drive-user-tab`): target Jack's own planner tab by
    conversation UUID. Used only when the task genuinely requires driving
    the user's page (hosts §12 explicit --tab-id targeting)."""
    m = CONVERSATION_UUID_RE.search(target_url)
    uuid = m.group(1) if m else target_url
    return _tab_by_uuid(session, "user", uuid)


def send_nudge(target: dict, nudge: dict, session: str,
               wait_s: int, timeout_s: int,
               drive_user_tab: bool = False) -> int:
    event_id: str = nudge["EVENT_ID"]
    route = "user-tab" if drive_user_tab else "agent-window-tab"
    if drive_user_tab:
        planner_tab = find_user_planner_tab(session, target["url"])
        if planner_tab is None:
            print(json.dumps({"event_id": event_id, "status": "TARGET_NOT_FOUND",
                              "detail": "no user tab matching the canonical "
                                        "conversation UUID"},
                             ensure_ascii=False))
            log_nudge({"event_id": event_id, "status": "TARGET_NOT_FOUND",
                       "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                       "route": route})
            sys.exit(5)
    else:
        planner_tab = resolve_own_agent_tab(session, target["url"])
        if planner_tab is None:
            print(json.dumps({"event_id": event_id, "status": "TARGET_NOT_FOUND",
                              "detail": "no Agent Window tab available "
                                        "(start a bsk session first)"},
                             ensure_ascii=False))
            log_nudge({"event_id": event_id, "status": "TARGET_NOT_FOUND",
                       "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                       "route": route})
            sys.exit(5)

    # 1a-bis. THINKING MODE (Jack 令 2026-10-20 固化): 免费档不开「思考」
    # 时回复短浅，规划席判词质量显著下降。幂等 + fail-soft：找不到开关或
    # 已开启都不阻塞发送；失败只记录，不重试。
    try:
        thinking = enable_thinking_mode(bsk_session=session,
                                        tab_id=str(planner_tab) if planner_tab else None)
        if thinking.get("found") and thinking.get("after") == "false":
            log_nudge({"event_id": event_id, "status": "THINKING_TOGGLE_UNVERIFIED",
                       "detail": "click attempted; after-state false", "route": "thinking"})
    except Exception as exc:  # fail-soft：绝不因开关失败而中断投递
        log_nudge({"event_id": event_id, "status": "THINKING_MODE_ERROR",
                   "detail": repr(exc)[:160], "route": "thinking"})

    # 1b. CAPACITY SENTINEL (hop-5 failure loop, 6244811447 §3 inv.5).
    #     Measured 2026-10-18: once the planner thread hits "聊天上下文已用完",
    #     the composer still accepts text but the send button keeps
    #     aria-disabled="true" and nothing is delivered. A sender that only
    #     checks "did I click send?" would report a false success here, so we
    #     probe thread capacity BEFORE injecting and fail loudly.
    js_capacity = """(() => {
  const body = document.body.innerText;
  const btn = [...document.querySelectorAll('button')].filter(b =>
    /发送|Send/i.test((b.getAttribute('aria-label')||'') + (b.textContent||'')))[0];
  return {
    exhaustedBanner: body.includes('聊天上下文已用完'),
    sendAriaDisabled: btn ? btn.getAttribute('aria-disabled') : null,
    composerPresent: !!([...document.querySelectorAll('div[contenteditable=true][role=textbox]')].find(e => e.offsetParent !== null))
  };
})()"""
    a0 = ["evaluate", "--session", session, "--json"]
    if planner_tab:
        a0 += ["--tab-id", str(planner_tab)]
    a0.append(js_capacity)
    try:
        cap_raw = subprocess.run([shutil.which("bsk") or "/Users/jack/.local/bin/bsk", *a0],
                                 capture_output=True, text=True, timeout=60).stdout
        cap = json.loads(cap_raw.strip())
        if isinstance(cap, dict) and isinstance(cap.get("value"), dict):
            cap = cap["value"]
        if not isinstance(cap, dict):
            cap = {}
    except (json.JSONDecodeError, subprocess.TimeoutExpired):
        cap = {}

    if cap.get("exhaustedBanner"):
        print(json.dumps({"event_id": event_id,
                          "status": "CHANNEL_ERROR_THREAD_EXHAUSTED",
                          "detail": "canonical planner thread reports "
                                    "'聊天上下文已用完'; sends are refused "
                                    "(send button aria-disabled=true even with "
                                    "text). Session rotation is out of scope "
                                    "(6244501732 §4) — needs a new canonical "
                                    "target decision.",
                          "capacity_probe": cap,
                          "route": route,
                          "target_url": target.get("url")},
                         ensure_ascii=False))
        log_nudge({"event_id": event_id,
                   "status": "CHANNEL_ERROR_THREAD_EXHAUSTED",
                   "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "route": route,
                   "capacity_probe": cap,
                   "target_url": target.get("url"),
                   "detail": "planner thread exhausted; send refused"})
        sys.exit(7)

    # 2. inject composer text (UTF-8-safe: base64 + TextDecoder).
    #    `--tab-id` is explicit per §12 discipline: never rely on the
    #    active-tab default. planner_tab None => Agent Window active tab
    #    (the create-route tab we opened at session start).
    b64 = base64.b64encode(nudge["text"].encode("utf-8")).decode("ascii")
    js_inject = f"""
(() => {{
  const b64 = '{b64}';
  const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  const text = new TextDecoder('utf-8').decode(bytes);
  const el = [...document.querySelectorAll('div[contenteditable=true][role=textbox]')].find(e => e.offsetParent !== null) || document.querySelector('div[contenteditable=true][role=textbox]');
  if (!el) return {{err: 'composer not found'}};
  el.focus();
  const ok = document.execCommand('insertText', false, text);
  return {{exec: ok, len: el.innerText.length,
          eid: el.innerText.includes('{event_id}'),
          mojibake: /[\\u00c0-\\u00ff]/.test(el.innerText.slice(-40))}};
}})()
"""
    args = ["evaluate", "--session", session, "--json"]
    if planner_tab:
        args += ["--tab-id", str(planner_tab)]
    args.append(js_inject)
    bsk_bin = shutil.which("bsk") or "/Users/jack/.local/bin/bsk"
    p = subprocess.run([bsk_bin, *args], capture_output=True, text=True, timeout=120)
    out = p.stdout.strip()
    try:
        r = json.loads(out)
    except json.JSONDecodeError:
        r = {"ok": False, "err": f"rc={p.returncode}: {out[:200]}\n{p.stderr[:200]}"}
    # `bsk evaluate --json` wraps the JS return under "value"; an RPC-level
    # failure carries "ok": false instead. Normalize both shapes.
    if isinstance(r, dict) and r.get("ok") is False:
        print(json.dumps({"event_id": event_id, "status": "SEND_FAILED",
                         "detail": r.get("message") or r.get("err") or str(r)},
                        ensure_ascii=False))
        log_nudge({"event_id": event_id, "status": "SEND_FAILED",
                   "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "route": route,
                   "detail": "evaluate rpc failure"})
        sys.exit(4)
    if isinstance(r, dict) and isinstance(r.get("value"), dict):
        r = r["value"]
    if not isinstance(r, dict):
        print(json.dumps({"event_id": event_id, "status": "SEND_FAILED",
                         "detail": f"unexpected evaluate payload: {out[:200]}"},
                        ensure_ascii=False))
        log_nudge({"event_id": event_id, "status": "SEND_FAILED", "route": route,
                   "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "detail": f"unexpected payload: {str(r)[:200]}"})
        sys.exit(4)
    if r.get("err") or not r.get("eid"):
        print(json.dumps({"event_id": event_id, "status": "SEND_FAILED",
                         "detail": f"inject readback failed: {r}"},
                        ensure_ascii=False))
        log_nudge({"event_id": event_id, "status": "SEND_FAILED", "route": route,
                   "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "detail": f"inject readback: {r}"})
        sys.exit(4)
    injected_len = r.get("len")

    # 3. send. Order matters and was established by measurement, not
    #    guesswork:
    #      a) NATIVE CDP click (`bsk click --selector`, real trusted mouse
    #         event sequence) — proven to work on canary #1.
    #      b) in-page `button.click()` fallback — observed to NO-OP on
    #         ChatGPT: execCommand-inserted text never reaches React's
    #         composer state, so the synthetic click is a dead end.
    #    After either attempt we *verify* (composer should clear); a send
    #    that leaves the composer populated is a failure, never a pass.
    def _composer_len() -> int:
        js = """(() => {
  const el = [...document.querySelectorAll('div[contenteditable=true][role=textbox]')].find(e => e.offsetParent !== null) || document.querySelector('div[contenteditable=true][role=textbox]');
  return {len: el ? el.innerText.length : -1};
})()"""
        a = ["evaluate", "--session", session, "--json"]
        if planner_tab:
            a += ["--tab-id", str(planner_tab)]
        a.append(js)
        try:
            out = subprocess.run([shutil.which("bsk") or "/Users/jack/.local/bin/bsk", *a],
                                 capture_output=True, text=True, timeout=60).stdout
            d = json.loads(out.strip())
            if isinstance(d, dict) and isinstance(d.get("value"), dict):
                d = d["value"]
            return int(d.get("len", -1))
        except Exception:
            return -1

    def _native_click() -> tuple[bool, str]:
        a2 = ["click", "--session", session,
              "--selector", 'button[aria-label="发送"]', "--json"]
        if planner_tab:
            a2 += ["--tab-id", str(planner_tab)]
        r2 = subprocess.run([shutil.which("bsk") or "/Users/jack/.local/bin/bsk", *a2],
                            capture_output=True, text=True, timeout=60)
        return r2.returncode == 0, r2.stderr[:200]

    js_send = """
(() => {
  const btns = [...document.querySelectorAll('button')].filter(b => {
    const l = (b.getAttribute('aria-label')||'') + (b.textContent||'');
    return /发送|Send/i.test(l);
  });
  if (!btns.length) return {clicked: false, reason: 'no send button'};
  if (btns[0].disabled) return {clicked: false, reason: 'send disabled'};
  btns[0].click();
  return {clicked: true};
})()
"""

    def _js_click() -> dict:
        a = ["evaluate", "--session", session, "--json"]
        if planner_tab:
            a += ["--tab-id", str(planner_tab)]
        a.append(js_send)
        r3 = subprocess.run([shutil.which("bsk") or "/Users/jack/.local/bin/bsk", *a],
                            capture_output=True, text=True, timeout=60)
        try:
            d = json.loads(r3.stdout.strip())
            if isinstance(d, dict) and isinstance(d.get("value"), dict):
                d = d["value"]
            return d if isinstance(d, dict) else {"clicked": False}
        except json.JSONDecodeError:
            return {"clicked": False, "reason": f"rc={r3.returncode} {r3.stderr[:120]}"}

    send_detail: dict = {}
    ok, err = _native_click()
    send_detail["native_click_rc_ok"] = ok
    if not ok:
        send_detail["native_click_err"] = err
    time.sleep(2)
    if _composer_len() > 1:
        # native click did not send; try the in-page click once
        send_detail["js_click"] = _js_click()
        time.sleep(2)
    if _composer_len() > 1:
        print(json.dumps({"event_id": event_id, "status": "SEND_FAILED",
                          "detail": "composer still populated after send "
                                    "attempts; message NOT delivered",
                          "send_detail": send_detail,
                          "injected_len": injected_len},
                         ensure_ascii=False))
        log_nudge({"event_id": event_id, "status": "SEND_FAILED", "route": route,
                   "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "detail": "composer not cleared after send attempts",
                   "send_detail": send_detail,
                   "injected_len": injected_len})
        sys.exit(4)

    # 4. readback: planner echoes the same EVENT_ID in a new assistant
    #    message region. Poll up to wait_s (bounded retries; the 2-min
    #    backoff rule from 6244811447 applies to *retries*, not to a
    #    single readback window).
    deadline = time.time() + max(0, wait_s)
    last = ""
    while time.time() < deadline:
        time.sleep(6)
        # Readback MUST prove an ASSISTANT turn quoted the EVENT_ID.
        # Measured 2026-10-18: a naive `body.innerText.split(EVENT_ID)`
        # counter returned 3 for a message whose reply had FAILED with
        # "消息流中的错误 / 重试" — the occurrences were the sidebar title,
        # the "你说:" label and our own user block. Counting text in the
        # page is NOT evidence of planner receipt; the assistant turn is.
        js_read = f"""
(() => {{
  const EID = '{event_id}';
  const ERR = /消息流中的错误|重试|出错|Something went wrong|NetworkError|生成回复时出错/;
  const cands = [...document.querySelectorAll('div')].filter(e => {{
    const t = (e.innerText || '').trim();
    return t.startsWith('GPT_NUDGE') && t.includes(EID);
  }});
  const user = cands.length ? cands[cands.length - 1] : null;
  let assistantText = null;
  if (user) {{
    let cur = user;
    for (let i = 0; i < 30 && cur; i++) {{
      const p = cur.parentElement;
      if (!p) break;
      const idx = [...p.children].indexOf(cur);
      if (idx >= 0 && p.children.length > idx + 1) {{
        for (let j = idx + 1; j < p.children.length; j++) {{
          const t = (p.children[j].innerText || '').trim();
          if (t.length > 0) {{ assistantText = t; break; }}
        }}
        if (assistantText !== null) break;
      }}
      cur = p;
    }}
  }}
  const vis = [...document.querySelectorAll('div[contenteditable=true][role=textbox]')]
      .find(e => e.offsetParent !== null);
  return {{
    userBlockFound: !!user,
    assistantText: assistantText === null ? null : assistantText.slice(0, 600),
    assistantQuotesEid: !!assistantText && assistantText.includes(EID),
    assistantError: !!assistantText && ERR.test(assistantText),
    composerCleared: (vis ? vis.innerText.length : 0) <= 1
  }};
}})()
"""
        args_read = ["evaluate", "--session", session, "--json"]
        if planner_tab:
            args_read += ["--tab-id", str(planner_tab)]
        args_read.append(js_read)
        p2 = subprocess.run([shutil.which("bsk") or "/Users/jack/.local/bin/bsk",
                             *args_read], capture_output=True, text=True, timeout=60)
        try:
            v = json.loads(p2.stdout.strip())
        except json.JSONDecodeError:
            continue
        if isinstance(v, dict) and isinstance(v.get("value"), dict):
            v = v["value"]
        if v.get("err"):
            continue
        last = json.dumps(v, ensure_ascii=False)
        if v.get("assistantQuotesEid"):
            status = "READBACK_CONFIRMED"
        elif v.get("assistantError"):
            # the planner turn itself failed (stream error) — this is a
            # channel error, never a pass and never a silent zero
            status = "CHANNEL_ERROR_ASSISTANT_FAILED"
        else:
            status = None  # keep polling
        if status:
            print(json.dumps({"event_id": event_id, "status": status,
                              "injected_len": injected_len,
                              "assistant_excerpt":
                                  (v.get("assistantText") or "")[:300],
                              "user_block_found": v.get("userBlockFound")},
                             ensure_ascii=False))
            log_nudge({"event_id": event_id, "status": status,
                       "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                            time.gmtime()),
                       "route": route,
                       "injected_len": injected_len,
                       "assistant_excerpt":
                           (v.get("assistantText") or "")[:300]})
            sys.exit(0 if status == "READBACK_CONFIRMED" else 9)
    print(json.dumps({"event_id": event_id, "status": "SENT_UNCONFIRMED",
                      "detail": f"no echo within {wait_s}s; last poll: "
                                f"{last[:200]}"},
                     ensure_ascii=False))
    log_nudge({"event_id": event_id, "status": "SENT_UNCONFIRMED",
               "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "route": route,
               "detail": f"wait window {wait_s}s exhausted; last={last[:200]}"})
    sys.exit(3)


def main() -> None:
    ap = argparse.ArgumentParser(description="Send a GPT_NUDGE via BSK")
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument("--target-url",
                    help="Override the configured conversation URL for this "
                         "send (e.g. a freshly-migrated chat whose URL has "
                         "not yet settled from a local handle to a UUID).")
    ap.add_argument("--session", required=True,
                    help="active bsk session id (started with "
                         "--no-focus against the target browser)")
    ap.add_argument("--event-id", required=True)
    ap.add_argument("--role", default="DSH_EXECUTOR",
                    choices=["DSH_EXECUTOR", "MCODE_EXECUTOR",
                             "MCODE_EXECUTOR", "ZCODE_EXECUTOR"])
    ap.add_argument("--generation", default="1")
    ap.add_argument("--target", default="Issue #4",
                    help="e.g. 'Issue #4 / comment 6244501732'")
    ap.add_argument("--evidence-url", required=True)
    ap.add_argument("--action", required=True,
                    help="what the planner should decide/do")
    ap.add_argument("--severity", default="INFO",
                    choices=["INFO", "DECISION_REQUIRED", "BLOCKED"])
    ap.add_argument("--extra", default="", help="freeform trailing note")
    ap.add_argument("--drive-user-tab", action="store_true",
                    help="Opt-in: target Jack's own planner tab by UUID "
                         "(default drives our own Agent Window tab, §12).")
    ap.add_argument("--wait", type=int, default=180,
                    help="readback window in seconds (default 180)")
    ap.add_argument("--registry-issue", type=int, default=3,
                    help="authoritative session registry issue (generation gate)")
    ap.add_argument("--registry-repo", default="jacjackai/novelUni",
                    help="registry repo (generation gate)")
    args = ap.parse_args()

    target = load_target(Path(args.config))
    if args.target_url:
        target = dict(target)
        target["url"] = args.target_url

    # NUC-COLLAB-SKILL-003 Layer 2: fail-closed generation gate BEFORE any
    # navigation, injection or click.
    gate_ok, gate_detail = verify_generation_gate(
        target, args.registry_repo, args.registry_issue)
    if not gate_ok:
        gate_detail.update({"event_id": args.event_id,
                            "status": "GENERATION_GATE_REFUSED"})
        print(json.dumps(gate_detail, ensure_ascii=False))
        log_nudge({"event_id": args.event_id,
                   "status": "GENERATION_GATE_REFUSED",
                   "reason": gate_detail.get("reason"),
                   "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "route": "generation-gate"})
        sys.exit(8)
    nudge_text = (
        f"GPT_NUDGE\n"
        f"EVENT_ID: {args.event_id}\n"
        f"ROLE: {args.role}\n"
        f"GENERATION: {args.generation}\n"
        f"REPO: jacjackai/novelUni\n"
        f"TARGET: {args.target}\n"
        f"EVIDENCE_URL: {args.evidence_url}\n"
        f"ACTION: {args.action}\n"
        f"SEVERITY: {args.severity}\n"
    )
    if args.extra:
        nudge_text += f"\n{args.extra}\n"
    nudge = {"EVENT_ID": args.event_id, "text": nudge_text}
    send_nudge(target, nudge, args.session, args.wait, 300,
               drive_user_tab=args.drive_user_tab)


if __name__ == "__main__":
    main()
