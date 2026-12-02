#!/usr/bin/env python3
"""collab_check — scan GitHub for new QODER_PLAN / VERDICT blocks.

Scans issues labeled <plan_label> (config) plus their comments. A plan is a
QODER_PLAN_BEGIN..END block; a verdict is a comment whose last two
non-empty lines are a normalized `VERDICT:` / `MERGE:` pair (T0-R2:
markers restated in prose, quote blocks or fenced code blocks — including
a fenced pair at the very end — are NOT verdicts, issue #1 verdict
6207551248). Already-seen item keys are recorded in .collab/state.json so
re-runs only surface new content.

Verdict vocabulary (upstream dev-collab WORKING_PROTOCOL.md §6): PASS | REWORK | HOLD |
UNCERTAIN. Legacy alias FAIL is accepted and normalized to REWORK.
MERGE vocabulary: ALLOW | HOLD | AUTHORIZED (single-repo owner-approval
surrogate, protocol_template §1).

Dedupe keys (T0 fix for databaseId=null in `gh issue view --json comments`):
numeric databaseId -> GraphQL node id -> URL tail #issuecomment-<n> ->
content hash. Issue bodies key on issue number + body hash, so an edited
plan re-surfaces exactly once and identical bodies never re-trigger.

Exit codes:
  0  no new content (no_finding)
  10 new plan found (details printed)
  11 new verdict found (details printed)
  2  channel error (gh failed / not authed) — NEVER reported as "no findings"
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

PLAN_RE = re.compile(r"QODER_PLAN_BEGIN(.*?)QODER_PLAN_END", re.S)
VERDICT_RE = re.compile(r"^\s*VERDICT:\s*(PASS|FAIL|REWORK|HOLD|UNCERTAIN)\s*$", re.M | re.I)
MERGE_RE = re.compile(r"^\s*MERGE:\s*(ALLOW|HOLD|AUTHORIZED)\s*$", re.M | re.I)
VERDICT_ALIASES = {"FAIL": "REWORK"}


def gh(args, repo):
    cmd = ["gh", *args, "-R", repo]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=60)
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        return None, f"gh 调用失败: {exc}"
    if proc.returncode != 0:
        return None, (proc.stderr or proc.stdout or "gh 失败").strip()[:500]
    return proc.stdout, None


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, state):
    state["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def formal_verdict(body):
    """Return (verdict_raw, merge) only for a terminal normalized pair.

    A formal verdict is the comment's last two non-empty lines: a
    `VERDICT: <word>` line followed by a `MERGE: <word>` line
    (upstream dev-collab WORKING_PROTOCOL.md §6 shape). Quoted/restated markers in
    prose, quote blocks or fenced code blocks — including a fenced pair
    at the very end — are NOT verdicts (T0-R2, issue #1 verdict
    6207551248)."""
    lines = (body or "").strip("\n").splitlines()
    nonempty = [(i, l.strip()) for i, l in enumerate(lines) if l.strip()]
    if len(nonempty) < 2:
        return None
    (vi, v_line), (_, m_line) = nonempty[-2], nonempty[-1]
    vm = VERDICT_RE.fullmatch(v_line)
    mm = MERGE_RE.fullmatch(m_line)
    if not (vm and mm):
        return None
    if sum(1 for l in lines[:vi] if l.strip().startswith("```")) % 2:
        return None
    return vm.group(1).upper(), mm.group(1).upper()


def item_key(ref, body):
    """Stable dedupe key for one scanned item (issue body or comment)."""
    if isinstance(ref, dict):
        cid = ref.get("databaseId")
        if cid:
            return str(cid)
        gid = ref.get("id")
        if gid:
            return str(gid)
        m = re.search(r"#issuecomment-(\d+)$", ref.get("url") or "")
        if m:
            return f"url-{m.group(1)}"
        num = ref.get("_issue")
        prefix = f"body-{num}" if num else "item"
    else:
        prefix = "item"
    return f"{prefix}-" + hashlib.sha256((body or "").encode("utf-8")).hexdigest()[:24]


def _url_num(ref):
    """Numeric comment id from databaseId or the URL tail, else None."""
    if isinstance(ref, dict):
        cid = ref.get("databaseId")
        if cid:
            return str(cid)
        m = re.search(r"#issuecomment-(\d+)$", ref.get("url") or "")
        if m:
            return m.group(1)
    return None


def _already_seen(key, seen_keys, url_num=None):
    if key in seen_keys or url_num and url_num in seen_keys:
        return True
    if url_num and f"url-{url_num}" in seen_keys:
        return True
    # legacy state.json stored numeric databaseIds as ints
    return bool(url_num) and url_num.isdigit() and int(url_num) in seen_keys


def scan_items(items, seen_keys):
    """items: list of (author, body, ref) where ref is a gh comment dict
    (may carry databaseId/id/url) or {"_issue": num} for the issue body.
    Returns (new_plans, new_verdicts); adds matched keys to seen_keys."""
    plans, verdicts = [], []
    for author, body, ref in items:
        key = item_key(ref, body)
        url_num = _url_num(ref)
        # seen-key forms must interoperate: one comment may be recorded as a
        # numeric databaseId (old gh), a GraphQL id, or url-<n> (T0-R2)
        if _already_seen(key, seen_keys, url_num):
            continue
        matched = False
        for m in PLAN_RE.finditer(body):
            matched = True
            issue_num = ref.get("_issue") if isinstance(ref, dict) else None
            plans.append({
                "task_id": _field(m.group(1), "task_id") or (f"issue-{issue_num}" if issue_num else None),
                "issue": issue_num,
                "comment_id": key,
                "plan": m.group(1).strip(),
            })
        fv = formal_verdict(body)
        if fv:
            matched = True
            raw, mg = fv
            issue_num = ref.get("_issue") if isinstance(ref, dict) else None
            verdicts.append({
                "issue": issue_num,
                "verdict": VERDICT_ALIASES.get(raw, raw),
                "raw_verdict": raw,
                "merge": mg,
                "comment_id": key,
                "author": author,
                "url": ref.get("url") if isinstance(ref, dict) else None,
                "excerpt": body.strip()[:300],
            })
        if matched:
            seen_keys.add(key)
            if url_num:
                seen_keys.add(url_num)
    return plans, verdicts


def select_issues_to_scan(issues, cache, full=False):
    """Return (to_scan, skipped, new_cache).

    GitHub bumps an issue's updatedAt on any new comment or body edit, so
    an unchanged timestamp means there is nothing new to parse. Missing
    timestamps fail open (the issue is scanned). new_cache only holds the
    issues from this listing, so it cannot grow without bound."""
    to_scan, skipped, new_cache = [], 0, {}
    for issue in issues:
        num = str(issue.get("number"))
        updated = issue.get("updatedAt") or ""
        new_cache[num] = updated
        if not full and updated and cache.get(num) == updated:
            skipped += 1
            continue
        to_scan.append(issue)
    return to_scan, skipped, new_cache


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None, help="path to collab config (default <repo>/.collab/config.json)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--full", action="store_true", help="ignore the updatedAt cache and scan every issue")
    args = ap.parse_args()

    cfg_path = Path(args.config) if args.config else _find_config()
    if not cfg_path or not cfg_path.exists():
        print("collab_check: FAIL —— 找不到 .collab/config.json，先跑 collab_init.py")
        return 2
    cfg = load(cfg_path)
    state_path = cfg_path.parent / "state.json"
    state = load(state_path) if state_path.exists() else {}

    repo = cfg["repo"]
    label = cfg.get("plan_label", "qoder-plan")

    issues_out, err = gh(
        ["issue", "list", "--state", "all", "--label", label, "--limit", "20",
         "--json", "number,title,updatedAt,state"], repo)
    if err:
        print(f"collab_check: CHANNEL_ERROR —— GitHub issue 列表失败: {err}")
        print("（通道故障按纪律不折算成「无新计划」；修好通道后重扫）")
        return 2

    issues = json.loads(issues_out) if issues_out.strip() else []
    seen_keys = set(state.get("seen_comment_ids", []))
    issue_cache = state.get("issue_updated_at", {})
    to_scan, skipped, new_cache = select_issues_to_scan(issues, issue_cache, args.full)
    new_plans, new_verdicts = [], []

    for issue in to_scan:
        num = issue["number"]
        detail_out, err = gh(
            ["issue", "view", str(num), "--json",
             "number,title,body,comments,updatedAt,state"], repo)
        if err:
            print(f"collab_check: CHANNEL_ERROR —— issue #{num} 读取失败: {err}")
            return 2
        detail = json.loads(detail_out)
        title = detail.get("title", "")
        items = [(title, detail.get("body") or "", {"_issue": num})]
        for c in detail.get("comments", []):
            c = dict(c)
            c["_issue"] = num
            items.append((c.get("author", {}).get("login", "?"), c.get("body") or "", c))

        plans, verdicts = scan_items(items, seen_keys)
        for p in plans:
            p["title"] = title
            p["state"] = detail.get("state", "")
            new_plans.append(p)
        new_verdicts.extend(verdicts)

    if new_plans or new_verdicts:
        state["seen_comment_ids"] = list(seen_keys)[-500:]
        if new_plans:
            latest = new_plans[-1]
            state["current_task_id"] = latest["task_id"]
            state["last_plan_issue"] = latest["issue"]
            state["last_plan_comment_id"] = latest["comment_id"]
        if new_verdicts:
            latest_v = new_verdicts[-1]
            state["last_verdict_comment_id"] = latest_v["comment_id"]
            state.setdefault("verdicts", {})[str(latest_v["issue"])] = {
                "verdict": latest_v["verdict"], "merge": latest_v["merge"]}
    if new_plans or new_verdicts or issue_cache != new_cache:
        state["issue_updated_at"] = new_cache
        save(state_path, state)

    if args.json:
        print(json.dumps({"new_plans": new_plans, "new_verdicts": new_verdicts},
                         ensure_ascii=False, indent=2))
    elif new_plans or new_verdicts:
        for p in new_plans:
            print(f"collab_check: NEW_PLAN #{p['issue']} task={p['task_id']}")
            print(f"---\n{p['plan'][:1200]}\n---")
        for v in new_verdicts:
            extra = f" merge={v['merge']}" if v["merge"] else ""
            url = f" @ {v['url']}" if v.get("url") else ""
            print(f"collab_check: NEW_VERDICT #{v['issue']} {v['verdict']}{extra} (by {v['author']}){url}")
            print(f"  {v['excerpt'][:200]}")
    else:
        print(f"collab_check: NO_FINDING —— 扫描正常（读取 {len(to_scan)} 个 {label} issue，"
              f"跳过 {skipped} 个未变化），无新计划/判词")
    return 10 if new_plans else (11 if new_verdicts else 0)


def _field(text, key):
    m = re.search(rf"^\s*{key}\s*:\s*(.+)$", text, re.M)
    return m.group(1).strip() if m else None


def _find_config():
    here = Path.cwd()
    for cand in [here / ".collab" / "config.json", here / "collab.json"]:
        if cand.exists():
            return cand
    return None


if __name__ == "__main__":
    sys.exit(main())
