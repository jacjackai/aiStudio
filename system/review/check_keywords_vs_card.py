#!/usr/bin/env python3
"""check_keywords_vs_card.py — 禁词表对卡校验（2026-11-09 qoder 复盘提案②，立即改级）

背景：v9-06 keywords 表误禁出场人物（头目/角色5/角色1），机检 rc 2 假警报——
禁词表由规划席手工维护，与卡面出场名单脱节。本脚本把两者的对账机检化。

查项：
  1. 禁词 ∩ 出场人物 ＝ ∅：卡面出场人物命中禁词表 → FAIL（会假警报）
  2. 不出场人物 ⊆ 禁词表：卡面声明「不出场」的具名人物未入禁词表 → WARN（防漏禁串扰）
     仅对「人物名册内的人名」生效——不出场行写的是人名才查；非人物条目（如
     「头目不出场，不命名」这类职能指代）跳过。

用法：check_keywords_vs_card.py <卡文件.md> <keywords 文件> [--roster 人物名册文件]
      --roster 提供人物总表/名册纯文本（用于判断「不出场」条目是否为具名人物；
      缺省则凡「不出场」行内出现的名字一律按人物处理）
rc：0=通过（WARN 不计）；2=有 FAIL；3=文件错；4=用法错
"""
import argparse
import json
import re
import sys


def strip_ws(text):
    return re.sub(r'(?a:\s)', '', text)


def split_sections(text):
    sections, current = {}, '_preamble'
    for line in text.splitlines():
        m = re.match(r'^##\s+(.+?)\s*$', line)
        if m:
            current = m.group(1)
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    return {k: '\n'.join(v) for k, v in sections.items()}


def parse_cast(section_text):
    """出场段 → (出场名单, 不出场名单)。列表项形如
    「- 名字——身份」/「- 名字（首现）——身份」/「- 头目（首现）——…」；
    「不出场」行形如「- 角色3、角色4、角色6不出场」。"""
    cast, absent = [], []
    for line in section_text.splitlines():
        s = line.strip()
        if not s.startswith('-'):
            continue
        s = s.lstrip('-').strip()
        if '不出场' in s:
            s2 = s.replace('不出场', '')
            for name in re.split(r'[、，,]', s2):
                name = name.strip()
                # 过滤修饰性尾注（如「头目不出场，不命名」切出的「不命名」，
                # 2026-11-11 实测对「不命名」误报 WARN）
                if name and not re.fullmatch(r'不命名|不命名者|无名|待定', name):
                    absent.append(name)
            continue
        name = re.split(r'[—–\-]{1,2}|（', s)[0].strip()
        name = re.sub(r'[（(].*$', '', name).strip()
        if name:
            cast.append(name)
    return cast, absent


def main():
    ap = argparse.ArgumentParser(description='禁词表对卡校验')
    ap.add_argument('card', help='章节卡 markdown 路径')
    ap.add_argument('keywords', help='keywords 禁词表路径')
    ap.add_argument('--roster', default='', help='人物名册纯文本（可选）')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    try:
        card = open(a.card, encoding='utf-8').read()
        kws = [w.strip() for w in open(a.keywords, encoding='utf-8').read().splitlines() if w.strip()]
    except OSError as e:
        print(f'文件错: {e}', file=sys.stderr)
        return 3

    sections = split_sections(card)
    cast_sec = next((v for k, v in sections.items() if '出场' in k), '')
    cast, absent = parse_cast(cast_sec)
    roster = open(a.roster, encoding='utf-8').read() if a.roster else ''

    fails, warns = [], []
    kw_set = set(kws)
    # 1. 禁词 ∩ 出场 ＝ ∅
    for name in cast:
        if name in kw_set:
            fails.append(f'出场人物「{name}」被误禁（机检会假警报）')
    # 2. 不出场具名人物 ⊆ 禁词表
    for name in absent:
        if roster and name not in roster:
            continue  # 非名册内人名（职能指代），跳过
        if name not in kw_set:
            warns.append(f'不出场人物「{name}」未入禁词表（防串扰漏禁）')

    report = {
        'card': a.card, 'keywords': a.keywords,
        'cast': cast, 'absent': absent,
        'fails': fails, 'warns': warns,
        'rc': 2 if fails else 0,
    }
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f'出场 {len(cast)} 人 / 不出场 {len(absent)} 人 / 禁词 {len(kws)} 条')
        for f in fails:
            print(f'[FAIL] {f}')
        for w in warns:
            print(f'[WARN] {w}')
        print('PASS' if report['rc'] == 0 else 'FAIL')
    return report['rc']


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        import tempfile
        card = tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, encoding='utf-8')
        card.write('# 样本卡\n\n## 出场\n\n- 角色2——主角\n- 角色5（首现）\n- 角色3、角色4不出场\n\n## 红线\n\n1. 废名不出现。\n\n## 执行边界与创作自由\n\n本卡约束分三类：必须满足、只规定结果、背景参考。自由。\n')
        card.close()
        kws = tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False, encoding='utf-8')
        kws.write('角色3\n角色4\n角色5\n')
        kws.close()
        sys.argv = ['check_keywords_vs_card.py', card.name, kws.name]
        rc = main()
        print('SELF-TEST rc=%d（期望 2：出场人物角色5被误禁）' % rc)
        sys.exit(0 if rc == 2 else 1)
    sys.exit(main())
