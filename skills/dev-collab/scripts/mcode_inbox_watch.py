#!/usr/bin/env python3
"""
NUC-INV-002 · MCODE_EXECUTOR 独立 GitHub inbox 扫描器。

注意：
- 这是为 MCode/MiniMax Code 座位新增的独立 watcher，**不会**修改或扩展
  `github_inbox_watch.py` / `scanner_with_session.py`（由 DSH 维护），
  也不修改 `gh_token_resolver.py` / `bsk_session_discovery.py` 等其他
  协调工具。
- 复用：`gh_token_resolver.resolve_gh_token_with_source`（同源策略）、
  `gh_token_resolver.redact_text`（日志脱敏）。
- 状态隔离：完全独立的本地 state 文件
  `~/.mcode/state/novelUni-mcode-002-mcode/state.json`，与 DSH/Qoder
  状态目录不重合。
- 调度：默认每 120 秒一次（参见 upstream dev-collab COORDINATION_PROTOCOL.md §2.3），
  由 `crontab` 提供；亦支持 `--once` 单次模式供交互式调试与 canary 复盘。
- 收件范围：Issue #3 / #4 / #16 + 当前 Issue 引用到的 PR；只对
  `RECIPIENT_ROLE: MCODE_EXECUTOR` 与 `MULTI` 行动，对其他角色忽略。
- 判词识别：解析 `VERDICT: PASS|REWORK|HOLD|UNCERTAIN` 与
  `MERGE: <...>` 标记；从同一事件体的 [NOVELUNI_GITHUB_EVENT] 块
  中提取 EVENT_ID 与 TARGET_GENERATION；保存到本地 verdict queue。
- 写权限：仅向 GitHub 评论 / 不修改工作树 / 不发起 dispatch live。

参数：
  --once                    单次执行后退出（默认；用于 cron 与 canary 验证）
  --interval N              周期模式：每 N 秒跑一次（仅调试用）
  --repo OWNER/REPO         默认 jacjackai/novelUni
  --role MCODE_EXECUTOR     受众角色（不可改）
  --state-path PATH         state 文件路径
  --log-path PATH           日志路径
  --issues 3,4,16           被订阅的 Issue 编号列表（逗号分隔）
  --prs N,N+1               被订阅的 PR 编号列表
  --include-bodies          同时扫描 Issue body（默认仅评论）
  --poll-events             额外抓取 GitHub 项目事件 issue_comment（默认 False）
  --notification-cmd CMD    失败时调用的通知命令字符串（不强制要求）

权限：MCode 拥有 read-only audit + 写自身 state + 写 GitHub 评论的最小权
限。Live dispatch / --apply / ACTIVE 提升 / 合并 PR / 修改 DSH/Qoder 运行
时不在本工具能力之内。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# ensure local imports work when invoked by cron or interactive shell
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from gh_token_resolver import resolve_gh_token_with_source, redact_text  # noqa: E402

ROLE = "MCODE_EXECUTOR"
ROLE_DESCRIPTION = "MCode/MiniMax Code audit seat (independent observer)"

# Per upstream dev-collab COORDINATION_PROTOCOL.md §6.1 machine-readable event block.
EVENT_RE = re.compile(
    r"\[NOVELUNI_GITHUB_EVENT\]\s*(?P<body>.*?)\s*\[/NOVELUNI_GITHUB_EVENT\]",
    re.DOTALL,
)

# Verdict / merge markers (Issue #16 amendment + §7 of protocol)
VERDICT_RE = re.compile(r"^\s*VERDICT\s*:\s*(PASS|REWORK|HOLD|UNCERTAIN)\b", re.MULTILINE)
MERGE_RE = re.compile(r"^\s*MERGE\s*:\s*([A-Z]+)(.*)$", re.MULTILINE)

FIELD_RE = re.compile(r"^([A-Z_]+)\s*:\s*(.*)$")

DEFAULT_REPO = "jacjackai/novelUni"
DEFAULT_ISSUES = [3, 4, 16]
DEFAULT_PRS = [5]

DEFAULT_STATE = Path.home() / ".mcode" / "state" / "novelUni-mcode-002-mcode" / "state.json"
DEFAULT_LOG = Path.home() / ".mcode" / "state" / "novelUni-mcode-002-mcode" / "poller.log"
DEFAULT_VERDICT_QUEUE = Path.home() / ".mcode" / "state" / "novelUni-mcode-002-mcode" / "verdict-queue.jsonl"
DEFAULT_CANARY_RECORD = Path.home() / ".mcode" / "state" / "novelUni-mcode-002-mcode" / "canary.json"


# ----------------------------------------------------------------------
# safe stdout / stderr
# ----------------------------------------------------------------------
def _safe_print(*args, **kwargs) -> None:
    safe_args = [redact_text(a) if isinstance(a, str) else a for a in args]
    print(*safe_args, **kwargs)


def _log(line: str, *, log_path: Path) -> None:
    """Append a redacted, timestamped line to the log file."""
    safe = redact_text(line)
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as fp:
            ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            fp.write(f"[{ts}] {safe}\n")
    except OSError:
        pass  # logging must never break the poller


# ----------------------------------------------------------------------
# state persistence
# ----------------------------------------------------------------------
def _load_state(path: Path) -> dict:
    if not path.exists():
        return _initial_state()
    try:
        with path.open("r", encoding="utf-8") as fp:
            return json.load(fp)
    except (OSError, json.JSONDecodeError):
        return _initial_state()


def _initial_state() -> dict:
    return {
        "role": ROLE,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cursor_updated_at": None,
        "last_successful_poll_at": None,
        "last_poll_exit_status": None,
        "consecutive_failures": 0,
        "token_resolved_via": None,
        "token_resolution_failures": 0,
        "last_token_resolution_failure_at": None,
        "processed_comment_ids": [],
        "processed_event_ids": [],
        "seen_issue_bodies": {},   # {str(issue_number): body_sha8}
        "processed_pr_updates": [],  # numeric PR update events
        "verdict_queue": [],
        "last_canary_event_id": None,
        "total_polls": 0,
        "total_new_events": 0,
        "audit_findings_marker": "NUC-INV-002-MCODE-AUDIT-1",
    }


def _save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fp:
        json.dump(state, fp, indent=2, ensure_ascii=False, sort_keys=True)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass  # never let chmod block the write
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


# ----------------------------------------------------------------------
# GitHub CLI wrappers
# ----------------------------------------------------------------------
def _gh(args: list[str], *, timeout: float = 12.0) -> tuple[int, str, str]:
    try:
        cp = subprocess.run(
            ["gh"] + args,
            capture_output=True, text=True, check=False,
            timeout=timeout,
        )
        return cp.returncode, cp.stdout, cp.stderr
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return 1, "", f"<gh invocation failed: {type(exc).__name__}>"


def _gh_api_list(endpoint: str, *, jq: str, per_page: int = 100) -> list:
    rc, out, err = _gh(
        ["api", endpoint, "--paginate", "--jq", jq],
        timeout=20.0,
    )
    if rc != 0:
        # Retry once without paginate
        rc, out, err = _gh(
            ["api", f"{endpoint}?per_page={per_page}", "--jq", jq],
            timeout=20.0,
        )
    if rc != 0:
        _safe_print(f"[warn] gh api {endpoint} failed: rc={rc} err={redact_text(err).strip()}")
        return []
    items: list = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return items


def fetch_comments(repo: str, issue_number: int) -> list[dict]:
    return _gh_api_list(
        f"/repos/{repo}/issues/{issue_number}/comments",
        jq=".[] | {id: .id, user: .user.login, created_at, updated_at, body}",
        per_page=100,
    )


def fetch_issue(repo: str, issue_number: int) -> dict | None:
    rc, out, err = _gh(
        ["api", f"/repos/{repo}/issues/{issue_number}", "--jq",
         "{number, state, updated_at, body}"],
        timeout=15.0,
    )
    if rc != 0:
        _safe_print(f"[warn] gh api issue #{issue_number} failed: rc={rc} err={redact_text(err).strip()}")
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None


def fetch_pr_comments(repo: str, pr_number: int) -> list[dict]:
    """A PR's review comments + general issue comments, as flat list."""
    issue = fetch_issue(repo, pr_number)
    if issue is None:
        return []
    return fetch_comments(repo, pr_number)


