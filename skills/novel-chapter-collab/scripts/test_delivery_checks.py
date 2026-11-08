#!/usr/bin/env python3
"""check_chapter_source.py 交付格式校验的边界样本（issue #25 P3 补证用）。

覆盖：六列表正常／转义竖线／未转义竖线／表头分隔行缺失与格数不符；
引文锚点跨 C1—C7 收录、概述性文字不误判、行号不符、跨行拼接、多处歧义；
人物核对段（缺段／行数不足／格数／锚点未命中／差异占位／合格／旧章不启用）；
字数自报只作旧稿诊断（不拦稿）。

用法：python3 test_delivery_checks.py；全部通过 rc 0，任一失败 rc 1。
"""
import importlib.util
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('chk', HERE / 'check_chapter_source.py')
chk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(chk)

HEAD = '| 项 | 值 | 备注 | 来源 | 状态 | 说明 |'
SEP = '|---|---|---|---|---|---|'
ROW = '| A | B | C | D | E | F |'


def body(table_rows, selfcheck=(), voice=()):
    lines = ['# 第04章　样本', '## 六列对照表', *table_rows]
    if voice:
        lines += ['## 人物核对', *voice]
    lines += ['## 交稿自查', *selfcheck]
    return '\n'.join(lines)


def ctx(table_rows, selfcheck=(), voice=()):
    b = body(table_rows, selfcheck, voice)
    return b.splitlines(), b


results = []


def case(name, ok, detail):
    results.append(ok)
    print(f'[{"PASS" if ok else "FAIL"}] {name}：{detail}')


rows, _ = ctx([HEAD, SEP, ROW])
ok, detail = chk.validate_table(rows)
case('T1 正常六列表', ok and '1 行数据行' in detail[0], detail[0])

rows, _ = ctx([HEAD, SEP, '| A | B \\| C | D | E | F | G |'])
ok, detail = chk.validate_table(rows)
cells, _, _ = chk.split_cells('| A | B \\| C | D | E | F | G |')
case('T2 转义竖线不切分', ok and len(cells) == 6, f'cells={len(cells)} {detail[0]}')

rows, _ = ctx([HEAD, SEP, '| A | B | C | D | E | F | G |'])
ok, detail = chk.validate_table(rows)
case('T3 未转义竖线多一格', not ok and any('7 格' in d for d in detail), '；'.join(detail)[:80])

rows, _ = ctx([HEAD, '|---|---|---|---|---|', ROW])
ok, detail = chk.validate_table(rows)
case('T4 分隔行 5 格', not ok and any('分隔行 5 格' in d for d in detail), '；'.join(detail)[:80])

rows, _ = ctx([HEAD, ROW])
ok, detail = chk.validate_table(rows)
case('T5 缺分隔行', not ok and any('缺分隔行' in d for d in detail), '；'.join(detail)[:80])

prose = ['第一行', '孙可可把送货单按在胸前。', '第三行', '远处，中继箱越过路肩。', '第五行']
sc = ['- **C2 免责闸**：L2「孙可可把送货单按在胸前」为当场动作。',
      '- **C5 章末六字段**：L4「远处，中继箱越过路肩」为可见状态。']
rows, b = ctx([HEAD, SEP, ROW], sc)
ok, detail, count, soft = chk.validate_anchors(b.splitlines(), prose)
case('T6 C2／C5 锚点均收录', ok and count == 2, f'count={count} {detail[0]}')

sc = ['- **C1 复盘闸**：L2 的动作型收束见正文，含 L80 的 L-004 司机自述。',
      '- **C3 对话闸**：见 L2，未复述原文。']
rows, b = ctx([HEAD, SEP, ROW], sc)
ok, detail, count, soft = chk.validate_anchors(b.splitlines(), prose)
case('T7 概述性文字不误判', ok and count == 0, f'count={count}')

sc = ['- **C1 复盘闸**：L5「孙可可把送货单按在胸前」行号不符。']
rows, b = ctx([HEAD, SEP, ROW], sc)
ok, detail, count, soft = chk.validate_anchors(b.splitlines(), prose)
case('T8 行号不符硬失败', not ok and any('行号不符' in d for d in detail), detail[0])

