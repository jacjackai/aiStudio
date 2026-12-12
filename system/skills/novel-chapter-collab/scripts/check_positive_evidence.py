#!/usr/bin/env python3
"""check_positive_evidence.py — 卷末正向判词三行证据的形式校验（2026-11-13，P1-4）

要阻止的缺陷：正向要求（世界规则可观察落点／主角主动改变局面／钩由新事件构成）
停在「规划席自问 → 同席自判 → 卷末自写成立」，没有一条可回查的行号证据。

本脚本**只做形式校验**：三行是否齐备、行号是否存在、引文能否在正文该行回查。
不判语义、不判退正文、不改稿、不要求写手登记；写手交付物仍只有正文全文。

判词文件 Markdown 格式（章标题里首个整数作章号，兼容任意章标识）：
## 第21章　某标题
- 落点：L37「可观察落点引文」
- 主角动作→局面：L45「动作与局面变化引文」
- 钩：L112「新事件构成的章末钩引文」

三行键名可识别的同义写法：
  落点／正向落点／可观察落点
  主角／主动／动作→局面／促成
  钩／翻页／章末钩
引文用「」或“”均可；行号用 L数字。

用法：
  check_positive_evidence.py --verdict <判词.md> \
      [--chapters-dir <正文目录> --pattern '<章文件名模板>'] [--json]
  check_positive_evidence.py --self-test
rc：0=三行齐备且形式全过；1=有 GAP 待人工核；2=判词格式错；3=文件错；4=用法错
"""
import argparse
import contextlib
import io
import json
import os
import re
import sys
import tempfile

DEFAULT_PATTERN = '第{n:02d}章.md'
HEAD_RE = re.compile(r'^#{1,6}\s+(.+?)\s*$')
LINE_RE = re.compile(r'L\s*(\d+)')
QUOTE_RE = re.compile(r'[「“]([^」”]{2,})[」”]')
KEYS = {
    'landing': ('落点', '正向落点', '可观察落点'),
    'agency': ('主角', '主动', '动作→局面', '动作-局面', '促成'),
    'hook': ('钩', '翻页', '章末钩'),
}


def classify(text):
    for key, words in KEYS.items():
        if any(w in text for w in words):
            return key
    return None


def parse_verdict(path):
    """返回 {章号: {key: {'line': int, 'quote': str, 'raw': str}}}。"""
    with open(path, encoding='utf-8') as f:
        lines = f.read().splitlines()
    out, cur = {}, None
    for raw in lines:
        m = HEAD_RE.match(raw)
        if m:
            n = re.search(r'\d+', m.group(1))
            if n:
                cur = int(n.group(0))
                out.setdefault(cur, {})
            continue
        if cur is None or not raw.lstrip().startswith(('-', '*', '•')):
            continue
        key = classify(raw)
        if not key:
            continue
        lm = LINE_RE.search(raw)
        qm = QUOTE_RE.search(raw)
        out[cur][key] = {
            'line': int(lm.group(1)) if lm else None,
            'quote': qm.group(1).strip() if qm else '',
            'raw': raw.strip()[:160],
        }
    return out


def chapter_path(chapters_dir, pattern, n):
    for fmt in ('{n:02d}', '{n}'):
        if fmt in pattern:
            return os.path.join(chapters_dir, pattern.format(n=n))
    return os.path.join(chapters_dir, pattern.format(n=n))


