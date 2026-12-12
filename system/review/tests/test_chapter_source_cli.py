#!/usr/bin/env python3
"""check_chapter_source CLI 回归：
- 缺仓库配置必须 fail-closed（rc=3），不得抛 AttributeError；
- 显式 --repo 或 GPT_NOVEL_REPO 配置后必须进入正常流程（桩 gh，零网络）。
"""
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECKER = HERE.parent / "check_chapter_source.py"

CARD_BODY = "# 第01章　样本标题\n\n" + "样本正文" * 400
COMMENTS = [[{
    "id": 101,
    "body": CARD_BODY,
    "created_at": "2026-01-01T00:00:00Z",
    "updated_at": "2026-01-01T00:00:00Z",
}]]


def make_stub_gh(tmp):
    payload = Path(tmp) / "payload.json"
    payload.write_text(json.dumps(COMMENTS, ensure_ascii=False), encoding="utf-8")
    stub = Path(tmp) / "gh"
    stub.write_text('#!/bin/sh\ncat "$STUB_GH_PAYLOAD"\n', encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    return tmp


def run(args, base_env=None):
    env = {k: v for k, v in os.environ.items() if k != "GPT_NOVEL_REPO"}
    env["PATH"] = env["PATH"]
    if base_env:
        env.update(base_env)
    return subprocess.run([sys.executable, str(CHECKER), *args],
                          capture_output=True, text=True, env=env)


def main():
    fails = []

    for extra in (["--card"], []):
        p = run(["--issue", "1", "--stdout", *extra])
        if p.returncode != 3:
            fails.append(f"缺配置 {extra}: rc={p.returncode}（期望 3）")
        if "未配置" not in p.stderr:
            fails.append(f"缺配置 {extra}: 未给出显式未配置错误")
        if "Traceback" in p.stderr or "AttributeError" in p.stderr:
            fails.append(f"缺配置 {extra}: 抛异常而非 fail-closed")

    common = ["--issue", "1", "--chapter", "1", "--card", "--stdout",
              "--min-chars", "20"]
    with tempfile.TemporaryDirectory() as tmp:
        make_stub_gh(tmp)
        env = {"PATH": tmp + os.pathsep + os.environ.get("PATH", ""),
               "STUB_GH_PAYLOAD": str(Path(tmp) / "payload.json")}

        p = run([*common, "--repo", "fixture/repo"], env)
        if p.returncode != 0 or "# 第01章" not in p.stdout:
            fails.append(f"--repo 正向: rc={p.returncode} stderr={p.stderr.strip()[:200]!r}")

        p = run(common, dict(env, GPT_NOVEL_REPO="fixture/repo"))
        if p.returncode != 0 or "# 第01章" not in p.stdout:
            fails.append(f"GPT_NOVEL_REPO 正向: rc={p.returncode} stderr={p.stderr.strip()[:200]!r}")

    if fails:
        for f in fails:
            print("[FAIL]", f)
        return 1
    print("[PASS] 缺配置 rc=3 且无异常；--repo 与 GPT_NOVEL_REPO 配置后均进入正常提取流程")
    return 0


if __name__ == "__main__":
    sys.exit(main())
