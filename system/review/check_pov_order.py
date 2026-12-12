#!/usr/bin/env python3
"""POV 命名时序定位：叙述首现是否早于自报／被介绍。

窄口径（只报可证的一种）：
  名字第一次出现是**叙述**、本行没有介绍线索，且后文存在明确介绍
  （「我叫X／我是X／叫我X／叫X／这是X」或「X，<身份词>」）→ 报。
  首次出现就在对话里（含他人叫名）＝叙述者已听到名字，不报。
  全篇没有明确介绍线索＝无法机判，不报。

这是定位器，不是判官：命中回原文看叙述者此刻是否真的已知该名。
角色名单由调用方传入，脚本不内置作品专名；POV 主角用 --pov 排除。

rc: 0=完成（默认只报告） 2=--strict 且有命中 3=参数或文件错误
"""
import argparse
import json
import pathlib
import re
import sys

QUOTE = re.compile(r"[“「『][^”」』]*[”」』]")
ROLE = (r"(?:老板|店主|司机|医生|工程师|维修|记录员|队长|领队|负责人|姑娘|"
        r"男人|女人|老人|少年|孩子|战士|会长|技术员|调度员|承包商|秤手|信使)")


def is_quoted(line, idx):
    return any(q.start() <= idx < q.end() for q in QUOTE.finditer(line))


def intro_patterns(name):
    n = re.escape(name)
    return [
        re.compile(r"(?:我叫|我是|叫我|大家都叫我|人称)\s*" + n),
        re.compile(r"(?:叫|名叫|叫做|这是|那是|这位是|那位是)\s*" + n),
        re.compile(n + r"\s*[（(，,、]\s*.{0,12}?" + ROLE),
        re.compile(r"[\u4e00-\u9fff]{1,8}的" + n),
    ]


def scan(path, names, pov, strict, prior=()):
    lines = pathlib.Path(path).read_text(encoding="utf-8").splitlines()
    rows, hits = [], []
    for name in names:
        if name in pov:
            continue
        if name in prior:
            # 此前章已介绍（--prior-introduced），本章叙述直用不属抢名
            continue
        first = None
        for no, line in enumerate(lines, 1):
            idx = line.find(name)
            if idx >= 0:
                first = (no, line, idx)
                break
        if first is None:
            continue
        no, line, idx = first
        quoted = is_quoted(line, idx)
        pats = intro_patterns(name)
        introduced_here = any(p.search(line) for p in pats)
        intro_line = None
        for later_no, later in enumerate(lines[no:], no + 1):
            if any(p.search(later) for p in pats):
                intro_line = later_no
                break
        flagged = (not quoted) and (not introduced_here) and intro_line is not None
        rows.append({"name": name, "line": no, "mode": "对话" if quoted else "叙述",
                     "intro_line": intro_line, "flagged": flagged,
                     "context": line.strip()[:80]})
        if flagged:
            hits.append(rows[-1])
    return rows, hits


def main():
    ap = argparse.ArgumentParser(description="POV 命名时序定位（首现早于介绍）")
    ap.add_argument("chapters", nargs="+")
    ap.add_argument("--names", required=True, help="逗号分隔的出场人名（不是文件路径）")
    ap.add_argument("--pov", default="", help="逗号分隔的 POV 主角名，跳过")
    ap.add_argument("--prior-introduced", default="", help="逗号分隔的此前章已介绍人名：本章叙述直用不 FLAG（2026-11-11 跨章误报修复）")
    ap.add_argument("--strict", action="store_true", help="有命中则 rc 2")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    names = [n.strip() for n in args.names.split(",") if n.strip()]
    prior = [w.strip() for w in (args.prior_introduced or "").split(",") if w.strip()]
    pov = {n.strip() for n in args.pov.split(",") if n.strip()}
    if not names:
        print("ERR --names 为空", file=sys.stderr)
        return 3
    # 误把文件路径喂给 --names 会静默返回「名单内无人物出现」的空心读数（2026-11-08 实测）
    paths = [n for n in names if "/" in n or "\\" in n or n.endswith((".md", ".txt"))]
    if paths:
        print(f"ERR --names 是逗号分隔的人名名单，不是文件路径：{', '.join(paths)}", file=sys.stderr)
        return 3

    results = {}
    total = 0
    for ch in args.chapters:
        if not pathlib.Path(ch).is_file():
            print(f"ERR 文件不存在: {ch}", file=sys.stderr)
            return 3
        rows, hits = scan(ch, names, pov, args.strict, prior=prior)
        total += len(hits)
        results[ch] = {"rows": rows, "hits": hits}

    if not any(r["rows"] for r in results.values()):
        print("WARN 名单内无任何人物在正文出现——空心读数：核对 --names 与本章出场人物；空心读数不算证据",
              file=sys.stderr)

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for ch, r in results.items():
            print(f"== {ch}")
            for row in r["rows"]:
                mark = "FLAG" if row["flagged"] else " ok "
                intro = f" → 介绍 L{row['intro_line']}" if row["intro_line"] else ""
                print(f"  [{mark}] {row['name']} 首现 L{row['line']} {row['mode']}{intro}")
                if row["flagged"]:
                    print(f"         {row['context']}")
            if not r["rows"]:
                print("  （名单内无人物出现）")
        print(f"--- POV 首现早于介绍：{total} 处（0＝通过；命中须回原文判语义）---")

    return 2 if args.strict and total else 0


if __name__ == "__main__":
    sys.exit(main())
