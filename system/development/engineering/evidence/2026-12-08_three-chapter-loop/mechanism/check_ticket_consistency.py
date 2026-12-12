#!/usr/bin/env python3
"""交付一致性前置校验（R05 复盘发现）。

用途：审阅票投递前，机器核对「票面三章全文」是否等于本地正文文件、
以及票面 unified diff 的 -/+ 行是否分别属于基线版与当前版。
语义判断不归机器，机器只做逐字节一致性与行归属核验。

用法：
  python3 check_ticket_consistency.py --ticket /tmp/issue105.md \
      --chapters-dir rounds/R05 --baseline-dir rounds/R04 [--json]

退出码：0=PASS，2=FAIL，3=参数/文件缺失。
"""
import argparse
import json
import re
import sys
from pathlib import Path

SECTION = "## R05 三章全文"
CH_HEAD = re.compile(r"^### 第0([123])章\s*$", re.M)
FENCE = "```"


def parse_chapter_blocks(text: str):
    """返回 {1: body, 2: body, 3: body}；取 '## R05 三章全文' 之后的代码块。"""
    if SECTION not in text:
        raise ValueError("票面缺少章节全文段标题 " + SECTION)
    tail = text.split(SECTION, 1)[1]
    heads = list(CH_HEAD.finditer(tail))
    if len(heads) != 3:
        raise ValueError(f"章节标题数应为 3，实得 {len(heads)}")
    out = {}
    for idx, h in enumerate(heads):
        start = h.end()
        end = heads[idx + 1].start() if idx + 1 < len(heads) else len(tail)
        seg = tail[start:end]
        m = re.search(r"^```\s*\n(.*?)\n^```\s*$", seg, re.M | re.S)
        if not m:
            raise ValueError(f"第0{h.group(1)}章缺少完整代码块围栏")
        out[int(h.group(1))] = m.group(1).rstrip()
    return out


def parse_diff(text: str):
    m = re.search(r"```diff\n(.*?)\n```", text, re.S)
    if not m:
        raise ValueError("票面缺少 ```diff 代码块")
    minus = [l[1:] for l in m.group(1).splitlines() if l.startswith("-") and not l.startswith("---")]
    plus = [l[1:] for l in m.group(1).splitlines() if l.startswith("+") and not l.startswith("+++")]
    return minus, plus


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticket", required=True)
    ap.add_argument("--chapters-dir", required=True)
    ap.add_argument("--baseline-dir", required=True)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    ticket = Path(a.ticket)
    cur = Path(a.chapters_dir)
    base = Path(a.baseline_dir)
    if not (ticket.is_file() and cur.is_dir() and base.is_dir()):
        print(json.dumps({"verdict": "ERROR", "reason": "参数路径不存在"}, ensure_ascii=False) if a.json else "ERROR 参数路径不存在")
        return 3

    problems, checks = [], []
    text = ticket.read_text(encoding="utf-8")
    try:
        blocks = parse_chapter_blocks(text)
    except ValueError as e:
        print(json.dumps({"verdict": "FAIL", "reason": str(e)}, ensure_ascii=False) if a.json else "FAIL " + str(e))
        return 2

    for n in (1, 2, 3):
        f = cur / f"chapter-0{n}.md"
        local = f.read_text(encoding="utf-8").rstrip()
        ok = blocks[n] == local
        checks.append({"check": f"chapter-0{n} 全文逐字节一致", "pass": ok,
                       "ticket_chars": len(blocks[n]), "local_chars": len(local)})
        if not ok:
            # 给出首个差异行，便于定位
            bl, ll = blocks[n].splitlines(), local.splitlines()
            for i in range(max(len(bl), len(ll))):
                x = bl[i] if i < len(bl) else "<EOF>"
                y = ll[i] if i < len(ll) else "<EOF>"
                if x != y:
                    checks[-1]["first_diff_line"] = i + 1
                    checks[-1]["ticket_line"] = x[:120]
                    checks[-1]["local_line"] = y[:120]
                    break
            problems.append(f"第0{n}章票面全文与本地正文不一致")

    try:
        minus, plus = parse_diff(text)
    except ValueError as e:
        print(json.dumps({"verdict": "FAIL", "reason": str(e)}, ensure_ascii=False) if a.json else "FAIL " + str(e))
        return 2

    base_lines = set((base / "chapter-03.md").read_text(encoding="utf-8").splitlines())
    cur_lines = set((cur / "chapter-03.md").read_text(encoding="utf-8").splitlines())
    bad_minus = [l for l in minus if l not in base_lines]
    bad_plus = [l for l in plus if l not in cur_lines]
    checks.append({"check": "diff 的 - 行全部属于基线版", "pass": not bad_minus, "count": len(minus), "bad": bad_minus[:3]})
    checks.append({"check": "diff 的 + 行全部属于当前版", "pass": not bad_plus, "count": len(plus), "bad": bad_plus[:3]})
    if bad_minus:
        problems.append(f"diff 的 {len(bad_minus)} 条 - 行不属于基线版")
    if bad_plus:
        problems.append(f"diff 的 {len(bad_plus)} 条 + 行不属于当前版")
    # 一致性硬条件：diff 的新行必须真的出现在票面全文里
    if "## R05 三章全文" in text:
        full = text.split(SECTION, 1)[1]
        missing_in_full = [l for l in plus if l.strip() and l not in full]
        checks.append({"check": "diff 的 + 行全部出现在票面全文段", "pass": not missing_in_full,
                       "count": len(plus), "missing": missing_in_full[:3]})
        if missing_in_full:
            problems.append("票面全文段未包含 diff 声明的新行（全文与 diff 不一致）")

    verdict = "PASS" if not problems else "FAIL"
    payload = {"verdict": verdict, "ticket": str(ticket), "checks": checks, "problems": problems}
    if a.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[{verdict}] {ticket}")
        for c in checks:
            print(f"  {'OK ' if c['pass'] else 'BAD'} {c['check']}")
        for p in problems:
            print("  - " + p)
    return 0 if verdict == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
