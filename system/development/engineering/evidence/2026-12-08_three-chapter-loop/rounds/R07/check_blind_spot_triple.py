#!/usr/bin/env python3
"""check_blind_spot_triple.py — 盲区登记三要素只读核查（票 #109 第 2 问，探针席独立件）。

只检查「已知不覆盖清单」是否逐类具备三要素，不判断正文、不改配置、不接派工链。
默认 rc=0（有 finding 也 0）；--strict 仅人工开关、有 finding 时 rc=1。

用法：
  python3 check_blind_spot_triple.py [--registry REGISTRY.md]
      [--rules RULES.md] [--out REPORT.json] [--strict]

退出码：0=核查完成（默认，有 finding 也 0）；1=--strict 且有 finding；
        3=输入文件缺失／不可读。
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

TOOL = "check_blind_spot_triple"
HERE = Path(__file__).resolve().parent
# 向上找含 AGENTS.md 的仓库根，避免依赖目录层级硬编码
ROOT = next((p for p in HERE.parents if (p / "AGENTS.md").is_file()),
            HERE.parents[6])
DEFAULT_REGISTRY = HERE / "blind-spot-triple-registry.md"
DEFAULT_RULES = ROOT / "system" / "external-model-mechanism-verdict-recheck.md"

# 三要素按表格列核查（第 3/4/5 列），测的是「内容齐备」而不是字面符号，
# 避免把「写了①②③三个符号但列是空的」误判为合规。
TRIPLE_ANCHORS = ("当前不覆盖的范围", "暂不补探针的理由", "重新评估的触发条件")
GENERAL_ANCHORS = TRIPLE_ANCHORS
PLACEHOLDER_REASONS = ("暂未做", "以后再说", "待补", "暂无理由", "N/A")
TRIGGER_TAGS = ("§3.1", "(a)", "(b)", "(c)", "(d)")


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--registry", default=str(DEFAULT_REGISTRY))
    ap.add_argument("--rules", default=str(DEFAULT_RULES))
    ap.add_argument("--out", default="")
    ap.add_argument("--strict", action="store_true",
                    help="有 finding 时 rc=1（仅人工开关，默认关闭）")
    a = ap.parse_args()

    registry, rules = Path(a.registry), Path(a.rules)
    for p in (registry, rules):
        if not p.is_file():
            print(f"[{TOOL}] ERROR 输入文件不存在: {p}", file=sys.stderr)
            sys.exit(3)

    reg_text = registry.read_text(encoding="utf-8")
    rules_text = rules.read_text(encoding="utf-8")
    findings = []

    def add(code, detail):
        findings.append({"code": code, "severity": "warning", "detail": detail})

    # A 逐类三要素：表格数据行 "| 1 | 名称 | ①范围列 | ②理由列 | ③触发列 | 判定 |"
    # 按列切分核查，空列／占位理由／无触发条件都算「未形成风险治理」。
    rows = re.findall(r"^\|\s*(\d{1,2})\s*\|(.+)$", reg_text, re.M)
    if not rows:
        add("A_REGISTRY_TABLE_MISSING", "未解析到盲区逐类核查表")
    seen = set()
    for num, body in rows:
        n = int(num)
        if n in seen:
            continue
        seen.add(n)
        cells = [c.strip() for c in body.split("|")]
        # cells: [名称, 范围, 理由, 触发, 判定, 尾部空串]
        if len(cells) < 5 or any(not cells[i] for i in (1, 2, 3)):
            add("A_TRIPLE_MISSING",
                f"第 {n} 条的范围／理由／触发三列有空列或列数不足")
            continue
        reason, trigger = cells[2], cells[3]
        for bad in PLACEHOLDER_REASONS:
            if bad in reason:
                add("A_PLACEHOLDER_REASON",
                    f"第 {n} 条出现无理由占位词「{bad}」")
                break
        if not any(tag in trigger for tag in TRIGGER_TAGS):
            add("A_TRIGGER_NOT_CONCRETE",
                f"第 {n} 条触发条件未具体化（须含 §3.1 或 (a)—(d) 之一）")
    for n in range(1, 12):
        if n not in seen:
            add("A_ROW_MISSING", f"缺第 {n} 条盲区／实现边界登记")

    # B 通用层 §3.1 三要素定义仍在（不重复定义，只核引用未被删除）
    for anchor in GENERAL_ANCHORS:
        if anchor not in rules_text:
            add("B_GENERAL_ANCHOR_MISSING", f"通用层三要素锚点缺失: {anchor}")
    if "3.1 登记三要素" not in rules_text:
        add("B_GENERAL_SECTION_MISSING", "通用层 §3.1 登记三要素章节缺失")

    # C 非阻断契约：本工具自身不得被写成闸门
    if "非阻断" not in reg_text and "non_blocking" not in reg_text:
        add("C_NON_BLOCKING_NOT_DECLARED", "登记表未声明非阻断")

    report = {
        "tool": TOOL,
        "inputs": {
            "registry": {"path": str(registry), "sha256": sha256(registry)},
            "rules": {"path": str(rules), "sha256": sha256(rules)},
        },
        "checks": ["A 逐类三要素", "B 通用层锚点", "C 非阻断声明"],
        "rows_scanned": len(seen),
        "rows_expected": 11,
        "findings": findings,
        "summary": {"total": len(findings),
                    "by_prefix": {p: sum(1 for f in findings if f["code"].startswith(p))
                                  for p in "ABC"}},
        "non_blocking": True,
        "strict": a.strict,
        "readonly": True,
        "verdict": "PASS" if not findings else "WARN_NON_BLOCKING",
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    print(f"[{TOOL}] {report['verdict']} findings={len(findings)} "
          f"rows={len(seen)}/11 non_blocking=True strict={a.strict}")
    for f in findings:
        print(f"  [warning] {f['code']}: {f['detail']}")
    if a.strict and findings:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
