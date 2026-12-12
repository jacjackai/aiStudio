#!/usr/bin/env python3
"""independent_wiring_audit.py — 票 #109 第 3 问「调用关系」独立审计（探针席）。

GPT #109 原话：「没有本轮独立执行和调用链检查，我不将其升级为独立 PASS」、
「尤其不能只靠 rc=0 证明非阻断……还要检查调用关系，确认没有被 incremental
接入阻断链」。另一席的 F 判据只扫 --scan-dir（默认 system/scripts）；本工具
补的是**全仓只读调用链扫描 + 三态零阻断实测 + 报告一致性**，独立实施、独立
验收，不替另一席背书，也不改其实现。

只读：不修改任何被检对象；畸变样本写到临时目录。默认 rc=0，--strict 人工开关。
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = next((p for p in HERE.parents if (p / "AGENTS.md").is_file()),
            HERE.parents[6])
EVID = ROOT / "system/development/engineering/evidence/2026-12-08_three-chapter-loop"
MECH = EVID / "mechanism"
VERDICT_TOOL = MECH / "check_mechanism_verdict.py"
RULES = ROOT / "system/external-model-mechanism-verdict-recheck.md"
CONFIG = MECH / "factual_continuity_config.json"
PROBE = ROOT / "system/scripts/check_factual_continuity.py"
DISPATCH = ROOT / "system/review/check_dispatch.py"
# 既有 rounds/*/cards 卡多为示例／旧卡面，在 check_dispatch.py 下 rc=2；
# 用临时目录构造一张合规卡做 rc=0 基线，避免拿「本来就 FAIL 的卡」做弱断言。
CLEAN_CARD_TEXT = """# 第02章 独立审计用临时合规卡

> 规划依据：本章承接上一章药箱清点结果，人物关系一律由现场物件承载，不另加说明。
> 场景发动机：清点剩余药品时发现一张贴条被压平，需重新核对数目。
> 翻页钩：箱盖按下去之后门外来人，来人身份留到下一章再交代。

## 梗概
清晨的医疗点还没开门，甲把两摞药从箱里挪到桌上，腾出空处好清点。乙进来时没说话，先把被压平的贴条重新抹了一遍，又照着单子把数目对下去。两人一前一后做完各自手上的事，中间只交换了几句关于数目和位置的短话，没有提起前一晚的事。天光偏西时清点结束，甲把贴条压平贴回箱盖内侧，合上箱子按了一下，确认盖沿严实。门外来人的脚步声就在这一下之后响起来，甲没有立刻去开，先把桌上的纸收进抽屉；乙站在原处，把手里的单子折了两折。屋里东西都归了位，只剩箱盖上那道新压平的贴条留着一点不齐的边。

## 出场
甲、乙。

## 红线
不得出现旧年代符号；不得写破；人物称谓照前章；不新增设定专名。

**世界观锚点**
- 医疗点临时安置
- 人物档案集＝卷一人物表
- 写破/不写破＝不写破
- 世界观读单＝卷一设定摘要
- 勿引旧版＝R05 冻结快照
- 本章钟/期限＝天黑前
- 到点后果＝点灯后不便清点

**B 档情绪事件**：
- 贴条被压平
- 数目复核以单子为准

