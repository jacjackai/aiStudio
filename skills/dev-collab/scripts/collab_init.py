#!/usr/bin/env python3
"""collab_init — generate .collab/config.json + state skeleton for dev-collab.

Seat-agnostic on the builder side; planner seat is fixed to web LLMs
(ChatGPT/千问/DeepSeek/GLM/豆包/Kimi…, driven via web-recruit) in the legacy
v2 flow. v3 (schema: 3) takes a seats roster file for N-party rosters where
roles are decoupled from vendors (issue #7 NUC-COLLAB-SKILL-001).

Usage:
  # v2 双席（兼容路径，行为不变）
  python3 collab_init.py --repo OWNER/NAME --repo-path PATH \
      --planner-seat chatgpt --planner-url URL \
      --builder-kind self [--builder-runner RUNNER] [--non-interactive]

  # v3 N 方名册（seats 文件见 references/examples/，先机检后写盘）
  python3 collab_init.py --repo OWNER/NAME --repo-path PATH \
      --schema 3 --seats-file seats.json [--non-interactive]

  # 只机检现有配置，不写盘
  python3 collab_init.py --check --config /path/to/config.json

  # 查看 N 方示例
  python3 collab_init.py --print-example 3   # 3|4|5|6

Exit codes: 0 = written/OK; 2 = missing required values / 校验拒收;
3 = 示例编号非法等用法错误。
"""
import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from collab_schema import check_environment, validate_config  # noqa: E402

CONFIG_DIR = ".collab"
EXAMPLES_DIR = HERE.parent / "references" / "examples"

DEFAULTS = {
    "version": 2,
    "plan_label": "qoder-plan",
    "report_target": "issue_comment",
    "base_branch": "main",
    "default_allowed_paths": [],
    "default_forbidden_paths": ["protocol/", ".github/", ".collab/"],
    "poll_interval_sec": 120,
    "wait_timeout_sec": 1800,
    "merge_policy": "VERDICT-allow + formal GitHub approval required",
    "planner_github_access": True,
}

PLANNER_KINDS = ["web"]
BUILDER_KINDS = ["self", "coder", "opencode", "dsh_session", "workbuddy"]


def ask(prompt, default=None, choices=None):
    suffix = f" [{'|'.join(choices)}]" if choices else f" [{default}]" if default else ""
    try:
        val = input(f"{prompt}{suffix}: ").strip()
    except EOFError:
        val = ""
    if choices and val not in choices:
        return default
    return val or default


def validate_or_fail(cfg, online=False):
    """Run schema preflight; print findings. Returns True when clean."""
    errors, warnings = validate_config(cfg)
    env_err, env_warn = check_environment(cfg, online=online)
    for line in errors + env_err:
        print(line)
    for line in warnings + env_warn:
        print(line)
    return not (errors or env_err)


def write_state_skeleton(st_file):
    if st_file.exists():
        return
    state = {
        "current_task_id": None,
        "last_plan_issue": None,
        "last_plan_comment_id": None,
        "last_verdict_comment_id": None,
        "posted_reports": {},
        "verdicts": {},
        "seen_comment_ids": [],
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    st_file.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")


def run_check_mode(args):
    path = Path(args.config) if args.config else None
    if not path or not path.exists():
        print("collab_init: FAIL —— --check 需要 --config 指向存在的配置文件")
        return 2
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"collab_init: FAIL —— 配置不是合法 JSON: {exc}")
        return 2
    ok = validate_or_fail(cfg, online=args.online)
    if ok:
        print(f"collab_init: OK —— {path} 校验通过")
        return 0
    print("collab_init: FAIL —— 配置拒收（见上）")
    return 2


