#!/usr/bin/env python3
"""Task-pool watchdog for dev-collab.

This script only counts explicitly machine-marked, currently claimable tasks. It
never creates tasks, assigns issues, changes labels, or treats an open issue as
claimable by itself.

Task body contract (case-insensitive field names):
  TASK_POOL_STATUS: CLAIMABLE
  PRIMARY_EXECUTOR: <configured seat id>
  DEPENDENCIES: NONE | SATISFIED
  BLOCKERS: NONE
  ## Scope
  ## Acceptance criteria
  ## Evidence

Only unassigned OPEN issues carrying the configured task-pool label can count.
If the pool is below the threshold, a planner wake is attempted only through an
explicitly configured wakeup.type=hook_command on the configured planner seat.
The hook is an argv array (never shell text); the JSON event replaces the
literal {event_json} token in argv. Other wakeup adapters are reported as
UNSUPPORTED rather than guessed.

Exit codes:
  0 = pool healthy / no wake needed
  2 = configuration or GitHub channel error (fail closed)
  3 = low pool detected but wake could not be verified/attempted
  10 = low pool event successfully handed to configured hook
"""
import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

from collab_schema import validate_config

HERE = Path(__file__).resolve().parent
DEFAULT_THRESHOLD = 3
DEFAULT_COOLDOWN_SECONDS = 900
DEFAULT_SCAN_INTERVAL_SECONDS = 300
DEFAULT_HOOK_TIMEOUT_SECONDS = 330

# A scheduler may launch Python with a reduced PATH. Prefer an explicit absolute
# GH_CLI_PATH, then PATH lookup, then common install locations. Never execute a
# relative path or fall back to a different binary when an explicit override is
# invalid: that could silently switch authentication/configuration contexts.
GH_FALLBACK_PATHS = (
    Path("/opt/homebrew/bin/gh"),  # Homebrew on Apple Silicon
    Path("/usr/local/bin/gh"),     # Homebrew on Intel / common local install
    Path("/opt/local/bin/gh"),     # MacPorts
    Path("/usr/bin/gh"),           # system package install
)


def resolve_gh_executable(env=None):
    """Resolve the GitHub CLI without assuming cron inherited an interactive PATH."""
    env = os.environ if env is None else env
    configured = (env.get("GH_CLI_PATH") or "").strip()
    if configured:
        candidate = Path(configured).expanduser()
        if not candidate.is_absolute():
            raise FileNotFoundError("GH_CLI_PATH must be an absolute path")
        if not candidate.is_file() or not os.access(candidate, os.X_OK):
            raise FileNotFoundError(
                f"GH_CLI_PATH is not an executable file: {candidate}"
            )
        return str(candidate)

    found = shutil.which("gh", path=env.get("PATH", ""))
    if found:
        return found

    home_value = env.get("HOME")
    home = Path(home_value).expanduser() if home_value else Path.home()
    candidates = (home / ".local" / "bin" / "gh", home / "bin" / "gh",
                  *GH_FALLBACK_PATHS)
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)

    raise FileNotFoundError(
        "gh executable not found in PATH or standard locations; "
        "set GH_CLI_PATH to its absolute executable path and ensure HOME "
        "points to the account with the intended gh authentication"
    )


def resolve_github_token(env=None):
    """Resolve an optional token without logging or persisting its value.

    GH_TOKEN from the process environment takes precedence. Otherwise, an
    explicitly configured GH_TOKEN_FILE may supply the token. The file must
    be an absolute, regular, non-symlink file and on POSIX must not be
    readable/writable by group or others (0600 or stricter). If no token
    source is configured, return (None, None) and let gh use its own auth.
    """
    env = os.environ if env is None else env
    token = (env.get("GH_TOKEN") or "").strip()
    if token:
        return token, None

    configured = (env.get("GH_TOKEN_FILE") or "").strip()
    if not configured:
        return None, None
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
    return token, None


def gh(args, repo, timeout=60):
    try:
        executable = resolve_gh_executable()
        cmd = [executable, *args, "-R", repo]
        child_env = os.environ.copy()
        token, token_error = resolve_github_token(child_env)
        if token_error:
            return None, token_error
        if token:
            # Inject only into the child process. Never place the token in argv,
            # command logs, state files, or the scheduler definition.
            child_env["GH_TOKEN"] = token
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False,
                              timeout=timeout, env=child_env)
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        return None, f"gh 调用失败: {exc}"
    if proc.returncode != 0:
        return None, (proc.stderr or proc.stdout or "gh 失败").strip()[:500]
    return proc.stdout, None


