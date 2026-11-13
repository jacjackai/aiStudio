#!/usr/bin/env python3
"""check_state_transition.py — 章末状态回流核对（2026-11-13，总则 §2.4 配套）

用途：把「章末有效状态」从悬空条款变成可回读的载体。规划席在逐章分配表里
维护四字段状态快照，验收席收章后回读；本脚本核对跨章状态是否被重新打开。

要阻止的缺陷（跨作品可复现的形态）：
  相邻两章把同一段事件各写一遍，前一章已收束、后一章又从返程途中重写，
  而首尾文字仍然接得住 —— 只验「接缝文字」的闸看不见这件事。

通用性：状态表、词表、章文件名模板全部由作品层经参数传入；
脚本不内置任何作品专名、章号、路径或默认词表。未配置词表时显式报「未配置」，
不得把「没扫」当成「扫过且通过」。

状态表 JSON（顶层数组；路径由 <书>/验收变量.md「结构锚点」槽自报）：
[
  {"id": "S1", "chapter": 13, "event": "事件标签（作品层自填）",
   "first_occurrence": true,       // 本章是否为该事件首次发生
   "closed": true,                 // 本章末该事件是否已收束
   "expected_next": "unchanged",  // 规划席预期：unchanged | any
   "actual_next": "reopened",     // 验收席回读：unchanged | reopened | null=未回读
   "present": ["在场者"], "situation": "局面", "objects": {"物件": "归属"},
   "constraints": ["仍生效限制"],
   "evidence_line": 117}
]

四字段快照＝在场者／局面／物件归属／仍生效限制；落逐章分配表一列，
不进卡面、不给写手、不新增交付物。

正文词表配置 JSON（可选，--config）：
{
  "close_markers": ["收束动词或短句"],
  "reopen_markers": ["重开／进行态动词或短句"],
  "tail_lines": 8,
  "head_paras": 3,
  "pattern": "第{n:02d}章.md"
}

判定（一律「定位非判官」，只报候选，不判退正文、不改稿、不要求写手登记）：
  EVENT_DUPLICATE   同一 event 被多章标为首次发生
  STATE_REOPEN      closed 条目的验收回读为 reopened（含 expected_next 冲突）
  STATE_UNVERIFIED  closed 条目尚未回读
  STATE_UNCHANGED   本章声明有事件发生，四字段快照却与上一章逐字全同（流水账形态）
  TEXT_REOPEN       前章末命中收束词、后章开卷段命中重开词（正文通道）

EVENT_DUPLICATE 只按事件标签判重，不承担语义判重；STATE_UNCHANGED 只报
「四格填满但状态没变」的形式候选，状态变化是否真实发生仍由独立判词人回读。

用法：
  check_state_transition.py --state-table <快照.json> \
      [--chapters-dir <正文目录> --config <词表.json> --pattern '<模板>'] [--json]
  check_state_transition.py --self-test
rc：0=无候选；1=有候选待人工核；2=状态表格式错；3=文件错；4=用法错
"""
import argparse
import json
import os
import sys
import tempfile

DEFAULT_PATTERN = '第{n:02d}章.md'
DEFAULT_TAIL_LINES = 8
DEFAULT_HEAD_PARAS = 3
SNAPSHOT_FIELDS = ('present', 'situation', 'objects', 'constraints')
EMPTY_VALUES = (None, '', [], {})


def snapshot_of(row):
    """四字段快照的可比表示；与字段顺序无关，dict 排序后序列化。"""
    return tuple(json.dumps(row.get(k), ensure_ascii=False, sort_keys=True)
                 for k in SNAPSHOT_FIELDS)


def has_snapshot(row):
    return any(row.get(k) not in EMPTY_VALUES for k in SNAPSHOT_FIELDS)


def unchanged_hits(rows):
    """流水账形态：本章声明有事件，四字段却与上一章逐字全同。

    按章分组、每章取最后一条有快照的记录作代表；上一章没有快照时不比较
    （缺登记属另一种缺口，不在此报）。定位非判官：同样的快照也可能真的
    什么都没发生，须回原文判事件是否成立。
    """
    by_chapter = {}
    for r in rows:
        n = r.get('chapter')
        if isinstance(n, int):
            by_chapter.setdefault(n, []).append(r)
    hits = []
    prev = None  # (章号, 快照, 上一章是否填了快照)
    for n in sorted(by_chapter):
        group = by_chapter[n]
        rep = next((r for r in reversed(group) if has_snapshot(r)), group[-1])
        snap = snapshot_of(rep)
        filled = has_snapshot(rep)
        declares_event = any((r.get('event') or '').strip()
                             and r.get('first_occurrence') is True for r in group)
        if prev and prev[2] and filled and declares_event and snap == prev[1]:
            hits.append({
                'kind': 'STATE_UNCHANGED', 'chapter': n, 'prev_chapter': prev[0],
                'event': rep.get('event'),
                'text': '本章声明有事件发生，四字段快照却与上一章全同；回原文判状态是否真的变化',
            })
        prev = (n, snap, filled)
    return hits


