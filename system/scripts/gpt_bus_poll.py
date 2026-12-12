#!/usr/bin/env python3
"""gpt_bus_poll.py — LEAD(ChatGPT 网页席) ↔ EXEC(本地执行席) 的 GitHub Issue 总线监听

设计要点
--------
双席提交账号相同（jacjackai），**不能靠作者名分席**，只能靠正文角色标记。
所以本脚本的全部判断都基于评论正文，不基于 user.login。

事实源：GitHub Issue 评论（唯一）。本脚本不猜网页侧状态。

子命令
------
  poll            列出未处理的新派工；有新派工 rc=10，无 rc=0，出错 rc=1
  list            列出全部角色化评论（含已处理），供人工核对
  show <id>       打印单条评论的解析结果
  mark <id> [...] 标记为已处理（可给多条）
  status          打印状态文件摘要

状态文件：.collab/gpt-bus-state.json（不进版本库的本地运行态可选加 .gitignore）
"""

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = "jacjackai/gpt-novel"
# 总线监听的 issue 面。新增协作账本时在此登记，或用 --issue 覆盖。
ISSUES = (44, 45)
STATE_PATH = Path(".collab/gpt-bus-state.json")

# 角色标记：首行 "# [LEAD→EXEC]" 或 "# [EXEC→LEAD]"，允许前后空白与额外方括号
# 角色标记。GPT 席有时用 [GPT→EXEC]，与 [LEAD→EXEC] 等价，必须一并识别，
# 否则会漏掉真实判词（2026-11-17 实测漏掉 6952096434）。
ROLE_RE = re.compile(r"\[(LEAD→EXEC|EXEC→LEAD|GPT→EXEC|GPT→LEAD)\]")
ROLE_ALIAS = {"GPT→EXEC": "LEAD→EXEC", "GPT→LEAD": "LEAD→EXEC"}
TASK_RE = re.compile(r"```exec-task\s*\n(.*?)```", re.S)
REPORT_RE = re.compile(r"```exec-report\s*\n(.*?)```", re.S)


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"命令失败({r.returncode}): {' '.join(cmd)}\n{r.stderr.strip()}")
    return r.stdout


def fetch_comments(repo=None, issues=None):
    """拉取所有被监听 issue 的评论，按时间升序合并。

    2026-11-17 修正：旧版只盯一个 issue，导致 LEAD 在 #45 上的裁定
    （6949024615）完全没被发现。总线必须跨 issue 聚合。
    """
    repo = repo or REPO
    issues = issues or ISSUES
    items = []
    for issue in issues:
        out = sh([
            "gh", "api", "--paginate",
            f"repos/{repo}/issues/{issue}/comments",
            "--jq", '.[] | {id, issue: .issue_url, author: .user.login, created: .created_at, body}',
        ])
        for line in out.splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            url = rec.get("issue") or ""
            rec["issue_number"] = int(url.rstrip("/").rsplit("/", 1)[-1]) if url else None
            items.append(rec)
    items.sort(key=lambda x: (x.get("created") or "", x.get("id") or 0))
    return items


# 历史评论没有角色标记时的启发式（仅兼容存量，不替代显式标记）。
# 只认首行/标题级强特征，避免正文提及「派工」「证据」等词把角色判反。
LEAD_HEAD = ("[GPT 规划席→本地执行席]", "[LEAD→EXEC]", "规划席→本地执行席")
EXEC_HEAD = ("[本地执行席→规划席]", "[EXEC→LEAD]", "本地执行席→规划席")


def infer_role(body):
    """只看前 3 个非空行（标题区），命中不了就返回 None，宁缺勿错。"""
    lines = [l.strip() for l in body.splitlines() if l.strip()][:3]
    head = " ".join(lines)
    if any(h in head for h in LEAD_HEAD):
        return "LEAD→EXEC", "heuristic"
    if any(h in head for h in EXEC_HEAD):
        return "EXEC→LEAD", "heuristic"
    return None, None


def parse(comment):
    """解析单条评论 -> {id, role, closeout, priority, task, report, ok_task}"""
    body = comment.get("body") or ""
    m = ROLE_RE.search(body)
    role = m.group(1) if m else None
    if role in ROLE_ALIAS:
        role = ROLE_ALIAS[role]
    role_source = "marker" if role else None
    if role is None:
        role, role_source = infer_role(body)
    head = body[:400]  # CLOSEOUT / PRIORITY 标记只认开头，避免正文提及误判
    item = {
        "id": comment.get("id"),
        "issue_number": comment.get("issue_number"),
        "created": comment.get("created"),
        "role": role,
        "role_source": role_source,
        "closeout": "CLOSEOUT" in head.upper(),
        "priority_high": "PRIORITY-HIGH" in head.upper(),
        "task": None,
        "report": None,
        "task_error": None,
    }
    if role == "LEAD→EXEC":
        tm = TASK_RE.search(body)
        if tm:
            try:
                item["task"] = json.loads(tm.group(1).strip())
            except json.JSONDecodeError as e:
                item["task_error"] = f"exec-task JSON 无效: {e}"
        else:
            item["task_error"] = "无 exec-task 块（自由文本派工，需人工解析）"
    if role == "EXEC→LEAD":
        rm = REPORT_RE.search(body)
        if rm:
            try:
                item["report"] = json.loads(rm.group(1).strip())
            except json.JSONDecodeError as e:
                item["report"] = {"parse_error": str(e)}
    return item