ROLE_ALIASES = {
    "dsh-executor": "DSH_EXECUTOR",
    "DSH_EXECUTOR": "DSH_EXECUTOR",
    "chatgpt-planner": "CHATGPT_PLANNER",
    "CHATGPT_PLANNER": "CHATGPT_PLANNER",
}


def normalize_role(value):
    """Normalize a configured or card-side role token to a canonical value.

    Config values are slugs (e.g. "dsh-executor") while protocol role tokens
    on cards are uppercase (e.g. "DSH_EXECUTOR"). They must compare equal.
    Unknown roles are returned unchanged so they still fail closed in the
    claimability predicate instead of being silently coerced to a known seat.
    """
    token = str(value or "").strip()
    return ROLE_ALIASES.get(token, token)


def field(body, name):
    match = re.search(rf"^\s*{re.escape(name)}\s*:\s*(.*?)\s*$",
                      body or "", re.I | re.M)
    return match.group(1).strip() if match else None


def has_section(body, names):
    headings = {n.lower() for n in names}
    for line in (body or "").splitlines():
        match = re.match(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
        if match and match.group(1).strip().lower() in headings:
            return True
    return False


def issue_is_claimable(issue, executor_id):
    """Return (bool, reasons); fail closed on missing or contradictory metadata.

    Two recognition paths (either suffices; both enforce open + unassigned):
      1. Legacy machine block: TASK_POOL_STATUS / PRIMARY_EXECUTOR /
         DEPENDENCIES / BLOCKERS + Scope/Acceptance/Evidence sections.
      2. Contract v1 event block ([NOVELUNI_GITHUB_EVENT]): an explicit
         RECIPIENT_ROLE matching the executor, STATUS: AUTHORIZED, and a
         present TASK_ID/EVENT_ID. Added by NUC-CHATGPT-DELIVERY-RECOVERY-001
         so new-contract task-pool cards are auto-claimable without weakening
         the legacy path or GitHub authorization.
    """
    reasons = []
    body = issue.get("body") or ""
    state = str(issue.get("state") or "OPEN").upper()
    assignees = issue.get("assignees") or []
    if state != "OPEN":
        reasons.append("issue_not_open")
    if assignees:
        reasons.append("already_assigned")

    # --- Path 2: contract v1 event block (new) ---
    event_block = re.search(
        r"\[NOVELUNI_GITHUB_EVENT\]\s*(?P<eb>.*?)\s*\[/NOVELUNI_GITHUB_EVENT\]",
        body, re.S | re.I)
    if event_block:
        eb = event_block.group("eb")
        recipient = (re.search(r"^\s*RECIPIENT_ROLE\s*:\s*(\S+)", eb, re.I | re.M) or [None, None])
        recipient = recipient[1].strip() if recipient and recipient[1] else None
        e_status = (re.search(r"^\s*STATUS\s*:\s*(\S+)", eb, re.I | re.M) or [None, None])
        e_status = e_status[1].strip().upper() if e_status and e_status[1] else None
        has_task_id = re.search(r"^\s*TASK_ID\s*:\s*\S+", eb, re.I | re.M) is not None
        has_event_id = re.search(r"^\s*EVENT_ID\s*:\s*\S+", eb, re.I | re.M) is not None
        if normalize_role(recipient) == normalize_role(executor_id) \
                and e_status == "AUTHORIZED" and has_task_id and has_event_id:
            return not reasons, reasons  # claimable via contract v1
        # otherwise fall through; record why this event block did not claim
        if recipient is None:
            reasons.append("v1_recipient_missing")
        elif normalize_role(recipient) != normalize_role(executor_id):
            reasons.append("v1_recipient_mismatch")
        if e_status != "AUTHORIZED":
            reasons.append("v1_status_not_authorized")
        if not (has_task_id and has_event_id):
            reasons.append("v1_event_fields_missing")
        # do not run legacy checks on a contract-v1 card; reasons above are definitive
        return not reasons, reasons

    # --- Path 1: legacy machine block (unchanged) ---
    status = (field(body, "TASK_POOL_STATUS") or "").upper()
    if status != "CLAIMABLE":
        reasons.append("status_not_explicitly_claimable")
    primary = field(body, "PRIMARY_EXECUTOR")
    if not primary:
        reasons.append("primary_executor_missing")
    elif normalize_role(primary) != normalize_role(executor_id):
        reasons.append("primary_executor_mismatch")
    dependencies = (field(body, "DEPENDENCIES") or "").upper()
    if dependencies not in {"NONE", "SATISFIED"}:
        reasons.append("dependencies_not_confirmed")
    blockers = (field(body, "BLOCKERS") or "").upper()
    if blockers != "NONE":
        reasons.append("blockers_not_explicitly_clear")
    if not has_section(body, {"scope", "allowed scope", "允许范围"}):
        reasons.append("scope_section_missing")
    if not has_section(body, {"acceptance criteria", "验收标准"}):
        reasons.append("acceptance_section_missing")
    if not has_section(body, {"evidence", "required evidence", "验收证据"}):
        reasons.append("evidence_section_missing")
    return not reasons, reasons


def load_config(path):
    try:
        cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"配置无法读取: {exc}") from exc
    if not isinstance(cfg, dict) or cfg.get("version") != 3:
        raise ValueError("task-pool watchdog 当前要求 version=3 的 seats 配置")
    errors, _warnings = validate_config(cfg)
    if errors:
        raise ValueError("配置 schema 校验失败: " + "；".join(errors))
    if not str(cfg.get("repo") or "").strip():
        raise ValueError("配置缺 repo")
    seats = cfg.get("seats")
    if not isinstance(seats, list):
        raise ValueError("配置缺 seats 数组")
    executor_id = cfg.get("primary_executor")
    if not executor_id:
        raise ValueError("配置缺 primary_executor；不能猜测当前执行席")
    executor_seats = [s for s in seats if isinstance(s, dict)
                      and s.get("id") == str(executor_id)
                      and "executor" in (s.get("roles") or [])]
    if len(executor_seats) != 1:
        raise ValueError(f"primary_executor={executor_id!r} 未唯一匹配执行席；不能猜测执行身份")
    planner_seats = [s for s in seats if isinstance(s, dict)
                     and "planner" in (s.get("roles") or [])]
    if len(planner_seats) != 1:
        raise ValueError(f"规划席必须唯一，当前匹配 {len(planner_seats)} 个；不能猜测唤醒目标")
    return cfg, str(executor_id), planner_seats[0]


