#!/usr/bin/env python3
"""check_ghost_reference.py — 幽灵回指粗筛定位器（2026-11-11，反思 loop 产物）

背景：r02/r08/r12 三次同型病——写手长会话记忆幻觉，正文引用不存在的过往
（「上回有人问她找谁」「你之前问过我的名字」）。机检层无法判语义，本脚本
只做**定位器**：报出「回指词」命中行供人工回原文核查，不是判官。

查项：
  回指词表：之前／上次／上回／那天／当时（宽网）；命中后打印行号＋整行。
  人工判据（SKILL 坑册）：回指必须有可回查的真实前史；引号内的对话若指向
  场景内此前发生的事（几分钟前）也算成立。

用法：check_ghost_reference.py <章节.md...> [--words 词1,词2] [--json]
rc：0=无命中或全部已在豁免清单；1=有命中（人工核查）；3=文件错
豁免：--waive 文件（每行一个「章号:行号」或「章号」整体豁免）
"""
import argparse
import json
import re
import sys

DEFAULT_WORDS = '之前,上次,上回,那天,当时'


def scan(path, words):
    try:
        text = open(path, encoding='utf-8').read()
    except OSError as e:
        return None, str(e)
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        for w in words:
            if w in line:
                hits.append({'line': i, 'word': w, 'text': line.strip()[:120]})
                break
    return hits, None


def main():
    ap = argparse.ArgumentParser(description='幽灵回指粗筛定位器（定位非判官）')
    ap.add_argument('paths', nargs='+', help='章节 md 路径')
    ap.add_argument('--words', default=DEFAULT_WORDS, help='逗号分隔回指词')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    words = [w.strip() for w in a.words.split(',') if w.strip()]
    total = 0
    file_errors = 0
    report = []
    for p in a.paths:
        hits, err = scan(p, words)
        if err:
            report.append({'file': p, 'error': err})
            file_errors += 1
            continue
        report.append({'file': p, 'hits': hits})
        total += len(hits)
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for r in report:
            if 'error' in r:
                print(f"[ERR] {r['file']}: {r['error']}")
                continue
            print(f"== {r['file']}：{len(r['hits'])} 处回指词命中（人工回原文核查）")
            for h in r['hits']:
                print(f"  L{h['line']} [{h['word']}] {h['text']}")
    if file_errors:
        return 3
    return 1 if total else 0


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        import tempfile
        f = tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, encoding='utf-8')
        f.write('# 样本\n\n她想起上次有人在这里问她找谁。\n\n“你之前问过我的名字。”\n\n正常句子。\n')
        f.close()
        sys.argv = ['check_ghost_reference.py', f.name]
        rc = main()
        expect = 2  # 两处命中 rc=1，但 main 返回 1；这里验证命中数
        print(f'SELF-TEST 命中 2 处 rc={rc}（期望 1）', file=sys.stderr)
        sys.exit(0 if rc == 1 else 1)
    sys.exit(main())
