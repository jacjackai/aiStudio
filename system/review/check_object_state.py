#!/usr/bin/env python3
"""check_object_state.py — 跨章物件状态／人称指代定位器（2026-11-12）

配套：生产技能 §2.01、通用十问 Q5、`system/writing-rules.md` §3。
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
  2. 人称指代（默认关闭，给 --pronoun-roster 才跑）：代词须落在句读／引号之后
     作独立回指（排除复合词素与「托住他／把他送出门」这类宾语位），且代词之前
     距离最近的具名人物性别相反 → PRONOUN 候选。同行多位具名不自动跳过，
     否则「A 做了某事。他…B」这类真错会被漏掉。口径刻意窄，仍会误报，必须回原文判。
     「他们／他的／他家／其他人／她们／她的」等复合词素一律不算独立代词
     （2026-11-12 实测：宽口径下 6 章 28 个候选中人称 20 个，会淹没物件候选）。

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

# 第三人称代词作独立词时才算候选。中文无分词边界，用「前后词素」表排除复合词：
# 前缀＝「其他／利他／排他／无他」，后缀＝「他们／他的／她家／她们／他人／他乡」等。
# 属语言级通用词法，不是作品词表；宁漏勿误，漏掉的由人工回原文判。
PRONOUN_PREFIX = frozenset('其利排无维')
PRONOUN_SUFFIX = frozenset('们的家人俩自乡处日方国杀律信物项者族')
# 代词作回指主语时通常落在句读／引号之后；动词或介词后的「他／她」多是宾语
# （「托住他」「把他送出门」「看向她」），指代的是另一个人，不算本项的候选。
PRONOUN_BOUNDARY = frozenset('。！？；，、：“”‘’（）()《》…—　 \t')


def standalone_pronoun_positions(line, pronoun):
    """返回行内该代词作独立回指出现的字符下标（复合词素／宾语位已排除）。"""
    hits = []
    for i, ch in enumerate(line):
        if ch != pronoun:
            continue
        prev = line[i - 1] if i else ''
        nxt = line[i + 1] if i + 1 < len(line) else ''
        if prev in PRONOUN_PREFIX or nxt in PRONOUN_SUFFIX:
            continue
        if prev and prev not in PRONOUN_BOUNDARY:
            continue
        hits.append(i)
    return hits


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
            present = [(n, g, line.find(n)) for n, g in roster if n in line]
            # 取代词之前、距离最近的具名人物作先行词；同行多位具名不自动跳过，
            # 否则「A 做了某事。他…B」这类真错会被漏掉。仍须回原文判语义。
            for pronoun, opposite in (('他', '女'), ('她', '男')):
                matched_name = None
                for p in standalone_pronoun_positions(line, pronoun):
                    prior = [x for x in present if x[2] < p]
                    if not prior:
                        continue
                    name, gender, _ = max(prior, key=lambda x: x[2])
                    if gender == opposite:
                        matched_name = name
                        break
                if matched_name:
                    hits.append({'kind': 'PRONOUN', 'line': no,
                                 'pronoun': pronoun, 'names': [matched_name],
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
    roster_f = os.path.join(d, 'roster_f.txt')
    roster_m = os.path.join(d, 'roster_m.txt')
    ch = os.path.join(d, 'ch19.md')
    clean = os.path.join(d, 'ch20.md')
    keep = os.path.join(d, 'ch21.md')
    with open(led, 'w', encoding='utf-8') as f:
        json.dump([{'id': 'O1', 'name': '铜扣', 'aliases': ['扣子'],
                    'location': '柜面', 'holder': '无人', 'condition': '完好',
                    'since_chapter': 17, 'since_line': 12}], f, ensure_ascii=False)
    with open(roster_f, 'w', encoding='utf-8') as f:
        f.write('# 具名人物\n角色一|女\n角色三|女\n')
    with open(roster_m, 'w', encoding='utf-8') as f:
        f.write('角色二|男\n')
    with open(ch, 'w', encoding='utf-8') as f:
        f.write('# 样本\n\n她从包里拿出那枚铜扣。\n\n角色一这才看见外衣。'
                '他拿起来穿上。\n\n角色一递过杯子。他接过去，随后走到角色三面前。\n')
    # 复合词素／所有格／宾语位不得当独立回指；收紧前这里会报一串人称噪声。
    with open(clean, 'w', encoding='utf-8') as f:
        f.write('# 样本\n\n角色一看见他们继续走，他家的门关着，他的包放在桌边，'
                '其他人没说话。\n\n角色二看着她家的窗，她的杯子还在，她们没走。\n\n'
                '角色二托住他，把人送出门洞。\n')
    # 真实独立代词仍须抓到（防收紧过度漏报）。
    with open(keep, 'w', encoding='utf-8') as f:
        f.write('# 样本\n\n角色一站在门口，他站起来把门带上。\n')
    verbs = list(DEFAULT_VERBS)
    r1, rep = run([ch], led, verbs, roster_f, False)
    r2, _ = run([clean], led, verbs, roster_f, False)
    r3, _ = run([clean], led, verbs, roster_m, False)
    r4, rep4 = run([keep], led, verbs, roster_f, False)
    kinds = sorted(h['kind'] for h in rep[0]['hits'])
    keep_kinds = sorted(h['kind'] for h in rep4[0]['hits'])
    pronouns = sum(1 for h in rep[0]['hits'] if h['kind'] == 'PRONOUN')
    print(f'SELF-TEST rc={(r1, r2, r3, r4)} 命中类型={kinds} keep={keep_kinds} '
          f'人称候选={pronouns}（期望 (1,0,0,1)、含 OBJECT_STATE/PRONOUN、'
          f'keep 含 PRONOUN、人称候选≥2）', file=sys.stderr)
    good = ((r1, r2, r3, r4) == (1, 0, 0, 1)
            and 'OBJECT_STATE' in kinds and 'PRONOUN' in kinds
            and 'PRONOUN' in keep_kinds and pronouns >= 2)
    return 0 if good else 1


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