sc = ['- **C1 复盘闸**：L1「第一行孙可可把送货单」跨行拼接。']
rows, b = ctx([HEAD, SEP, ROW], sc)
ok, detail, count, soft = chk.validate_anchors(b.splitlines(), prose)
case('T9 跨行拼接硬失败', not ok and any('找不到' in d for d in detail), detail[0])

prose2 = ['孙可可把送货单按在胸前。', '孙可可把送货单按在胸前。', '第三行']
sc = ['- **C1 复盘闸**：L3「孙可可把送货单按在胸前」两处同文。']
rows, b = ctx([HEAD, SEP, ROW], sc)
ok, detail, count, soft = chk.validate_anchors(b.splitlines(), prose2)
case('T10 多处命中只报歧义', ok and soft == 1, detail[0])

sc = ['- **C2 免责闸**：L2：「孙可可把送货单按在胸前」为当场动作。']
rows, b = ctx([HEAD, SEP, ROW], sc)
ok, detail, count, soft = chk.validate_anchors(b.splitlines(), prose)
case('T11 冒号式锚点也收录', ok and count == 1, f'count={count}')

sc = ['**字数自检**：正文含标题，去除 ASCII 空白后 2563 字。']
rows, b = ctx([HEAD, SEP, ROW], sc)
rc = chk.validate_delivery(b, 4, prose, 2566, 'sample')
case('T12 字数自报只报告', rc == 0, f'rc={rc}')

rows, _ = ctx([HEAD, SEP, ROW, 'A | B | C | D | E | F |'])
ok, detail = chk.validate_table(rows)
case('T13 缺首竖线不被过滤', not ok and any('缺首竖线' in d for d in detail),
     '；'.join(detail)[:100])

VHEAD = '| 人物 | 卡片句法锚点 | 本章言行落点 | 与他人的差异（句法） | 结论 |'
VSEP = '|---|---|---|---|---|'
V1 = '| 孙可可 | 称呼用职务 | L2「孙可可把送货单按在胸前」 | 句长短促，对方连缀 | 通过 |'
V2 = '| 司机 | 先结论后条件 | L4「远处，中继箱越过路肩」 | 先铺条件再给结论 | 通过 |'

rows, b = ctx([HEAD, SEP, ROW])
rc = chk.validate_delivery(b, 4, prose, 2566, 'sample', require_voice=True)
case('T14 缺人物核对段硬失败', rc == 2, f'rc={rc}')

v = [VHEAD, VSEP, V1]
rows, b = ctx([HEAD, SEP, ROW], voice=v)
rc = chk.validate_delivery(b, 4, prose, 2566, 'sample', require_voice=True)
case('T15 人物核对仅 1 行', rc == 2, f'rc={rc}')

v = [VHEAD, VSEP, V1, '| 司机 | 先结论 | L4「远处，中继箱越过路肩」 | 通过 |']
rows, b = ctx([HEAD, SEP, ROW], voice=v)
rc = chk.validate_delivery(b, 4, prose, 2566, 'sample', require_voice=True)
case('T16 人物核对 4 格', rc == 2, f'rc={rc}')

v = [VHEAD, VSEP, V1, V2.replace('L4「远处，中继箱越过路肩」', 'L3「远处，中继箱」')]
rows, b = ctx([HEAD, SEP, ROW], voice=v)
rc = chk.validate_delivery(b, 4, prose, 2566, 'sample', require_voice=True)
case('T17 落点锚点未命中', rc == 2, f'rc={rc}')

v = [VHEAD, VSEP, V1, V2.replace('先铺条件再给结论', '无差异')]
rows, b = ctx([HEAD, SEP, ROW], voice=v)
rc = chk.validate_delivery(b, 4, prose, 2566, 'sample', require_voice=True)
case('T18 差异栏占位', rc == 2, f'rc={rc}')

v = [VHEAD, VSEP, V1, V2]
rows, b = ctx([HEAD, SEP, ROW], voice=v)
rc = chk.validate_delivery(b, 4, prose, 2566, 'sample', require_voice=True)
case('T19 人物核对合格', rc == 0, f'rc={rc}')

rows, b = ctx([HEAD, SEP, ROW])
rc = chk.validate_delivery(b, 4, prose, 2566, 'sample')
case('T20 旧章未启用人物核对不拦稿', rc == 0, f'rc={rc}')

print(f'RESULT: {sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
