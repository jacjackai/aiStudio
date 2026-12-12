#!/usr/bin/env python3
"""交稿自查机检：C1 段末复盘／C2 元免责句的定位清单（复核席内部用，不投递写手）。

口径（issue #22 收敛案，2026-11-06 作者批准）：
- 只扫引号外的叙述；对话行不算 C1/C2（对话走 C3）。
- 命中只作**定位**，不作定罪：复核席须回原文判语义，只把确属病句的进退修清单。
- 命中数不进漏报统计；词面未命中不证明无病。
- 词表不投递给写手（防写「过闸句」）。

局限：C1 的结构面（「场景最后一段是否复述本场已演完的意思」）词面扫不出，
本脚本只捞其中的词汇指示子集，段末结构判定仍由人工逐场做。

rc: 0=完成（默认只报告）
    2=--strict 且发现强指示命中
    3=参数或文件错误
"""
import argparse
import json
import pathlib
import re
import sys

# 强指示：命中后仍需人核，但误报率低（标定样本＝v9-01—03 的 15 处 + 5 处免责句）
# 弱指示末条补「否定动作句 + 抽象声明」结构候选（2026-11-06，v9 返修单 17 处 C2 中标定）
STRONG = [
    ("意味着", "结论直给"),
    ("记住了", "知限/记忆声明"),
    ("没(?:有)?把.{0,12}(?:当成|当作)证据", "证据地位声明"),
    ("没有替.{0,8}解释", "免责句"),
    ("只看见", "知限声明"),
    ("没(?:有)?猜", "免责句"),
    ("不打算", "计划/边界声明"),
    ("不是.{0,10}账", "记账地位声明"),
    ("没有.{0,12}作证", "证据/记账地位声明"),
    ("没有登记", "用「没做」声明规则"),
    ("走到了头", "段末复盘"),
    ("看清了.{0,8}规矩", "段末复盘/口诀化"),
    ("知道自己", "旁白代人物判断"),
    ("没有伸手", "动作已完成再声明"),
    ("只记住", "知限/记忆声明"),
    ("算进.{0,8}账", "记账地位声明"),
    ("当.{0,8}来源", "证据地位声明"),
]

# 弱指示：定位线索，需结合段落位置人核
WEAK = [
    ("(?:她|他)没有?把.{0,12}写进", "用「没做」替代行为"),
    ("没有交给", "记账地位声明"),
    ("没有拿到", "清单式复述"),
    ("没换到", "清单式复述"),
    ("只能先", "段首要旨复述"),
    ("必须.{0,8}记住", "段末念钩子"),
    ("没有.{0,8}承诺", "清单式复述"),
    ("等于.{0,10}(?:堵|断|没)", "推断直给"),
    # 否定动作句之后补抽象声明（C2 最集中病形）；只捞抽象宾语，不把「没松手」类动作算病
    (r"(?:^|[。！？，；])(?:也|并|又|都)?(?:没有|没|并未|不曾)[^。！？]{0,24}?"
     r"(?:证据|账|解释|承诺|判断|猜|用途|来源|作证|规矩|结论|关系|"
     r"后遗症|交换人|经手人|当成|当作|说成|替.{0,8}(?:骂|解释|判断|作证|猜))",
     "否定声明（C2 候选）"),
]

QUOTE = re.compile(r"[“「][^”」]*[”」]")


def strip_quotes(line):
    return QUOTE.sub("", line)


def scan(path):
    text = pathlib.Path(path).read_text(encoding="utf-8")
    strong, weak = [], []
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        prose = strip_quotes(line).strip()
        if not prose or not re.search(r"[\u4e00-\u9fff]", prose):
            continue
        for pat, kind in STRONG:
            m = re.search(pat, prose)
            if m:
                s = max(0, m.start() - 10)
                strong.append((no, kind, m.group(0), prose[s:m.end() + 10]))
                break
        else:
            for pat, kind in WEAK:
                m = re.search(pat, prose)
                if m:
                    s = max(0, m.start() - 10)
                    weak.append((no, kind, m.group(0), prose[s:m.end() + 10]))
                    break
    return strong, weak


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("chapters", nargs="+", help="待检章节 markdown（可多份）")
    ap.add_argument("--strict", action="store_true", help="有强指示命中则 rc 2")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    results = {}
    total_strong = 0
    for ch in args.chapters:
        p = pathlib.Path(ch)
        if not p.is_file():
            print(f"ERR 文件不存在: {ch}", file=sys.stderr)
            return 3
        strong, weak = scan(p)
        total_strong += len(strong)
        results[str(p)] = {"strong": strong, "weak": weak}

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for name, r in results.items():
            print(f"== {name}  强指示 {len(r['strong'])} / 弱指示 {len(r['weak'])}")
            for no, kind, hit, ctx in r["strong"]:
                print(f"  L{no:<4} [强/{kind}] 「{hit}」 … {ctx}")
            for no, kind, hit, ctx in r["weak"]:
                print(f"  L{no:<4} [弱/{kind}] 「{hit}」 … {ctx}")
            if not r["strong"] and not r["weak"]:
                print("  （词面无命中——不等于无病，C1 段末结构仍须逐场人判）")

    if args.strict and total_strong:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
