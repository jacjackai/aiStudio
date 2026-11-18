#!/usr/bin/env python3
"""【已退役 2026-11-18】本测试件【不得】作为现行验收依据，也不应纳入 CI。

它测的 `check_card.py` 已于 2026-11-16（#35 S-01）退化为 LEGACY 指针
（唯一卡面闸＝`skills/novel-chapter-collab/scripts/check_dispatch.py`，
原实现移入同目录 `legacy/check_card_impl_20261109.py`）。
因此本文件 9 个用例必然全部失败——失败原因是【主体已退役】，不是代码缺陷。

保留原因：历史复现，以及与 legacy 实现对照。
替代物：现行卡面回归见 `skills/novel-chapter-collab/scripts/test_dispatch_checks.py`
（已经 CI 调用）。若需针对 check_dispatch.py 的卡面回归，应另写测试，不要复活本文件。

--- 以下为原文（历史保留）---

check_dispatch.py 取值样本（章节卡 v2 制，2026-11-09）。

样组：
  A 合格章节卡（四段齐全、梗概在软带、旧制零残留）→ rc 0
  B 旧派工单六节样（含「必落事实清单」）→ rc 2，命中旧制残留
  C 缺「出场」段 → rc 2
  D 废名出卡（红线段外出现「伊莲」）→ rc 2；红线段内列出豁免
  E 梗概过短（<80 字）→ rc 2
  F 越软带不判退（260 字梗概）→ rc 0 + WARN
  G --json 输出可解析

用法：python3 test_dispatch_checks.py；全部通过 rc 0，任一失败 rc 1。
"""
import json
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
CHECKER = HERE / "check_card.py"
RETIRED = "张三,李四,王五"

GOOD_CARD = """# 第04章　中继室、黑帮货栈

> 规划依据：承接 v9-03 章末（中继箱单抬＋布条结把手内侧），兑现 P4 揭晓 04 端＋P5 念编号埋点；评价＝04 破「撞墙」形状换动手章；收编＝03 的布条结描述细节。
> 翻页钩：读者读完迫切想知道宋也能否在暴怒的黑帮眼皮底下把泵修起来。

## 梗概

黑帮把扣来的那台中继箱交给宋也恢复。他把箱子和扣车清单对了一遍：清单上记着布条结压在把手内侧，箱子是原箱，没被换过，他念了一遍设备编号才动手拆修。恢复过程中他翻门禁和调度记录，发现自己的权限只够看本地这一层；维护日志里留着一只早就废弃的旧中继地址，而那条预告送到的时间比车队抵达还早。预告是谁发的，记录里没有答案。

## 出场

- 宋也——黑帮货栈修理工
- 黑帮技术人员——不命名

## 红线

1. 废名不出现：张三、李四、王五；无色情描写。
2. 不提前揭示：预告是谁发的；宋也另有别的身份。

## 其余自由

除梗概事实与红线外全部写手自定，鼓励生活质感。
"""

LEGACY_SHEET = """# v9-03 派工单｜《交易棚、扣车道路》

## 1. 章号／推进器／总字数预算

- 章号：v9-03

## 2. 必落事实清单

| 事实 ID | 读者必须看见什么 |
|---|---|

## 3. 按簇预算

| 事实簇 | 字数区间 |
|---|---|

## 4. 不可改动项

- 因果先后：略
"""

MISSING_SECTION = """# 第05章　临时仓库、识别门

## 梗概

""" + "孙可可和亚伦去仓库取测距器，手续核不出毛病仓库却不放行，机器人明明绕开了他们，维修员报出来的却是无故障，最后看守收走登记页，测距器没取出来，两人空手回酒吧。" + """

## 红线

1. 无色情描写。

## 其余自由

全部写手自定。
"""

BANNED_LEAK = GOOD_CARD.replace("- 宋也——黑帮货栈修理工", "- 张三——黑帮货栈修理工")

