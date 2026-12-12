#!/usr/bin/env python3
"""同源证据包前置闸（R06 新增，只读）。

背景：R05 首投第二模型时，材料只含「评分卡＋设定摘要＋三章正文」，缺章节卡／
人物状态变化记录／规划闭环证据／下一章卡；且落在最低档位、思考模式未核。
同一张评分卡 ≠ 同一测量条件，83 与 90 因此不可横比。票 #107 裁定要求
「补齐同源证据包后盲测重跑」。本闸把这段纪律固化成投递前的只读检查。

检查项：
  A 清单完整性：配置给的必需节关键词全部命中；
  B 独立性：包内不得出现既有分数／判词／外部意见（正则由项目层配置）；
  C 三章全文与本地正文逐字节一致，输出 SHA-256 表；
  D 两道准备留痕：观察到的全部档位、最终档位（须为最高）、思考是否开及
    核对证据、会话是否隔离（preflight JSON，必填）；
  E 附 packet / config / chapters SHA，供判官与后续复核。

语义判断不归机器。退出码：0=PASS；2=FAIL；3=参数/文件缺失。
用法：
  python3 check_evidence_packet.py --packet PACKET.md --chapters-dir DIR \
      --config CFG.json --preflight PREFLIGHT.json [--out REPORT.json]
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

TOOL = "check_evidence_packet"


def sha256(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def die(code, msg):
    print(f"[{TOOL}] {msg}", file=sys.stderr)
    sys.exit(code)


def load_json(path, label):
    p = Path(path)
    if not p.is_file():
        die(3, f"{label}不存在: {p}")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        die(3, f"{label}解析失败: {e}")


def parse_chapter_blocks(text, head_regex):
    """返回 {章号: 代码块正文}；标题必须恰好 3 个且顺序为 1/2/3。"""
    try:
        h = re.compile(head_regex, re.M)
    except re.error as e:
        die(3, f"章节标题正则非法: {e}")
    heads = list(h.finditer(text))
    if len(heads) != 3:
        raise ValueError(f"待审章节标题数应为 3，实得 {len(heads)}")
    out = {}
    for i, m in enumerate(heads):
        st = m.end()
        en = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        seg = text[st:en]
        mm = re.search(r"^```\s*\n(.*?)\n^```\s*$", seg, re.M | re.S)
        if not mm:
            raise ValueError(f"第{m.group(1)}章缺少完整 ``` 代码块")
        out[int(m.group(1))] = mm.group(1).rstrip("\n")
    return out


PREFLIGHT_FIELDS = {
    "observed_tiers": list,
    "selected_tier": str,
    "selected_tier_is_highest": bool,
    "thinking_enabled": bool,
    "thinking_evidence": str,
    "isolated_session": bool,
    "session_evidence": str,
}


def check_preflight(pf):
    problems = []
    if not isinstance(pf, dict):
        return ["preflight 顶层必须是对象"]
    for k, typ in PREFLIGHT_FIELDS.items():
        if k not in pf:
            problems.append(f"preflight 缺字段 {k}")
            continue
        if not isinstance(pf[k], typ) or (typ is bool and not isinstance(pf[k], bool)):
            problems.append(f"preflight 字段 {k} 类型应为 {typ.__name__}")
    if not problems:
        if not pf["observed_tiers"]:
            problems.append("observed_tiers 不得为空（须记录页面上看到的全部档位）")
        if not pf["selected_tier"].strip():
            problems.append("selected_tier 不得为空")
        if not pf["selected_tier_is_highest"]:
            problems.append("selected_tier_is_highest 不为 true：本轮未取最高可用档")
        if not pf["thinking_enabled"]:
            problems.append("thinking_enabled 不为 true：思考模式未开或未核对")
        if not pf["thinking_evidence"].strip():
            problems.append("thinking_evidence 不得为空（须给页面核对证据）")
        if not pf["isolated_session"]:
            problems.append("isolated_session 不为 true：未隔离既有判词历史")
        if not pf["session_evidence"].strip():
            problems.append("session_evidence 不得为空")
    return problems


def main():
    ap = argparse.ArgumentParser(description="同源证据包前置闸（只读）")
    ap.add_argument("--packet", required=True)
    ap.add_argument("--chapters-dir", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--preflight", required=True)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    packet_path = Path(a.packet)
    if not packet_path.is_file():
        die(3, f"证据包不存在: {packet_path}")
    cfg = load_json(a.config, "配置")
    pf = load_json(a.preflight, "preflight")
    text = packet_path.read_text(encoding="utf-8")

    problems = []
    checks = {}

    # A 清单完整性
    required = cfg.get("required_sections") or []
    missing = [s for s in required if s not in text]
    checks["A_required_sections"] = {
        "required": required, "missing": missing, "ok": not missing}
    if missing:
        problems.append(f"A 清单缺节: {missing}")

    # B 独立性
    forbidden = cfg.get("forbidden_patterns") or []
    leaks = []
    for pat in forbidden:
        try:
            m = re.search(pat, text)
        except re.error:
            problems.append(f"B 正则非法: {pat}")
            continue
        if m:
            leaks.append({"pattern": pat, "match": m.group(0)[:60]})
    checks["B_independence"] = {"patterns": forbidden, "leaks": leaks, "ok": not leaks}
    if leaks:
        problems.append(f"B 独立性泄漏: {leaks}")

    # C 三章全文与本地正文逐字节一致
    chapter_files = cfg.get("chapter_files") or {}
    head_regex = cfg.get("chapter_section_regex") or \
        r"^### 第0([123])章（待审正文）\s*$"
    try:
        blocks = parse_chapter_blocks(text, head_regex)
    except ValueError as e:
        problems.append(f"C 解析失败: {e}")
        blocks = {}
    shas = {}
    for n in (1, 2, 3):
        name = chapter_files.get(str(n)) or f"chapter-0{n}.md"
        p = Path(a.chapters_dir) / name
        if not p.is_file():
            problems.append(f"C 本地章节缺失: {p}")
            continue
        local = p.read_text(encoding="utf-8").rstrip("\n")
        pack = blocks.get(n)
        shas[str(n)] = {"file": name, "packet_sha256": sha256(pack) if pack is not None else None,
                        "local_sha256": sha256(local),
                        "identical": pack is not None and pack == local}
        if pack is None:
            problems.append(f"C 包内缺第{n:02d}章全文")
        elif pack != local:
            problems.append(f"C 第{n:02d}章全文与本地逐字节不一致")
    checks["C_chapter_identity"] = {"chapters": shas,
                                    "ok": all(v["identical"] for v in shas.values())
                                    and len(shas) == 3}

    # D 两道准备留痕
    pf_problems = check_preflight(pf)
    checks["D_preflight"] = {"ok": not pf_problems, "problems": pf_problems}
    problems += [f"D {p}" for p in pf_problems]

    report = {
        "tool": TOOL,
        "packet": str(packet_path),
        "packet_sha256": sha256(text),
        "config": str(a.config),
        "config_sha256": sha256(Path(a.config).read_text(encoding="utf-8")),
        "preflight": str(a.preflight),
        "checks": checks,
        "problems": problems,
        "verdict": "PASS" if not problems else "FAIL",
        "read_only": True,
    }
    out = json.dumps(report, ensure_ascii=False, indent=2)
    if a.out:
        Path(a.out).write_text(out + "\n", encoding="utf-8")
    print(f"[{TOOL}] {report['verdict']} " +
          " ".join(f"{k}={'OK' if v.get('ok') else 'BAD'}" for k, v in checks.items()))
    for p in problems:
        print(f"  - {p}")
    sys.exit(0 if not problems else 2)


if __name__ == "__main__":
    main()
