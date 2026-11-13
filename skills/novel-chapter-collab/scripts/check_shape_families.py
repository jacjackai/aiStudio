#!/usr/bin/env python3
"""check_shape_families.py — 形态家族扫描与修复副作用定位（2026-11-13，P0-3）

要阻止的缺陷：同一句式病换措辞复发；修复动作本身造出新病。
逐字禁句清单仍由 check_regression.py 兜底，本脚本按「形态家族」定位。

用法：
  check_shape_families.py <章节.md...> --families <注册表.json> \
      [--fixes <修复记录.json>] [--json]
  check_shape_families.py --self-test

修复记录 JSON（作品层自填，深读轮每修一处实质缺陷登记一条）：
[{"id": "FIX1", "chapter": 22, "line": 77,
  "before": "旧句", "after": "替换后的新句", "note": "删警句"}]

本脚本对每条 after 用宽松模式重跑全部家族扫描；命中即报 FIX_SIDE_EFFECT，
提示「修法本身落进了已登记的形态族」，回原文判语义。

同时强制跑回归用例自检：注册表里每条 regression_cases 必须能被本族重新抓到，
报不出即「尺子失灵」，不得标收敛（十问 §3 零发现校验的执行路由）。

**定位非判官**：一律只报候选，不判退正文、不改稿、不要求写手登记任何东西。

**接通契约（2026-11-13 G5）**：注册表可登记 `noise_baseline`（真实稿抽样误报率）
与 `exempt_reason`（理由＋谁豁免）。带噪声基线的族会在报告里提示「候选只供
验收侧消化、不下发写手、不作判词」；有豁免样本却没留理由的显式 WARN，防止
「全豁免」无痕。`exempt_samples` 只作留痕、**工具不据此过滤候选**，豁免判断
回原文由独立判词人给出。echo 族默认只认「问句→答句」相邻对，见 `shape_families.py` 头部。
rc：0=无候选且用例自检全过；1=有候选／用例 GAP 待人工核；2=格式错；3=文件错；4=用法错
"""
import argparse
import json
import os
import sys
import tempfile

from shape_families import (load_families, scan_text, scan_lines,
                            check_regression_cases)


def load_json(path, label, want_list=True):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        return None, f'{label}不存在：{path}'
    except Exception as e:
        return None, f'{label}读取失败：{e}'
    if want_list and not isinstance(data, list):
        return None, f'{label}顶层须为数组'
    return data, None


def run(args):
    fam_data, err = load_json(args.families, '家族注册表')
    if err:
        print(f'[ERR] {err}')
        return 3
    families, err = load_families(fam_data)
    if err:
        print(f'[ERR] {err}')
        return 2

    report, hits = [], []
    for path in args.chapters:
        try:
            with open(path, encoding='utf-8') as f:
                text = f.read()
        except OSError as e:
            print(f'[ERR] {path}: {e}')
            return 3
        h = scan_text(text, families)
        report.append({'file': path, 'hits': h})
        hits.extend(h)

    fix_hits = []
    if args.fixes:
        fixes, err = load_json(args.fixes, '修复记录')
        if err:
            print(f'[ERR] {err}')
            return 3
        for fx in fixes:
            after = fx.get('after') or ''
            if not after:
                continue
            h = scan_text(after, families, relaxed=True)
            for x in h:
                fix_hits.append({'kind': 'FIX_SIDE_EFFECT', 'fix_id': fx.get('id'),
                                 'chapter': fx.get('chapter'), 'line': fx.get('line'),
                                 'family': x['family'], 'label': x['label'],
                                 'text': after[:120], 'detail': x['detail']})

    gaps, total = check_regression_cases(families)

    for fam in families:
        nb = fam.get('noise_baseline')
        if nb:
            print(f'WARN 族 {fam["id"]} 噪声基线 {nb}｜候选只供验收侧消化，'
                  f'不下发写手、不作判词')
        if fam.get('exempt_samples') and not fam.get('exempt_reason'):
            print(f'WARN 族 {fam["id"]} 有豁免样本却未留「理由＋谁豁免」')

    for r in report:
        if r['hits']:
            for h in r['hits']:
                print(f"★{h['family']} {h['label']} {os.path.basename(r['file'])} "
                      f"L{h['line']}｜{h['detail']}｜{h['text'][:60]}")
    for h in fix_hits:
        print(f"★FIX_SIDE_EFFECT {h['fix_id']} 章{h['chapter']} L{h['line']} "
              f"族{h['family']}｜{h['text'][:60]}")
    for g in gaps:
        print(f"★REGRESSION_GAP 族{g['family']}｜{g['reason']}｜{g['case'][:60]}")
    if gaps:
        print(f'—— 回归用例 {total} 条，抓不到 {len(gaps)} 条：尺子失灵，不得标收敛')
    else:
        print(f'—— 回归用例 {total} 条，全部可复现')
    n = len(hits) + len(fix_hits) + len(gaps)
    print(f'—— {len(report)} 章，形态候选 {len(hits)}、修复副作用 {len(fix_hits)}、'
          f'用例 GAP {len(gaps)}（定位非判官，回原文核）')
    if args.json:
        print(json.dumps({'chapters': len(report), 'hits': hits,
                          'fix_hits': fix_hits, 'regression_gaps': gaps,
                          'total': n}, ensure_ascii=False))
    return 1 if n else 0


