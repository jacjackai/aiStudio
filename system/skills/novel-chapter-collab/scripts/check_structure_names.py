#!/usr/bin/env python3
"""结构层退役名扫描：改名轮之后，活口径段落里不得再出现旧名。

判据三条，任一成立即视为「已注记」，不报：
  1. 命中行本身含行级注记词（改名／旧名／退役／现行名／按当时写法／不回改／历史）；
  2. 命中行所在小节内，更靠前的任一行含行级注记词，或该小节标题含标题级记录词
     （历史记录／复现记录／退回记录／执行记录／测量记录／台账）；
  3. 文首说明块（第一个小节标题之前）含「不回改」或「按当时写法」＝整份文件声明为
     历史台账，不扫。

被引号包住的写法（“梅姐”、「阿棠」）是**提及**而非**使用**，不计命中；一行里只剩
被提及的写法时该行自然不报。

标题级词表刻意不含光秃秃的「记录」二字：正文里「证据记录」「登记」到处都是，
放宽一档就会把真正该报的活口径段落豁免掉。

用法：retired 名单由调用方传入（本书取值见《验收变量》§5），脚本不内置任何作品专名。
"""
import argparse
import re
import sys

LINE_MARKS = ['改名', '旧名', '退役', '现行名', '按当时写法', '不回改', '历史']
HEAD_MARKS = ['历史记录', '复现记录', '退回记录', '执行记录', '测量记录', '台账']
FILE_MARKS = ['不回改', '按当时写法']
QUOTED = re.compile(r'[“「『"][^”」』"]*[”」』"]')


def mentioned_only(line, name):
    """name 在本行是否只出现在引号里（＝提及，不是使用）。"""
    hits = [m.start() for m in re.finditer(re.escape(name), line)]
    return bool(hits) and all(
        any(q.start() <= i < q.end() for q in QUOTED.finditer(line)) for i in hits
    )


def scan(path, retired):
    lines = open(path, encoding='utf-8').read().split('\n')
    bounds = [i for i, l in enumerate(lines) if l.startswith('#')]
    head_end = bounds[1] if len(bounds) > 1 else len(lines)
    if any(m in l for l in lines[:head_end] for m in FILE_MARKS):
        return []
    out = []
    for idx, line in enumerate(lines):
        hits = [r for r in retired if r in line and not mentioned_only(line, r)]
        if not hits:
            continue
        start = max([b for b in bounds if b < idx], default=-1)
        head = lines[start] if start >= 0 else ''
        if any(m in line for m in LINE_MARKS):
            continue
        if any(m in head for m in HEAD_MARKS):
            continue
        if any(m in l for l in lines[start + 1:idx] for m in LINE_MARKS):
            continue
        out.append((idx + 1, hits, (head or '(文件头)').strip()[:48], line.strip()[:90]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('paths', nargs='+')
    ap.add_argument('--retired', required=True, help='逗号分隔的退役名清单')
    a = ap.parse_args()
    retired = [r for r in a.retired.split(',') if r]
    total = 0
    for p in a.paths:
        for n, hits, head, snippet in scan(p, retired):
            total += 1
            print(f'未注记 {p}:{n} [{"/".join(hits)}] 节＝{head}')
            print(f'    {snippet}')
    print(f'--- 退役名未注记命中：{total} 处（0＝通过）---')
    return 1 if total else 0


if __name__ == '__main__':
    sys.exit(main())
