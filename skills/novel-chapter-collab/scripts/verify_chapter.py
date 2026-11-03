#!/usr/bin/env python3
"""章节机械验收：字数（去空白口径）+ 硬边界词扫描 + 结尾钩子预览。

字数口径与生产闭环一致：仅去除 ASCII 空白（全角空格保留）。
rc: 0=通过  1=字数越界  2=命中硬边界词  3=两者皆有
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
    in_range = a.min <= n <= a.max

    lines = text.splitlines()
    body_start = 0
    while body_start < len(lines) and not lines[body_start].strip().startswith('#'):
        body_start += 1
    body_start += 1
    body = '\n'.join(lines[body_start:])
    hook = re.sub(r'(?a:\s)', '', body)[-a.hook_len:]

    print(f'文件: {a.path}')
    print(f'总字符(含空白): {len(text)}')
    print(f'去空白字符: {n}  (范围 {a.min}-{a.max}, {"在范围内" if in_range else "越界"})')
    print(f'汉字数: {hanzi}')
    print(f'硬边界词命中: {hits if hits else "无"}')
    print(f'结尾钩子({a.hook_len}字): {hook}')

    rc = 0
    if not in_range:
        rc += 1
    if hits:
        rc += 2
    print(json.dumps({'rc': rc, 'chars_no_ws': n, 'total_chars': len(text),
                      'hanzi': hanzi, 'hits': hits, 'in_range': in_range},
                     ensure_ascii=False))
    sys.exit(rc)


if __name__ == '__main__':
    main()