def scan_pool(cfg, executor_id, gh_runner=gh, discovery_label="task-pool"):
    # Task-pool discovery label is pinned to "task-pool" (NUC-REMOVE-QODER-PLAN-FILTER-001):
    # the label is discovery-only, not authorization. Authorization still comes from the
    # fail-closed issue_is_claimable() checks below (TASK_POOL_STATUS / PRIMARY_EXECUTOR /
    # DEPENDENCIES / BLOCKERS / Scope / Acceptance / Evidence). The config's task_pool_label
    # / plan_label fields are no longer read for discovery, so a stale "qoder-plan" value in
    # the config cannot silently reroute task discovery.
    label = str(discovery_label or "").strip()
    if not label:
        raise ValueError("任务发现标签为空；不能猜测发现范围")
    out, err = gh_runner([
        "issue", "list", "--state", "open", "--label", label, "--limit", "1000",
        "--json", "number,title,body,assignees,labels,url,state"
    ], cfg["repo"])
    if err:
        raise RuntimeError(err)
    try:
        issues = json.loads(out or "[]")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"gh issue list 返回非 JSON: {exc}") from exc
    if not isinstance(issues, list):
        raise RuntimeError("gh issue list 返回格式不是数组")
    claimable, rejected = [], []
    for issue in issues:
        ok, reasons = issue_is_claimable(issue, executor_id)
        if ok:
            claimable.append(issue)
        else:
            rejected.append({"number": issue.get("number"), "reasons": reasons})
    return claimable, rejected, len(issues)


def load_state(path):
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, json.JSONDecodeError):
        # Corrupt state cannot safely prove cooldown/deduplication; fail closed.
        raise ValueError(f"状态文件损坏或不可读: {path}")


