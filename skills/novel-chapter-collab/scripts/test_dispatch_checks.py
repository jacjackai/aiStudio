#!/usr/bin/env python3
"""check_dispatch.py 取值样本：关系线（第 5 查）、主场景手段（第 6 查）、必见／背景（第 7 查）。

关系线合法：无／无（不承担）／建立／推进／兑现／关系线｜阶段。
关系线非法：无（待定）／尚未建立／不推进／留空。
手段合法：核验／交涉／动手／移动／决断／劳动；非法：组合值、任意词、留空。
分级合法：必见 1 件、必见 2 件各带理由；非法：无必见、必见 3 件、未标级。

用法：python3 test_dispatch_checks.py；全部通过 rc 0，任一失败 rc 1。
"""
import pathlib
import subprocess
import sys
import tempfile

CHECKER = pathlib.Path(__file__).with_name('check_dispatch.py')

GRADES_OK = """| F04-01 | 样本必见事实 | 无 | 必见 | 主簇 |
| F04-02 | 样本背景事实 | 无 | 背景 | 主簇 |"""

TEMPLATE = """# 派工单｜v9-04《样本》

## 1. 章号／推进器／总字数预算
- 章号：v9-04
- 推进器：样本
- 主场景手段：{means}
- 总字数预算：2400—2600

## 2. 必落事实清单
| 事实 ID | 读者必须看见什么 | 证据 id | 必见／背景 | 所属事实簇 |
|---|---|---|---|---|
{grades}
| 关系线 | {rel} | — | — | 路由指针（不占预算） |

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


def run(td, name, rel='建立', means='动手', grades=GRADES_OK):
    p = pathlib.Path(td) / f'{name}.md'
    p.write_text(TEMPLATE.format(rel=rel, means=means, grades=grades), encoding='utf-8')
    proc = subprocess.run([sys.executable, str(CHECKER), str(p)],
                          capture_output=True, text=True)
    return proc.returncode, proc.stdout


results = []

with tempfile.TemporaryDirectory() as td:
    rel_cases = [
        ('无', 0), ('无（不承担）', 0), ('建立', 0), ('推进', 0), ('兑现', 0),
        ('孙可可—陈好静｜建立', 0),
        ('无（待定）', 2), ('尚未建立', 2), ('不推进', 2), ('', 2),
    ]
    for i, (rel, want) in enumerate(rel_cases):
        got, out = run(td, f'rel{i}', rel=rel)
        line = next((l.strip() for l in out.splitlines() if '关系线事实行' in l), '')
        ok = got == want
        results.append(ok)
        print(f'[{"PASS" if ok else "FAIL"}] 关系线 {rel!r}：rc={got}（期望 {want}）{line}')

    means_cases = [
        ('核验', 0), ('交涉', 0), ('动手', 0), ('移动', 0), ('决断', 0), ('劳动', 0),
        ('动手（拆机）', 0),
        ('核验／交涉', 2), ('拆箱', 2), ('', 2),
    ]
    for i, (means, want) in enumerate(means_cases):
        got, out = run(td, f'means{i}', means=means)
        line = next((l.strip() for l in out.splitlines() if '主场景手段' in l), '')
        ok = got == want
        results.append(ok)
        print(f'[{"PASS" if ok else "FAIL"}] 手段 {means!r}：rc={got}（期望 {want}）{line}')

    grade_cases = [
        ('必见 1 件', GRADES_OK, 0),
        ('必见 2 件带理由',
         '| F04-01 | 样本 | 无 | 必见（两件缺一不可） | 主簇 |\n'
         '| F04-02 | 样本 | 无 | 必见（对照用） | 主簇 |', 0),
        ('无必见',
         '| F04-01 | 样本 | 无 | 背景 | 主簇 |\n'
         '| F04-02 | 样本 | 无 | 背景 | 主簇 |', 2),
        ('必见 3 件',
         '| F04-01 | 样本 | 无 | 必见 | 主簇 |\n'
         '| F04-02 | 样本 | 无 | 必见 | 主簇 |\n'
         '| F04-03 | 样本 | 无 | 必见 | 主簇 |', 2),
        ('必见 2 件无理由',
         '| F04-01 | 样本 | 无 | 必见 | 主簇 |\n'
         '| F04-02 | 样本 | 无 | 必见 | 主簇 |', 2),
        ('未标级',
         '| F04-01 | 样本 | 无 | — | 主簇 |\n'
         '| F04-02 | 样本 | 无 | 背景 | 主簇 |', 2),
    ]
    for i, (name, grades, want) in enumerate(grade_cases):
        got, out = run(td, f'grade{i}', grades=grades)
        line = next((l.strip() for l in out.splitlines() if '必见／背景分级' in l), '')
        ok = got == want
        results.append(ok)
        print(f'[{"PASS" if ok else "FAIL"}] 分级 {name}：rc={got}（期望 {want}）{line}')

print(f'RESULT: {sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
