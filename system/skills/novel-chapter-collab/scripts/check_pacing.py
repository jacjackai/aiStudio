#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 〔已退役 2026-11-06〕作者裁决「章末钩子退役」：本脚本连同钩子四型判型／同型轮换闸一并退役，
# 仅作历史复现，不作执行口径。裁决依据＝projects/001_空心纪元/讨论记录_2026-11-06_章末钩子退役.md；
# 契约层改动见 projects/001_空心纪元/验收变量.md §7.4 作废注记、outline/第一卷章节大纲.md §2 第九栏。
# 代码与历史 JSON（outline/第一卷节奏评分表v9.json、outline/第一卷钩子定型修码前基线v9.json）一律不动。
"""卷级节奏（pacing）机检闸（已退役，仅作历史复现）。原用途：大纲定稿提案落盘前必跑，硬伤未清零不得称「定稿」。

评分表 JSON 格式（每章一条，键为章号字符串）：
  {"1": {"NI":4,"CE":3,"GP":2,"hook":"代价","flip":0,"breath":1}, ...}
  NI 新信息量／CE 冲突升级量／GP 目标接近度，各 0—10；flip=本章有无期待翻转；
  breath=本章是否为喘息段。hook 可省略，改用 --outline 由接缝表机械定型。

用法:
  check_pacing.py SCORES.json [--scores2 对席.json] [--outline 大纲.md]
                  [--exception 20-26] [--neutral 18,19] [--hook-override 15=关系]
退出码：0 无硬伤（或硬伤已获作者明示接受）｜2 有硬伤｜3 输入错误、缺手判或缺接受出处
"""
import argparse
import json
import math
import re
import sys

W = {'NI': .25, 'CE': .50, 'GP': .25}
# 冻结口径（issue #19 六条规则，2026-11-05 修码）：钩子型取「首个含可识别行动动词的独立行动子句」内
# 最早的行动动词，不是回扫整格取最早命中词；类别优先序只在同一短语并列时作 tie-break；
# 动词前出现「其后／随后／之后／然后」的，属原文自标的后续事项，不得抢作首行动。
LEX = [('威胁', ['突袭', '拒交', '反击', '摧毁', '夺回', '封路', '停摆', '开枪', '压制', '压向', '逼']),
       ('代价', ['接诊', '送', '安排', '分配', '处理', '结账', '承担', '撤离', '保护', '接管',
             '转找', '取', '回应', '救治', '组织']),
       ('线索', ['核对', '追查', '查记录', '质问', '对质', '拆开', '复述', '审定']),
       ('关系', ['去留', '立场', '承认', '授权', '谈定', '带回', '索要'])]
FRAMING = ['突袭第一波', '突袭第二波']
CLAUSE_SEP = '，。；：、！？／/'
SEQ_MARKS = ('其后', '随后', '之后', '然后')


def die(msg):
    print(msg, file=sys.stderr)
    sys.exit(3)


def load(path):
    try:
        d = json.load(open(path, encoding='utf-8'))
    except Exception as e:
        die(f'{path} 读取失败：{e}')
    out = {}
    for k, v in d.items():
        n = int(k)
        miss = [c for c in ('NI', 'CE', 'GP') if c not in v]
        if miss:
            die(f'{path} 第{n}章缺字段 {miss}（需 NI/CE/GP）')
        for c in ('NI', 'CE', 'GP'):
            if not 0 <= v[c] <= 10:
                die(f'{path} 第{n}章 {c}={v[c]} 越界（0—10）')
        out[n] = dict(v, Y=round(sum(v[c] * W[c] for c in W), 2))
    if sorted(out) != list(range(1, len(out) + 1)):
        die(f'{path} 章号不连续，应从 1 到 {len(out)}')
    return out


def seam_table(md):
    """取接缝表的「下章首行动」列：| A→B | 承接 | 首行动 | 等级 |"""
    rows, head = {}, None
    for line in open(md, encoding='utf-8'):
        m = re.match(r'^\|\s*(\d+)\s*→\s*(\d+)\s*\|', line.strip())
        if m:
            c = [x.strip() for x in line.strip().strip('|').split('|')]
            if len(c) >= 4:
                rows[int(m.group(1))] = c[2]
            continue
        if '→' in line and head is None and line.strip().startswith('|'):
            head = [x.strip() for x in line.strip().strip('|').split('|')]
    if not rows:
        die(f'{md} 里找不到接缝表（需 | A→B | 承接 | 下章首行动 | 等级 |）')
    return rows


