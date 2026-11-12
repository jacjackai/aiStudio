#!/usr/bin/env python3
"""check_fulfillment.py — 卷末承诺兑付核对（2026-11-12，§2.01 配套）

用途：骨架里设计过的条目（暗线／设定／悬念），在正文里是否真的有埋点与兑付。
规划席卷末收口时跑一次；**定位非判官**——缺项报 GAP，不判退正文、不改稿、
不要求写手做任何登记。

通用性：台账由作品层提供，脚本不内置任何作品词表、章号、人名或文件名。

台账 JSON 格式（顶层数组，每条一个对象）：
[
  {
    "id": "任意标识",
    "label": "条目说明（作品层自填）",
    "scope": "卷内",              // 卷内 | 跨卷
    "status": "paid",             // paid | planted | pending | deferred
    "plant":  [{"chapter": 2, "line": 37, "text": "可选引文片段"}],
    "payoff": [{"chapter": 9, "line": 15, "text": "可选引文片段"}]
  }
]

判定：
  - scope=跨卷 且 status=deferred → 合法，不计欠账；
  - scope=卷内 缺 plant → GAP「缺埋点」；缺 payoff → GAP「缺兑付」；
  - 给 --chapters-dir 时，对带 text 的引用按 --pattern 定位章节文件并回查行号：
    指定行命中＝OK；相邻 ±1 行命中＝NEAR（只报告）；都不命中＝REF_MISMATCH（算 GAP）。
    --pattern 用 {n} 作章号占位，支持 {n:02d} 与 glob 通配。

用法：
  check_fulfillment.py --ledger <台账.json> \
      [--chapters-dir <正文目录> --pattern '第{n:02d}章.md'] [--json]
  check_fulfillment.py --self-test
rc：0=无 GAP；1=有 GAP／引文不符（待人工核）；2=台账格式错；3=文件错
"""
import argparse
import glob
import json
import os
import sys
import tempfile

SCOPES = ('卷内', '跨卷')
STATUSES = ('paid', 'planted', 'pending', 'deferred')
DEFAULT_PATTERN = '第{n:02d}章.md'


def load_ledger(path):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except OSError as e:
        return None, 3, f'台账读不到：{path}（{e}）'
    except json.JSONDecodeError as e:
        return None, 2, f'台账不是合法 JSON：{e}'
    if not isinstance(data, list):
        return None, 2, '台账格式错：顶层须为数组'
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            return None, 2, f'第 {i + 1} 条不是对象'
        for k in ('id', 'scope', 'status'):
            if not item.get(k):
                return None, 2, f'第 {i + 1} 条缺字段 {k}'
        if item['scope'] not in SCOPES:
            return None, 2, f'第 {i + 1} 条 scope 非法：{item["scope"]}'
        if item['status'] not in STATUSES:
            return None, 2, f'第 {i + 1} 条 status 非法：{item["status"]}'
        for k in ('plant', 'payoff'):
            refs = item.get(k, [])
            if not isinstance(refs, list):
                return None, 2, f'第 {i + 1} 条 {k} 须为数组'
            for r in refs:
                if not isinstance(r, dict) or not isinstance(r.get('chapter'), int) \
                        or not isinstance(r.get('line'), int):
                    return None, 2, f'第 {i + 1} 条 {k} 引用须含整数 chapter／line'
    return data, 0, None


def resolve(chapters_dir, pattern, chapter):
    try:
        name = pattern.format(n=chapter)
    except (KeyError, IndexError, ValueError) as e:
        return None, f'--pattern 模板无效（须含 {{n}}）：{e}'
    cands = sorted(glob.glob(os.path.join(chapters_dir, name)))
    if not cands:
        return None, f'找不到章节文件：{name}'
    return cands[0], None


def verify_refs(refs, chapters_dir, pattern, cache):
    notes = []
    for r in refs:
        text = r.get('text')
        if not text:
            continue
        ch = r['chapter']
        if ch not in cache:
            path, err = resolve(chapters_dir, pattern, ch)
            if err:
                cache[ch] = (None, err)
            else:
                with open(path, encoding='utf-8') as f:
                    cache[ch] = (f.read().splitlines(), None)
        lines, err = cache[ch]
        if err:
            notes.append(('REF_MISMATCH', ch, r['line'], err))
            continue
        idx = r['line'] - 1
        if 0 <= idx < len(lines) and text in lines[idx]:
            continue
        near = any(0 <= j < len(lines) and text in lines[j]
                   for j in (idx - 1, idx + 1))
        if near:
            notes.append(('NEAR', ch, r['line'], '引文在相邻行，行号请复核'))
        else:
            notes.append(('REF_MISMATCH', ch, r['line'], f'指定行未见引文：{text[:30]}'))
    return notes