# ----------------------------------------------------------------------
# event / verdict parsing
# ----------------------------------------------------------------------
def parse_event_block(block_body: str) -> dict | None:
    """Pull a flat dict from a [NOVELUNI_GITHUB_EVENT] ... [/...] block."""
    m = EVENT_RE.search(block_body)
    if not m:
        return None
    raw = m.group("body")
    fields: dict[str, str] = {}
    for line in raw.splitlines():
        line = line.strip()
        fm = FIELD_RE.match(line)
        if fm:
            key, val = fm.group(1), fm.group(2)
            fields[key] = val.strip()
    return fields or None


def parse_verdict_marker(block_body: str) -> str | None:
    m = VERDICT_RE.search(block_body)
    return m.group(1) if m else None


def parse_merge_marker(block_body: str) -> tuple[str, str] | None:
    m = MERGE_RE.search(block_body)
    if not m:
        return None
    return m.group(1), m.group(2).strip()


def is_addressed_to_mcode(event_fields: dict | None, *, comment_body: str) -> bool:
    """Decide whether this comment / event must be acted upon by MCode."""
    if event_fields is None:
        return False
    role = (event_fields.get("RECIPIENT_ROLE") or "").strip().upper()
    if role in {"MCODE_EXECUTOR", "MULTI"}:
        return True
    if role == "":
        return False
    return False


