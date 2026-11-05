#!/usr/bin/env python3
"""术语漂移检查：本章首现的场所/器物/单据类名词，与既有正文比对。

主要判据是「疑似漂移」：同后缀、等长、只差一个字的既有词
（实测：新写「补给棚」，全书既定是「配给棚」）。

口径：后缀表见 SUFFIXES，取后缀前 2—3 个汉字作词干；词干开头若是虚词/代词/趋向字，
先剥掉再取，避免「在补给棚」被当成四字词而漏检。

rc: 0=完成（默认只报告漂移）
    2=--strict 且发现疑似漂移
    3=参数或文件错误
"""
import argparse
import pathlib
import re
import sys
from collections import Counter

SUFFIXES = "棚室仓库门牌单页联条册簿账柜箱"
STOP_CHARS = set("的了着过是在把被就也都又还和与向从对一不没上下里外前后们他她我你这那有要会能可到去来说看走拿放站坐")


def is_cjk(ch):
    return "\u4e00" <= ch <= "\u9fff"


def extract_terms(text):
    """后缀前取连续的 2—3 个汉字作词干，剥掉开头虚词后再取。"""
    out = []
    for m in re.finditer(rf"[{SUFFIXES}]", text):
        i = m.start()
        j = i
        while j > 0 and i - j < 3 and is_cjk(text[j - 1]):
            j -= 1
        stem = text[j:i]
        while stem and stem[0] in STOP_CHARS:
            stem = stem[1:]
        if len(stem) < 2 or any(c in STOP_CHARS for c in stem):
            continue
        out.append(stem + m.group(0))
    return out


def drift_matches(term, ref_counter):
    """首字不同、其余相同，且既有词在全书中至少出现 2 次——防把短语当名词。"""
    hits = []
    for ref, freq in ref_counter.items():
        if len(ref) != len(term) or ref[-1] != term[-1] or freq < 2:
            continue
        diff = [k for k, (x, y) in enumerate(zip(term, ref)) if x != y]
        if diff == [0]:
            hits.append((ref, freq))
    return [r for r, _ in sorted(hits, key=lambda x: -x[1])]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("target", help="待检章节 markdown")
    ap.add_argument("--refs-dir", action="append", default=None,
                    help="参考语料目录（可重复）；默认取目标文件所在目录")
    ap.add_argument("--refs", nargs="*", default=[],
                    help="额外参考文件")
    ap.add_argument("--allow", default="",
                    help="已知新词，逗号分隔，直接放行")
    ap.add_argument("--list-new", action="store_true",
                    help="同时列出没有近似词的首现词（噪声较多，默认不显示）")
    ap.add_argument("--strict", action="store_true",
                    help="发现疑似漂移时 rc 2")
    a = ap.parse_args()

    target = pathlib.Path(a.target)
    if not target.is_file():
        print(f"找不到文件: {target}", file=sys.stderr)
        return 3
    dirs = a.refs_dir or [str(target.parent)]

    ref_files = []
    for d in dirs:
        p = pathlib.Path(d)
        if not p.is_dir():
            print(f"找不到参考目录: {p}", file=sys.stderr)
            return 3
        ref_files += [f for f in sorted(p.glob("*.md")) if f.resolve() != target.resolve()]
    ref_files += [pathlib.Path(f) for f in a.refs]
    missing = [str(f) for f in ref_files if not f.is_file()]
    if missing:
        print(f"参考文件缺失: {', '.join(missing)}", file=sys.stderr)
        return 3

    ref_counter = Counter()
    for f in ref_files:
        ref_counter.update(extract_terms(f.read_text(encoding="utf-8")))

    target_terms = set(extract_terms(target.read_text(encoding="utf-8")))
    allowed = {w.strip() for w in a.allow.split(",") if w.strip()}
    new_terms = sorted(target_terms - set(ref_counter) - allowed)

    drift, plain = [], []
    for t in new_terms:
        near = drift_matches(t, ref_counter)
        (drift.append((t, near)) if near else plain.append(t))

    print(f"文件: {target}")
    print(f"参考语料: {len(ref_files)} 个文件 / {len(ref_counter)} 个词")
    if not new_terms:
        print("首现词: 无")
        print('{"rc": 0, "new": [], "drift": []}')
        return 0

    print(f"疑似漂移（同后缀、等长、差 1 字；{len(drift)} 条）:")
    for t, near in drift:
        print(f"  {t}  ← 既有: {' / '.join(near)}")
    if not drift:
        print("  无")
    if a.list_new:
        print(f"其他首现词（{len(plain)} 条，新物件请对照章纲或 --allow 放行）:")
        for t in plain:
            print(f"  {t}")

    rc = 2 if (a.strict and drift) else 0
    print(f'{{"rc": {rc}, "new": {new_terms}, "drift": {[t for t, _ in drift]}}}')
    return rc


if __name__ == "__main__":
    sys.exit(main())