def run(ledger_path, chapters_dir, pattern, as_json):
    data, rc, err = load_ledger(ledger_path)
    if err:
        print(err, file=sys.stderr)
        return rc, None

    gaps, notes = [], []
    cache = {}
    counts = {'total': len(data), 'in_volume': 0, 'deferred': 0, 'closed': 0}
    for item in data:
        if item['scope'] == '跨卷' and item['status'] == 'deferred':
            counts['deferred'] += 1
            continue
        if item['scope'] == '卷内':
            counts['in_volume'] += 1
        plant, payoff = item.get('plant', []), item.get('payoff', [])
        if not plant:
            gaps.append({'id': item['id'], 'kind': '缺埋点', 'label': item.get('label', '')})
        if not payoff:
            gaps.append({'id': item['id'], 'kind': '缺兑付', 'label': item.get('label', '')})
        if plant and payoff:
            counts['closed'] += 1
        if chapters_dir:
            notes += [(item['id'],) + n for n in
                      verify_refs(plant + payoff, chapters_dir, pattern, cache)]

    mismatches = [n for n in notes if n[1] == 'REF_MISMATCH']
    summary = {'counts': counts, 'gaps': gaps, 'notes': notes,
               'mismatches': len(mismatches)}
    if as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"条目 {counts['total']} 条：卷内 {counts['in_volume']}、"
              f"跨卷延后 {counts['deferred']}、已闭环 {counts['closed']}")
        for g in gaps:
            print(f"  [GAP] {g['id']} {g['kind']}：{g['label']}")
        for n in notes:
            print(f"  [{n[1]}] {n[0]} 第{n[2]}章 L{n[3]}：{n[4]}")
        print(f'GAP {len(gaps)} 项，引文不符 {len(mismatches)} 项'
              f'（定位非判官，不判退正文）')
    return (1 if gaps or mismatches else 0), summary


def self_test():
    d = tempfile.mkdtemp(prefix='check_fulfill_')
    chapters = os.path.join(d, 'chapters')
    os.makedirs(chapters)
    with open(os.path.join(chapters, '第02章.md'), 'w', encoding='utf-8') as f:
        f.write('# 第02章\n\n一句埋点引文。\n')
    with open(os.path.join(chapters, '第09章.md'), 'w', encoding='utf-8') as f:
        f.write('# 第09章\n\n一句兑付引文。\n')

    def ledger(name, items):
        p = os.path.join(d, name)
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(items, f, ensure_ascii=False)
        return p

    ok = [{'id': 'A1', 'label': '闭环', 'scope': '卷内', 'status': 'paid',
           'plant': [{'chapter': 2, 'line': 3, 'text': '埋点引文'}],
           'payoff': [{'chapter': 9, 'line': 3, 'text': '兑付引文'}]},
          {'id': 'A2', 'label': '跨卷', 'scope': '跨卷', 'status': 'deferred',
           'plant': [], 'payoff': []}]
    gap = [{'id': 'B1', 'label': '只有埋点', 'scope': '卷内', 'status': 'pending',
            'plant': [{'chapter': 2, 'line': 3}], 'payoff': []}]
    bad_ref = [{'id': 'C1', 'label': '引文不符', 'scope': '卷内', 'status': 'paid',
                'plant': [{'chapter': 2, 'line': 3, 'text': '根本不存在的句子'}],
                'payoff': [{'chapter': 9, 'line': 3, 'text': '兑付引文'}]}]
    r1, _ = run(ledger('ok.json', ok), chapters, DEFAULT_PATTERN, False)
    r2, _ = run(ledger('gap.json', gap), None, DEFAULT_PATTERN, False)
    r3, _ = run(ledger('bad.json', bad_ref), chapters, DEFAULT_PATTERN, False)
    r4, _ = run(ledger('fmt.json', [{'id': 'X'}]), None, DEFAULT_PATTERN, False)
    print(f'SELF-TEST rc={(r1, r2, r3, r4)}（期望 (0,1,1,2)）', file=sys.stderr)
    return 0 if (r1, r2, r3, r4) == (0, 1, 1, 2) else 1


def main():
    ap = argparse.ArgumentParser(description='卷末承诺兑付核对（定位非判官）')
    ap.add_argument('--ledger', help='承诺兑付台账 JSON')
    ap.add_argument('--chapters-dir', help='正文目录（启用引文回查）')
    ap.add_argument('--pattern', default=DEFAULT_PATTERN,
                    help='章文件名模板，用 {n} 作章号（默认 第{n:02d}章.md）')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.ledger:
        print('用法错：须给 --ledger', file=sys.stderr)
        return 4
    if a.chapters_dir and not os.path.isdir(a.chapters_dir):
        print(f'正文目录不存在：{a.chapters_dir}', file=sys.stderr)
        return 3
    rc, _ = run(a.ledger, a.chapters_dir, a.pattern, a.json)
    return rc


if __name__ == '__main__':
    sys.exit(main())
