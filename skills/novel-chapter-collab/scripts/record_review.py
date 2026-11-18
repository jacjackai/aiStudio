#!/usr/bin/env python3
"""Persist reviewer JSON from a GitHub issue comment; never synthesize a verdict."""
import argparse, json, os, re, subprocess, sys, tempfile
from pathlib import Path

BLOCK = re.compile(r"\x60\x60\x60review-record\s*\n(.*?)\n\x60\x60\x60", re.S)
SOURCE_FIELDS = {"source_comment_id", "source_ref", "source_actor"}

def main():
    ap = argparse.ArgumentParser()
    for f in ("comment-id", "repo", "ticket", "config", "output"):
        ap.add_argument("--" + f, required=True)
    a = ap.parse_args()
    try:
        cid, ticket = int(a.comment_id), int(a.ticket)
        config = json.loads(Path(a.config).read_text(encoding="utf-8"))
        allow = config.get("reviewer_github_logins")
        if not isinstance(allow, list) or not allow: raise ValueError("reviewer_github_logins 未配置")
        p = subprocess.run(["gh", "api", f"repos/{a.repo}/issues/comments/{cid}"], capture_output=True, text=True, check=False)
        if p.returncode: raise ValueError(f"gh api 失败 rc={p.returncode}: {p.stderr.strip()}")
        c = json.loads(p.stdout)
        if not c.get("issue_url", "").endswith(f"/issues/{ticket}"): raise ValueError("评论不属于指定章节 Issue")
        actor = (c.get("user") or {}).get("login", "")
        if actor not in allow: raise ValueError(f"评论作者不在 reviewer allowlist: {actor}")
        m = BLOCK.search(c.get("body", ""))
        if not m: raise ValueError("评论缺少 review-record JSON 块")
        record = json.loads(m.group(1))
        if record.get("reviewer") != "novel-chapter-review": raise ValueError("只有 novel-chapter-review 可签审查记录")
        if record.get("verdict") not in {"PASS", "REVIEW_BLOCKED", "REVIEW_REQUIRED", "UNCERTAIN"}: raise ValueError("verdict 非法")
        if SOURCE_FIELDS & set(record): raise ValueError("reviewer JSON 不得自行填写 GitHub 来源身份字段")
        record["source_comment_id"] = cid
        record["source_ref"] = c.get("html_url")
        record["source_actor"] = actor
        dest = Path(a.output); dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=dest.name + ".", dir=str(dest.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(record, f, ensure_ascii=False, indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
            os.replace(tmp, dest)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
        print(f"RECORDED {dest}")
        return 0
    except (OSError, ValueError, json.JSONDecodeError, TypeError) as exc:
        print(f"[BLOCKED] {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
