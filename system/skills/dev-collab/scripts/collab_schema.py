#!/usr/bin/env python3
"""collab_schema — dev-collab 配置 schema v3 + preflight 校验。

v3 在 v2 标量键之上 additive 扩展：
  seats[]           席位名册（角色×通道×地址×唤醒×代次×状态×证据）
  registry          会话注册表定位（GitHub issue 等，可选）
  primary_executor  当前主执行席 seat id（任务计划可覆盖）

设计约束（issue #7 冻结）：
  - 角色与厂商解耦：vendor 仅注释，任何逻辑不得依赖厂商名。
  - 会话 UUID 是身份观测，不是可投递地址（D1）；address.value 不得等于裸 UUID。
  - v2 配置继续合法（旧双席模式）；v3 对未知键严格（防拼写错误静默错路由），
    对 v2 键宽容。
  - 校验纯函数化，不做 IO；环境依赖检查在 check_environment()。

Exit codes: 0 = 通过（可能有 WARN 行）；2 = 有 ERR 行（拒收）。
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROLES = {"planner", "verifier", "executor", "observer"}
KINDS = {"web_model", "cli_agent", "api", "other"}
ADDR_TYPES = {"url", "github_inbox", "command", "endpoint"}
WAKEUP_TYPES = {"bsk_composer_inject", "web_recruit", "github_comment",
                "dshctl", "hook_command", "none"}
STATUSES = {"candidate", "active", "unverified", "superseded"}

V2_TOP_KEYS = {
    "version", "repo", "repo_path", "plan_label", "report_target",
    "base_branch", "default_allowed_paths", "default_forbidden_paths",
    "poll_interval_sec", "wait_timeout_sec", "merge_policy",
    "planner_github_access", "planner_kind", "planner_seat", "planner_url",
    "planner_session_history", "builder_kind", "builder_runner",
}
V3_EXTRA_KEYS = {
    "seats", "registry", "primary_executor", "task_pool_label",
    "min_claimable_tasks", "task_pool_scan_interval_sec",
    "planner_wake_cooldown_sec", "planner_wake_timeout_sec",
    "pending_task_ledger",
}
KNOWN_TOP_KEYS = V2_TOP_KEYS | V3_EXTRA_KEYS
SEAT_KEYS = {"id", "roles", "kind", "vendor", "address", "session_id",
             "wakeup", "github_access", "generation", "status", "evidence", "notes"}

UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                     r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _err(errors, code, msg):
    errors.append(f"ERR-{code} {msg}")


def _warn(warnings, code, msg):
    warnings.append(f"WARN-{code} {msg}")


def validate_config(cfg):
    """Validate one parsed config dict. Returns (errors, warnings)."""
    errors, warnings = [], []
    if not isinstance(cfg, dict):
        _err(errors, "SCHEMA", "配置必须是 JSON object")
        return errors, warnings

    version = cfg.get("version", 2)
    if version not in (2, 3):
        _err(errors, "VERSION", f"不支持的 version: {version!r}（合法 2/3）")
        return errors, warnings

    v3 = version == 3
    unknown = {k for k in set(cfg) - KNOWN_TOP_KEYS if not k.startswith("_")}
    if unknown and v3:
        _err(errors, "UNKNOWN-KEY", f"v3 配置含未知顶层键: {sorted(unknown)}")
    elif unknown:
        _warn(warnings, "UNKNOWN-KEY", f"v2 配置含未识别键（已忽略）: {sorted(unknown)}")

    if not (cfg.get("repo") or "").strip():
        _err(errors, "MISSING", "repo 必填（OWNER/NAME）")
    if not (cfg.get("repo_path") or "").strip():
        _err(errors, "MISSING", "repo_path 必填")
    if not (cfg.get("plan_label") or "").strip():
        _warn(warnings, "NO-LABEL", "plan_label 未填，扫描器将用默认 qoder-plan")

    if "seats" in cfg and not v3:
        _warn(warnings, "MIXED", "v2 配置携带 seats 键被忽略；要启用名册请 version: 3")

    seats = cfg.get("seats") or []
    if v3:
        _validate_seats(seats, cfg, errors, warnings)
    else:
        _validate_v2_scalars(cfg, errors, warnings)
        declared = [k for k in ("planner_kind", "builder_kind") if k in cfg]
        if not declared and "seats" not in cfg:
            _err(errors, "MISSING", "v2 配置缺座位声明（planner_kind/builder_kind）；"
                                    "N 方名册请用 version: 3 + seats")
        elif len(declared) == 1:
            _warn(warnings, "PARTIAL-SEAT",
                  f"v2 只声明了 {declared[0]}（缺 {'builder_kind' if declared[0] == 'planner_kind' else 'planner_kind'}）；"
                  "扫描可用，派工/唤醒不可用")

    if v3:
        if "task_pool_label" in cfg and not str(cfg.get("task_pool_label") or "").strip():
            _err(errors, "TASK-POOL", "task_pool_label 显式配置时不得为空")
        for key, minimum in (("min_claimable_tasks", 1),
                             ("task_pool_scan_interval_sec", 5),
                             ("planner_wake_cooldown_sec", 0),
                             ("planner_wake_timeout_sec", 1)):
            if key in cfg:
                value = cfg[key]
                if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                    _err(errors, "TASK-POOL",
                         f"{key} 必须是 ≥{minimum} 的整数: {value!r}")
                elif key == "planner_wake_timeout_sec" and value > 900:
                    _err(errors, "TASK-POOL",
                         f"{key} 必须是 ≤900 的整数: {value!r}")
    if v3 and seats and "seats" in cfg:
        pass
    return errors, warnings


def _validate_v2_scalars(cfg, errors, warnings):
    if "planner_kind" in cfg and cfg["planner_kind"] != "web":
        _err(errors, "SEAT-KIND", f"v2 planner_kind 只支持 web: {cfg['planner_kind']!r}")
    if "planner_kind" in cfg and not (cfg.get("planner_seat") or "").strip():
        _err(errors, "MISSING", "v2 web 规划席必须给 planner_seat")
    if "builder_kind" in cfg and cfg["builder_kind"] not in (
            "self", "coder", "opencode", "dsh_session", "workbuddy"):
        _err(errors, "SEAT-KIND", f"非法 builder_kind: {cfg['builder_kind']!r}")
    purl = (cfg.get("planner_url") or "").strip()
    if purl and not purl.startswith(("http://", "https://")):
        _err(errors, "ADDRESS", f"planner_url 必须是 URL，不是: {purl[:60]!r}")


def _validate_seats(seats, cfg, errors, warnings):
    if not isinstance(seats, list) or not seats:
        _err(errors, "MISSING", "v3 seats 必须是非空数组")
        return

    ids = []
    role_counts = {r: 0 for r in ROLES}
    for i, seat in enumerate(seats):
        tag = f"seats[{i}]"
        if not isinstance(seat, dict):
            _err(errors, "SCHEMA", f"{tag} 必须是 object")
            continue
        unknown = {k for k in set(seat) - SEAT_KEYS if not k.startswith("_")}
        if unknown:
            _err(errors, "UNKNOWN-KEY", f"{tag} 含未知键: {sorted(unknown)}")
        sid = (seat.get("id") or "").strip()
        if not sid:
            _err(errors, "MISSING", f"{tag} 缺 id")
        elif sid in ids:
            _err(errors, "DUP", f"{tag} seat id 重复: {sid}")
        else:
            ids.append(sid)

        roles = seat.get("roles")
        if not isinstance(roles, list) or not roles:
            _err(errors, "MISSING", f"{tag}({sid}) 缺 roles")
            roles = []
        for r in roles:
            if r not in ROLES:
                _err(errors, "ROLE", f"{tag}({sid}) 非法角色: {r!r}（合法 {sorted(ROLES)}）")
            else:
                role_counts[r] += 1

        kind = seat.get("kind")
        if kind not in KINDS:
            _err(errors, "SEAT-KIND", f"{tag}({sid}) 非法 kind: {kind!r}（合法 {sorted(KINDS)}）")

        addr = seat.get("address")
        addr_value = ""
        if not isinstance(addr, dict) or not (addr.get("value") or "").strip():
            _err(errors, "MISSING", f"{tag}({sid}) 缺 address.value")
        else:
            addr_value = addr["value"].strip()
            if addr.get("type") not in ADDR_TYPES:
                _err(errors, "ADDRESS-TYPE",
                     f"{tag}({sid}) 非法 address.type: {addr.get('type')!r}（合法 {sorted(ADDR_TYPES)}）")
            if addr.get("type") == "url" and not addr_value.startswith(("http://", "https://")):
                _err(errors, "ADDRESS",
                     f"{tag}({sid}) address.type=url 但值不是 URL: {addr_value[:60]!r}"
                     "（会话 UUID 是身份不是地址，D1）")
            if UUID_RE.match(addr_value):
                _err(errors, "UUID-AS-ADDRESS",
                     f"{tag}({sid}) address.value 是裸 UUID——不是可投递地址（D1）；"
                     "投递地址用 github_inbox/command/endpoint，UUID 记 session_id")

        wakeup = seat.get("wakeup")
        needs_wakeup = bool({"planner", "verifier", "executor"} & set(roles))
        if wakeup is None and needs_wakeup:
            _err(errors, "MISSING", f"{tag}({sid}) 角色 {roles} 需要 wakeup 配置")
        elif wakeup is not None:
            if not isinstance(wakeup, dict) or wakeup.get("type") not in WAKEUP_TYPES:
                _err(errors, "WAKEUP",
                     f"{tag}({sid}) 非法 wakeup.type: {(wakeup or {}).get('type')!r}"
                     f"（合法 {sorted(WAKEUP_TYPES)}）")
            elif wakeup["type"] == "none" and needs_wakeup:
                _err(errors, "WAKEUP", f"{tag}({sid}) 承担 {roles} 却配置 wakeup=none")
            elif wakeup["type"] == "hook_command":
                params = wakeup.get("params") or {}
                argv = params.get("argv") if isinstance(params, dict) else None
                if not isinstance(argv, list) or not argv or not all(
                        isinstance(arg, str) and arg.strip() for arg in argv):
                    _err(errors, "WAKEUP",
                         f"{tag}({sid}) hook_command 必须配置 params.argv 非空字符串数组；"
                         "不会通过 shell 执行任意字符串")

        status = seat.get("status", "unverified")
        if status not in STATUSES:
            _err(errors, "STATUS", f"{tag}({sid}) 非法 status: {status!r}（合法 {sorted(STATUSES)}）")
        gen = seat.get("generation", 1)
        if not isinstance(gen, int) or gen < 1:
            _err(errors, "GENERATION", f"{tag}({sid}) generation 必须是 ≥1 整数: {gen!r}")
        if status == "active":
            ev = seat.get("evidence") or []
            if not ev:
                _warn(warnings, "ACTIVE-NO-EVIDENCE",
                      f"{tag}({sid}) status=active 但无 evidence——ACTIVE 须附挑战回读证据（D3）")
            if not (seat.get("session_id") or "").strip():
                _warn(warnings, "ACTIVE-NO-ID", f"{tag}({sid}) status=active 但无 session_id 观测")

    if role_counts["planner"] == 0:
        _err(errors, "ROSTER", "名册缺规划席（roles 含 planner）")
    if role_counts["executor"] == 0:
        _err(errors, "ROSTER", "名册缺执行席（roles 含 executor）")
    if role_counts["planner"] > 1:
        _warn(warnings, "MULTI-PLANNER",
              f"{role_counts['planner']} 个规划席：每项任务当值规划席须由任务计划指定")
    if role_counts["verifier"] == 0 and role_counts["planner"] >= 1:
        pass  # 规划席可兼任验收，合法

    pe = cfg.get("primary_executor")
    if pe is not None:
        exec_ids = {s.get("id") for s in seats
                    if isinstance(s, dict) and "executor" in (s.get("roles") or [])}
        if pe not in exec_ids:
            _err(errors, "PRIMARY", f"primary_executor={pe!r} 不是执行席 id（执行席: {sorted(exec_ids)}）")

    reg = cfg.get("registry")
    if reg is not None:
        if not isinstance(reg, dict):
            _err(errors, "SCHEMA", "registry 必须是 object")
        else:
            issue = reg.get("issue")
            if issue is not None and (not isinstance(issue, int) or issue < 1):
                _err(errors, "REGISTRY", f"registry.issue 必须是正整数: {issue!r}")
            unknown = {k for k in set(reg) - {"issue", "label", "note"}
                       if not k.startswith("_")}
            if unknown:
                _err(errors, "UNKNOWN-KEY", f"registry 含未知键: {sorted(unknown)}")


def check_environment(cfg, online=False):
    """Dependency checks beyond pure schema. Returns (errors, warnings)."""
    errors, warnings = [], []
    if not shutil.which("gh"):
        _err(errors, "DEP", "gh CLI 未安装/不在 PATH")
        return errors, warnings
    if online:
        proc = subprocess.run(["gh", "auth", "status"], capture_output=True,
                              text=True, timeout=15, check=False)
        if proc.returncode != 0:
            _err(errors, "DEP", "gh 未登录（gh auth status 失败）")
    repo_path = (cfg.get("repo_path") or "").strip()
    if repo_path:
        p = Path(repo_path)
        if not p.exists():
            _err(errors, "DEP", f"repo_path 不存在: {repo_path}")
        elif not (p / ".git").exists():
            _err(errors, "DEP", f"repo_path 不是 git 仓库: {repo_path}")
    return errors, warnings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, help="config.json 路径")
    ap.add_argument("--online", action="store_true", help="附带 gh 登录态检查")
    args = ap.parse_args()
    path = Path(args.config)
    if not path.exists():
        print(f"collab_schema: ERR-IO 配置文件不存在: {path}")
        return 2
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"collab_schema: ERR-JSON 配置不是合法 JSON: {exc}")
        return 2
    errors, warnings = validate_config(cfg)
    env_err, env_warn = check_environment(cfg, online=args.online)
    for line in errors + env_err:
        print(line)
    for line in warnings + env_warn:
        print(line)
    n_err = len(errors) + len(env_err)
    if n_err:
        print(f"collab_schema: FAIL —— {n_err} 项错误，配置拒收")
        return 2
    print(f"collab_schema: OK —— 校验通过（{len(warnings) + len(env_warn)} 条警告）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
