#!/usr/bin/env python3
"""collab_bootstrap — 项目级 GitHub 初始化/体检（幂等，dry-run 默认）。

做什么：
  1. 依赖体检：gh 在 PATH、已登录（--online 时实测）、repo_path 是 git 仓库。
  2. label 保障：plan_label（默认 qoder-plan）与 registry label（默认 coordination）
     缺则列出待建；--apply 才真正创建。已存在则跳过，绝不覆盖既有 label。
  3. registry issue 保障：config.registry.issue 已配置 → 只核对可达并报告；
     未配置 → 按 registry label + 标题标记搜索，找不到则 --apply 时创建
     （正文用 references/registry_issue_template.md）。
  4. G9 明示：共享 GitHub 身份下评论作者 ≠ 席位认证，每次运行都打印。

不做：改 issue 正文、动既有 label 颜色描述、自动升级任何席位 ACTIVE。

Exit codes: 0 = 完成（dry-run 或 apply 均可能 0）；2 = 依赖/通道故障；
3 = 有冲突需人工处理（apply 中止，不自动覆盖）。
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REGISTRY_TITLE_MARKER = "[REGISTRY]"
REGISTRY_TEMPLATE = HERE.parent / "references" / "registry_issue_template.md"


def gh(args, repo, timeout=60):
    cmd = ["gh", *args, "-R", repo]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=timeout)
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        return None, f"gh 调用失败: {exc}"
    if proc.returncode != 0:
        return None, (proc.stderr or proc.stdout or "gh 失败").strip()[:500]
    return proc.stdout, None


def ensure_label(repo, name, gh_fn, apply, actions):
    out, err = gh_fn(["label", "list", "--json", "name", "--limit", "100"], repo)
    if err:
        return f"ERR: label 列表失败: {err}"
    names = {n["name"] for n in json.loads(out or "[]")}
    if name in names:
        actions.append(f"SKIP  label `{name}` 已存在")
        return None
    if not apply:
        actions.append(f"DRY   将创建 label `{name}`")
        return None
    _, err = gh_fn(["label", "create", name, "--description",
                    "dev-collab bootstrap"], repo)
    if err:
        return f"ERR: 创建 label `{name}` 失败: {err}"
    actions.append(f"CREATE label `{name}`")
    return None


def find_or_plan_registry_issue(repo, reg_label, gh_fn, apply, actions, title):
    out, err = gh_fn(["issue", "list", "--state", "open", "--label", reg_label,
                      "--search", f"{REGISTRY_TITLE_MARKER} in:title",
                      "--limit", "20", "--json", "number,title"], repo)
    if err:
        return f"ERR: registry issue 搜索失败: {err}"
    found = json.loads(out or "[]")
    if found:
        nums = ", ".join(f"#{i['number']}" for i in found)
        if len(found) > 1:
            actions.append(f"WARN  多个 registry 候选 issue: {nums} —— 人工指定 config.registry.issue，不自动选")
            return "conflict"
        actions.append(f"SKIP  registry issue 已存在: #{found[0]['number']} {found[0]['title']}")
        return None
    if not apply:
        actions.append(f"DRY   将创建 registry issue（title={title!r}，label={reg_label}）")
        return None
    if not REGISTRY_TEMPLATE.exists():
        return f"ERR: 模板缺失 {REGISTRY_TEMPLATE}"
    _, err = gh_fn(["issue", "create", "--title", title, "--label", reg_label,
                    "--body-file", str(REGISTRY_TEMPLATE)], repo)
    if err:
        return f"ERR: 创建 registry issue 失败: {err}"
    actions.append(f"CREATE registry issue（title={title!r}）")
    return None


def check_configured_registry_issue(repo, issue_no, gh_fn, actions):
    out, err = gh_fn(["issue", "view", str(issue_no), "--json", "number,title,state"], repo)
    if err:
        actions.append(f"ERR   config.registry.issue #{issue_no} 不可达: {err}")
        return "err"
    d = json.loads(out)
    actions.append(f"SKIP  registry issue #{d['number']}（{d['state']}）{d['title']}")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--apply", action="store_true", help="真正执行变更（默认 dry-run）")
    ap.add_argument("--online", action="store_true", help="附 gh 登录态实测")
    args = ap.parse_args()

    cfg_path = Path(args.config) if args.config else _find_config()
    if not cfg_path or not cfg_path.exists():
        print("collab_bootstrap: FAIL —— 找不到 .collab/config.json，先跑 collab_init.py")
        return 2
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    repo = (cfg.get("repo") or "").strip()
    if not repo:
        print("collab_bootstrap: FAIL —— config 缺 repo")
        return 2

    sys.path.insert(0, str(HERE))
    from collab_schema import check_environment, validate_config
    errors, warnings = validate_config(cfg)
    env_err, _ = check_environment(cfg, online=args.online)
    if errors or env_err:
        for line in errors + env_err:
            print(line)
        print("collab_bootstrap: FAIL —— 配置拒收，先修 config")
        return 2

    plan_label = cfg.get("plan_label") or "qoder-plan"
    reg = cfg.get("registry") or {}
    reg_label = reg.get("label") or "coordination"
    actions = []

    out, err = gh(["auth", "status"], repo)
    if err and args.online:
        print(f"collab_bootstrap: FAIL —— gh 登录态异常: {err}")
        return 2

    failures = []
    for label in dict.fromkeys([plan_label, reg_label]):
        e = ensure_label(repo, label, gh, args.apply, actions)
        if e:
            failures.append(e)

    reg_issue = reg.get("issue")
    if reg_issue:
        r = check_configured_registry_issue(repo, reg_issue, gh, actions)
        if r == "err":
            failures.append("registry issue 不可达")
    else:
        title = f"{REGISTRY_TITLE_MARKER} Seat registry — {repo}"
        r = find_or_plan_registry_issue(repo, reg_label, gh, args.apply, actions, title)
        if r:
            failures.append(r)

    print("—— bootstrap 计划/结果 ——")
    for a in actions:
        print(f"  {a}")
    print("—— G9 明示（每次运行必读）——")
    print("  共享 GitHub 身份下，评论作者身份 ≠ 席位身份认证；席位可信度以")
    print("  Session Registry 挑战回读为准，不得据此自动执行高风险操作。")
    if failures:
        print(f"collab_bootstrap: CONFLICT —— {len(failures)} 项需人工处理：")
        for f in failures:
            print(f"  {f}")
        return 3
    mode = "APPLY 完成" if args.apply else "DRY-RUN（未做任何变更；确认后加 --apply）"
    print(f"collab_bootstrap: OK —— {mode}")
    return 0


def _find_config():
    here = Path.cwd()
    for cand in [here / ".collab" / "config.json", here / "collab.json"]:
        if cand.exists():
            return cand
    return None


if __name__ == "__main__":
    sys.exit(main())