def run(args):
    try:
        verdict = parse_verdict(args.verdict)
    except OSError as e:
        print(f'[ERR] 判词文件：{e}')
        return 3
    if not verdict:
        print('[ERR] 判词里没解析出任何章标题（标题须含数字）')
        return 2

    gaps = []
    for n, rows in sorted(verdict.items()):
        for key, label in (('landing', '可观察落点'), ('agency', '主角动作→局面'),
                           ('hook', '章末钩')):
            if key not in rows:
                gaps.append({'kind': 'MISSING_LINE', 'chapter': n, 'item': label,
                             'text': f'缺「{label}」一行'})
                continue
            r = rows[key]
            if r['line'] is None:
                gaps.append({'kind': 'MISSING_LINENO', 'chapter': n, 'item': label,
                             'text': f'{label}行缺 L行号：{r["raw"][:60]}'})
                continue
            if not args.chapters_dir:
                continue
            p = chapter_path(args.chapters_dir, args.pattern, n)
            if not os.path.isfile(p):
                gaps.append({'kind': 'CHAPTER_FILE_MISSING', 'chapter': n,
                             'item': label, 'text': f'正文文件不存在：{p}'})
                continue
            with open(p, encoding='utf-8') as f:
                body = f.read().splitlines()
            if r['line'] < 1 or r['line'] > len(body):
                gaps.append({'kind': 'LINE_OUT_OF_RANGE', 'chapter': n, 'item': label,
                             'text': f'L{r["line"]} 超出正文 {len(body)} 行'})
                continue
            q = r['quote']
            if len(q) >= 4:
                window = '｜'.join(body[max(0, r['line'] - 2):r['line'] + 1])
                if q not in window:
                    gaps.append({'kind': 'QUOTE_MISMATCH', 'chapter': n,
                                 'item': label,
                                 'text': f'L{r["line"]}±1 行回查不到引文：{q[:40]}'})
    for g in gaps:
        print(f"★{g['kind']} 章{g['chapter']} {g['item']}｜{g['text']}")
    print(f'—— {len(verdict)} 章判词，三行证据 GAP {len(gaps)} 项'
          f'（仅形式校验，不判语义、不判退）')
    if not args.chapters_dir:
        print('WARN 未给 --chapters-dir：只验三行齐备与 L行号格式，未回查正文')
    if args.json:
        print(json.dumps({'chapters': len(verdict), 'gaps': gaps,
                          'total': len(gaps)}, ensure_ascii=False))
    return 1 if gaps else 0


def self_test():
    d = tempfile.mkdtemp(prefix='pos_ev_')
    vd = os.path.join(d, 'verdict.md')
    ch1 = os.path.join(d, '第01章.md')
    ch2 = os.path.join(d, '第02章.md')
    open(ch1, 'w', encoding='utf-8').write(
        '# 第01章\n\n天黑了，门板上的烫印还在。\n\n她把钥匙拨进抽屉最里层。\n'
        '\n门外有人报了个数，队伍散了。\n')
    open(ch2, 'w', encoding='utf-8').write('# 第02章\n\n天亮了。\n')
    open(vd, 'w', encoding='utf-8').write(
        '## 第01章　测试\n'
        '- 落点：L3「门板上的烫印还在」\n'
        '- 主角动作→局面：L5「她把钥匙拨进抽屉最里层」\n'
        '- 钩：L7「门外有人报了个数」\n\n'
        '## 第02章　测试\n'
        '- 落点：L999「根本不在这行」\n'
        '- 钩：L2「天亮了」\n')
    a = argparse.Namespace(verdict=vd, chapters_dir=d, pattern=DEFAULT_PATTERN,
                           json=False)
    rc = run(a)
    parsed = parse_verdict(vd)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        a2 = argparse.Namespace(verdict=vd, chapters_dir=d,
                                pattern=DEFAULT_PATTERN, json=True)
        run(a2)
    last = buf.getvalue().strip().splitlines()[-1]
    data = json.loads(last)
    kinds = {g['kind'] for g in data['gaps']}
    need = {'MISSING_LINE', 'LINE_OUT_OF_RANGE'}
    print(f'SELF-TEST rc={rc} GAP类型={sorted(kinds)} 解析章数={len(parsed)}'
          f'（期望 rc=1、含缺行与越界）', file=sys.stderr)
    return 0 if rc == 1 and need <= kinds else 1


def main():
    ap = argparse.ArgumentParser(description='卷末正向判词三行证据形式校验')
    ap.add_argument('--verdict', help='卷末判词 Markdown')
    ap.add_argument('--chapters-dir', help='正文目录')
    ap.add_argument('--pattern', default=DEFAULT_PATTERN, help='章文件名模板')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    if not a.verdict:
        print('ERR 需 --verdict', file=sys.stderr)
        return 4
    return run(a)


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        sys.exit(self_test())
    sys.exit(main())