def load_json(path, label):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f), None
    except FileNotFoundError:
        return None, f'{label}不存在：{path}'
    except Exception as e:
        return None, f'{label}读取失败：{e}'


def chapter_path(chapters_dir, pattern, n):
    for fmt in ('{n:02d}', '{n}'):
        if fmt in pattern:
            return os.path.join(chapters_dir, pattern.format(n=n))
    return os.path.join(chapters_dir, pattern.format(n=n))


def paragraphs(path):
    with open(path, encoding='utf-8') as f:
        return [ln.strip() for ln in f if ln.strip()]


def structural_hits(rows):
    hits = []
    by_event = {}
    for r in rows:
        ev = (r.get('event') or '').strip()
        if ev:
            by_event.setdefault(ev, []).append(r)
    for ev, group in by_event.items():
        firsts = [r for r in group if r.get('first_occurrence') is True]
        if len(firsts) > 1:
            hits.append({
                'kind': 'EVENT_DUPLICATE', 'event': ev,
                'chapters': [r.get('chapter') for r in firsts],
                'text': '同一事件被多章标为首次发生，回原文判是否把一段事写了两遍',
            })
    for r in rows:
        if r.get('closed') is not True:
            continue
        actual = r.get('actual_next')
        if actual == 'reopened':
            hits.append({
                'kind': 'STATE_REOPEN', 'chapter': r.get('chapter'),
                'id': r.get('id'), 'event': r.get('event'),
                'expected': r.get('expected_next'), 'actual': actual,
                'text': '本章末已收束的状态在下一章被重新打开',
            })
        elif actual in (None, '', 'unknown'):
            hits.append({
                'kind': 'STATE_UNVERIFIED', 'chapter': r.get('chapter'),
                'id': r.get('id'), 'event': r.get('event'),
                'text': '本章末收束状态尚无验收回读，不能记为已核对',
            })
    hits.extend(unchanged_hits(rows))
    return hits


def text_hits(rows, chapters_dir, pattern, cfg):
    close_markers = cfg.get('close_markers') or []
    reopen_markers = cfg.get('reopen_markers') or []
    if not close_markers or not reopen_markers:
        return [], 'WARN 未配置正文词表（close_markers／reopen_markers），正文通道跳过；不得把未扫当作通过'
    tail_n = int(cfg.get('tail_lines', DEFAULT_TAIL_LINES))
    head_n = int(cfg.get('head_paras', DEFAULT_HEAD_PARAS))
    hits = []
    seen = set()
    for r in rows:
        if r.get('closed') is not True:
            continue
        n = r.get('chapter')
        if not isinstance(n, int) or n in seen:
            continue
        seen.add(n)
        p1 = chapter_path(chapters_dir, pattern, n)
        p2 = chapter_path(chapters_dir, pattern, n + 1)
        if not (os.path.isfile(p1) and os.path.isfile(p2)):
            continue
        prev_paras = paragraphs(p1)
        next_paras = paragraphs(p2)
        tail = '｜'.join(prev_paras[-tail_n:])
        head = '｜'.join(next_paras[:head_n])
        c_hit = [w for w in close_markers if w in tail]
        r_hit = [w for w in reopen_markers if w in head]
        if c_hit and r_hit:
            hits.append({
                'kind': 'TEXT_REOPEN', 'chapter': n, 'next_chapter': n + 1,
                'close_markers': c_hit, 'reopen_markers': r_hit,
                'text': '前章末收束形态与后章开卷进行态同现，回原文判是否同一事件被重写',
            })
    return hits, None


def run(args):
    rows, err = load_json(args.state_table, '状态表')
    if err:
        print(f'[ERR] {err}')
        return 3
    if not isinstance(rows, list):
        print('[ERR] 状态表顶层须为数组')
        return 2
    warnings = []
    hits = structural_hits(rows)
    pattern = args.pattern
    if args.chapters_dir:
        if args.config:
            cfg, err = load_json(args.config, '词表配置')
            if err:
                print(f'[ERR] {err}')
                return 3
            if not isinstance(cfg, dict):
                print('[ERR] 词表配置顶层须为对象')
                return 2
            pattern = cfg.get('pattern') or pattern
            extra, warn = text_hits(rows, args.chapters_dir, pattern, cfg)
            hits.extend(extra)
            if warn:
                warnings.append(warn)
        else:
            warnings.append('WARN 给了 --chapters-dir 但未给 --config，正文通道未运行')
    for w in warnings:
        print(w)
    if not hits:
        print(f'—— {len(rows)} 条章末状态快照，无跨章重开候选。')
    else:
        for h in hits:
            loc = h.get('chapter')
            if loc is None:
                loc = '、'.join(str(x) for x in h.get('chapters', [])) or '-'
            print(f"★{h['kind']} 章{loc} {h.get('event') or ''}｜{h['text']}")
        print(f'—— {len(rows)} 条快照，候选 {len(hits)} 项（定位非判官，回原文核）')
    if args.json:
        print(json.dumps({'rows': len(rows), 'hits': hits,
                          'warnings': warnings, 'total': len(hits)},
                         ensure_ascii=False))
    return 1 if hits else 0


