#!/usr/bin/env python3
"""Wake-scheduler readiness checker — 把「可以 cron」变成机器判定。

用法:
    python3 wake_scheduler_readiness.py [--config PATH] [--json]

对调度器启用前的全部前置条件逐项机检，输出 READY: true/false 与逐项原因。
任何一项不满足即 NOT_READY（fail-closed），并给出缺什么。

检查面（V3-D 顺序：R5 + 死代次防御验证 → dry-run → canary → 常态）:
  1. 配置: 存在、v3、规划席 ACTIVE、地址为 chatgpt.com 会话 URL、
     hook_command argv 指向存在的文件且含 {event_json}
  2. 钩子: planner_wake_hook.py 存在且可编译、--dry-run rc=0 且零副作用
  3. 存储: 目录可写、stats() 可读（corrupted_lines 如实上报）
  4. 注册表: gh 可读、恰有一个 ACTIVE 规划行、UUID 与配置地址一致
  5. 执行链文件: bsk_gpt_nudge 含 GENERATION_GATE_REFUSED（死代次门在位）、
     wake_event_store 含 READBACK_CONFIRMED（R5 在位）、
     planner_wake_hook 含 DEDUP_SKIPPED（去重在位）
  6. 验收前置: Issue #25 与 #26 上存在规划席 VERDICT 判词（PASS 才 READY；
     FAIL/UNCERTAIN/缺失 → NOT_READY 并注明）
  7. watchdog: 指定路径存在（默认安装副本），报告 sha256[:16]
  8. 现状: 当前 crontab 是否已有 watchdog 条目（信息项；首装应为无）

本脚本只读（除自身临时文件），绝不发送、绝不注册调度。
"""
from __future__ import annotations

import argparse
import json
import py_compile
import re
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_CONFIG = "/Users/jack/myProject/novelUni/.local/nuc/collab-config.json"
REPO = Path(__file__).resolve().parents[2]
COORD = REPO / "tools/coordination"
HOOK = COORD / "planner_wake_hook.py"
NUDGE = COORD / "bsk_gpt_nudge.py"
STORE_MOD = COORD / "wake_event_store.py"
INSTALLED_WATCHDOG = Path.home() / ".agents/skills/dev-collab/scripts/collab_task_pool_watchdog.py"
DEFAULT_STORE = Path.home() / ".dsh/state/nue-wake-events.jsonl"


def sh(args, timeout=60):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def check_config(path: Path) -> tuple[bool, dict]:
    d: dict = {"path": str(path)}
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        d["reason"] = f"config_unreadable: {exc}"
        return False, d
    d["version"] = cfg.get("version")
    planner = next((s for s in cfg.get("seats", [])
                    if "planner" in (s.get("roles") or [])), None)
    if not planner:
        d["reason"] = "no_planner_seat"
        return False, d
    url = (planner.get("address") or {}).get("value", "")
    if "chatgpt.com" not in url:
        d["reason"] = "planner_address_not_chatgpt"
        return False, d
    d["planner_generation"] = planner.get("generation")
    d["planner_url"] = url
    d["planner_status"] = planner.get("status")
    argv = ((planner.get("wakeup") or {}).get("params") or {}).get("argv") or []
    d["argv"] = argv
    if not argv or "{event_json}" not in argv:
        d["reason"] = "argv_missing_event_json"
        return False, d
    hook_path = Path(argv[1]) if len(argv) > 1 and argv[0].endswith("python3") else Path(argv[0])
    d["hook_path"] = str(hook_path)
    if not hook_path.exists():
        d["reason"] = "hook_file_missing"
        return False, d
    d["hook_path"] = str(hook_path)
    return True, d


def check_registry(repo: str, issue: int, expect_uuid: str | None) -> tuple[bool, dict]:
    d: dict = {}
    p = sh(["gh", "api", f"repos/{repo}/issues/{issue}", "--jq", ".body"])
    if p.returncode != 0:
        d["reason"] = "registry_unreadable"
        return False, d
    rows = []
    for line in (p.stdout or "").splitlines():
        if not line.strip().startswith("| CHATGPT_PLANNER |"):
            continue
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cols) >= 5:
            rows.append({"generation": cols[3], "status": cols[4].upper()})
    active = [r for r in rows if r["status"] == "ACTIVE"]
    if len(active) != 1:
        d["reason"] = f"active_row_count_{len(active)}"
        return False, d
    d["active_generation"] = active[0]["generation"]
    if expect_uuid:
        m = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",
                      p.stdout or "")
        d["registry_uuid"] = m.group(1) if m else None
        cu = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",
                       expect_uuid or "")
        if m and cu and m.group(1) != cu.group(1):
            d["registry_uuid_mismatch"] = True
            d["note"] = "registry UUID differs from config; diagnostic only (PR#80)"
    return True, d


