#!/usr/bin/env python3
"""CI 反空转检查：确保仓库里的测试/回归件都被 CI 真正调用。

## 为什么需要这个

「测试写了但没人跑」是极难在日常中发现的失效模式。2026-11-18 实测：
`test_review_record_gate.py` 在仓库里存在多时，但从未出现在任何 workflow 里，
等于一道闸门长期没有回归保护。

## 判定规则

扫描仓库内所有 `test_*.py` / `regression_*.py`，逐个检查是否被
`.github/workflows/*.yml` 中的某条 run 命令显式引用。

未被引用的一律失败，除非在 `EXEMPT` 里显式登记原因。

**豁免必须写明理由与去向**，不能只写"跳过"——否则这个检查本身会退化成走过场。

## 用法

    python3 system/scripts/check_ci_coverage.py            # 校验
    python3 system/scripts/check_ci_coverage.py --list     # 只列出统计

退出码：0 全部覆盖或已登记豁免；1 有未覆盖且未登记的测试件；3 环境不成立。
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path


def repo_root():
    """仓库根由 git 判定，不按本文件所在目录的深度反推。

    本件 2026-12-03 迁入 `system/scripts/`（issue #87）：原先的 `parent.parent` 会静默指到
    `system/`，于是 `.github/workflows` 判为「缺目录」→ rc=3，或更糟——扫错一片测试件。
    解析后断言根上确有仓库根独有的标记，实际路径随结果一起打印，便于落地侧复验。
    """
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit("[FATAL] git rev-parse --show-toplevel 跑不了——不在 git 仓库内？")
    root = Path(out.stdout.strip())
    missing = [m for m in ("AGENTS.md", ".github/workflows") if not (root / m).exists()]
    if missing:
        raise SystemExit(f"[FATAL] 解析到的仓库根 {root} 缺标记：{', '.join(missing)}")
    return root


ROOT = repo_root()

# 已退役 / 不适用 CI 的测试件：必须写明原因与替代物
#
# 2026-11-20 SYS-1.0 阶段 4：原有一条针对 test_card.py 的豁免，说明写的是
# 「该测试件随主体一同失效，不应纳入 CI」，与事实不符，已删除。现状：
#   - test_card.py 现为「兼容入口」，不是卡面检查器：正文只有
#     runpy.run_path(test_spine_contract.py)，转调新版契约测试；
#     docstring 明写 "This is not a card checker."
#   - 它已被 .github/workflows/novel-skill-contracts.yml 的
#     「Run spine compatibility entry tests」步骤实际执行；
#   - 因此 is_referenced() 判为已覆盖，根本走不到 EXEMPT 分支——
#     那条豁免早已是死条目（既不生效、又会误导人以为它「不该进 CI」）。
#    删除后本检查器的判定结果不变：仍 7/7 被 CI 调用。
# 真正的卡面闸是 system/review/check_dispatch.py，
# 其回归在 test_dispatch_checks.py。日后确需豁免，在此登记原因与替代物。
EXEMPT = {}

PATTERNS = ("test_*.py", "regression_*.py")
SKIP_DIRS = {".git", "legacy", "__pycache__", "node_modules", ".venv", "venv"}


def find_tests():
    found = []
    for pat in PATTERNS:
        for p in ROOT.rglob(pat):
            if any(part in SKIP_DIRS for part in p.parts):
                continue
            found.append(p.relative_to(ROOT).as_posix())
    return sorted(set(found))


def workflow_text():
    wf_dir = ROOT / ".github" / "workflows"
    if not wf_dir.is_dir():
        return None, []
    files = sorted(wf_dir.glob("*.yml")) + sorted(wf_dir.glob("*.yaml"))
    if not files:
        return "", []
    return "\n".join(f.read_text(encoding="utf-8") for f in files), [f.name for f in files]


def run_blocks(text):
    """只取 workflow 里 `run:` 步骤的可执行内容。

    必须排除 `assert "xxx.py" in ...` 这类字符串断言——文件名出现在断言里
    不等于被调用。严格抓取 run: | 或 run: 之后的命令体。
    """
    blocks = []
    for m in re.finditer(r"^\s*run:\s*(\||>)?\s*$", text, re.M):
        start = m.end()
        nxt = re.search(r"^\s*-\s+name:", text[start:], re.M)
        blocks.append(text[start: start + (nxt.start() if nxt else len(text))])
    for m in re.finditer(r"^\s*run:\s*([^|>\n].*)$", text, re.M):
        blocks.append(m.group(1))
    return "\n".join(blocks)


def is_referenced(rel_path, text):
    """只认 run 步骤里真正执行的引用。

    要排除两类假阳性：
      1) `assert "xxx.py" in ...` —— 字符串断言，不是调用
      2) 内联 heredoc 脚本（python3 - <<'PY' ... PY）内部的断言
    因此逐行扫描，跳过断言行与 heredoc 内部。
    """
    body = run_blocks(text)
    if not body.strip():
        return False
    name = Path(rel_path).name
    pat = re.compile(r"(?<![\w./-])(" + re.escape(name) + r"|" + re.escape(rel_path) + r")(?![\w.-])")

    in_heredoc = False
    for line in body.splitlines():
        s = line.strip()
        # heredoc 起止
        if re.search(r"<<-?\s*['\"]?\w+['\"]?\s*$", s):
            in_heredoc = True
            continue
        if in_heredoc:
            if s in ("PY", "EOF", "PYEOF", "EOT") or s.endswith(("\nPY",)):
                in_heredoc = False
            continue
        # 跳过断言行与注释
        if s.startswith(("assert ", "#")) or " assert " in s:
            continue
        if pat.search(line):
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="只列出统计")
    args = ap.parse_args()

    tests = find_tests()
    print(f"仓库根：{ROOT}")
    if not tests:
        print("[FATAL] 未在仓库中找到任何 test_*.py / regression_*.py", file=sys.stderr)
        return 3

    text, wf_names = workflow_text()
    if text is None:
        print("[FATAL] 缺少 .github/workflows/ 目录——无法确认测试是否被调用", file=sys.stderr)
        return 3

    covered, exempted, missing = [], [], []
    for rel in tests:
        if is_referenced(rel, text):
            covered.append(rel)
        elif rel in EXEMPT:
            exempted.append((rel, EXEMPT[rel]))
        else:
            missing.append(rel)

    if args.list:
        print(f"测试件总数: {len(tests)}")
        print(f"CI 已调用: {len(covered)}")
        print(f"已登记豁免: {len(exempted)}")
        print(f"未覆盖: {len(missing)}")
        return 0 if not missing else 1

    print(f"workflow: {', '.join(wf_names) or '(空)'}")
    print(f"测试件 {len(tests)} 个：CI 调用 {len(covered)}，豁免 {len(exempted)}，未覆盖 {len(missing)}\n")

    for rel in covered:
        print(f"  [OK]      {rel}")
    for rel, why in exempted:
        print(f"  [EXEMPT]  {rel}")
        print(f"            {why}")
    for rel in missing:
        print(f"  [MISSING] {rel}")

    # 过期豁免提醒：豁免项若已不存在，应清理
    stale = [r for r in EXEMPT if r not in tests]
    if stale:
        print("\n[WARN] 以下豁免登记的测试件已不存在，请清理 EXEMPT：")
        for r in stale:
            print(f"  - {r}")

    if missing:
        print("\n[FAIL] 有测试件存在但从未被 CI 调用。二选一：")
        print("  1) 加入 .github/workflows/ 的某个 run 步骤；")
        print("  2) 在 EXEMPT 里登记原因与替代物（不得只写「跳过」）。")
        for rel in missing:
            print(f"     - {rel}")
        return 1

    print("\n[PASS] 所有测试件均已接入 CI 或已登记豁免")
    return 0


if __name__ == "__main__":
    sys.exit(main())