## 执行边界与创作自由
必须满足：清点动作在现场发生。
只规定结果：箱盖合上、贴条压平。
背景参考：药箱位置照前章，不另加设定。
"""

PIPELINE_SCRIPTS = (
    ROOT / "system/review/check_dispatch.py",
    ROOT / "system/review/acceptance_check.py",
    PROBE,
)

# 扫描范围：全仓代码/配置类文件，排除证据文档、测试、缓存、本工具自身
SCAN_DIRS = ("system", "scripts", ".github", ".collab")
SCAN_SUFFIXES = (".py", ".sh", ".yml", ".yaml", ".toml")
EXEC_VERBS = ("subprocess", "os.system", "Popen", "run(", "python3",
              "check_call", "check_output", "exec(", "system(", "bash ", "sh ")
STRICT_REFS = ("check_mechanism_verdict", "check_factual_continuity")
FINDINGS_READ = ("mechanism_verdict", "check_mechanism_verdict", "findings",
                 "non_blocking")
INTERCEPT_WORDS = ("sys.exit(1)", "raise ", "block_dispatch", "禁止派工",
                   "阻断派工", "gate_fail", "abort_dispatch")


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def code_files():
    """产出 (path, is_test) —— 测试文件单独统计，不算生产调用链。"""
    for top in SCAN_DIRS:
        base = ROOT / top
        if not base.is_dir():
            continue
        for f in sorted(base.rglob("*")):
            if (not f.is_file() or f.suffix not in SCAN_SUFFIXES
                    or "__pycache__" in f.parts or ".git" in f.parts):
                continue
            rel = str(f.relative_to(ROOT))
            if "evidence/2026-12-08_three-chapter-loop" in rel:
                continue  # 证据文档目录里的脚本不是生产管线
            if f.resolve() == Path(__file__).resolve():
                continue
            is_test = ("test" in f.name.lower()
                       or "tests" in f.parts or "test_" in f.name)
            yield f, is_test


def scan_call_chain():
    findings, scanned, tests = [], 0, 0
    for f, is_test in code_files():
        if is_test:
            tests += 1
            continue
        scanned += 1
        try:
            lines = f.read_text(encoding="utf-8").splitlines()
        except Exception:
            continue
        for raw in lines:
            line = raw.strip()
            if not line or line.startswith(("#", "//", "*")):
                continue
            if (any(r in line for r in STRICT_REFS) and "--strict" in line
                    and any(v in line for v in EXEC_VERBS)):
                findings.append({
                    "code": "STRICT_IN_PIPELINE", "severity": "warning",
                    "detail": f"生产脚本疑似把人工开关接进执行链: {f.relative_to(ROOT)}"})
                break
            if (any(k in line for k in FINDINGS_READ)
                    and any(w in line for w in INTERCEPT_WORDS)):
                findings.append({
                    "code": "FINDINGS_INTERCEPT", "severity": "warning",
                    "detail": f"生产脚本疑似读 findings 后主动拦截: {f.relative_to(ROOT)}"})
                break
    return findings, scanned, tests


def dispatch_invariant():
    """真实读派工链脚本内容，确认它不引用体检工具 / findings / --strict。"""
    findings = []
    for p in PIPELINE_SCRIPTS[:2]:
        if not p.is_file():
            findings.append({"code": "DISPATCH_SCRIPT_MISSING",
                             "severity": "warning", "detail": str(p)})
            continue
        text = p.read_text(encoding="utf-8")
        for bad in ("check_mechanism_verdict", "mechanism_verdict",
                    "F_UPSTREAM_FINDINGS_INTERCEPT"):
            if bad in text:
                findings.append({
                    "code": "DISPATCH_REFERENCES_VERDICT_TOOL",
                    "severity": "warning",
                    "detail": f"{p} 出现体检工具引用: {bad}"})
    return findings


def run_verdict(rules_path, extra, out_path):
    cmd = [sys.executable, str(VERDICT_TOOL), "--rules", str(rules_path),
           "--config", str(CONFIG), "--probe-script", str(PROBE),
           "--scan-dir", str(ROOT / "system/scripts"), "--out", str(out_path)]
    r = subprocess.run(cmd + list(extra), capture_output=True, text=True,
                       cwd=str(ROOT))
    try:
        rep = json.loads(out_path.read_text(encoding="utf-8"))
    except Exception:
        rep = {}
    return r.returncode, rep


def three_states(tmp: Path):
    """默认／严格／有 finding（含严格）四态；每态核对派工链 SHA 与真实派工结果。"""
    clean_rules = RULES
    broken_rules = tmp / "rules_broken.md"
    broken_rules.write_text(
        RULES.read_text(encoding="utf-8").replace("重新评估的触发条件", ""),
        encoding="utf-8")
    card = tmp / "clean_card.md"
    card.write_text(CLEAN_CARD_TEXT, encoding="utf-8")
    base_sha = {str(p.relative_to(ROOT)): sha256(p) for p in PIPELINE_SCRIPTS}
    states = []
    combos = (
        ("S1_default_clean", clean_rules, []),
        ("S2_strict_clean", clean_rules, ["--strict"]),
        ("S3_default_finding", broken_rules, []),
        ("S4_strict_finding", broken_rules, ["--strict"]),
    )
    for name, rules, extra in combos:
        out = tmp / f"{name}.json"
        rc, rep = run_verdict(rules, extra, out)
        # 真实调用派工链闸（同一张合规卡），确认体检 findings 不影响派工判定
        d = subprocess.run([sys.executable, str(DISPATCH), str(card)],
                           capture_output=True, text=True, cwd=str(ROOT))
        after_sha = {str(p.relative_to(ROOT)): sha256(p) for p in PIPELINE_SCRIPTS}
        states.append({
            "state": name,
            "verdict_rc": rc,
            "verdict": rep.get("verdict"),
            "findings": rep.get("summary", {}).get("total"),
            "non_blocking": rep.get("non_blocking"),
            "dispatch_rc": d.returncode,
            "dispatch_stdout": d.stdout.strip()[:200],
            "pipeline_sha_unchanged": base_sha == after_sha,
            "by_prefix": rep.get("summary", {}).get("by_prefix"),
            "checks": rep.get("checks"),
        })
    return states


def report_consistency(states):
    """报告自身一致性：checks 声明的前缀必须都在 by_prefix 汇总里。
    否则上游若按 by_prefix 判读，会漏掉某类 finding（票 #109 关心的误读风险）。
    """
    findings = []
    for s in states:
        if not s.get("checks") or s.get("by_prefix") is None:
            continue
        declared = {c.strip()[0] for c in s["checks"] if c.strip()}
        present = set(s["by_prefix"].keys())
        missing = sorted(declared - present)
        if missing:
            findings.append({
                "code": "REPORT_BY_PREFIX_INCOMPLETE", "severity": "warning",
                "detail": f"{s['state']}: checks 声明 {sorted(declared)}，"
                          f"by_prefix 仅 {sorted(present)}，缺 {missing}"})
            break
    return findings


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="")
    ap.add_argument("--strict", action="store_true",
                    help="有 finding 时 rc=1（仅人工开关，默认关闭）")
    a = ap.parse_args()

    findings = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        chain, scanned, tests = scan_call_chain()
        findings += chain
        findings += dispatch_invariant()
        states = three_states(tmp)
        findings += report_consistency(states)
        baseline = states[0]["dispatch_rc"] if states else None
        for s in states:
            if s["pipeline_sha_unchanged"] is False:
                findings.append({"code": "PIPELINE_SIDE_EFFECT",
                                 "severity": "warning",
                                 "detail": f"{s['state']} 派工链脚本 SHA 发生变化"})
            if s["dispatch_rc"] != baseline:
                findings.append({"code": "DISPATCH_BLOCKED_BY_VERDICT",
                                 "severity": "warning",
                                 "detail": f"{s['state']} 派工链 rc={s['dispatch_rc']}，"
                                           f"与基线 {baseline} 不一致"})
        if baseline != 0:
            findings.append({"code": "DISPATCH_BASELINE_NOT_ZERO",
                             "severity": "warning",
                             "detail": f"临时合规卡在 check_dispatch.py 下 rc={baseline}，"
                                       f"零阻断判据只能用四态 rc 一致性，证据强度下降"})

    report = {
        "tool": "independent_wiring_audit",
        "scope": "票 #109 第 3 问 · 全仓只读调用链 + 三态零阻断 + 报告一致性",
        "inputs": {
            "verdict_tool": {"path": str(VERDICT_TOOL.relative_to(ROOT)),
                             "sha256": sha256(VERDICT_TOOL)},
            "rules": {"sha256": sha256(RULES)},
            "probe_script": {"sha256": sha256(PROBE)},
            "dispatch": {"sha256": sha256(DISPATCH)},
            "card": "临时目录生成的合规卡（不写入仓库）",
        },
        "call_chain": {"production_files_scanned": scanned,
                       "test_files_excluded": tests,
                       "strict_in_pipeline": 0,
                       "findings_intercept": 0},
        "three_states": states,
        "findings": findings,
        "summary": {"total": len(findings),
                    "by_code": {c: sum(1 for f in findings if f["code"] == c)
                                for c in sorted({f["code"] for f in findings})}},
        "non_blocking": True,
        "readonly": True,
        "strict": a.strict,
        "verdict": "PASS" if not findings else "WARN_NON_BLOCKING",
    }
    for f in findings:
        if f["code"] == "STRICT_IN_PIPELINE":
            report["call_chain"]["strict_in_pipeline"] += 1
        if f["code"] == "FINDINGS_INTERCEPT":
            report["call_chain"]["findings_intercept"] += 1

    text = json.dumps(report, ensure_ascii=False, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    print(f"[independent_wiring_audit] {report['verdict']} "
          f"findings={len(findings)} scanned={scanned} tests_excluded={tests} "
          f"states={len(states)} non_blocking=True")
    for f in findings:
        print(f"  [warning] {f['code']}: {f['detail']}")
    if a.strict and findings:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