def self_test():
    d = tempfile.mkdtemp(prefix='state_trans_')
    table = os.path.join(d, 'states.json')
    cfg = os.path.join(d, 'cfg.json')
    ch1 = os.path.join(d, '第01章.md')
    ch2 = os.path.join(d, '第02章.md')
    ch3 = os.path.join(d, '第03章.md')
    json.dump([
        {'id': 'S1', 'chapter': 1, 'event': '返程收束', 'first_occurrence': True,
         'closed': True, 'expected_next': 'unchanged', 'actual_next': 'reopened',
         'evidence_line': 9},
        {'id': 'S2', 'chapter': 2, 'event': '返程收束', 'first_occurrence': True,
         'closed': False, 'expected_next': 'any', 'actual_next': None,
         'evidence_line': 3},
        {'id': 'S3', 'chapter': 2, 'event': '另起一事', 'first_occurrence': True,
         'closed': True, 'expected_next': 'unchanged', 'actual_next': None,
         'present': ['角色一'], 'situation': '仍在屋里',
         'objects': {'物件': '柜面'}, 'constraints': ['门已落闩'],
         'evidence_line': 8},
        # 流水账：本章声明「又一日」发生，四字段却逐字复制上一章。
        {'id': 'S4', 'chapter': 3, 'event': '又一日', 'first_occurrence': True,
         'closed': False, 'expected_next': 'any', 'actual_next': None,
         'present': ['角色一'], 'situation': '仍在屋里',
         'objects': {'物件': '柜面'}, 'constraints': ['门已落闩'],
         'evidence_line': 3},
    ], open(table, 'w', encoding='utf-8'), ensure_ascii=False)
    json.dump({'close_markers': ['落了闩', '回来了就好'],
               'reopen_markers': ['出巷口', '一切顺利'],
               'tail_lines': 3, 'head_paras': 2, 'pattern': '第{n:02d}章.md'},
              open(cfg, 'w', encoding='utf-8'), ensure_ascii=False)
    open(ch1, 'w', encoding='utf-8').write(
        '# 第01章\n\n天黑了。\n\n她把门落了闩。\n\n回来了就好，没有人回头去看。\n')
    open(ch2, 'w', encoding='utf-8').write(
        '# 第02章\n\n出巷口的时候，一切顺利。\n\n路还长。\n')
    open(ch3, 'w', encoding='utf-8').write('# 第03章\n\n天亮了。\n')
    sys.argv = ['check_state_transition.py', '--state-table', table,
                '--chapters-dir', d, '--config', cfg]
    rc = run(argparse.Namespace(state_table=table, chapters_dir=d, config=cfg,
                                pattern=DEFAULT_PATTERN, json=False))
    hits = structural_hits(json.load(open(table, encoding='utf-8')))
    kinds = {h['kind'] for h in hits}
    need = {'EVENT_DUPLICATE', 'STATE_REOPEN', 'STATE_UNVERIFIED', 'STATE_UNCHANGED'}
    print(f'SELF-TEST rc={rc} 结构命中={sorted(kinds)}（期望 rc=1 且含四类）',
          file=sys.stderr)
    return 0 if rc == 1 and need <= kinds else 1


def main():
    ap = argparse.ArgumentParser(description='章末状态回流核对（定位非判官）')
    ap.add_argument('--state-table', help='四字段状态快照 JSON')
    ap.add_argument('--chapters-dir', help='正文目录（配合 --config 启用正文通道）')
    ap.add_argument('--config', help='正文词表配置 JSON')
    ap.add_argument('--pattern', default=DEFAULT_PATTERN, help='章文件名模板，{n}／{n:02d}')
    ap.add_argument('--json', action='store_true', help='附加一行 JSON 汇总')
    a = ap.parse_args()
    if not a.state_table:
        print('ERR 需 --state-table', file=sys.stderr)
        return 4
    return run(a)


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        sys.exit(self_test())
    sys.exit(main())
