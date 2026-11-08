#!/usr/bin/env python3
"""check_dispatch.py 第 5 查的关系线取值样本（issue #25 P1 收窄补证）。

合法：无／无（不承担）／建立／推进／兑现／关系线｜阶段。
非法：无（待定）／尚未建立／不推进／留空。

用法：python3 test_dispatch_checks.py；全部通过 rc 0，任一失败 rc 1。
"""
import pathlib
import subprocess
import sys
import tempfile

CHECKER = pathlib.Path(__file__).with_name('check_dispatch.py')

TEMPLATE = """# 派工单｜v9-04《样本》

## 1. 章号／推进器／总字数预算
- 章号：v9-04
- 推进器：样本
- 总字数预算：2400—2600

## 2. 必落事实清单
| 事实 ID | 读者必须看见什么 | 证据 id | 所属事实簇 |
|---|---|---|---|
| F04-01 | 样本事实 | 无 | 主簇 |
| 关系线 | {rel} | — | 路由指针（不占预算） |

## 3. 按簇预算
| 事实簇 | 字数区间 | 说明 |
|---|---|---|

## 4. 不可改动项
- 因果先后：样本
- 证据边界与隔离：样本
- 章末有效状态：样本

## 5. 明确交给写手的部分
无（不授权合并）

## 6. 本章落名声明
| 姓名 | 谁在哪一句叫出 |
|---|---|
| 孙可可 | 样本 |
"""

CASES = [
    ('无', 0), ('无（不承担）', 0), ('建立', 0), ('推进', 0), ('兑现', 0),
    ('孙可可—陈好静｜建立', 0),
    ('无（待定）', 2), ('尚未建立', 2), ('不推进', 2), ('', 2),
]

results = []
with tempfile.TemporaryDirectory() as td:
    for i, (rel, want) in enumerate(CASES):
        p = pathlib.Path(td) / f'sheet{i}.md'
        p.write_text(TEMPLATE.format(rel=rel), encoding='utf-8')
        proc = subprocess.run([sys.executable, str(CHECKER), str(p)],
                              capture_output=True, text=True)
        got = proc.returncode
        line = next((l.strip() for l in proc.stdout.splitlines() if '关系线事实行' in l), '')
        ok = got == want
        results.append(ok)
        print(f'[{"PASS" if ok else "FAIL"}] 取值 {rel!r}：rc={got}（期望 {want}）{line}')

print(f'RESULT: {sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
