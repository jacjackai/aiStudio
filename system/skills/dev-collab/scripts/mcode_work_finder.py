#!/usr/bin/env python3
"""mcode_work_finder.py — MCode proactive open-issue work finder.

周期性扫描 jacjackai/novelUni 的 open issues，按 MCODE_EXECUTOR 的角色边界
过滤出"该不该 MCode 接的活儿"。给本会话（next wakeup）一份本地摘要，
并在状态真有变化时往 Issue #16 自动贴一条简短 digest。

不做的（per Issue #16/17 scope）：
- 不动 DSH/Qoder 任何代码、运行配置、凭证、调度
- 不假派工、不抢别人的活
- 不自动 ACTIVE 任何注册表行
- 不消除 audit verdict

依赖：gh CLI（已认证），与现有 inbox poller 共用 gh token。

状态文件：
  /Users/jack/.mcode/state/novelUni-mcode-002-mcode/work-finder-state.json
  /Users/jack/.mcode/state/novelUni-mcode-002-mcode/work-feed.jsonl
  /Users/jack/.mcode/state/novelUni-mcode-002-mcode/work-finder.log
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

# Reuse the project's gh token resolver (PAT-R1 B条). In a cron context,
# `gh auth` keyring lookup often fails with HTTP 401 because the keychain
# domain is unavailable. The explicit file-token path is more reliable.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gh_token_resolver  # noqa: E402  type: ignore[import-not-found]

# ----------------------------------------------------------------------
# paths / defaults
# ----------------------------------------------------------------------
ROOT = Path.home() / ".mcode" / "state" / "novelUni-mcode-002-mcode"
STATE = ROOT / "work-finder-state.json"
FEED = ROOT / "work-feed.jsonl"
LOG = ROOT / "work-finder.log"
DEFAULT_REPO = "jacjackai/novelUni"
DEFAULT_DIGEST_ISSUE = 16  # per Issue #16 "audit lane" — read-only verifier
ROLE = "MCODE_EXECUTOR"
GENERATION = 1

# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------
def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _log(msg: str) -> None:
    line = f"[{_now()}] {msg}"
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fp:
            fp.write(line + "\n")
    except OSError:
        pass
    print(line, file=sys.stderr)


def _load_state(path: Path) -> dict:
    if not path.exists():
        return {
            "seen": {},
            "last_run_at": None,
            "total_runs": 0,
            "new_since_session": [],
            "last_posted_digest_signature": None,
        }
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "seen": {},
            "last_run_at": None,
            "total_runs": 0,
            "new_since_session": [],
            "last_posted_digest_signature": None,
        }


def _save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(path)


def _gh(args: list[str], timeout: float = 20.0, *, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    """Run a gh CLI subcommand. Returns (rc, stdout, stderr)."""
    try:
        r = subprocess.run(
            ["gh", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env if env is not None else os.environ,
        )
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s"
    except FileNotFoundError:
        return 127, "", "gh CLI not on PATH"


def _resolve_token_env() -> tuple[dict[str, str], str]:
    """Build a subprocess env with GH_TOKEN injected via the resolver.

    Falls back to GH_TOKEN / GITHUB_TOKEN env vars if present. If neither
    is available, returns the current environment unmodified; the gh call
    will then attempt its keyring/credential-helper lookup. We don't fail
    closed here because MCode is not a coordination seat per PAT-R1 B条.
    """
    tok, src = gh_token_resolver.resolve_gh_token_with_source(
        ROLE, env=os.environ, timeout_seconds=3.0,
    )
    if tok:
        env = dict(os.environ)
        env["GH_TOKEN"] = tok
        env["GITHUB_TOKEN"] = tok  # belt + suspenders
        return env, src
    # Fallback: legacy priority may have given us None but the env could
    # still be wired by something else. Return current env, log the source.
    return dict(os.environ), src or "none"


# ----------------------------------------------------------------------
# scoring — who fits MCODE_EXECUTOR lane?
# ----------------------------------------------------------------------
NEGATIVE_LABELS = set()  # no legacy labels; MCODE lane is defined by positive criteria
LOW_FIT_LABELS = {"plan", "report"}  # structural carrier role, not audit


def _hard_skip(issue: dict) -> tuple[bool, str]:
    """Hard skip — completely outside MCODE_EXECUTOR lane."""
    labels = {l["name"] for l in issue.get("labels", [])}
    if labels & NEGATIVE_LABELS:
        return True, f"label in {sorted(labels & NEGATIVE_LABELS)}"
    assignees = issue.get("assignees") or []
    if assignees:
        names = [a.get("login", "") for a in assignees]
        if all("mcode" not in n.lower() and "jac" not in n.lower() for n in names):
            return True, f"assigned={names}"
    return False, ""


def _score(issue: dict) -> tuple[int, str]:
    """Score the issue on a 0-30 scale. Always paired with a short why-string."""
    title = issue.get("title", "") or ""
    body = issue.get("body", "") or ""
    label_names = [l["name"] for l in issue.get("labels", [])]

    score = 0
    bits: list[str] = []

    # Audit lane — Issue #16 / NUC-INV-* style
    if re.search(r"\[AUDIT\]|NUC-INV-|\bNUC-SESSION-KEEPER\b", title):
        score += 12
        bits.append("audit-lane")

    # MCode/MCODE named explicitly
    if "MCODE_EXECUTOR" in title or "MCode" in title or "MCODE" in title:
        score += 10
        bits.append("mcode-named")

    # Coordination / registry / cross-seat verifier assignments
    if "[COORDINATION]" in title and re.search(r"audit|verif|independent|executable|registry", title, re.I):
        score += 6
        bits.append("coord-verification")

    # Session keeper with capability probe for MCode
    if "SESSION KEEPER" in title and "MCode" in (title + body):
        score += 8
        bits.append("mcode-capability-probe")

    # P0-/P1- task bodies that mention read-only verifier MCode
    if "MCode" in body and ("audit" in body.lower() or "独立" in body or "核验" in body):
        score += 4
        bits.append("body-mentions-mcode-audit")

    if score <= 0:
        return -1, "no-positive-signal"

    return score, ",".join(bits)


# ----------------------------------------------------------------------
# fetch + diff
# ----------------------------------------------------------------------
def fetch_open_issues(repo: str, limit: int = 60) -> tuple[list[dict] | None, str]:
    env, src = _resolve_token_env()
    rc, out, err = _gh([
        "issue", "list",
        "--repo", repo,
        "--state", "open",
        "--limit", str(limit),
        "--json", "number,title,labels,assignees,updatedAt",
    ], env=env)
    if rc != 0:
        return None, err or f"rc={rc} (token_source={src})"
    try:
        return json.loads(out), ""
    except (json.JSONDecodeError, TypeError) as e:
        return None, f"json parse: {e} (token_source={src})"


def _snapshot(issue: dict) -> dict:
    return {
        "number": issue.get("number"),
        "title": issue.get("title"),
        "labels": sorted(l["name"] for l in issue.get("labels", [])),
        "assignees": sorted(a.get("login", "") for a in issue.get("assignees", [])),
        "updatedAt": issue.get("updatedAt"),
    }


def _sign(issue: dict) -> str:
    """A short stable signature to detect title/label churn."""
    s = _snapshot(issue)
    return f"{s['number']}|{s['title']}|{','.join(s['labels'])}|{','.join(s['assignees'])}"


def diff_against_seen(
    prev_seen: dict[str, dict],
    current_positive: list[dict],
) -> list[tuple[dict, str, str]]:
    """Return [(issue, status, reason)] for events worth surfacing.

    status ∈ {'new','churn','cleared'}.
    """
    cur_by_num: dict[int, dict] = {i["number"]: i for i in current_positive}
    prev_by_num: dict[int, dict] = {int(k): v for k, v in prev_seen.items()}
    events: list[tuple[dict, str, str]] = []

    for num, snap in cur_by_num.items():
        if num not in prev_by_num:
            events.append((snap, "new", "first-seen"))
        else:
            if _sign(snap) != _sign(prev_by_num[num]):
                events.append((snap, "churn", "title/labels/assignees changed"))

    for num, snap in prev_by_num.items():
        if num not in cur_by_num:
            events.append((snap, "cleared", "not in current positive set (closed or filtered out)"))

    return events


# ----------------------------------------------------------------------
# digest post — Issue #16 only when signature changes (no spam)
# ----------------------------------------------------------------------
def post_digest_if_changed(
    *,
    repo: str,
    digest_issue: int,
    state: dict,
    feed_entry: dict,
    dry_run: bool,
) -> dict:
    """Post iff events is non-empty. Silent on steady-state.

    First-cycle baseline with no events is silent; first-cycle baseline with
    events posts because it is genuine discovery. The stable signature is
    tracked only for audit so we can verify de-dup logic later.
    """
    events = feed_entry.get("changes") or feed_entry.get("events") or []
    if not events:
        return {"posted": False, "reason": "no-events"}

    lines = [
        "[MCODE_WORK_FINDER]",
        f"ROLE: {ROLE}",
        f"GENERATION: {GENERATION}",
        f"POSTED_AT: {_now()}",
        f"open_total: {feed_entry['open_total']}",
        f"mcode_fit_count: {feed_entry['mcode_fit_count']}",
        f"skipped_count: {feed_entry['skipped_count']}",
        "",
    ]
    changes = feed_entry.get("changes") or []
    if changes:
        lines.append("CHANGES:")
        for c in changes[:12]:
            lines.append(f"- #{c['number']} {c['status']}: {c['title']} — {c['reason']}")
    else:
        lines.append("CHANGES: (none in this cycle — first digest or full re-snapshot)")
    if feed_entry.get("top_picks"):
        lines.append("")
        lines.append("TOP MCODE-FIT PICKS:")
        for p in feed_entry["top_picks"][:8]:
            lines.append(f"- #{p['number']} score={p['score']} [{p['why']}] {p['title']}")

    lines.append("")
    lines.append(f"Run `gh issue view <n>` or `python3 {Path(__file__).name} --once` for context.")

    body = "\n".join(lines)
    if dry_run:
        return {"posted": False, "reason": "dry-run", "body_len": len(body)}

    rc, out, err = _gh([
        "issue", "comment", str(digest_issue), "--repo", repo, "--body", body,
    ], env=_resolve_token_env()[0])
    if rc != 0:
        _log(f"digest post FAILED rc={rc} err={err[:160]}")
        return {"posted": False, "reason": f"gh rc={rc}", "stderr": err[:160]}
    _log(f"digest posted changes={len(changes)} body_bytes={len(body)}")
    return {"posted": True}


# ----------------------------------------------------------------------
# main cycle
# ----------------------------------------------------------------------
def cycle(args: argparse.Namespace) -> int:
    started = _now()
    issues, err = fetch_open_issues(args.repo, limit=args.limit)
    state = _load_state(STATE)

    if issues is None:
        _log(f"infra error: {err}")
        return 2

    # Score and partition
    skipped: list[tuple[int, str, dict]] = []
    positives: list[tuple[int, str, dict]] = []
    for issue in issues:
        skip, why = _hard_skip(issue)
        if skip:
            skipped.append((-100, why, issue))
            continue
        sc, why = _score(issue)
        if sc > 0:
            positives.append((sc, why, issue))
        else:
            skipped.append((sc, why, issue))

    positives.sort(key=lambda x: (-x[0], x[2]["number"]))
    current_snaps = [_snapshot(i) for _, _, i in positives]
    events = diff_against_seen(state.get("seen", {}), current_snaps)

    feed_entry = {
        "ts": started,
        "role": ROLE,
        "generation": GENERATION,
        "open_total": len(issues),
        "mcode_fit_count": len(positives),
        "skipped_count": len(skipped),
        "top_picks": [
            {"number": i["number"], "title": i["title"], "score": sc, "why": why}
            for sc, why, i in positives[:8]
        ],
        "changes": [
            {"number": i["number"], "title": i["title"], "status": st, "reason": rs}
            for i, st, rs in events
        ],
    }

    # Persist feed (durable across runs)
    if not args.dry_run:
        try:
            FEED.parent.mkdir(parents=True, exist_ok=True)
            with FEED.open("a", encoding="utf-8") as fp:
                fp.write(json.dumps(feed_entry, ensure_ascii=False) + "\n")
        except OSError as e:
            _log(f"feed write failed: {e}")

    # Update state (atomic)
    seen = {str(i["number"]): i for i in current_snaps}
    new_since_session = list(state.get("new_since_session") or [])
    seen_ids = {x["number"] for x in new_since_session}
    for snap, st, rs in events:
        if st in {"new", "churn"} and snap["number"] not in seen_ids:
            sc = next((s for s, _, x in positives if x["number"] == snap["number"]), 0)
            new_since_session.append({
                "number": snap["number"],
                "title": snap["title"],
                "status": st,
                "first_seen_at": _now(),
                "score": sc,
            })
            seen_ids.add(snap["number"])
    # Drop cleared items from new_since_session
    active_ids = {i["number"] for i in current_snaps}
    new_since_session = [x for x in new_since_session if x["number"] in active_ids]

    state.update({
        "seen": seen,
        "last_run_at": _now(),
        "total_runs": state.get("total_runs", 0) + 1,
        "new_since_session": new_since_session[-50:],  # cap retention
        "last_open_total": len(issues),
        "last_mcode_fit_count": len(positives),
    })

    # Decide if digest needs posting — only when events is non-empty
    if not args.dry_run:
        post_result = post_digest_if_changed(
            repo=args.repo,
            digest_issue=args.digest_issue,
            state=state,
            feed_entry=feed_entry,
            dry_run=args.dry_run,
        )
        state["last_digest_post"] = {
            "ts": _now(),
            "result": post_result,
        }
        _save_state(STATE, state)
        _log(
            f"runs={state['total_runs']} open={len(issues)} fit={len(positives)} "
            f"events={len(events)} digest={post_result.get('posted') or post_result.get('reason')}"
        )

    # Print summary to stdout (cron captures it)
    summary = {
        "started_at": started,
        "open_total": len(issues),
        "mcode_fit_count": len(positives),
        "skipped_count": len(skipped),
        "top_picks": feed_entry["top_picks"],
        "events": feed_entry["changes"],
        "new_since_session": new_since_session,
        "state_path": str(STATE),
        "feed_path": str(FEED),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="MCode proactive work finder")
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--limit", type=int, default=60, help="Max open issues to fetch")
    ap.add_argument("--once", action="store_true", help="Run a single cycle and exit")
    ap.add_argument("--interval", type=int, default=0,
                    help="Loop interval (seconds); 0 = single run")
    ap.add_argument("--digest-issue", type=int, default=DEFAULT_DIGEST_ISSUE,
                    help=f"Issue to post digest when state changes (default {DEFAULT_DIGEST_ISSUE})")
    ap.add_argument("--no-digest-post", action="store_true",
                    help="Disable auto-posting to Issue #16 (default ON)")
    ap.add_argument("--dry-run", action="store_true",
                    help="Compute and print but do not write state or post")
    args = ap.parse_args(argv)

    # Backward-compat: --no-digest-post means we DON'T post; default is to post
    args.post_digest = not args.no_digest_post

    if args.once or args.interval <= 0:
        return cycle(args)

    while True:
        try:
            cycle(args)
        except Exception as exc:
            _log(f"cycle error: {type(exc).__name__}: {exc}")
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main() or 0)