SHORT_GAIYAO = GOOD_CARD.split("## 出场")[0].replace(
    "黑帮把扣来的那台中继箱交给宋也恢复。他把箱子和扣车清单对了一遍：清单上记着布条结压在把手内侧，箱子是原箱，没被换过，他念了一遍设备编号才动手拆修。恢复过程中他翻门禁和调度记录，发现自己的权限只够看本地这一层；维护日志里留着一只早就废弃的旧中继地址，而那条预告送到的时间比车队抵达还早。预告是谁发的，记录里没有答案。",
    "宋也修箱子，发现记录有缺口。") + "## 出场" + GOOD_CARD.split("## 出场")[1]

NO_NOTE_CARD = GOOD_CARD.replace(
    "> 规划依据：承接 v9-03 章末（中继箱单抬＋布条结把手内侧），兑现 P4 揭晓 04 端＋P5 念编号埋点；评价＝04 破「撞墙」形状换动手章；收编＝03 的布条结描述细节。\n> 翻页钩：读者读完迫切想知道宋也能否在暴怒的黑帮眼皮底下把泵修起来。\n\n", "")

LONG_GAIYAO = GOOD_CARD.replace(
    "预告是谁发的，记录里没有答案。",
    "预告是谁发的、权限缺口是谁留的，记录里都没有答案。宋也把能核对的都核对了一遍，把不能核对的记在心里，等天黑交班的时候再想一遍，看看有没有漏掉的地方可以明天接着查。他还把清单上的每一栏都对回了箱子本身，确认登记的人没有看走眼，也没有把别人的箱子错记到这一台上。")


def run(args, text=None):
    tmp = None
    if text is not None:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8")
        tmp.write(text)
        tmp.close()
        args = args + [tmp.name]
    p = subprocess.run([sys.executable, str(CHECKER)] + args,
                       capture_output=True, text=True)
    return p


def main() -> int:
    results = []

    p = run(["--retired", RETIRED], GOOD_CARD)
    results.append(("A 合格卡 rc0", p.returncode == 0, p.stdout))

    p = run([], LEGACY_SHEET)
    results.append(("B 旧制拦截 rc2", p.returncode == 2 and "旧制残留" in p.stdout, p.stdout))

    p = run([], MISSING_SECTION)
    results.append(("C 缺出场 rc2", p.returncode == 2 and "出场" in p.stdout, p.stdout))

    p = run(["--retired", RETIRED], BANNED_LEAK)
    results.append(("D 废名出卡 rc2", p.returncode == 2 and "张三" in p.stdout, p.stdout))

    p = run([], SHORT_GAIYAO)
    results.append(("E 梗概过短 rc2", p.returncode == 2 and "梗概长度" in p.stdout, p.stdout))

    p = run([], LONG_GAIYAO)
    results.append(("F 越软带 WARN rc0", p.returncode == 0 and "WARN" in p.stdout, p.stdout))

    p = run(["--json", "--retired", RETIRED], GOOD_CARD)
    ok_json = False
    try:
        json.loads(p.stdout)
        ok_json = p.returncode == 0
    except json.JSONDecodeError:
        pass
    results.append(("G JSON 可解析", ok_json, p.stdout))

    p = run([], NO_NOTE_CARD)
    results.append(("H 缺规划依据 WARN rc0", p.returncode == 0 and "规划依据" in p.stdout and "WARN" in p.stdout, p.stdout))

    NO_HOOK_CARD = GOOD_CARD.replace(
        "> 翻页钩：读者读完迫切想知道宋也能否在暴怒的黑帮眼皮底下把泵修起来。\n", "")
    p = run([], NO_HOOK_CARD)
    results.append(("I 缺翻页钩 WARN rc0", p.returncode == 0 and "翻页钩" in p.stdout and "WARN" in p.stdout, p.stdout))

    failed = 0
    for name, passed, out in results:
        print(f"[{'PASS' if passed else 'FAIL'}] {name}")
        if not passed:
            failed += 1
            print(out)
    print(f"{len(results) - failed}/{len(results)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
