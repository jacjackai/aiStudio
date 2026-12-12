#!/usr/bin/env python3
"""交付一致性前置闸（通用层 · 评审/工程侧）。

投递前回答一个问题：**送出去的是不是当前正文，以及与之对应的 diff？**
只做逐字节一致性与行归属核验；语义判断不归本闸。只读、无副作用、不改任何文件。

与送达确认的关系（GPT #106 裁定）：本闸＝投递前「内容完整性闸」；
`knock_and_verify.sh` 等＝投递后「传输／送达确认」。**串联而非合并**：
本闸 PASS 才允许投递，投递后再由送达工具确认；两者职责不得互相替代。

用法示例：
  python3 system/review/check_ticket_consistency.py \
      --ticket /tmp/issueXXX.md \
      --chapters-dir <当前版章节目录> --baseline-dir <基线版章节目录> \
      [--section '^##\\s+.*全文\\s*$'] \
      [--chapter-head-regex '^###\\s*第?0*(\\d+)章\\s*$'] \
      [--chapter-file-template 'chapter-{n:02d}.md'] [--json]

退出码：0=PASS，2=FAIL（内容不一致/结构错误），3=参数或文件缺失。
"""
import argparse
import json
import re
import sys
from pathlib import Path

FENCE = "```"


def find_section(text: str, section_re: str):
    pat = re.compile(section_re, re.M)
    m = pat.search(text)
    if not m:
        raise ValueError(f"票面缺少全文段标题（正则 {section_re!r}）")
    return text[m.end():]


def parse_chapter_blocks(text: str, head_re: str):
    pat = re.compile(head_re, re.M)
    heads = list(pat.finditer(text))
    if len(heads) != 3:
        raise ValueError(f"全文段章节标题数应为 3，实得 {len(heads)}")
    out = {}
    for idx, h in enumerate(heads):
        end = heads[idx + 1].start() if idx + 1 < len(heads) else len(text)
        seg = text[h.end():end]
        m = re.search(r"^```\s*\n(.*?)\n^```\s*$", seg, re.M | re.S)
        if not m:
            raise ValueError(f"第 {h.group(1)} 章缺少完整代码块围栏")
        out[int(h.group(1))] = m.group(1).rstrip()
    return out


def parse_diff(text: str):
    m = re.search(r"```diff\n(.*?)\n```", text, re.S)
    if not m:
        raise ValueError("票面缺少 ```diff 代码块")
    minus = [l[1:] for l in m.group(1).splitlines()
             if l.startswith("-") and not l.startswith("---")]
    plus = [l[1:] for l in m.group(1).splitlines()
            if l.startswith("+") and not l.startswith("+++")]
    return minus, plus


def build_checks(ticket_text: str, cur: Path, base: Path, section_re: str,
                 head_re: str, file_tpl: str):
    problems, checks = [], []
    try:
        tail = find_section(ticket_text, section_re)
        blocks = parse_chapter_blocks(tail, head_re)
    except ValueError as e:
        return ["FAIL", [{"check": "票面结构解析", "pass": False, "reason": str(e)}], [str(e)]]

    for n in sorted(blocks):
        f = cur / file_tpl.format(n=n)
        if not f.is_file():
            raise FileNotFoundError(str(f))
        local = f.read_text(encoding="utf-8").rstrip()
        ok = blocks[n] == local
        c = {"check": f"{f.name} 全文逐字节一致", "pass": ok,
             "ticket_chars": len(blocks[n]), "local_chars": len(local)}
        if not ok:
            bl, ll = blocks[n].splitlines(), local.splitlines()
            for i in range(max(len(bl), len(ll))):
                x = bl[i] if i < len(bl) else "<EOF>"
                y = ll[i] if i < len(ll) else "<EOF>"
                if x != y:
                    c.update(first_diff_line=i + 1, ticket_line=x[:120], local_line=y[:120])
                    break
            problems.append(f"{f.name} 票面全文与本地正文不一致")
        checks.append(c)

    try:
        minus, plus = parse_diff(ticket_text)
    except ValueError as e:
        checks.append({"check": "diff 代码块解析", "pass": False, "reason": str(e)})
        problems.append(str(e))
        return ["FAIL", checks, problems]

    baseline_file = base / file_tpl.format(n=3)
    current_file = cur / file_tpl.format(n=3)
    if not (baseline_file.is_file() and current_file.is_file()):
        raise FileNotFoundError(f"{baseline_file} 或 {current_file} 不存在")
    base_lines = set(baseline_file.read_text(encoding="utf-8").splitlines())
    cur_lines = set(current_file.read_text(encoding="utf-8").splitlines())

    bad_minus = [l for l in minus if l not in base_lines]
    bad_plus = [l for l in plus if l not in cur_lines]
    checks.append({"check": "diff 的 - 行全部属于基线版", "pass": not bad_minus,
                   "count": len(minus), "bad": bad_minus[:3]})
    checks.append({"check": "diff 的 + 行全部属于当前版", "pass": not bad_plus,
                   "count": len(plus), "bad": bad_plus[:3]})
    if bad_minus:
        problems.append(f"diff 的 {len(bad_minus)} 条 - 行不属于基线版")
    if bad_plus:
        problems.append(f"diff 的 {len(bad_plus)} 条 + 行不属于当前版")

    # 硬条件：diff 声明的新行必须真的出现在票面全文段，否则「全文与 diff 不同源」
    missing = [l for l in plus if l.strip() and l not in tail]
    checks.append({"check": "diff 的 + 行全部出现在票面全文段", "pass": not missing,
                   "count": len(plus), "missing": missing[:3]})
    if missing:
        problems.append("票面全文段未包含 diff 声明的新行（全文与 diff 不同源）")
    return ["PASS" if not problems else "FAIL", checks, problems]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticket", required=True)
    ap.add_argument("--chapters-dir", required=True)
    ap.add_argument("--baseline-dir", required=True)
    ap.add_argument("--section", default=r"^##\s+.*全文\s*$")
    ap.add_argument("--chapter-head-regex", default=r"^###\s*第?0*(\d+)章\s*$")
    ap.add_argument("--chapter-file-template", default="chapter-{n:02d}.md")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    ticket, cur, base = Path(a.ticket), Path(a.chapters_dir), Path(a.baseline_dir)
    if not (ticket.is_file() and cur.is_dir() and base.is_dir()):
        payload = {"verdict": "ERROR", "reason": "参数路径不存在"}
        print(json.dumps(payload, ensure_ascii=False) if a.json else "ERROR 参数路径不存在")
        return 3

    text = ticket.read_text(encoding="utf-8")
    try:
        verdict, checks, problems = build_checks(
            text, cur, base, a.section, a.chapter_head_regex, a.chapter_file_template)
    except (FileNotFoundError, ValueError) as e:
        payload = {"verdict": "ERROR", "reason": str(e)}
        print(json.dumps(payload, ensure_ascii=False) if a.json else "ERROR " + str(e))
        return 3

    payload = {"verdict": verdict, "ticket": str(ticket), "checks": checks,
               "problems": problems, "side_effects": "none (read-only)"}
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