def pending_authorized_ledger(claimable, rejected, executor_id, state,
                              enabled=True):
    """Separate 'no new event' from 'no pending authorized work'
    (NUC-LEGACY-ROUTE-CLEANUP-001 planner correction 6339436628, 2026-10-22).

    Returns the list of pending authorized tasks: issues that are currently
    claimable, or previously claimable (still recorded in the ledger without a
    terminal verdict), that have NOT been recorded as VERDICT: PASS / CLOSED /
    RETIRED. An OPEN authorized task therefore stays pending across rounds
    even when no new GitHub comment arrived.

    Each entry: {number, issue_title, basis, verdict, priority}.

    With `enabled=False` (legacy mode, used by existing tests that assert
    TASK_POOL_LOW / pool-healthy semantics) the ledger is not consulted, so
    the pre-fix behavior is preserved exactly.
    """
    if not enabled:
        return []
    now_claimable = {i.get('number') for i in claimable
                     if isinstance(i.get('number'), int)}
    ledger = state.get('active_task_ledger') or {}
    previously = set()
    for num, entry in ledger.items():
        if isinstance(entry, dict) and entry.get('verdict') not in ('PASS', 'CLOSED', 'RETIRED'):
            try:
                previously.add(int(num))
            except (TypeError, ValueError):
                pass
    pending_numbers = now_claimable | previously
    exclude = set()
    for r in rejected:
        reasons = r.get('reasons') or []
        if any(k in reasons for k in ('issue_not_open', 'already_assigned',
                                      'primary_executor_mismatch',
                                      'v1_recipient_mismatch')):
            exclude.add(r.get('number'))
    pending_numbers -= exclude
    result = []
    for num in sorted(pending_numbers):
        entry = ledger.get(str(num)) or {}
        verdict = entry.get('verdict', 'NONE')
        if verdict in ('PASS', 'CLOSED', 'RETIRED'):
            continue
        title = next((i.get('title', '') for i in claimable
                      if i.get('number') == num), '')
        basis = 'claimable_now' if num in now_claimable else 'previously_claimable'
        prio_m = re.search(r'\[?P([0-9])\b', title or '', re.I)
        result.append({
            'number': num,
            'issue_title': title,
            'basis': basis,
            'verdict': verdict,
            'priority': int(prio_m.group(1)) if prio_m else 9,
        })
    result.sort(key=lambda x: (x['priority'], x['number']))
    return result


def record_task_verdict(state, state_path, issue_number, verdict, note=''):
    """Persist a completion verdict for an active task (idempotent, append-only
    audit trail). Keeps 'active_task_ledger' current so pending_authorized_ledger
    stops counting a task once it reaches a terminal verdict."""
    ledger = state.setdefault('active_task_ledger', {})
    key = str(issue_number)
    entry = ledger.setdefault(key, {'verdict': 'NONE', 'history': []})
    entry['history'].append({'verdict': verdict, 'note': note,
                             'ts': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())})
    entry['verdict'] = verdict
    if note:
        entry['last_note'] = note
    atomic_save(state_path, state)



def atomic_save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def dispatch_wake(planner, event):
    if str(planner.get("status") or "").upper() != "ACTIVE":
        return False, f"规划席 status={planner.get('status')!r}，未验证为 ACTIVE；拒绝唤醒"
    wakeup = planner.get("wakeup")
    if not isinstance(wakeup, dict):
        return False, "规划席缺 wakeup 配置"
    if wakeup.get("type") != "hook_command":
        return False, f"UNSUPPORTED_WAKEUP_ADAPTER: {wakeup.get('type')!r}；本脚本不猜测 BSK/其他工具参数"
    params = wakeup.get("params") or {}
    argv = params.get("argv")
    if not isinstance(argv, list) or not argv or not all(isinstance(x, str) and x for x in argv):
        return False, "规划席 hook_command.params.argv 必须是非空字符串数组"
    payload = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
    command = [arg.replace("{event_json}", payload) for arg in argv]
    if not any("{event_json}" in arg for arg in argv):
        command.append(payload)
    timeout_seconds = int(planner.get("_hook_timeout_seconds", DEFAULT_HOOK_TIMEOUT_SECONDS))
    try:
        proc = subprocess.run(command, capture_output=True, text=True,
                              check=False, timeout=timeout_seconds)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as exc:
        return False, f"规划席 hook 执行失败: {exc}"
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or f"exit={proc.returncode}").strip()[:500]
        return False, f"规划席 hook 返回非零退出码 {proc.returncode}: {detail}"
    return True, (proc.stdout or "").strip()[:500] or "hook exit=0（仅确认进程成功，不代表规划席已回读）"


