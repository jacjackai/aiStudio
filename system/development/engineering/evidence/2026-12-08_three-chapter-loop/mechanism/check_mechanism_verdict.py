#!/usr/bin/env python3
"""外部模型机制判词回核 · 只读形式体检（R06 后机制增量，非阻断）。

定位：给「机制判词回核纪律」做**形式体检**，机器只核字段/锚点/契约，
不判语义、不判作品质量、不替代人工裁定。

检查项（全部输出 finding，severity=warning，默认不影响退出码）：
  A 配置显式性   项目层配置须显式给定词根集合（非空数组），不得留空走自动拆字；
                  须配置排除词降噪。
  B 清单完整性   通用层纪律文件须写明八类已知不覆盖盲区 + 三条边界 + 五条防线。
  C 非阻断契约   探针脚本须含 non_blocking 契约、默认 rc=0、人工开关可分离。
  D 派工链零接入 扫描生产脚本目录，除探针自身/测试/本工具外不得出现
                  「调用探针且带人工开关」的接入点。
  E 交付物冻结   纪律文件须写明「不新增写手交付物」「修改权归编辑」。
  F 上游拦截风险 扫描生产脚本目录，是否有人读取本工具的 report/findings
                  并据此「主动拦截」派工（票 #109：不能只靠 rc=0，
                  即使工具返回 0，上游仍可能读 findings 后自行阻断）。

边界（硬性，票 #108 A′）：
  - 本工具默认 rc=0，即使有 finding 也 0；--strict 仅人工开关、rc=1，
    不得由任何派工链隐式触发。
  - 只读：不写任何输入文件；--out 只写报告（调用方显式指定）。
  - 本工具不是新闸、不接入派工阻断链、不增加写手交付物。
  - 不含任何作品专属值；全部路径由参数给出。

用法：
  python3 check_mechanism_verdict.py --rules RULES.md --config CFG.json \
      --probe-script PROBE.py [--scan-dir DIR] [--out REPORT.json] [--strict]

退出码：0=体检完成（默认，有 finding 也 0）；1=--strict 且有 finding；
        3=参数错误或必需文件缺失。
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

TOOL = "check_mechanism_verdict"

# 通用层锚点词（不含任何作品专名）
BLIND_SPOTS = [
    "身体状态连续性", "道具归属与数量", "死亡与在场", "地理与位移",
    "绝对时间推进", "专名与称谓漂移", "非引语的事实回顾", "隐式时间跳",
]
BOUNDARIES = ["书信", "显式事件锚点", "叙事诡计"]
DEFENSES = ["字段级物理隔离", "熔断机制", "匹配规则对写手黑箱",
            "交付物冻结", "修改权归编辑"]
# 票 #109 第 2 问裁定：登记三要素，缺一即「未形成风险治理」
REGISTRY_TRIPLE = ["当前不覆盖的范围", "暂不补探针的理由", "重新评估的触发条件"]
NON_BLOCKING_ANCHORS = ["non_blocking", "sys.exit(0)"]
FROZEN_ANCHORS = ["不新增写手交付物", "修改权归编辑"]


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"[{TOOL}] 参数错误: {message}", file=sys.stderr)
        sys.exit(3)


def main():
    ap = _Parser(description="外部模型机制判词回核 · 只读形式体检（非阻断）")
    ap.add_argument("--rules", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--probe-script", required=True)
    ap.add_argument("--scan-dir", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--strict", action="store_true",
                    help="有 finding 时 rc=1（仅人工开关，默认关闭）")
    a = ap.parse_args()

    rules = Path(a.rules)
    cfg_p = Path(a.config)
    probe = Path(a.probe_script)
    for label, p in (("rules", rules), ("config", cfg_p), ("probe-script", probe)):
        if not p.is_file():
            print(f"[{TOOL}] 必需文件缺失: {label} -> {p}", file=sys.stderr)
            sys.exit(3)

    findings = []

    def add(code, detail):
        findings.append({"code": code, "severity": "warning", "detail": detail})

    # A 配置显式性
    try:
        cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
    except Exception as e:
        cfg = None
        add("A_CONFIG_UNPARSEABLE", f"配置解析失败: {e}")
    if isinstance(cfg, dict):
        roots = cfg.get("root_tokens")
        if not isinstance(roots, list) or not roots:
            add("A_ROOT_TOKENS_NOT_EXPLICIT",
                "词根集合未显式给定（空/缺失）→ 脚本会回退自动拆字，单字歧义无边界")
        elif any(len(str(t)) == 1 for t in roots):
            # 单字词根本身不违规（由人按红线原意判），只提示须配降噪
            if not cfg.get("root_exclude_words"):
                add("A_SINGLE_CHAR_ROOT_NO_EXCLUDE",
                    "存在单字词根但未配置排除词降噪 → 误报风险升高，须人工确认")
        if not cfg.get("banned_compounds"):
            add("A_NO_BANNED_COMPOUNDS", "未配置完整禁用复合词，P3 无基准")

    # B 清单完整性
    rules_text = rules.read_text(encoding="utf-8")
    for w in BLIND_SPOTS:
        if w not in rules_text:
            add("B_BLIND_SPOT_MISSING", f"已知不覆盖清单缺少锚点: {w}")
    for w in BOUNDARIES:
        if w not in rules_text:
            add("B_BOUNDARY_MISSING", f"边界声明缺少锚点: {w}")
    for w in DEFENSES:
        if w not in rules_text:
            add("B_DEFENSE_MISSING", f"越界防线缺少锚点: {w}")
    for w in REGISTRY_TRIPLE:
        if w not in rules_text:
            add("B_REGISTRY_TRIPLE_MISSING",
                f"已知不覆盖登记缺少三要素之一: {w}（票 #109 裁定：缺一即未形成风险治理）")

    # C 非阻断契约
    probe_text = probe.read_text(encoding="utf-8")
    for w in NON_BLOCKING_ANCHORS:
        if w not in probe_text:
            add("C_NON_BLOCKING_ANCHOR_MISSING", f"探针缺少非阻断契约锚点: {w}")
    if "--strict" not in probe_text or "action=\"store_true\"" not in probe_text:
        add("C_STRICT_NOT_SEPARABLE", "人工开关与默认模式不可分离")

    # D 派工链零接入（只读扫描）
    # 只扫可执行脚本（.py/.sh），且只认「真实调用行 + 人工开关」：
    #   ①逐行判定，跳过注释行（# 开头）——文档式讨论 / NOTE 注释不算接入；
    #   ②同一行须同时含探针名与 --strict；
    #   ③该行须有执行动词（subprocess / os.system / Popen / run( / python3 / check_call
    #      / .sh 直接调用），纯字符串或 print 不算。
    # 目的：避免把「讨论 --strict」误报成接入点（假阳性回归 test_08）。
    scan = Path(a.scan_dir) if a.scan_dir else None
    scanned = 0
    EXEC_VERBS = ("subprocess", "os.system", "Popen", "run(", "python3",
                  "check_call", "check_output", "exec(", "system(")
    PROBE_REF = "check_factual_continuity"
    if scan and scan.is_dir():
        for f in sorted(scan.rglob("*")):
            if not f.is_file() or f.suffix not in (".py", ".sh"):
                continue
            name = f.name
            if name in (probe.name, Path(__file__).name) or "test" in name.lower():
                continue
            scanned += 1
            try:
                lines = f.read_text(encoding="utf-8").splitlines()
            except Exception:
                continue
            for raw in lines:
                line = raw.strip()
                if not line or line.startswith("#") or line.startswith("//"):
                    continue
                if PROBE_REF in line and "--strict" in line and any(v in line for v in EXEC_VERBS):
                    add("D_PIPE_CHAIN_STRICT_INJECTION",
                        f"疑似派工链接入点（探针调用带人工开关）: {f}")
                    break

    # E 交付物冻结
    for w in FROZEN_ANCHORS:
        if w not in rules_text:
            add("E_FROZEN_DELIVERABLE_MISSING", f"交付物冻结声明缺少锚点: {w}")

    # F 上游拦截风险（票 #109 GPT 裁定第 3 问）：
    # 不能只靠本工具 rc=0 证明非阻断——上游可能读 report/findings 后主动拦截。
    # 扫生产脚本，找「读本工具报告 + 拦截/禁派/失败」的组合。
    UPSTREAM_READ = ("check_mechanism_verdict", "mechanism_verdict", "findings",
                     "non_blocking")
    INTERCEPT_WORDS = ("sys.exit(1)", "raise ", "block_dispatch", "禁止派工",
                       "阻断派工", "abort", "FAIL", "deny", "gate_fail")
    if scan and scan.is_dir():
        for f in sorted(scan.rglob("*")):
            if not f.is_file() or f.suffix not in (".py", ".sh"):
                continue
            name = f.name
            if name in (probe.name, Path(__file__).name) or "test" in name.lower():
                continue
            try:
                flines = f.read_text(encoding="utf-8").splitlines()
            except Exception:
                continue
            for raw in flines:
                line = raw.strip()
                if not line or line.startswith("#") or line.startswith("//"):
                    continue
                if (any(k in line for k in UPSTREAM_READ)
                        and any(w in line for w in INTERCEPT_WORDS)):
                    add("F_UPSTREAM_FINDINGS_INTERCEPT",
                        f"疑似上游读取 findings 后主动拦截派工: {f}")
                    break

    checks = ["A 配置显式性", "B 清单完整性", "C 非阻断契约",
              "D 派工链零接入", "E 交付物冻结", "F 上游拦截风险"]
    # by_prefix 由 checks 声明动态派生，不再硬编码 "ABCDE"。
    # 票 #109 独立审计发现：checks 声明了 F 但 by_prefix 只统计 A—E，
    # 上游若按 by_prefix 判读会漏掉 F 类 finding（判词「findings 不得被上游误读」同向缺陷）。
    check_prefixes = [c.split(" ")[0] for c in checks]
    report = {
        "tool": TOOL,
        "inputs": {
            "rules": {"path": str(rules), "sha256": sha256(rules)},
            "config": {"path": str(cfg_p), "sha256": sha256(cfg_p)},
            "probe_script": {"path": str(probe), "sha256": sha256(probe)},
            "scan_dir": str(scan) if scan else None,
            "files_scanned": scanned,
        },
        "checks": checks,
        "findings": findings,
        "summary": {"total": len(findings),
                    "by_prefix": {p: sum(1 for f in findings if f["code"].startswith(p))
                                  for p in check_prefixes}},
        "non_blocking": True,
        "strict": a.strict,
        "verdict": "PASS" if not findings else "WARN_NON_BLOCKING",
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    print(f"[{TOOL}] {report['verdict']} findings={len(findings)} "
          f"scanned={scanned} non_blocking=True strict={a.strict}")
    for f in findings:
        print(f"  [warning] {f['code']}: {f['detail']}")
    if a.strict and findings:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
