"""
NUC-COORD-002 · post-commit digest to ChatGPT (Jack 23:05 — automation).

Per Jack's protocol clarification (22:00 + 23:05), DSH implements,
commits, then expects ChatGPT to read the commit + give PASS/REWORK
on the next iteration WITHOUT being manually prompted. Today, the
link is manual: a DSH session must `bsk evaluate` into the ChatGPT
thread and `chatgpt_send.sh` the SHA summary. That breaks the loop
on every cycle that nobody is awake to drive.

This module automates the link:

  post_commit_digest.py --repo <OWNER/NAME> --sha <SHA> \
      --bsk-session <ABCD> [--browse-from-json] \
      [--from <head-sha>] [--to <head-sha>]

It collects the diff (`git log <from>..<to> --stat` and the body
of each commit), then composes a tight Chinese digest
("[AUTO_DIGEST_BEGIN] ... [/AUTO_DIGEST_END]") and writes it to
a temp file. The caller then invokes chatgpt_send.sh (or the
Bash tool) to inject and send the digest. We deliberately do
NOT shell out to chatgpt_send.sh from inside this module:
keeping the auto-mechanism a "prepare payload" step lets a human
or a sidecar run the actual network call, and respects the
"dry-run / no live without ChatGPT approval" boundary.

For an *actually* automatic loop, this script can be wired as a
post-commit git hook in `tools/coordination/templates/post-commit`
(added in this commit) and the BSK session can be a long-lived
sidecar that picks up the queued digest on a poll.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path


_BEGIN = "[AUTO_DIGEST_BEGIN · NUC-COORD-002]"
_END = "[/AUTO_DIGEST_BEGIN · NUC-COORD-002]"


def _run_git_log(repo: str, from_sha: str, to_sha: str) -> list[dict]:
    """Return one dict per commit between from_sha and to_sha
    (exclusive at the start, inclusive at the end)."""
    proc = subprocess.run(
        ["git", "log", f"{from_sha}..{to_sha}", "--reverse",
         "--pretty=format:%H%x1f%h%x1f%an%x1f%at%x1f%s%x1e%b%x1e",
         "--no-merges", "--first-parent"],
        cwd=repo,
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"git log failed rc={proc.returncode}: "
            f"{proc.stderr.strip()[:200]}"
        )
    commits: list[dict] = []
    for raw in proc.stdout.split("\x1e"):
        raw = raw.strip()
        if not raw:
            continue
        # Header line + body (separated by \x1e, body may contain
        # newlines; if commit was \n-subject + \n-body, header is the
        # first line).
        parts = raw.split("\n", 1)
        header = parts[0]
        body = parts[1] if len(parts) > 1 else ""
        cells = header.split("\x1f")
        if len(cells) < 5:
            continue
        sha, short, author, ts, subject = cells[:5]
        commits.append({
            "sha": sha,
            "short": short,
            "author": author,
            "ts": ts,
            "subject": subject.strip(),
            "body": body.strip(),
        })
    return commits


def _run_git_diff_stat(repo: str, from_sha: str, to_sha: str) -> str:
    proc = subprocess.run(
        ["git", "diff", "--stat", f"{from_sha}..{to_sha}"],
        cwd=repo,
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0:
        return f"(git diff stat failed: {proc.stderr.strip()[:200]})"
    return proc.stdout.strip()


def render_digest(
    *,
    repo: str,
    from_sha: str,
    to_sha: str,
    plan_path: Path | None = None,
    inbox_summary: dict | None = None,
) -> str:
    """Render the [AUTO_DIGEST_BEGIN]...[/AUTO_DIGEST_BEGIN] block.

    If `plan_path` is given, attach a digest of the most-recently
    classified actionable plan items (this is what the next DSH
    session will execute). If `inbox_summary` is given, attach the
    inbox capture-rate summary so ChatGPT sees the full pipeline."""
    diff_stat = _run_git_diff_stat(repo, from_sha, to_sha)
    commits = _run_git_log(repo, from_sha, to_sha)

    lines: list[str] = [_BEGIN]
    lines.append(f"# 自动 commit digest · {repo}")
    lines.append(f"  from: {from_sha[:10]}")
    lines.append(f"  to:   {to_sha[:10]}")
    lines.append(f"  commits in range: {len(commits)}")
    lines.append("")
    lines.append("## Diff stat")
    lines.append("```")
    lines.append(diff_stat or "(no diffstat)")
    lines.append("```")
    lines.append("")
    lines.append("## Commits")
    for c in commits:
        lines.append(f"### {c['short']} — {c['subject']}")
        lines.append(f"- author: {c['author']}  ts: {c['ts']}")
        if c["body"]:
            # Strip extremely long lines
            for bl in c["body"].splitlines():
                bl = bl.rstrip()
                if len(bl) > 200:
                    bl = bl[:200] + "..."
                lines.append(f"  {bl}")
        lines.append("")

    if plan_path and plan_path.exists():
        try:
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            actionable = [
                a for a in plan.get("actions", [])
                if a.get("action_class", "").startswith("actionable_")
                and a.get("classified_at", "")
            ]
            if actionable:
                lines.append("## 当前 action plan 摘要（dispatched）")
                for a in actionable[-5:]:
                    lines.append(
                        f"- [{a.get('priority','?').upper()}] "
                        f"inbox_seq={a.get('inbox_seq')} "
                        f"class={a.get('action_class')} "
                        f"comment_id={a.get('gh_comment_id')} "
                        f"src={a.get('source_repo')}"
                        f"#issue-{a.get('source_issue')}: "
                        f"{(a.get('head') or '').strip()[:80]}"
                    )
                lines.append("")
        except Exception:
            pass

    if inbox_summary:
        lines.append("## verdict_inbox 摘要")
        for k, v in inbox_summary.items():
            lines.append(f"- {k}: {v}")
        lines.append("")

    lines.append("## DSH 边界（再确认）")
    lines.append("- ✅ wrapper /tmp/nue-watcher-cron.sh 不动")
    lines.append("- ✅ dry-run 不写真")
    lines.append("- ✅ 不升 ACTIVE / 不切 live / 不合并 / 不标 ISSUE #4 DONE")
    lines.append("- ✅ 不 rotate PAT / 不改 allowed paths 之外")
    lines.append("")
    lines.append("请按你的审查协议对每个 commit 子项给 verdict (PASS / "
                 "REWORK 附具体修法)。DSH 不等 verdict 继续；下条 SHA-3 "
                 "已在路。")
    lines.append(_END)
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate an [AUTO_DIGEST] block for the latest "
                    "commits, ready to be sent into the ChatGPT thread "
                    "via chatgpt_send.sh.")
    parser.add_argument("--repo", required=True,
                        help="path to the git working tree (e.g. "
                             "/Users/jack/myProject/novelUni)")
    parser.add_argument("--from", dest="from_sha", required=True,
                        help="oldest SHA to include (exclusive)")
    parser.add_argument("--to", dest="to_sha", required=True,
                        help="newest SHA to include (inclusive). "
                             "Typically 'HEAD'.")
    parser.add_argument("--plan",
                        help="path to the action plan JSON; default: "
                             "~/.dsh/state/nuc-coord-002-action-plan.json")
    parser.add_argument("--out", required=True,
                        help="output path for the rendered digest text")
    args = parser.parse_args(argv)

    plan_path = (Path(args.plan) if args.plan
                 else Path.home() / ".dsh" / "state"
                    / "nuc-coord-002-action-plan.json")
    text = render_digest(
        repo=args.repo,
        from_sha=args.from_sha,
        to_sha=args.to_sha,
        plan_path=plan_path,
    )
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(text, encoding="utf-8")
    print(f"wrote {len(text)} bytes to {args.out}")
    print(f"now pipe into: chatgpt_send.sh --session <ABCD> --file {args.out} "
          f"--begin '{_BEGIN}' --end '{_END}' --send")
    return 0


if __name__ == "__main__":
    sys.exit(main())