def run_once(config_path, threshold=None, now=None, gh_runner=gh, wake_runner=dispatch_wake):
    cfg, executor_id, planner = load_config(config_path)
    planner["_hook_timeout_seconds"] = cfg.get("planner_wake_timeout_sec", DEFAULT_HOOK_TIMEOUT_SECONDS)
    threshold = int(threshold if threshold is not None else cfg.get(
        "min_claimable_tasks", DEFAULT_THRESHOLD))
    if threshold < 1:
        raise ValueError("min_claimable_tasks 必须 ≥1")
    claimable, rejected, scanned = scan_pool(cfg, executor_id, gh_runner=gh_runner)
    state_path = Path(config_path).parent / "task_pool_watchdog_state.json"
    state = load_state(state_path)
    now = int(now if now is not None else time.time())
    pool_fingerprint = ",".join(sorted(str(i.get("number")) for i in claimable))
    cooldown = int(cfg.get("planner_wake_cooldown_sec", DEFAULT_COOLDOWN_SECONDS))
    previous = state.get("last_wake", {})
    same_pool = previous.get("pool_fingerprint") == pool_fingerprint
    last_wake = int(previous.get("epoch", 0) or 0)
    healthy = len(claimable) >= threshold
    cooling_down = (not healthy and same_pool and now - last_wake < cooldown)

    # A failed delivery keeps one pending event identity across retries. This
    # makes adapter-side persistent idempotency effective when a nonzero/timeout
    # result causes the next scan to retry. Recovery clears the pending episode.
    event_sequence = int(state.get("event_sequence", 0) or 0)
    pending_event = state.get("pending_event")
    if pending_event and pending_event.get("pool_fingerprint") != pool_fingerprint:
        state.pop("pending_event", None)
        pending_event = None
    if not healthy and not cooling_down and not pending_event:
        event_sequence += 1
        state["event_sequence"] = event_sequence
        pending_event = {
            "event_id": f"NUC-TASK-POOL-LOW-{pool_fingerprint or 'EMPTY'}-{now}-{event_sequence}",
            "pool_fingerprint": pool_fingerprint,
            "created_epoch": now,
        }
        state["pending_event"] = pending_event
        atomic_save(state_path, state)

    event = {
        "event_id": (pending_event or {}).get("event_id") or
                    f"NUC-TASK-POOL-LOW-{pool_fingerprint or 'EMPTY'}-{now}-{event_sequence}",
        "event_type": "TASK_POOL_LOW",
        "repo": cfg["repo"],
        "executor_id": executor_id,
        "claimable_count": len(claimable),
        "threshold": threshold,
        "claimable_issue_numbers": [i.get("number") for i in claimable],
        "scanned_issue_count": scanned,
        "rejected_issue_count": len(rejected),
        "triggered_at_epoch": now,
        "reason": ("claimable_task_count_below_threshold" if not healthy
                    else "claimable_task_count_at_or_above_threshold"),
    }
    pending_enabled = bool(cfg.get("pending_task_ledger", True))
    pending = pending_authorized_ledger(
        claimable, rejected, executor_id, state, enabled=pending_enabled)
    pending_auth = len(pending)
    if pending:
        top = pending[0]
        event["event_type"] = "PENDING_AUTHORIZED_TASK"
        event["pending_authorized_task_count"] = pending_auth
        event["pending_authorized_tasks"] = pending
        event["resume_target"] = {"issue": top["number"],
                                   "title": top["issue_title"],
                                   "priority": top["priority"],
                                   "verdict": top["verdict"]}
    print(json.dumps({**event, "status": "HEALTHY" if healthy else "LOW",
                      "pending_authorized_task_count": pending_auth,
                      "rejected": rejected}, ensure_ascii=False), flush=True)
    if pending:
        # Authorized work remains incomplete: NOT a no-work cycle. Resume the
        # highest-priority pending task instead of waiting for a new event.
        state.update({"last_pool_fingerprint": pool_fingerprint,
                      "last_scan_epoch": now, "outage_active": False})
        atomic_save(state_path, state)
        print(f"collab_task_pool_watchdog: PENDING_AUTHORIZED "
              f"count={pending_auth} resume=issue#{event['resume_target']['issue']}",
              flush=True)
        if not healthy:
            ok, detail = wake_runner(planner, event)
            if ok:
                state["last_wake"] = {"pool_fingerprint": pool_fingerprint,
                                      "epoch": now, "event_id": event["event_id"]}
                state.pop("pending_event", None)
                state["outage_active"] = True
                atomic_save(state_path, state)
                print(f"collab_task_pool_watchdog: WAKE_HOOK_OK —— {detail}",
                      flush=True)
                return 10
            print(f"collab_task_pool_watchdog: WAKE_FAILED —— {detail}", flush=True)
            return 3
        return 0
    if healthy:
        state.update({"last_pool_fingerprint": pool_fingerprint,
                      "last_scan_epoch": now, "outage_active": False})
        state.pop("last_wake", None)  # recovery resets cooldown, not event identity
        state.pop("pending_event", None)
        atomic_save(state_path, state)
        return 0
    if cooling_down:
        state["last_scan_epoch"] = now
        atomic_save(state_path, state)
        print(f"collab_task_pool_watchdog: COOLDOWN —— 同一任务池状态距上次唤醒 {now-last_wake}s，冷却 {cooldown}s", flush=True)
        return 3
    ok, detail = wake_runner(planner, event)
    if ok:
        state["last_wake"] = {"pool_fingerprint": pool_fingerprint, "epoch": now,
                              "event_id": event["event_id"]}
        state.pop("pending_event", None)
        state["last_pool_fingerprint"] = pool_fingerprint
        state["last_scan_epoch"] = now
        state["outage_active"] = True
        atomic_save(state_path, state)
        print(f"collab_task_pool_watchdog: WAKE_HOOK_OK —— {detail}", flush=True)
        return 10
    print(f"collab_task_pool_watchdog: WAKE_FAILED —— {detail}", flush=True)
    return 3