def run_example_mode(args):
    n = args.print_example
    if n not in (3, 4, 5, 6):
        print("collab_init: FAIL —— --print-example 只支持 3|4|5|6")
        return 3
    path = EXAMPLES_DIR / f"collab_{n}seat.json"
    if not path.exists():
        print(f"collab_init: FAIL —— 示例缺失: {path}")
        return 3
    print(path.read_text(encoding="utf-8"), end="")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", help="GitHub repo OWNER/NAME")
    ap.add_argument("--repo-path", help="local repo path")
    ap.add_argument("--plan-label", default=DEFAULTS["plan_label"])
    ap.add_argument("--planner-kind", choices=PLANNER_KINDS, default="web",
                    help="v2 planner seat kind (legacy flow, web only)")
    ap.add_argument("--planner-seat", help="web seat id: chatgpt/qwen/deepseek/doubao/kimi")
    ap.add_argument("--planner-url", help="planner session URL (web seats)")
    ap.add_argument("--planner-github-access", choices=["true", "false"], default=None)
    ap.add_argument("--builder-kind", choices=BUILDER_KINDS)
    ap.add_argument("--builder-runner", help="runner spec, e.g. dsh:<ws>:<session> / hr:workbuddy")
    ap.add_argument("--poll-interval", type=int, default=DEFAULTS["poll_interval_sec"])
    ap.add_argument("--base-branch", default=DEFAULTS["base_branch"])
    ap.add_argument("--non-interactive", action="store_true")
    ap.add_argument("--schema", type=int, choices=[2, 3], default=None,
                    help="2 = legacy dual-seat (default); 3 = N-party seats roster")
    ap.add_argument("--seats-file", help="v3: seats roster JSON (see references/examples/)")
    ap.add_argument("--check", action="store_true", help="只校验 --config 指向的配置，不写盘")
    ap.add_argument("--config", help="--check 模式的配置路径")
    ap.add_argument("--online", action="store_true", help="--check 时附 gh 登录态实测")
    ap.add_argument("--print-example", type=int, choices=[3, 4, 5, 6], default=None,
                    help="打印 N 方示例配置")
    args = ap.parse_args()

    if args.print_example is not None:
        return run_example_mode(args)
    if args.check:
        return run_check_mode(args)

    schema = args.schema
    if schema is None:
        schema = 3 if args.seats_file else 2
    if schema == 3 and not args.seats_file:
        print("collab_init: FAIL —— --schema 3 需要 --seats-file（示例：--print-example 4）")
        return 2
    if schema == 2 and args.seats_file:
        print("collab_init: FAIL —— --seats-file 属于 v3 名册路径（加 --schema 3）")
        return 2

    repo, repo_path = args.repo, args.repo_path
    pk, ps, purl = args.planner_kind, args.planner_seat, args.planner_url
    bk, br = args.builder_kind, args.builder_runner

    seats_draft = {}
    if schema == 3:
        spath = Path(args.seats_file)
        if not spath.exists():
            print(f"collab_init: FAIL —— seats 文件不存在: {spath}")
            return 2
        try:
            seats_draft = json.loads(spath.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            print(f"collab_init: FAIL —— seats 文件不是合法 JSON: {exc}")
            return 2
        if not isinstance(seats_draft, dict):
            print("collab_init: FAIL —— seats 文件必须是 JSON object（示例：--print-example 4）")
            return 2
        repo = repo or seats_draft.get("repo")
        repo_path = repo_path or seats_draft.get("repo_path")
    elif not args.non_interactive:
        repo = repo or ask("GitHub 仓库 (OWNER/NAME)")
        repo_path = repo_path or ask("本机仓库路径", str(Path.cwd()))
        print("—— 座位设定（无默认组合，必答）——")
        pk = pk or "web"  # 规划验收席固定网页版大模型
        ps = ps or ask("规划席网页席位（chatgpt/qwen/deepseek/glm/doubao/kimi…，必答）")
        purl = purl or ask("规划席会话 URL")
        bk = bk or ask("施工实测席 kind（施工+本机实测）", choices=BUILDER_KINDS)
        br = br or ask("施工席 runner（coder/opencode/dsh_session/workbuddy 时填）")

    missing = [n for n, v in [("repo", repo), ("repo_path", repo_path)] if not v]
    if schema == 2:
        missing += [n for n, v in [("planner-kind", pk), ("builder-kind", bk)] if not v]
    if missing:
        print(f"collab_init: FAIL —— 缺必填项: {', '.join(missing)}（或去掉 --non-interactive 交互补齐）")
        return 2
    if schema == 2 and (pk not in PLANNER_KINDS or bk not in BUILDER_KINDS):
        print(f"collab_init: FAIL —— 非法座位 kind（planner: {PLANNER_KINDS} / builder: {BUILDER_KINDS}）")
        return 2
    if schema == 2 and pk == "web" and not ps:
        print("collab_init: FAIL —— web 规划席必须给 --planner-seat（如 chatgpt/qwen/deepseek）")
        return 2

    repo_path = str(Path(repo_path).resolve())
    if not (Path(repo_path) / ".git").exists():
        print(f"collab_init: FAIL —— {repo_path} 不是 git 仓库")
        return 2

    if schema == 3:
        config = dict(DEFAULTS)
        config["version"] = 3
        for k in ("seats", "registry", "primary_executor", "plan_label",
                  "base_branch", "poll_interval_sec", "wait_timeout_sec",
                  "default_allowed_paths", "default_forbidden_paths",
                  "task_pool_label", "min_claimable_tasks",
                  "task_pool_scan_interval_sec", "planner_wake_cooldown_sec"):
            if k in seats_draft:
                config[k] = seats_draft[k]
        config.update({
            "repo": repo,
            "repo_path": repo_path,
            "plan_label": args.plan_label,
            "poll_interval_sec": args.poll_interval,
            "base_branch": args.base_branch,
        })
        if args.planner_github_access is not None:
            config["planner_github_access"] = args.planner_github_access == "true"
        if not validate_or_fail(config, online=True):
            print("collab_init: FAIL —— v3 配置校验拒收，未写盘（见上）")
            return 2
    else:
        config = dict(DEFAULTS)
        config.update({
            "version": 2,
            "repo": repo,
            "repo_path": repo_path,
            "planner_kind": pk,
            "planner_seat": ps or "",
            "planner_url": purl or "",
            "planner_session_history": [],
            "builder_kind": bk,
            "builder_runner": br or "",
            "plan_label": args.plan_label,
            "poll_interval_sec": args.poll_interval,
            "base_branch": args.base_branch,
        })
        if args.planner_github_access is not None:
            config["planner_github_access"] = args.planner_github_access == "true"
        if not validate_or_fail(config, online=False):
            print("collab_init: FAIL —— v2 配置校验拒收，未写盘（见上）")
            return 2

    cdir = Path(repo_path) / CONFIG_DIR
    cdir.mkdir(parents=True, exist_ok=True)
    cfg_file = cdir / "config.json"
    st_file = cdir / "state.json"

    if cfg_file.exists():
        old = json.loads(cfg_file.read_text(encoding="utf-8"))
        history = old.get("planner_session_history",
                          old.get("chatgpt_session_history", []))
        old_url = old.get("planner_url") or old.get("chatgpt_url")
        new_url = config.get("planner_url") or ""
        if old_url and old_url != new_url:
            history.append(old_url)
        if "planner_session_history" in config:
            merged = list(dict.fromkeys(history + config["planner_session_history"]))
            config["planner_session_history"] = merged
        else:
            config["planner_session_history"] = history
        print(f"collab_init: 已有配置，更新 {cfg_file}（旧会话 URL 入 history）")

    cfg_file.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_state_skeleton(st_file)

    print(f"collab_init: OK —— {cfg_file}")
    print(f"  repo={repo}")
    if schema == 3:
        for s in config.get("seats", []):
            print(f"  席位 {s.get('id')}: roles={','.join(s.get('roles', []))}"
                  f" kind={s.get('kind')} status={s.get('status', 'unverified')}")
        print("下一步：collab_bootstrap.py（默认 dry-run）保障 label/registry issue；"
              "然后 collab_check.py 扫描。")
    else:
        print(f"  规划验收席: {pk}" + (f"/{ps}" if ps else "") + ("（GitHub 直读 " + str(config['planner_github_access']) + "）" if pk == "web" else ""))
        print(f"  施工实测席: {bk}" + (f"（runner={br}）" if br else ""))
        print("下一步：填 references/protocol_template.md 投给规划席当宪法；然后 collab_check.py 扫描。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
