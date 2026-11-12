#!/usr/bin/env python3
"""check_object_state.py — 跨章物件状态／人称指代定位器（2026-11-12）

配套：生产技能 §2.01、通用十问 Q5、`system/写作总则.md` §3。
用途：把「同一件器物跨章回环时，位置／持有者／完好度是否一致」从纯人工记忆
变成可定位的候选行；验收席据此更新台账，逐章判词固定带一行核对结论。

**定位非判官**：所有命中都只是「请回原文核」，不判对错、不判退正文、
不设写手阈值、不要求写手交任何东西。台账与词表全部外部提供，
脚本不内置任何作品词表、器物名、人名或章号。

台账 JSON 格式（顶层数组）：
[
  {"id": "O1", "name": "器物名", "aliases": ["别称"],
   "location": "当前位置", "holder": "当前持有者",
   "condition": "完好度", "since_chapter": 17, "since_line": 12}
]
--pronoun-roster 名单：每行「名字|性别」，性别取 男／女；# 开头为注释。

查项：
  1. 物件状态：章节行里出现物件名／别名，且同行命中状态转移动词 → OBJECT_STATE
     候选，报告台账当前状态供人工对照「本章是否已改变」。
  2. 人称指代（默认关闭，给 --pronoun-roster 才跑）：同行出现具名人物与异性
     代词 → PRONOUN 候选。口径刻意窄（同行＋具名），仍会误报，必须回原文判。

用法：
  check_object_state.py <章节.md...> --ledger <台账.json> \
      [--pronoun-roster <名单.txt>] [--verbs 动词1,动词2] [--json]
  check_object_state.py --self-test
rc：0=无候选；1=有候选待人工核；3=文件错；4=用法错
"""
import argparse
import json
import os
import sys
import tempfile

DEFAULT_VERBS = ('拿出', '取出', '掏出', '放回', '放下', '搁在', '留在', '留下',
                 '带走', '揣进', '装进', '收进', '递给', '捡起', '揣着', '带着',
                 '披上', '穿上', '摘下', '扣上', '摔坏', '磕坏', '弄丢')


def load_json(path, what):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except OSError as e:
        return None, f'{what}读不到：{path}（{e}）'
    except json.JSONDecodeError as e:
        return None, f'{what}不是合法 JSON：{e}'
    if not isinstance(data, list):
        return None, f'{what}格式错：顶层须为数组'
    for item in data:
        if not isinstance(item, dict) or not item.get('name'):
            return None, f'{what}格式错：每条须含 name'
    return data, None


def load_roster(path):
    roster = []
    try:
        with open(path, encoding='utf-8') as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith('#'):
                    continue
                if '|' not in s:
                    return None, f'名单格式错（须「名字|男／女」）：{s}'
                name, gender = (x.strip() for x in s.split('|', 1))
                if gender not in ('男', '女') or not name:
                    return None, f'名单格式错：{s}'
                roster.append((name, gender))
    except OSError as e:
        return None, f'名单读不到：{path}（{e}）'
    return roster, None


def scan(path, objects, verbs, roster):
    try:
        with open(path, encoding='utf-8') as f:
            lines = f.read().splitlines()
    except OSError as e:
        return None, str(e)
    names = []
    for o in objects:
        for n in [o['name']] + list(o.get('aliases') or []):
            if n:
                names.append((n, o))
    names.sort(key=lambda x: len(x[0]), reverse=True)

    hits = []
    for no, line in enumerate(lines, 1):
        for n, obj in names:
            if n not in line:
                continue
            matched = [v for v in verbs if v in line]
            if matched:
                hits.append({
                    'kind': 'OBJECT_STATE', 'line': no, 'object': n,
                    'id': obj.get('id', ''), 'verbs': matched,
                    'ledger': {k: obj.get(k, '') for k in
                               ('location', 'holder', 'condition')},
                    'text': line.strip()[:120],
                })
            break
        if roster:
            present = [(n, g) for n, g in roster if n in line]
            if '他' in line and any(g == '女' for _, g in present):
                hits.append({'kind': 'PRONOUN', 'line': no,
                             'pronoun': '他', 'names': [n for n, g in present if g == '女'],
                             'text': line.strip()[:120]})
            if '她' in line and any(g == '男' for _, g in present):
                hits.append({'kind': 'PRONOUN', 'line': no,
                             'pronoun': '她', 'names': [n for n, g in present if g == '男'],
                             'text': line.strip()[:120]})
    return hits, None