def self_test():
    d = tempfile.mkdtemp(prefix='shape_fam_')
    fam_path = os.path.join(d, 'families.json')
    ch = os.path.join(d, '第01章.md')
    fix = os.path.join(d, 'fixes.json')
    families = [
        {'id': 'F1', 'label': '对仗回环', 'kind': 'balanced', 'scope': 'dialogue',
         'regression_cases': ['甲不挑乙，乙不挑甲。']},
        {'id': 'F2', 'label': '同义复述', 'kind': 'synonym', 'scope': 'line',
         'markers': ['没有答', '没有人答', '也没答'], 'min_hits': 3,
         'regression_cases': ['没有人答。']},
        {'id': 'F3', 'label': '复述顶针', 'kind': 'echo', 'scope': 'dialogue',
         'min_shared': 3, 'regression_cases': ['“那张纸先收着？”\n“那张纸先收着。”']},
    ]
    json.dump(families, open(fam_path, 'w', encoding='utf-8'), ensure_ascii=False)
    open(ch, 'w', encoding='utf-8').write(
        '# 第01章\n\n“甲不挑乙，乙不挑甲。”\n\n没有人答。\n\n没有人答。\n\n也没答。\n')
    json.dump([{'id': 'FIX1', 'chapter': 1, 'line': 9,
                'before': '旧句', 'after': '没有人答。'}],
              open(fix, 'w', encoding='utf-8'), ensure_ascii=False)
    a = argparse.Namespace(families=fam_path, chapters=[ch], fixes=fix, json=False)
    rc = run(a)
    text = open(ch, encoding='utf-8').read()
    kinds = {h['kind'] for h in scan_text(text, families)}
    gaps, total = check_regression_cases(families)
    echo_only = [f for f in families if f['id'] == 'F3']
    noise = scan_text('“十五瓶。”\n“十五瓶。”', echo_only)
    print(f'SELF-TEST rc={rc} 形态命中={sorted(kinds)} 用例GAP={len(gaps)}/{total} '
          f'echo陈述噪声={len(noise)}'
          f'（期望 rc=1、含 balanced/synonym、GAP=0、陈述噪声=0）', file=sys.stderr)
    return 0 if (rc == 1 and {'balanced', 'synonym'} <= kinds
                 and not gaps and not noise) else 1


def main():
    ap = argparse.ArgumentParser(description='形态家族扫描（定位非判官）')
    ap.add_argument('chapters', nargs='*', help='章节正文 .md')
    ap.add_argument('--families', help='外置形态家族注册表 JSON')
    ap.add_argument('--fixes', help='修复记录 JSON（每修一处登记一条）')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    if not a.families or not a.chapters:
        print('ERR 需 --families 与至少一个章节文件', file=sys.stderr)
        return 4
    return run(a)


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        sys.exit(self_test())
    sys.exit(main())
