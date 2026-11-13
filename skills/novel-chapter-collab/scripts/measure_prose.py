#!/usr/bin/env python3
"""measure_prose.py — 全口径叙事读数（2026-11-13，P1-5）

纯统计、非判官：自动产出五项并与上一版同比，堵住「收官只报有利口径」。
不设判退阈值、不抬字数档、不设对白配额、不进机检；口径缺失＝报告不完整。

五项：
  对白字重 dialogue_weight       引号内字数／去空白总字数 ×100
  每千字对话轮 rounds_per_kchar  对话轮数／去空白总字数 ×1000
  平均段长 avg_para_len          去空白总字数／非空段数
  对白起头占比 dialogue_start_pct  以对白引号起头的段／非空段数 ×100
  章间方差 weight_variance       各章对白字重的总体方差（另报极差 weight_range）

用法：
  measure_prose.py <章节.md...> [--compare <上一版目录>] [--json]
  measure_prose.py --self-test
rc：0=统计完成（有偏离读数也 rc 0）；3=文件错；4=用法错
"""
import argparse
import json
import os
import re
import sys
import tempfile

QUOTE_RE = re.compile(r'“([^”]*)”')
FIELDS = ('dialogue_weight', 'rounds_per_kchar', 'avg_para_len',
          'dialogue_start_pct', 'weight_variance')
LABELS = {
    'dialogue_weight': '对白字重 %',
    'rounds_per_kchar': '每千字对话轮',
    'avg_para_len': '平均段长',
    'dialogue_start_pct': '对白起头占比 %',
    'weight_variance': '章间对白字重方差',
}


def measure(paths):
    per, tot_chars, tot_dlg, tot_rounds, tot_paras, dlg_start = [], 0, 0, 0, 0, 0
    for p in paths:
        with open(p, encoding='utf-8') as f:
            raw = f.read()
        paras = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        chars = len(re.sub(r'\s', '', raw))
        quotes = QUOTE_RE.findall(raw)
        dlg = sum(len(q) for q in quotes)
        ds = sum(1 for x in paras if x.startswith('“'))
        w = dlg / chars * 100 if chars else 0.0
        per.append({'file': os.path.basename(p), 'chars': chars,
                    'paras': len(paras), 'rounds': len(quotes),
                    'dialogue_weight': round(w, 2)})
        tot_chars += chars
        tot_dlg += dlg
        tot_rounds += len(quotes)
        tot_paras += len(paras)
        dlg_start += ds
    weights = [x['dialogue_weight'] for x in per]
    mean = sum(weights) / len(weights) if weights else 0.0
    var = sum((w - mean) ** 2 for w in weights) / len(weights) if weights else 0.0
    agg = {
        'chapters': len(per), 'chars': tot_chars, 'paras': tot_paras,
        'dialogue_weight': round(tot_dlg / tot_chars * 100, 2) if tot_chars else 0.0,
        'rounds_per_kchar': round(tot_rounds / tot_chars * 1000, 2) if tot_chars else 0.0,
        'avg_para_len': round(tot_chars / tot_paras, 2) if tot_paras else 0.0,
        'dialogue_start_pct': round(dlg_start / tot_paras * 100, 2) if tot_paras else 0.0,
        'weight_variance': round(var, 2),
        'weight_range': [round(min(weights), 2), round(max(weights), 2)] if weights else [],
    }
    return agg, per


def fmt(title, agg, delta=None):
    print(f'=== {title}（{agg["chapters"]} 章／{agg["chars"]} 字）===')
    for k in FIELDS:
        d = '' if delta is None else f'  同比 {delta[k]:+.2f}'
        print(f'  {LABELS[k]:<16} {agg[k]:>9.2f}{d}')
    print(f'  章间对白字重极差  {agg["weight_range"]}')


def run(args):
    try:
        cur, per = measure(args.chapters)
    except OSError as e:
        print(f'[ERR] {e}')
        return 3
    base = delta = None
    warnings = []
    if args.compare:
        pairs = [os.path.join(args.compare, os.path.basename(p)) for p in args.chapters]
        missing = [p for p in pairs if not os.path.isfile(p)]
        if missing:
            warnings.append(f'WARN 上一版缺 {len(missing)} 个同名章文件，同比按现有文件计算')
            pairs = [p for p in pairs if os.path.isfile(p)]
        if pairs:
            base, _ = measure(pairs)
            delta = {k: round(cur[k] - base[k], 2) for k in FIELDS}
        else:
            warnings.append('WARN 上一版无可比对文件，同比缺失＝报告不完整')
    else:
        warnings.append('WARN 未给 --compare：同比缺失＝报告不完整（不是判退）')
    for w in warnings:
        print(w)
    fmt('当前版', cur, delta)
    if args.json:
        print(json.dumps({'current': cur, 'baseline': base, 'delta': delta,
                          'per_chapter': per, 'warnings': warnings},
                         ensure_ascii=False))
    return 0


def self_test():
    d = tempfile.mkdtemp(prefix='measure_')
    old = os.path.join(d, 'old')
    new = os.path.join(d, 'new')
    os.makedirs(old)
    os.makedirs(new)
    for i in (1, 2):
        open(os.path.join(old, f'第{i:02d}章.md'), 'w', encoding='utf-8').write(
            f'# 第{i:02d}章\n\n' + '他沿着墙根走了一路，把看见的门牌都记下来。' * 6 + '\n')
        open(os.path.join(new, f'第{i:02d}章.md'), 'w', encoding='utf-8').write(
            f'# 第{i:02d}章\n\n“去哪儿？”\n\n“巷口。”\n\n“几时回？”\n\n“天黑前。”\n'
            + '他沿着墙根走了一路，把看见的门牌都记下来。' * 3 + '\n')
    paths = [os.path.join(new, f'第{i:02d}章.md') for i in (1, 2)]
    a = argparse.Namespace(chapters=paths, compare=old, json=True)
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = run(a)
    line = buf.getvalue().strip().splitlines()[-1]
    data = json.loads(line)
    ok = (rc == 0 and data['delta']['dialogue_weight'] > 0
          and all(k in data['current'] for k in FIELDS)
          and len(data['per_chapter']) == 2)
    print(f'SELF-TEST rc={rc} 对白字重同比={data["delta"]["dialogue_weight"]:+.2f}'
          f'（期望 >0 且五项齐全）', file=sys.stderr)
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description='全口径叙事读数（纯统计、非判官）')
    ap.add_argument('chapters', nargs='*', help='章节正文 .md')
    ap.add_argument('--compare', help='上一版正文目录（按同名章文件比对）')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    if not a.chapters:
        print('ERR 需至少一个章节文件', file=sys.stderr)
        return 4
    return run(a)


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        sys.exit(self_test())
    sys.exit(main())
