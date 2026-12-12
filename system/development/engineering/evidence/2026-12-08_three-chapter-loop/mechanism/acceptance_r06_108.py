#!/usr/bin/env python3
"""票 #108 边界验收（本席独占，只读，不改任何生产文件）。

按 GPT #108 裁定逐条验收：
  ② 三处精确勘误   —— 恰好 3 处、原 R05 快照零改动、机检全绿
  A′ 有条件认可     —— 非阻断（默认 rc=0 / non_blocking=True / 未接入派工阻断链）、
                       负测试覆盖 L55/L27/L69、正样本 rc=0、缺参 rc=3、只读零副作用
  B′ 认可           —— 项目层配置词族、假阳性回归（P3 只报担子相关，排除词生效）
  C′ 认可           —— 模板含「锚点精确到行号必填」「派工前回核」「并存状态／记录服从正文」

退出码：0=全部通过，2=有 FAIL。输出 JSON 到 stdout，并写
mechanism/R06_108_验收报告.json。
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

LOOP = Path(__file__).resolve().parents[1]           # 2026-12-08_three-chapter-loop
ROOT = LOOP.parents[4]                               # 仓库根 gpt-novel
R05 = LOOP / "rounds/R05"
ERRATA = LOOP / "rounds/R05-errata"
CFG = LOOP / "mechanism/factual_continuity_config.json"
PROBE = ROOT / "system/scripts/check_factual_continuity.py"
TEMPLATE = ROOT / "system/templates/character-state-change.md"
EXPECTED_R05_SHA = {
    "chapter-01.md": "e83fdd817f7fa82fcba6e6dc377e4465c7e78924c2461a2ce1897186f569ef0a",
    "chapter-02.md": "b263284ca521514ec6e9dcfc5920c1c97ce0440ca97572c83dfb95769adab047",
    "chapter-03.md": "12ba1e79cf43426c905998be2d5b76303e9ef0ec1062f9c4495e31c8962ad66c",
}

results = []


def check(name, ok, detail=""):
    results.append({"check": name, "pass": bool(ok), "detail": str(detail)})
    return bool(ok)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def probe(extra=None, out="/tmp/r06_108_probe.json"):
    cmd = [sys.executable, str(PROBE), "--chapters-dir", str(R05),
           "--config", str(CFG), "--out", out] + (extra or [])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr, out


def main():
    # ---------- ② 三处精确勘误 ----------
    shas_before = {f: sha(R05 / f) for f in EXPECTED_R05_SHA}
    check("原 R05 三章 SHA 与 RESULT.md §三 记录一致",
          shas_before == EXPECTED_R05_SHA, shas_before)

    total_changed = 0
    per_chapter = {}
    for f in EXPECTED_R05_SHA:
        a = (R05 / f).read_text(encoding="utf-8").splitlines()
        b = (ERRATA / f).read_text(encoding="utf-8").splitlines()
        d = list(subprocess.run(
            ["diff", str(R05 / f), str(ERRATA / f)],
            capture_output=True, text=True).stdout.splitlines())
        minus = sum(1 for l in d if l.startswith("<"))
        plus = sum(1 for l in d if l.startswith(">"))
        per_chapter[f] = {"minus": minus, "plus": plus, "equal_lines": len(a) == len(b)}
        total_changed += minus
    check("勘误 diff 恰好 3 处（3 删 3 加）",
          total_changed == 3 and all(v["minus"] == v["plus"] for v in per_chapter.values())
          and per_chapter["chapter-01.md"]["minus"] == 0
          and per_chapter["chapter-02.md"]["minus"] == 1
          and per_chapter["chapter-03.md"]["minus"] == 2,
          per_chapter)
    check("ch01 勘误版与 R05 逐字节一致", sha(ERRATA / "chapter-01.md") == EXPECTED_R05_SHA["chapter-01.md"])
    check("三章行数未变（未重写章节）", all(v["equal_lines"] for v in per_chapter.values()), per_chapter)

    # 机检
    machine = {}
    for f in EXPECTED_R05_SHA:
        t = (ERRATA / f).read_text(encoding="utf-8")
        banned = [w for w in ["账", "名单", "铜钱", "挑担", "戏台", "缎衫", "算盘"] if w in t]
        eng = re.findall(r"[A-Za-z]{2,}", t)
        lines = [l.strip() for l in t.splitlines() if l.strip()]
        machine[f] = {"banned": banned, "english": eng[:3], "dup": len(lines) - len(set(lines))}
    check("勘误版机检：零禁词／零英文／零重复行",
          all(not v["banned"] and not v["english"] and v["dup"] == 0 for v in machine.values()),
          machine)

    # ---------- A′ 非阻断 ----------
    rc0, out0, rep = probe()
    d0 = json.loads(Path(rep).read_text(encoding="utf-8"))
    check("探针默认 rc=0（命中 8 条仍非阻断）", rc0 == 0, f"rc={rc0}")
    check("报告标 non_blocking=True 且 strict 未启用",
          d0.get("non_blocking") is True and not d0.get("strict"),
          {"non_blocking": d0.get("non_blocking"), "strict": d0.get("strict")})
    findings = d0.get("findings", [])
    anchors = {(f["chapter"], f["line"], f["probe"]) for f in findings}
    check("负测试覆盖 #108 点名的 L55/L27/L69 定位",
          (2, 55, "P1") in anchors and (3, 27, "P2") in anchors and (3, 69, "P4") in anchors,
          sorted(anchors))
    check("五类探针全覆盖（P1—P5 各至少 1 条）",
          len({f["probe"] for f in findings}) == 5,
          {p: sum(1 for f in findings if f["probe"] == p) for p in "P1 P2 P3 P4 P5".split()})
    check("命中一律 severity=candidate（不自动判罚）",
          all(f.get("severity") == "candidate" for f in findings))

    shas_after = {f: sha(R05 / f) for f in EXPECTED_R05_SHA}
    check("探针只读零副作用（运行前后三章 SHA 不变）", shas_before == shas_after)

    rc3, out3, _ = probe(extra=["--chapters-dir", "/nonexistent", "--config", "/nonexistent"])
    check("缺参／文件不存在 rc=2 或 3（失败退出路径存在）", rc3 in (2, 3), f"rc={rc3} out={out3[-160:]}")

    # 未接入派工阻断链：只扫「生产脚本目录」；evidence 留档件、test_/acceptance
    # 验收件与探针自身均不属派工链（该边界由规则文档 §3/§4.1 的流程纪律约束）。
    prod_dirs = [ROOT / "system/review", ROOT / "system/scripts",
                 ROOT / "system/skills", ROOT / ".collab", ROOT / "system"]
    callers, seen = [], set()
    for d in prod_dirs:
        if not d.is_dir():
            continue
        it = d.glob("*.sh") if d == ROOT / "system" else d.rglob("*")
        for p in it:
            if p.suffix not in (".py", ".sh") or not p.is_file() or p in seen:
                continue
            seen.add(p)
            n = p.name
            if n == "check_factual_continuity.py" or n.startswith("test_") or "acceptance" in n:
                continue
            try:
                if "check_factual_continuity" in p.read_text(encoding="utf-8", errors="ignore"):
                    callers.append(str(p.relative_to(ROOT)))
            except OSError:
                pass
    check("A′ 未接入任何派工阻断链（#108 严禁变相硬闸）", not callers, callers)

    # ---------- B′ 项目层配置与假阳性 ----------
    cfg = json.loads(CFG.read_text(encoding="utf-8"))
    check("B′ 词族／排除词由项目层配置提供（脚本零专名）",
          "banned_compounds" in cfg and "root_tokens" in cfg and "root_exclude_words" in cfg,
          {"banned_compounds": cfg.get("banned_compounds"), "root_tokens": cfg.get("root_tokens")})
    p3 = [f for f in findings if f["probe"] == "P3"]
    check("B′ 假阳性受控：P3 恰好 3 条且全为担子相关行",
          len(p3) == 3 and sorted(f["line"] for f in p3) == [11, 13, 23],
          [(f["chapter"], f["line"]) for f in p3])
    check("配置附 SHA-256 便于追责", "config_sha256" in d0 and len(d0["config_sha256"]) == 64)

    # ---------- C′ 模板规则 ----------
    tpl = TEMPLATE.read_text(encoding="utf-8")
    for label, token in [
        ("C′ 回核律已入模板", "回核律"),
        ("C′ 锚点精确到行号必填", "章号＋行号，必填"),
        ("C′ 派工前回核字段", "派工前回核"),
        ("C′ 并存状态不得压成单一标签", "不得把复杂状态压成单一标签"),
        ("C′ 记录服从正文", "记录服从正文，不是正文服从记录"),
        ("C′ 不重开 R03 READY", "不重开 R03 READY"),
    ]:
        check(label, token in tpl)

    # ---------- 汇总 ----------
    passed = sum(1 for r in results if r["pass"])
    payload = {"verdict": "PASS" if passed == len(results) else "FAIL",
               "passed": passed, "total": len(results),
               "checks": results,
               "scope": "R05 原快照／R05-errata 勘误版／P1—P5 探针／character-state-change 模板",
               "note": "只读验收；未改任何生产脚本／正文／状态文件"}
    out_path = LOOP / "mechanism/R06_108_验收报告.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["verdict"] == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