def run(paths, ledger, verbs, roster, as_json):
    objects, err = load_json(ledger, '物件状态台账')
    if err:
        print(err, file=sys.stderr)
        return 3, None
    if roster:
        roster, err = load_roster(roster)
        if err:
            print(err, file=sys.stderr)
            return 3, None
    else:
        roster = []

    report, total = [], 0
    for p in paths:
        hits, e = scan(p, objects, verbs, roster)
        if e:
            print(f'章节读不到：{p}（{e}）', file=sys.stderr)
            return 3, None
        report.append({'file': p, 'hits': hits})
        total += len(hits)

    if as_json:
        print(json.dumps({'ok': total == 0, 'total': total, 'report': report},
                         ensure_ascii=False, indent=2))
    else:
        for r in report:
            print(f"== {r['file']}：{len(r['hits'])} 处候选（回原文核，不判退）")
            for h in r['hits']:
                if h['kind'] == 'OBJECT_STATE':
                    led = h['ledger']
                    print(f"  L{h['line']} [物件] 「{h['object']}」＋{','.join(h['verbs'])}"
                          f"｜台账：位置={led['location']} 持有={led['holder']} "
                          f"完好={led['condition']}")
                else:
                    print(f"  L{h['line']} [人称] 「{h['pronoun']}」"
                          f"同行具名（异性）＝{','.join(h['names'])}")
                print(f"       {h['text']}")
        print(f'合计 {total} 处候选（定位非判官）')
    return (1 if total else 0), report


def self_test():
    d = tempfile.mkdtemp(prefix='check_obj_')
    led = os.path.join(d, 'objects.json')
    roster = os.path.join(d, 'roster.txt')
    ch = os.path.join(d, '第19章.md')
    clean = os.path.join(d, '第20章.md')
    with open(led, 'w', encoding='utf-8') as f:
        json.dump([{'id': 'O1', 'name': '铜扣', 'aliases': ['扣子'],
                    'location': '柜面', 'holder': '无人', 'condition': '完好',
                    'since_chapter': 17, 'since_line': 12}], f, ensure_ascii=False)
    with open(roster, 'w', encoding='utf-8') as f:
        f.write('# 具名人物\n角色一|女\n')
    with open(ch, 'w', encoding='utf-8') as f:
        f.write('# 第19章\n\n她从包里拿出那枚铜扣。\n\n角色一这才看见外衣。'
                '他拿起来穿上。\n')
    with open(clean, 'w', encoding='utf-8') as f:
        f.write('# 第20章\n\n天亮了，他们继续走。\n')
    r1, rep = run([ch], led, list(DEFAULT_VERBS), roster, False)
    r2, _ = run([clean], led, list(DEFAULT_VERBS), roster, False)
    kinds = sorted(h['kind'] for h in rep[0]['hits'])
    print(f'SELF-TEST rc={(r1, r2)} 命中类型={kinds}'
          f'（期望 (1,0) 且含 OBJECT_STATE/PRONOUN）', file=sys.stderr)
    return 0 if (r1, r2) == (1, 0) and 'OBJECT_STATE' in kinds and 'PRONOUN' in kinds else 1


def main():
    ap = argparse.ArgumentParser(description='跨章物件状态／人称指代定位器（定位非判官）')
    ap.add_argument('paths', nargs='*', help='章节 md 路径')
    ap.add_argument('--ledger', help='物件状态台账 JSON')
    ap.add_argument('--pronoun-roster', default='', help='具名人物性别名单（可选）')
    ap.add_argument('--verbs', default='', help='覆盖默认状态转移动词，逗号分隔')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.ledger or not a.paths:
        print('用法错：须给 --ledger 与至少一个章节文件', file=sys.stderr)
        return 4
    verbs = [v.strip() for v in a.verbs.split(',') if v.strip()] or list(DEFAULT_VERBS)
    rc, _ = run(a.paths, a.ledger, verbs, a.pronoun_roster, a.json)
    return rc


if __name__ == '__main__':
    sys.exit(main())
