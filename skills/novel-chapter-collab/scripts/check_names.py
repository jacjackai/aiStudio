#!/usr/bin/env python3
"""姓名预检：正文只许用现行名，旧名/全名/同音错字一律命中即拦。

默认禁词：伊莲、伊莲·维尔、Elen、阿棠、梁秋禾、秋禾、早川秋穗、亚纶。
其中「亚纶」是「亚伦」的同音错字防线；「早川秋穗」只禁全名，正文用「秋穗」。

用法：
  check_names.py projects/001_空心纪元/manuscript/第一卷
  check_names.py 第01章.md 第02章.md --forbid 某旧名,某别名
rc: 0=干净（含空目录）  2=命中  3=路径不存在
"""
import argparse
import json
import os
import re
import sys

DEFAULT_FORBIDDEN = ['伊莲', '伊莲·维尔', 'Elen', '阿棠', '梁秋禾', '秋禾',
                     '早川秋穗', '亚纶']


def iter_files(paths):
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                for n in sorted(names):
                    if n.endswith('.md'):
                        yield os.path.join(root, n)
        elif p.endswith('.md') and os.path.isfile(p):
            yield p


def scan_line(line, terms):
    hits = []
    for t in terms:
        start = 0
        while True:
            i = line.find(t, start)
            if i < 0:
                break
            hits.append((i, i + len(t), t))
            start = i + len(t)
    hits.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    out, last_end = [], -1
    for s, e, t in hits:
        if s >= last_end:
            out.append((s, e, t))
            last_end = e
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('paths', nargs='+')
    ap.add_argument('--forbid', default='', help='额外禁词，逗号分隔')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    terms = DEFAULT_FORBIDDEN + [x for x in a.forbid.split(',') if x]
    terms = sorted(set(terms), key=len, reverse=True)
    files = list(iter_files(a.paths))
    if not files:
        missing = [p for p in a.paths if not os.path.exists(p)]
        if missing:
            print(f'路径不存在：{", ".join(missing)}', file=sys.stderr)
            sys.exit(3)
        print('没有可读的 .md 文件（目录为空，视为通过）')

    findings = []
    for path in files:
        for no, line in enumerate(open(path, encoding='utf-8'), 1):
            for s, e, t in scan_line(line, terms):
                ctx = line[max(0, s - 18):min(len(line), e + 18)].strip()
                findings.append({'file': path, 'line': no, 'term': t, 'context': ctx})

    if a.json:
        print(json.dumps({'ok': not findings, 'files': files, 'findings': findings},
                         ensure_ascii=False))
    else:
        for f in findings:
            print(f"{f['file']}:{f['line']}: 「{f['term']}」 … {f['context']}")
        print(f'扫描 {len(files)} 个文件，命中 {len(findings)} 处')
    sys.exit(2 if findings else 0)


if __name__ == '__main__':
    main()