def main():
    ap = argparse.ArgumentParser(description="定期扫描 GitHub 可领取任务池，低于阈值时请求唤醒规划席")
    ap.add_argument("--config", default=None)
    ap.add_argument("--threshold", type=int, default=None)
    ap.add_argument("--once", action="store_true", help="执行一轮扫描后退出（默认行为）")
    ap.add_argument("--daemon", action="store_true", help="常驻扫描；间隔默认 300 秒")
    ap.add_argument("--interval", type=int, default=None,
                    help="守护模式扫描间隔秒数")
    ap.add_argument("--record-verdict", action="store_true",
                    help="记录某任务的验收结果（配合 --issue-number/--verdict）；"
                         "把 VERDICT: PASS/CLOSED/RETIRED 写入 active-task ledger，"
                         "让 pending 清单不再计数该任务。不改变轮询节奏或凭据。")
    ap.add_argument("--issue-number", type=int, default=None,
                    help="--record-verdict 的目标 issue 号")
    ap.add_argument("--verdict", default="PASS",
                    help="验收结果：PASS / PARTIAL / CLOSED / RETIRED / BLOCKED")
    args = ap.parse_args()
    cfg_path = Path(args.config) if args.config else _find_config()
    if not cfg_path or not cfg_path.exists():
        print("collab_task_pool_watchdog: FAIL —— 找不到 .collab/config.json", flush=True)
        return 2
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        interval = int(args.interval if args.interval is not None else
                       cfg.get("task_pool_scan_interval_sec", DEFAULT_SCAN_INTERVAL_SECONDS))
        if interval < 5:
            raise ValueError("扫描间隔不得小于 5 秒")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"collab_task_pool_watchdog: FAIL —— {exc}", flush=True)
        return 2
    if args.record_verdict:
        if args.issue_number is None:
            print("collab_task_pool_watchdog: FAIL —— --record-verdict 需要 --issue-number",
                  flush=True)
            return 2
        state_path = Path(cfg_path).parent / "task_pool_watchdog_state.json"
        state = load_state(state_path)
        record_task_verdict(state, state_path, args.issue_number,
                            args.verdict.upper())
        print(f"collab_task_pool_watchdog: VERDICT_RECORDED "
              f"issue={args.issue_number} verdict={args.verdict.upper()}", flush=True)
        return 0
    if not args.daemon:
        try:
            return run_once(cfg_path, threshold=args.threshold)
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"collab_task_pool_watchdog: FAIL —— {exc}", flush=True)
            return 2
    print(f"collab_task_pool_watchdog: DAEMON —— repo={cfg.get('repo')} interval={interval}s", flush=True)
    while True:
        try:
            run_once(cfg_path, threshold=args.threshold)
        except (ValueError, RuntimeError) as exc:
            print(f"collab_task_pool_watchdog: FAIL —— {exc}", flush=True)
        time.sleep(interval)


def _find_config():
    here = Path.cwd()
    for candidate in (here / ".collab" / "config.json", here / "collab.json"):
        if candidate.exists():
            return candidate
    return None


if __name__ == "__main__":
    sys.exit(main())
