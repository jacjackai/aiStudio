#!/usr/bin/env python3
"""collab_send — post a QODER_REPORT to the plan issue on GitHub.

Posts the given report file as a comment on the current plan issue (or the
issue/PR given via --issue/--pr). Re-posting the identical report body is
refused (sha256 dedupe) to avoid double delivery.

Exit codes: 0 = posted; 2 = failure; 3 = duplicate (already posted).
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path


def gh(args, repo, timeout=60):
    cmd = ["gh", *args, "-R", repo]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=timeout)
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        return None, f"gh 调用失败: {exc}"
    if proc.returncode != 0:
        return None, (proc.stderr or proc.stdout or "gh 失败").strip()[:500]
    return proc.stdout, None


def find_config():
    here = Path.cwd()
    for cand in [here / ".collab" / "config.json", here / "collab.json"]:
        if cand.exists():
            return cand
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", required=True, help="report markdown file (QODER_REPORT block)")
    ap.add_argument("--issue", type=int, default=None, help="target issue number (default: current plan issue)")
    ap.add_argument("--pr", type=int, default=None, help="also/instead comment on PR number")
    ap.add_argument("--config", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    report_path = Path(args.report)
    if not report_path.exists():
        print(f"collab_send: FAIL —— 报告文件不存在: {report_path}")
        return 2
    body = report_path.read_text(encoding="utf-8")
    if "QODER_REPORT_BEGIN" not in body:
        print("collab_send: FAIL —— 报告缺 QODER_REPORT_BEGIN 标记，拒发（格式纪律）")
        return 2

    cfg_path = Path(args.config) if args.config else find_config()
    if not cfg_path or not cfg_path.exists():
        print("collab_send: FAIL —— 找不到 .collab/config.json，先跑 collab_init.py")
        return 2
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    state_path = cfg_path.parent / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}

    issue = args.issue or state.get("last_plan_issue")
    if not issue and not args.pr:
        print("collab_send: FAIL —— 无目标 issue（state 里没有当前计划 issue，用 --issue/--pr 指定）")
        return 2

    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    task = state.get("current_task_id") or f"issue-{issue}"
    posted = state.get("posted_reports", {})
    if task in posted and posted[task].get("sha256") == digest:
        print(f"collab_send: DUPLICATE —— task {task} 同一报告已发过（{posted[task].get('comment_url')}），拒重发")
        return 3

    targets = []
    if issue:
        targets.append(("issue", issue))
    if args.pr:
        targets.append(("pr", args.pr))

    results = []
    for kind, num in targets:
        sub = ["issue" if kind == "issue" else "pr"]
        out, err = gh([*sub, "comment", str(num), "--body-file", str(report_path)], cfg["repo"])
        if err:
            print(f"collab_send: CHANNEL_ERROR —— {kind} #{num} 评论失败: {err}")
            return 2
        url = out.strip().splitlines()[-1] if out.strip() else ""
        results.append({"kind": kind, "number": num, "url": url})
        print(f"collab_send: POSTED {kind} #{num} → {url}")

    posted[task] = {"sha256": digest, "comment_url": results[0]["url"],
                    "posted_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    state["posted_reports"] = posted
    state["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps({"task": task, "results": results}, ensure_ascii=False))
    else:
        print(f"collab_send: OK —— task={task} 报告已入 GitHub；"
              f"下一步：nudge ChatGPT 复核，然后 collab_watch.py --wait 等判词")
    return 0


if __name__ == "__main__":
    sys.exit(main())