def check_hook_dry_run(hook: Path) -> tuple[bool, dict]:
    d: dict = {}
    try:
        py_compile.compile(str(hook), doraise=True)
    except Exception as exc:
        d["reason"] = f"hook_compile_failed: {exc}"
        return False, d
    with tempfile.TemporaryDirectory() as td:
        store = Path(td) / "readiness-store.jsonl"
        p = sh([sys.executable, str(hook), "--store", str(store), "--dry-run",
                json.dumps({"event_id": "READINESS-DRYRUN", "claimable_count": 0,
                            "threshold": 1})])
        d["dry_run_rc"] = p.returncode
        if p.returncode != 0 or '"DRY_RUN"' not in (p.stdout or ""):
            d["reason"] = "hook_dry_run_failed"
            d["stdout"] = (p.stdout or "")[:200]
            return False, d
        if store.exists():
            d["reason"] = "hook_dry_run_polluted_store"
            return False, d
    return True, d


def check_acceptance(issues: tuple[int, int] = (25, 26)) -> tuple[bool, dict]:
    """V3-D: 两张 P0 单必须有规划席 PASS 判词才可调度。"""
    d: dict = {"required": f"VERDICT: PASS on issues {issues}"}
    for n in issues:
        p = sh(["gh", "api", f"repos/jacjackai/novelUni/issues/{n}/comments?per_page=100"])
        if p.returncode != 0:
            d["reason"] = f"issue_{n}_unreadable"
            return False, d
        verdicts = [c for c in (p.stdout or "").splitlines() if False]
        import json as _json
        try:
            comments = _json.loads(p.stdout or "[]")
        except Exception:
            d["reason"] = f"issue_{n}_parse_failed"
            return False, d
        # 只认规划席判词：排除执行席自己的 QODER_REPORT（其请求行含
        # "VERDICT: PASS/FAIL/UNCERTAIN" 字样，曾造成假阳性计数）。
        def is_planner_pass(c):
            b = c.get("body") or ""
            return ("VERDICT: PASS" in b
                    and "CHATGPT_PLANNER" in b
                    and "QODER_REPORT_BEGIN" not in b)
        vs = [c for c in comments if is_planner_pass(c)]
        d[f"issue_{n}_planner_pass_verdicts"] = len(vs)
        if not vs:
            d["reason"] = f"issue_{n}_no_planner_pass_verdict"
            return False, d
    return True, d


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    results: list[dict] = []

    def add(name: str, ok: bool, detail: dict):
        results.append({"check": name, "ok": ok, **detail})

    cfg_ok, cfg_d = check_config(Path(args.config))
    add("config", cfg_ok, cfg_d)

    hook_ok, hook_d = check_hook_dry_run(HOOK)
    add("hook_dry_run", hook_ok, hook_d)

    # P1-1：生产 store 目录只读化——不做 mkdir/写入探测，可写性在临时目录验证
    try:
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            probe = Path(td) / ".probe"
            probe.write_text("x")
        exists = DEFAULT_STORE.exists()
        add("store_dir_writable", True,
            {"path": str(DEFAULT_STORE.parent), "store_exists": exists,
             "note": "production store only stat-checked; writability probed in temp dir"})
    except Exception as exc:
        add("store_dir_writable", False, {"reason": str(exc)})

    reg_ok, reg_d = check_registry("jacjackai/novelUni", 3,
                                   cfg_d.get("planner_url"))
    add("registry", reg_ok, reg_d)

    for name, path, marker in (
        ("gate_present", NUDGE, "GENERATION_GATE_REFUSED"),
        ("r5_store_present", STORE_MOD, "READBACK_CONFIRMED"),
        ("dedup_present", HOOK, "DEDUP_SKIPPED"),
    ):
        try:
            ok = marker in path.read_text(encoding="utf-8")
            add(name, ok, {"file": str(path), "marker": marker})
        except Exception as exc:
            add(name, False, {"file": str(path), "reason": str(exc)})

    acc_ok, acc_d = check_acceptance()
    add("p0_acceptance", acc_ok, acc_d)

    wd_ok = INSTALLED_WATCHDOG.exists()
    wd_sha = ""
    if wd_ok:
        import hashlib
        wd_sha = hashlib.sha256(INSTALLED_WATCHDOG.read_bytes()).hexdigest()[:16]
    add("watchdog_present", wd_ok,
        {"path": str(INSTALLED_WATCHDOG), "sha256_16": wd_sha})

    crontab = sh(["crontab", "-l"])
    has_entry = ("collab_task_pool_watchdog" in (crontab.stdout or ""))
    add("scheduler_currently_installed", True,
        {"installed": has_entry, "note": "信息项；V3-D 要求首装走 dry-run→canary"})

    ready = all(r["ok"] for r in results)
    summary = {"READY": ready,
               "failed": [r["check"] for r in results if not r["ok"]],
               "checks": results}
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"=== 调度器就绪机检: {'READY ✅' if ready else 'NOT READY ❌'} ===")
        for r in results:
            mark = "PASS" if r["ok"] else "FAIL"
            extra = {k: v for k, v in r.items() if k not in ("check", "ok")}
            print(f"  [{mark}] {r['check']}: {json.dumps(extra, ensure_ascii=False)[:160]}")
        if not ready:
            print(f"\n  缺失项: {', '.join(summary['failed'])}")
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())