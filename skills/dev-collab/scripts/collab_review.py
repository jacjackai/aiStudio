#!/usr/bin/env python3
"""collab_review — executor-side review evidence bridge.

The planner/verifier seat is meant to stay read-only on code and CI; the
executor posts the plumbing it needs to judge:

  status      POST /repos/{repo}/statuses/{sha}
              Personal tokens cannot create check runs (those need a
              GitHub App), so commit status is the portable channel for
              publishing test/CI verdicts the planner can read.

  pr-comment  POST /repos/{repo}/pulls/{pr}/comments
              One line-level review comment anchored to a file/line of
              the PR diff. GitHub rejects lines outside the diff (422);
              that is surfaced as CHANNEL_ERROR, never silently dropped.

Repo comes from --repo or .collab/config.json. Exit codes:
  0 posted (or --dry-run printed); 2 config/channel error.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

STATUS_STATES = ("error", "failure", "pending", "success")
DEFAULT_CONTEXT = "dev-collab/verify"


def gh(args, repo, timeout=60):
    cmd = ["gh", *args, "-R", repo]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=timeout)
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        return None, f"gh 调用失败: {exc}"
    if proc.returncode != 0:
        return None, (proc.stderr or proc.stdout or "gh 失败").strip()[:500]
    return proc.stdout, None


def build_status_args(repo, sha, state, context, description, target_url=None):
    args = ["api", "-X", "POST", f"repos/{repo}/statuses/{sha}",
            "-f", f"state={state}", "-f", f"context={context}",
            "-f", f"description={description}"]
    if target_url:
        args += ["-f", f"target_url={target_url}"]
    return args


def build_review_comment_args(repo, pr, commit_id, path, line, side, body):
    return ["api", "-X", "POST", f"repos/{repo}/pulls/{pr}/comments",
            "-f", f"body={body}", "-f", f"commit_id={commit_id}",
            "-f", f"path={path}", "-F", f"line={line}", "-f", f"side={side}"]


def find_config():
    here = Path.cwd()
    for cand in [here / ".collab" / "config.json", here / "collab.json"]:
        if cand.exists():
            return cand
    return None


def resolve_repo(args):
    if args.repo:
        return args.repo, None
    cfg_path = Path(args.config) if args.config else find_config()
    if not cfg_path or not cfg_path.exists():
        return None, "找不到 .collab/config.json，用 --repo 或先跑 collab_init.py"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    repo = cfg.get("repo")
    return (repo, None) if repo else (None, "config 缺 repo 字段")


def resolve_head(repo, pr):
    out, err = gh(["pr", "view", str(pr), "--json", "headRefOid", "--jq", ".headRefOid"], repo)
    if err:
        return None, err
    return out.strip(), None


def read_body(args):
    if args.body_file:
        p = Path(args.body_file)
        if not p.exists():
            return None, f"body 文件不存在: {p}"
        return p.read_text(encoding="utf-8"), None
    if args.body:
        return args.body, None
    return None, "需要 --body 或 --body-file"


def cmd_status(args, repo):
    body = {"sha": args.sha, "state": args.state, "context": args.context,
            "description": args.description}
    if args.target_url:
        body["target_url"] = args.target_url
    call = build_status_args(repo, args.sha, args.state, args.context,
                             args.description, args.target_url)
    if args.dry_run:
        print(json.dumps({"dry_run": True, "gh": call, "payload": body},
                         ensure_ascii=False, indent=2))
        return 0
    out, err = gh(call, repo)
    if err:
        print(f"collab_review: CHANNEL_ERROR —— commit status 失败: {err}")
        return 2
    data = json.loads(out) if out.strip() else {}
    result = {"kind": "status", "sha": args.sha, "state": args.state,
              "context": args.context, "url": data.get("url")}
    print(json.dumps(result, ensure_ascii=False) if args.json else
          f"collab_review: STATUS {args.state} @ {args.sha[:12]} context={args.context} → {data.get('url', '')}")
    return 0


def cmd_pr_comment(args, repo):
    body, err = read_body(args)
    if err:
        print(f"collab_review: FAIL —— {err}")
        return 2
    commit_id = args.commit
    if not commit_id:
        commit_id, err = resolve_head(repo, args.pr)
        if err:
            print(f"collab_review: CHANNEL_ERROR —— 读取 PR head 失败: {err}")
            return 2
    call = build_review_comment_args(repo, args.pr, commit_id, args.path,
                                     args.line, args.side, body)
    if args.dry_run:
        print(json.dumps({"dry_run": True, "gh": call,
                          "payload": {"pr": args.pr, "commit_id": commit_id,
                                      "path": args.path, "line": args.line,
                                      "side": args.side}},
                         ensure_ascii=False, indent=2))
        return 0
    out, err = gh(call, repo)
    if err:
        print(f"collab_review: CHANNEL_ERROR —— 行级评论失败: {err}")
        print("（422 通常是 line 不在 diff 内：改用 diff 内的行号或缩减范围）")
        return 2
    data = json.loads(out) if out.strip() else {}
    result = {"kind": "pr-comment", "pr": args.pr, "path": args.path,
              "line": args.line, "url": data.get("html_url")}
    print(json.dumps(result, ensure_ascii=False) if args.json else
          f"collab_review: PR #{args.pr} {args.path}:{args.line} 评论已发 → {data.get('html_url', '')}")
    return 0


def main():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=None, help="owner/name（默认读 .collab/config.json）")
    common.add_argument("--config", default=None)
    common.add_argument("--json", action="store_true")
    common.add_argument("--dry-run", action="store_true", help="只打印 gh 调用，不发请求")

    ap = argparse.ArgumentParser(description="executor-side review evidence bridge")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_status = sub.add_parser("status", parents=[common],
                              help="post a commit status (test/CI verdict)")
    p_status.add_argument("--sha", required=True)
    p_status.add_argument("--state", required=True, choices=STATUS_STATES)
    p_status.add_argument("--context", default=DEFAULT_CONTEXT)
    p_status.add_argument("--description", default="")
    p_status.add_argument("--target-url", default=None)

    p_pr = sub.add_parser("pr-comment", parents=[common],
                          help="post one line-level PR review comment")
    p_pr.add_argument("--pr", type=int, required=True)
    p_pr.add_argument("--path", required=True)
    p_pr.add_argument("--line", type=int, required=True)
    p_pr.add_argument("--side", choices=["RIGHT", "LEFT"], default="RIGHT")
    p_pr.add_argument("--commit", default=None, help="默认取 PR head")
    p_pr.add_argument("--body", default=None)
    p_pr.add_argument("--body-file", default=None)

    args = ap.parse_args()
    repo, err = resolve_repo(args)
    if err:
        print(f"collab_review: FAIL —— {err}")
        return 2
    if args.cmd == "status":
        return cmd_status(args, repo)
    return cmd_pr_comment(args, repo)


if __name__ == "__main__":
    sys.exit(main())