def clauses(txt):
    """按分隔符切独立行动子句，返回 (起, 止) 且下标对齐 txt，便于报出整格内定位。"""
    spans, start = [], 0
    for i, ch in enumerate(txt):
        if ch in CLAUSE_SEP:
            spans.append((start, i))
            start = i + 1
    spans.append((start, len(txt)))
    return spans


def type_from_action(first):
    txt = first
    for f in FRAMING:
        txt = txt.replace(f, '')
    for a, b in clauses(txt):
        clause = txt[a:b]
        if not clause.strip():
            continue
        hits = []
        for ci, (name, kws) in enumerate(LEX):
            for k in kws:
                i = clause.find(k)
                if i < 0 or any(m in clause[:i] for m in SEQ_MARKS):
                    continue
                hits.append((a + i, ci, name, k))
        if hits:
            i, _, name, k = sorted(hits)[0]
            return name, f'第{i + 1}字「{k}」'
    return None, '未命中'


def runs_flag(seq, pred, minlen):
    """连续 pred 值相同且长度≥minlen 的段，返回 (起, 止, 值)。"""
    ks = sorted(seq)
    out, cur = [], 0
    for i in range(1, len(ks) + 1):
        stop = i == len(ks) or pred(ks[i]) != pred(ks[cur])
        if stop:
            if i - cur >= minlen:
                out.append((ks[cur], ks[i - 1], pred(ks[cur])))
            cur = i
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('scores')
    ap.add_argument('--scores2')
    ap.add_argument('--outline')
    ap.add_argument('--exception', action='append', default=[], help='不计入钩子三连的章段，如 20-26')
    ap.add_argument('--neutral', default='', help='喘息章等不计连数的章号，逗号分隔')
    ap.add_argument('--hook-override', action='append', default=[], help='手判定型：N=型（须在判词里引同一栏）')
    ap.add_argument('--accept', action='append', default=[], help='作者明示接受的硬伤名，如 不换气')
    ap.add_argument('--accept-src', default='', help='该接受的判词出处（issue 号＋日期），缺即拒跑')
    a = ap.parse_args()

    S = load(a.scores)
    if a.outline:
        seams = seam_table(a.outline)
        missing = [n for n in S if n < max(seams) and n not in seams]
        if missing:
            print(f'  注意：接缝表缺 {missing}，这些章的钩子沿用评分表')
        for n, first in seams.items():
            if n in S:
                t, why = type_from_action(first)
                S[n]['hook_auto'] = t
                S[n]['hook_src'] = first
                if t is None:
                    print(f'  {n:02d}→{n+1:02d} 首行动「{first[:28]}」未命中动词表，需手判')
    for spec in a.hook_override:
        n, t = spec.split('=')
        S[int(n)]['hook'] = t
        S[int(n)]['hook_overridden'] = True
    neutral = {int(x) for x in a.neutral.split(',') if x.strip()}
    exc = set(neutral)
    for e in a.exception:
        lo, hi = e.split('-')
        exc |= set(range(int(lo), int(hi) + 1))
    need = []
    if a.outline:
        seams_n = set()  # 已被接缝表覆盖的章
        for line in open(a.outline, encoding='utf-8'):
            m = re.match(r'^\|\s*(\d+)\s*→\s*(\d+)\s*\|', line.strip())
            if m:
                seams_n.add(int(m.group(1)))
        untyped = sorted(n for n in seams_n
                         if n in S and not S[n].get('hook_auto') and not S[n].get('hook_overridden'))
        if untyped:
            die(f'第{untyped}章的「下章首行动」未命中动词表：必须用 --hook-override N=型 手判'
                f'并在判词里引同一栏的理由；不许回落到评分表自报的标签')
    for n in S:
        # 冻结口径优先：接缝表能定型的，一律用接缝表；评分表自报的 hook 只在无接缝表时用
        if a.outline and S[n].get('hook_auto') and not S[n].get('hook_overridden'):
            S[n]['hook'] = S[n]['hook_auto']
        elif S[n].get('hook') is None:
            S[n]['hook'] = S[n].get('hook_auto')
        if S[n].get('hook') is None:
            need.append(n)
    if need:
        last = max(S)
        if need == [last] and not S[last].get('hook_auto'):
            die(f'末章第{last}章没有下一章，钩子型须在评分表里给出（跨卷钩子标「跨卷」）')
        die(f'第{need}章首行动未命中动词表：必须用 --hook-override N=型 手判，'
            f'并在判词里引同一栏的理由（不许留空，也不许回落到自报标签）')

    hard, soft = [], []
    ks = sorted(S)
    Y = {n: S[n]['Y'] for n in ks}
    CE = {n: S[n]['CE'] for n in ks}
    mean_y = round(sum(Y.values()) / len(ks), 2)

    # G1 停滞区
    run, runs = 0, []
    for n in ks:
        run = run + 1 if Y[n] < 4 else 0
        if run == 5:
            runs.append((n - 4, n))
    for lo, hi in runs:
        (hard if hi - lo + 1 >= 15 else soft).append(f'停滞区 Y<4：第{lo}—{hi}章（连续{hi-lo+1}章）')
    # G2 平段
    run, plateaus = 1, []
    for i in range(1, len(ks)):
        run = run + 1 if abs(Y[ks[i]] - Y[ks[i - 1]]) < 0.5 else 1
        if run == 3:
            plateaus.append((ks[i - 2], ks[i]))
    for lo, hi in plateaus:
        soft.append(f'平段 |ΔY|<0.5：第{lo}—{hi}章起（推进度挤成缓坡）')
    # G3 高压不换气
    run, peak = 0, []
    for n in ks:
        run = run + 1 if CE[n] >= 9 and not S[n].get('breath') else 0
        if run >= 5:
            if peak and peak[-1][1] == n - 1:
                peak[-1] = (peak[-1][0], n)
            else:
                peak.append((n - run + 1, n))
    for lo, hi in peak:
        hard.append(f'不换气：第{lo}—{hi}章 CE≥9 且无喘息段（连续{hi-lo+1}章）')
    # G4 钩子同型三连
    seq = {n: S[n]['hook'] for n in ks if n not in exc}
    for lo, hi, t in runs_flag(seq, lambda x: seq[x], 3):
        hard.append(f'钩子同型三连：第{lo}—{hi}章 {t}型（限定例外段与喘息章已排除）')
    # G5 翻转断档
    nf = {n: (1 if S[n].get('flip') else 0) for n in ks}
    for lo, hi, v in runs_flag(nf, lambda n: nf[n], 3):
        if v == 0:
            soft.append(f'连续无期待翻转：第{lo}—{hi}章')

    mix = {}
    for n in ks:
        mix[S[n]['hook']] = mix.get(S[n]['hook'], 0) + 1
    print(f'章数 {len(ks)}｜全卷均值 Y={mean_y}｜钩子配比 {mix}')
    print(f'低点 {[f"{n}={Y[n]}" for n in ks if Y[n] < 4] or "无（Y<4 为零）"}')

    if a.scores2:
        T = load(a.scores2)
        common = [n for n in ks if n in T]
        cells = [(S[n][c] - T[n][c]) for n in common for c in W]
        ys, yt = [S[n]['Y'] for n in common], [T[n]['Y'] for n in common]
        my, mt = sum(ys) / len(ys), sum(yt) / len(yt)
        den = math.sqrt(sum((p - my) ** 2 for p in ys) * sum((q - mt) ** 2 for q in yt))
        num = sum((p - my) * (q - mt) for p, q in zip(ys, yt))
        r = num / den if den else 0.0
        d = round(sum(abs(x) for x in cells) / len(cells), 2)
        print(f'两席对比（{len(common)} 章）：单元平均差 {d}｜最大差 {max(abs(x) for x in cells)}｜r={round(r,3)}')
        if d > 0.5 or max(abs(x) for x in cells) > 2.0:
            hard.append(f'两席读数未收敛：平均差 {d}／最大单元差 {max(abs(x) for x in cells)}，须逐格对质锚点，不投票')

    acc = []
    if a.accept:
        if not a.accept_src:
            die('--accept 必须配 --accept-src 出处（issue 号＋日期）：作者没明示的接受不算放行')
        keep = []
        for x in hard:
            if any(x.startswith(k) for k in a.accept):
                acc.append(f'{x} ← 作者已接受（{a.accept_src}）')
            else:
                keep.append(x)
        hard = keep
    print('\n硬伤（清零才能定稿）：' if hard else '\n硬伤：无')
    for x in hard:
        print(f'  ✗ {x}')
    print('软风险（如实呈作者，不自动修）：' if soft else '软风险：无')
    for x in soft:
        print(f'  · {x}')
    for x in acc:
        print(f'  ✓ 已接受：{x}')
    print(f'\n例外口径：不计连数 {sorted(exc) or "无"}｜手判定型 {a.hook_override or "无"}'
          + (f'｜作者接受 {a.accept}（出处 {a.accept_src}）' if a.accept else ''))
    return 2 if hard else 0


if __name__ == '__main__':
    sys.exit(main())