def load_state():
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"repo": REPO, "issues": list(ISSUES), "processed": {}, "updated": None}


def save_state(st):
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    st["updated"] = datetime.now(timezone.utc).isoformat()
    STATE_PATH.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def cmd_poll(args):
    parsed = [parse(c) for c in fetch_comments()]
    st = load_state()
    done = set(str(k) for k in st.get("processed", {}))
    lead = [p for p in parsed if p["role"] == "LEAD→EXEC"]
    pending = [p for p in lead if str(p["id"]) not in done]

    if not pending:
        total = len(lead)
        print(f"[POLL] 无新派工（历史 LEAD 评论 {total} 条，均已处理）")
        return 0

    print(f"[POLL] 发现 {len(pending)} 条未处理 LEAD 评论\n")
    for p in pending:
        tag = []
        if p["closeout"]:
            tag.append("CLOSEOUT")
        if p["priority_high"]:
            tag.append("PRIORITY-HIGH")
        iss = f"#{p['issue_number']} " if p.get("issue_number") else ""
        print(f"=== {iss}comment {p['id']} @ {p['created']} {'[' + '/'.join(tag) + ']' if tag else ''}")
        if p["task"]:
            t = p["task"]
            print(f"  task_id : {t.get('task_id')}")
            print(f"  title   : {t.get('title')}")
            print(f"  priority: {t.get('priority')}")
            if t.get("commands"):
                print("  commands:")
                for c in t["commands"]:
                    print(f"    - {c}")
            if t.get("expect"):
                print(f"  expect  : {t['expect']}")
            if t.get("boundaries"):
                print(f"  bounds  : {'; '.join(t['boundaries'])}")
        else:
            print(f"  !! {p['task_error']}")
        print()
    print("处理完请执行: python3 system/scripts/gpt_bus_poll.py mark " + " ".join(str(p["id"]) for p in pending))
    return 10


def cmd_list(args):
    parsed = [parse(c) for c in fetch_comments()]
    st = load_state()
    done = set(str(k) for k in st.get("processed", {}))
    if not parsed:
        print("(无评论)")
        return 0
    for p in parsed:
        mark = "✓" if str(p["id"]) in done else " "
        role = p["role"] or "—"
        if p.get("role_source") == "heuristic":
            role += "?"
        extra = ""
        if p["closeout"]:
            extra += " CLOSEOUT"
        if p["priority_high"]:
            extra += " PRIORITY-HIGH"
        tid = (p["task"] or {}).get("task_id", "")
        if tid:
            extra += f" task={tid}"
        if p["task_error"] and p["role"] == "LEAD→EXEC":
            extra += f" [{p['task_error'][:28]}]"
        iss = f"#{p['issue_number']} " if p.get("issue_number") else ""
        print(f"{mark} {iss}{p['id']}  {p['created']}  {role:<12}{extra}")
    print(f"\n共 {len(parsed)} 条；已标记处理 {len(done & set(str(p['id']) for p in parsed))} 条")
    return 0


def cmd_show(args):
    for c in fetch_comments():
        if str(c.get("id")) == str(args.id):
            print(json.dumps(parse(c), ensure_ascii=False, indent=1))
            return 0
    print(f"未找到评论 {args.id}", file=sys.stderr)
    return 1


def cmd_mark(args):
    st = load_state()
    for cid in args.ids:
        st.setdefault("processed", {})[str(cid)] = {
            "marked_at": datetime.now(timezone.utc).isoformat(),
            "by": "gpt_bus_poll.py mark",
        }
    save_state(st)
    print(f"已标记 {len(args.ids)} 条: {' '.join(args.ids)}")
    return 0


def cmd_status(args):
    st = load_state()
    print(json.dumps({
        "repo": st.get("repo"), "issues": st.get("issues") or list(ISSUES),
        "updated": st.get("updated"),
        "processed_count": len(st.get("processed", {})),
        "processed_ids": sorted(st.get("processed", {}).keys(), key=lambda x: int(x) if x.isdigit() else 0),
        "state_file": str(STATE_PATH),
    }, ensure_ascii=False, indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser(description="ChatGPT LEAD ↔ 本地 EXEC 的 GitHub Issue 总线监听")
    ap.add_argument("--repo", default="jacjackai/gpt-novel")
    ap.add_argument("--issue", type=int, nargs="+", default=None,
                    help="要监听的 issue 编号，可多个（省略则用默认 44 45）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("poll")
    sub.add_parser("list")
    sp = sub.add_parser("show"); sp.add_argument("id")
    sp = sub.add_parser("mark"); sp.add_argument("ids", nargs="+")
    sub.add_parser("status")
    args = ap.parse_args()

    global REPO, ISSUES
    REPO = args.repo
    if args.issue:
        ISSUES = tuple(args.issue)
    handler = {"poll": cmd_poll, "list": cmd_list, "show": cmd_show,
               "mark": cmd_mark, "status": cmd_status}[args.cmd]
    try:
        return handler(args)
    except RuntimeError as e:
        print(f"[ERR] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