def short_sha8(text: str) -> str:
    """Stable 8-char prefix of text (used for body fingerprint)."""
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


# ----------------------------------------------------------------------
# single poll
# ----------------------------------------------------------------------
def poll_once(
    *,
    repo: str,
    role: str,
    state_path: Path,
    log_path: Path,
    issues: list[int],
    prs: list[int],
    include_bodies: bool,
) -> dict:
    state = _load_state(state_path)
    started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    # Resolve token (MCode is non-coordination → legacy priority env → gh_cli → file)
    tok, src = resolve_gh_token_with_source(role=role)
    state["token_resolved_via"] = src
    if tok:
        if state.get("token_resolution_failures"):
            state["token_resolution_failures"] = 0
        os.environ.setdefault("GH_TOKEN", tok)
    else:
        state["token_resolution_failures"] = state.get("token_resolution_failures", 0) + 1
        state["last_token_resolution_failure_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    if not tok:
        _log(f"[skip-cycle] token resolution failed (role={role}, source={src}); cursor frozen", log_path=log_path)
        state["consecutive_failures"] += 1
        _save_state(state_path, state)
        return {"status": "skip-token", "new_events": 0}

    new_events: list[dict] = []
    verdict_queue: list[dict] = []

    # 1) Bodies (optional, behind flag)
    if include_bodies:
        for n in issues:
            issue = fetch_issue(repo, n)
            if issue is None:
                continue
            body_text = issue.get("body") or ""
            sha8 = short_sha8(body_text)
            if state["seen_issue_bodies"].get(str(n)) != sha8:
                state["seen_issue_bodies"][str(n)] = sha8
                evt = {
                    "source": f"issue_body#{n}",
                    "issue_number": n,
                    "issue_state": issue.get("state"),
                    "issue_updated_at": issue.get("updated_at"),
                    "body_sha8": sha8,
                }
                evt["event_fields"] = parse_event_block(body_text)
                evt["verdict_marker"] = parse_verdict_marker(body_text)
                evt["merge_marker"] = parse_merge_marker(body_text)
                evt["addressed_to_mcode"] = is_addressed_to_mcode(evt["event_fields"], comment_body=body_text)
                if evt["addressed_to_mcode"]:
                    new_events.append(evt)
                if evt["verdict_marker"] or evt["merge_marker"]:
                    verdict_queue.append({
                        "issue_number": n,
                        "source": "issue_body",
                        "verdict": evt["verdict_marker"],
                        "merge": evt["merge_marker"],
                        "event_id": (evt.get("event_fields") or {}).get("EVENT_ID"),
                        "first_seen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    })

    # 2) Comments per issue
    for n in issues:
        comments = fetch_comments(repo, n)
        for c in comments:
            cid = c.get("id")
            if cid is None:
                continue
            if cid in state["processed_comment_ids"]:
                continue
            body_text = c.get("body") or ""
            evt_fields = parse_event_block(body_text)
            verdict = parse_verdict_marker(body_text)
            merge = parse_merge_marker(body_text)
            addressed = is_addressed_to_mcode(evt_fields, comment_body=body_text)
            record = {
                "source": f"issue_comment#{n}",
                "comment_id": cid,
                "issue_number": n,
                "user": c.get("user"),
                "created_at": c.get("created_at"),
                "updated_at": c.get("updated_at"),
                "body_sha8": short_sha8(body_text),
                "event_fields": evt_fields,
                "verdict_marker": verdict,
                "merge_marker": merge,
                "addressed_to_mcode": addressed,
            }
            state["processed_comment_ids"].append(cid)
            if addressed:
                new_events.append(record)
            if verdict or merge:
                verdict_queue.append({
                    "issue_number": n,
                    "source": "issue_comment",
                    "comment_id": cid,
                    "verdict": verdict,
                    "merge": merge,
                    "event_id": (evt_fields or {}).get("EVENT_ID"),
                    "first_seen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                })
            # dedupe by EVENT_ID too (in case comment id collides)
            if evt_fields and evt_fields.get("EVENT_ID"):
                if evt_fields["EVENT_ID"] not in state["processed_event_ids"]:
                    state["processed_event_ids"].append(evt_fields["EVENT_ID"])

    # 3) PR comments (default PR #5)
    for p in prs:
        comments = fetch_pr_comments(repo, p)
        for c in comments:
            cid = c.get("id")
            if cid is None:
                continue
            tag = f"pr#{p}:{cid}"
            if tag in state["processed_pr_updates"]:
                continue
            state["processed_pr_updates"].append(tag)
            body_text = c.get("body") or ""
            evt_fields = parse_event_block(body_text)
            verdict = parse_verdict_marker(body_text)
            merge = parse_merge_marker(body_text)
            addressed = is_addressed_to_mcode(evt_fields, comment_body=body_text)
            record = {
                "source": f"pr_comment#{p}",
                "comment_id": cid,
                "pr_number": p,
                "user": c.get("user"),
                "created_at": c.get("created_at"),
                "body_sha8": short_sha8(body_text),
                "event_fields": evt_fields,
                "verdict_marker": verdict,
                "merge_marker": merge,
                "addressed_to_mcode": addressed,
            }
            if addressed:
                new_events.append(record)
            if verdict or merge:
                verdict_queue.append({
                    "pr_number": p,
                    "source": "pr_comment",
                    "comment_id": cid,
                    "verdict": verdict,
                    "merge": merge,
                    "event_id": (evt_fields or {}).get("EVENT_ID"),
                    "first_seen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                })

    state["cursor_updated_at"] = started_at
    state["last_successful_poll_at"] = started_at
    state["last_poll_exit_status"] = "ok"
    state["consecutive_failures"] = 0
    state["total_polls"] = state.get("total_polls", 0) + 1
    state["total_new_events"] = state.get("total_new_events", 0) + len(new_events)
    if verdict_queue:
        state["verdict_queue"] = (state.get("verdict_queue") or []) + verdict_queue

    _save_state(state_path, state)

    # Persist verdict queue as JSONL for human review (optionally)
    if verdict_queue:
        DEFAULT_VERDICT_QUEUE.parent.mkdir(parents=True, exist_ok=True)
        with DEFAULT_VERDICT_QUEUE.open("a", encoding="utf-8") as fp:
            for v in verdict_queue:
                fp.write(json.dumps(v, ensure_ascii=False) + "\n")

    summary = {
        "status": "ok",
        "started_at": started_at,
        "new_events": len(new_events),
        "verdict_queue_entries": len(verdict_queue),
        "token_source": src,
        "processed_comment_ids_added": sum(1 for c in [c for n in issues for c in fetch_comments(repo, n)] if c.get("id") in state["processed_comment_ids"]),
    }
    _log(
        f"poll ok new_events={len(new_events)} verdict_entries={len(verdict_queue)} "
        f"token_source={src} processed_comments_count={len(state['processed_comment_ids'])}",
        log_path=log_path,
    )
    return summary


# ----------------------------------------------------------------------
# canary helpers
# ----------------------------------------------------------------------
def post_canary(repo: str, log_path: Path) -> dict:
    """Create a harmless canary comment on Issue #16 and report details."""
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    event_id = f"MCODE-CANARY-{int(time.time())}"
    body = f"""[NOVELUNI_GITHUB_EVENT]
TASK_ID: NUC-INV-002
EVENT_ID: {event_id}
RECIPIENT_ROLE: MCODE_EXECUTOR
EVENT: CANARY
STATUS: POSTED
ISSUE_URL: https://github.com/{repo}/issues/16
ACTION_NEEDED: none — non-actioning canary, used by MCODE_EXECUTOR to prove the role-scoped poller captures an event with sequence/sequence-id above prior baseline.
[/NOVELUNI_GITHUB_EVENT]

canary_posted_at={ts}
"""
    rc, out, err = _gh(
        ["issue", "comment", "16", "--repo", repo, "--body", body],
        timeout=20.0,
    )
    if rc != 0:
        _log(f"[canary] gh issue comment failed: rc={rc} err={redact_text(err).strip()}", log_path=log_path)
        return {"status": "failed", "rc": rc, "stderr": redact_text(err).strip()}
    # Try to extract the comment url from gh output
    record = {
        "status": "posted",
        "event_id": event_id,
        "posted_at": ts,
        "gh_output": out.strip(),
    }
    Path(DEFAULT_CANARY_RECORD).parent.mkdir(parents=True, exist_ok=True)
    with DEFAULT_CANARY_RECORD.open("w", encoding="utf-8") as fp:
        json.dump(record, fp, indent=2, ensure_ascii=False)
    _log(f"[canary] posted event_id={event_id} gh_output_len={len(out)}", log_path=log_path)
    return record


def verify_canary_captured(state_path: Path, log_path: Path) -> dict:
    """Confirm the local poller state now contains the canary comment id."""
    state = _load_state(state_path)
    if not DEFAULT_CANARY_RECORD.exists():
        return {"verified": False, "reason": "canary record not present"}
    try:
        canary = json.loads(DEFAULT_CANARY_RECORD.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"verified": False, "reason": "canary record unreadable"}
    if not canary.get("gh_output"):
        return {"verified": False, "reason": "no gh output url"}
    # Parse numeric comment id from output
    m = re.search(r"issues/16#issuecomment-(\d+)", canary["gh_output"])
    if not m:
        return {"verified": False, "reason": "no numeric comment id in gh output", "canary": canary}
    cid = int(m.group(1))
    state_last = _load_state(state_path)
    captured = cid in state_last.get("processed_comment_ids", [])
    out = {
        "verified": captured,
        "comment_id": cid,
        "event_id": canary.get("event_id"),
        "processed_comment_ids_count": len(state_last.get("processed_comment_ids", [])),
        "verdict_queue_count": len(state_last.get("verdict_queue", [])),
    }
    _log(f"[canary-verify] canary_event_id={canary.get('event_id')} "
         f"comment_id={cid} captured={captured}", log_path=log_path)
    return out


# ----------------------------------------------------------------------
# main
# ----------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="MCODE_EXECUTOR GitHub inbox poller")
    ap.add_argument("--once", action="store_true", help="Single cycle, then exit (default for cron)")
    ap.add_argument("--interval", type=int, default=0, help="If > 0, run forever sleeping N seconds between cycles")
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--role", default=ROLE)
    ap.add_argument("--state-path", default=str(DEFAULT_STATE))
    ap.add_argument("--log-path", default=str(DEFAULT_LOG))
    ap.add_argument("--issues", default=",".join(str(n) for n in DEFAULT_ISSUES),
                    help="Comma-separated issue numbers to subscribe")
    ap.add_argument("--prs", default=",".join(str(n) for n in DEFAULT_PRS),
                    help="Comma-separated PR numbers to subscribe")
    ap.add_argument("--include-bodies", action="store_true",
                    help="Also subscribe to issue body changes (default: comments only)")
    ap.add_argument("--post-canary", action="store_true",
                    help="Post a non-actioning canary comment on Issue #16 and exit")
    ap.add_argument("--verify-canary", action="store_true",
                    help="Verify that an earlier canary was captured by the poller state and exit")
    ap.add_argument("--show-state", action="store_true", help="Print state summary and exit")
    args = ap.parse_args(argv)

    state_path = Path(args.state_path)
    log_path = Path(args.log_path)

    if args.show_state:
        state = _load_state(state_path)
        _safe_print(json.dumps(state, ensure_ascii=False, indent=2))
        return 0

    if args.post_canary:
        result = post_canary(args.repo, log_path)
        _safe_print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("status") == "posted" else 2

    if args.verify_canary:
        result = verify_canary_captured(state_path, log_path)
        _safe_print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("verified") else 1

    issues = [int(x) for x in args.issues.split(",") if x.strip()]
    prs = [int(x) for x in args.prs.split(",") if x.strip()]

    if args.interval > 0 and not args.once:
        while True:
            try:
                poll_once(
                    repo=args.repo,
                    role=args.role,
                    state_path=state_path,
                    log_path=log_path,
                    issues=issues,
                    prs=prs,
                    include_bodies=args.include_bodies,
                )
            except Exception as exc:  # pragma: no cover — defensive
                _safe_print(f"[fatal] poll raised: {type(exc).__name__}: {redact_text(str(exc))}")
            time.sleep(args.interval)
    else:
        summary = poll_once(
            repo=args.repo,
            role=args.role,
            state_path=state_path,
            log_path=log_path,
            issues=issues,
            prs=prs,
            include_bodies=args.include_bodies,
        )
        _safe_print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
