#!/usr/bin/env python3
"""章节机械验收：字数（去空白口径）+ 硬边界词扫描 + 结尾钩子预览。

字数口径与生产闭环一致：仅去除 ASCII 空白（全角空格保留）。
上限带容差（作者 2026-11-05 规则）：超过 --max 但未超过 --max×--over-tolerance（默认 2 倍）
不判越界、不要求削减，只在报告里标「超目标上限」；超硬上限才判越界。
下限无容差。
rc: 0=通过（含超目标上限但在容差内）  1=字数越界  2=命中硬边界词  3=两者皆有
"""
import argparse
import json
import re
import sys


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('path', help='章节 markdown 路径')
    ap.add_argument('--min', type=int, default=2200, help='字数下限（默认 2200）')
    ap.add_argument('--max', type=int, default=2600, help='字数上限（默认 2600）')
    ap.add_argument('--keywords', default='', help='逗号分隔硬边界词')
    ap.add_argument('--keywords-file', default=None, help='每行一个硬边界词的文件')
    ap.add_argument('--over-tolerance', type=float, default=2.0,
                    help='上限容差倍数（默认 2.0：超过 --max 但未超 --max×倍数不判越界）')
    ap.add_argument('--hook-len', type=int, default=300, help='结尾钩子预览字符数（默认 300）')
    a = ap.parse_args()

    text = open(a.path, encoding='utf-8').read()
    kw = [k for k in (a.keywords or '').split(',') if k]
    if a.keywords_file:
        kw += [l.strip() for l in open(a.keywords_file, encoding='utf-8') if l.strip()]

    chars_no_ws = re.sub(r'(?a:\s)', '', text)
    n = len(chars_no_ws)
    hanzi = sum(1 for c in chars_no_ws if '\u4e00' <= c <= '\u9fff')
    hits = {k: text.count(k) for k in kw if k in text}
    hard_max = int(a.max * a.over_tolerance)
    in_range = a.min <= n <= a.max
    over_target = a.max < n <= hard_max
    trim_required = n < a.min or n > hard_max
    if in_range:
        length_state = '在范围内'
    elif over_target:
        length_state = f'超目标上限但在 {a.over_tolerance:g} 倍容差内（{a.max}<N≤{hard_max}），不判越界、不削减'
    elif n < a.min:
        length_state = f'低于下限 {a.min}，不足'
    else:
        length_state = f'超硬上限 {hard_max}（={a.max}×{a.over_tolerance:g}），须削减'

    lines = text.splitlines()
    body_start = 0
    while body_start < len(lines) and not lines[body_start].strip().startswith('#'):
        body_start += 1
    body_start += 1
    body = '\n'.join(lines[body_start:])
    hook = re.sub(r'(?a:\s)', '', body)[-a.hook_len:]

    print(f'文件: {a.path}')
    print(f'总字符(含空白): {len(text)}')
    print(f'去空白字符: {n}  (下限 {a.min}, 目标上限 {a.max}, 硬上限 {hard_max}, {length_state})')
    print(f'汉字数: {hanzi}')
    print(f'硬边界词命中: {hits if hits else "无"}')
    print(f'结尾钩子({a.hook_len}字): {hook}')

    rc = 0
    if trim_required:
        rc += 1
    if hits:
        rc += 2
    print(json.dumps({'rc': rc, 'chars_no_ws': n, 'total_chars': len(text),
                      'hanzi': hanzi, 'hits': hits, 'in_range': in_range,
                      'over_target': over_target, 'target_max': a.max,
                      'hard_max': hard_max, 'trim_required': trim_required},
                     ensure_ascii=False))
    sys.exit(rc)


if __name__ == '__main__':
    main()
