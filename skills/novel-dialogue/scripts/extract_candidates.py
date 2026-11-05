#!/usr/bin/env python3
"""对话抽取辅助：只召回、不判定。

从章文件的引号对话中抽取可能携带「可核对事实」的片段，输出候选清单。
命中不等于违规；验收席只拿候选去核「有没有登记 id」。

用法:
  extract_candidates.py <章节文件> [--json] [--all] [--context N]

  --json     输出 JSON（默认 TSV）
  --all      连旁白一起抽（默认只抽引号内对话）
  --context  附加上下文宽度，默认 12 字

退出码: 0=正常（无论有无命中）  2=文件读不到
"""
import argparse
import json
import re
import sys

QUOTE_RE = re.compile(r'“([^”]{1,500})”|「([^」]{1,500})」')
PATTERNS = [
    ('数字', re.compile(r'\d+(?:\.\d+)?')),
    ('量词计量', re.compile(
        r'[一二三四五六七八九十百千万亿零两半]+'
        r'(?:个|只|件|段|包|层|份|杯|枚|圈|道|次|天|年|月|日|点|刻|分钟|小时|'
        r'斤|升|步|根|张|块|条|碗|瓶|袋|箱|盒|套|把|支|颗|粒|片|页|处|户|人|名)')),
    ('日期时间', re.compile(
        r'(?:[一二三四五六七八九十百零\d]+点[一二三四五六七八九十百零\d]*分?)'
        r'|(?:\d{1,2}[:：]\d{2})'
        r'|(?:[一二三四五六七八九十百零\d]+月[一二三四五六七八九十百零\d]+[日号])'
        r'|(?:\d{4}\s*年)')),
    ('编号', re.compile(r'[A-Za-z]{1,4}[-_]?\d{2,}|\d{2,}[-_]?[A-Za-z]{1,4}')),
    ('台账名', re.compile(
        r'登记册|收件簿|台账|账本|清单|名册|名单|记录|凭条|货单|送货单|交接单|'
        r'告示|轮值牌|封签|路条|通行条|配额|名额')),
    ('差额表述', re.compile(r'差额|相差|差了|少了|多了|剩下|不足|超出|对不上|多了|缺了')),
]


def spans(text):
    out = []
    for tag, rx in PATTERNS:
        for m in rx.finditer(text):
            out.append((m.start(), m.end(), tag))
    out.sort(key=lambda x: (x[0], -x[1]))
    merged = []
    for s, e, tag in out:
        if merged and s < merged[-1][1]:
            ps, pe, ptags = merged[-1]
            merged[-1] = (ps, max(pe, e), ptags if tag in ptags else ptags + '/' + tag)
        else:
            merged.append((s, e, tag))
    return merged


def collect(path, include_narration, context):
    with open(path, encoding='utf-8') as f:
        lines = f.read().split('\n')
    rows = []
    for ln, line in enumerate(lines, 1):
        units = []
        if include_narration:
            units.append((1, len(line), line, '旁白'))
        for m in QUOTE_RE.finditer(line):
            g = 1 if m.group(1) is not None else 2
            units.append((m.start(g), m.end(g), m.group(g), '对话'))
        for us, ue, text, kind in units:
            for s, e, tag in spans(text):
                frag = text[s:e]
                ctx_s = max(0, s - context)
                ctx_e = min(len(text), e + context)
                rows.append({
                    'line': ln,
                    'kind': kind,
                    'col': us + s + 1,
                    'fragment': frag,
                    'tags': tag,
                    'context': text[ctx_s:ctx_e],
                })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--context', type=int, default=12)
    a = ap.parse_args()
    try:
        rows = collect(a.path, a.all, a.context)
    except OSError as e:
        print(f'读取失败: {e}', file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        print('line\tkind\tcol\tfragment\ttags\tcontext')
        for r in rows:
            print(f"{r['line']}\t{r['kind']}\t{r['col']}\t{r['fragment']}\t{r['tags']}\t{r['context']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
