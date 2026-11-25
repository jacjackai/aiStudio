#!/usr/bin/env python3
"""章节卡 v2 checker 回归；全部使用合成卡，不读取项目正文。"""
import json
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
CHECKER = HERE / "check_dispatch.py"
RETIRED = "伊莲·维尔,伊莲,Elen,阿棠,梁秋禾,秋禾,梅姐,亚纶"

SUMMARY = (
    "黑帮把扣来的中继箱交给宋也恢复。他先核对箱体编号和扣车清单，确认布条结仍压在把手内侧，"
    "才拆开外壳检查线路。门禁记录显示他的权限只够查看本地一层，维护日志却留着早已废弃的旧中继地址。"
    "那条预告送达的时间比车队抵达还早。宋也把记录抄下，决定交班前再查一次，预告是谁发的仍没有答案。宋也决定次日继续追查下去。"
)

GOOD_CARD = f"""# 第04章　中继室、黑帮货栈

> 规划依据【必须填写】：承接上一章的中继箱单抬，兑现权限异常线索；本章只确认本地权限缺口，不揭示预告来源。读者可见的异常是维护日志时间早于车队抵达。本场由扣车清单与设备核验推进，线路排查可展开，幕后解释压缩。
> 场景发动机【必须填写】：宋也想恢复中继箱；黑帮只给有限权限；他必须选择先修设备还是先查日志；章末权限缺口与预告时间矛盾不可逆地进入调查记录。
> 翻页钩【必须填写】：宋也能否查出那条废弃地址是谁重新启用的？

## 梗概

{SUMMARY}

## 出场

- 宋也——黑帮货栈修理工
- 黑帮技术人员——协助拆修

## 红线

1. 废名不出现：伊莲、Elen、阿棠、梁秋禾、秋禾、梅姐、亚纶；无色情描写。
2. 不提前揭示预告发送者。

## 执行边界与创作自由

本卡约束分三类：必须满足＝红线和固定事实；只规定结果＝规划推进结果，不规定台词动作；背景参考＝样例仅解释语境，不照抄场景。除此之外由写手自定。

**世界观锚点【必须满足；样例仅背景参考】**
- 配给点数过环扣转与实物交易并存；旧帆布袋为常见器物。

**钟/期限【必须满足】**
- 本章钟/期限＝轻钟：货车早晚两趟，下一趟在傍晚。
- 到点后果＝傍晚车队离开后，本次设备核验窗口关闭。

**B 档情绪事件【必须满足】**：
- 宋也当场发火并摔下扳手；技术员被吓退，拒绝继续提供权限记录，造成调查延误。

**资料指针【必须满足】**
- 人物档案集＝projects/001_空心纪元/characters/；写手只读出场名单中的人物卡。
- 写破/不写破＝由本卡红线与规划依据裁定；写手照卡执行。
- 世界观读单＝projects/001_空心纪元/worldbuilding/底盘表.md。
- 勿引旧版＝v9 人物总表、旧版章节卡。
"""

def run(text, *args):
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(text)
        path = f.name
    try:
        return subprocess.run([sys.executable, str(CHECKER), *args, path],
                              capture_output=True, text=True)
    finally:
        pathlib.Path(path).unlink(missing_ok=True)

def run_many(texts, *args, json_output=False):
    paths = []
    try:
        for text in texts:
            with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
                f.write(text)
                paths.append(f.name)
        cmd = [sys.executable, str(CHECKER), *args, *paths]
        if json_output:
            cmd.insert(2, "--json")
        return subprocess.run(cmd, capture_output=True, text=True)
    finally:
        for path in paths:
            pathlib.Path(path).unlink(missing_ok=True)


def run_planning_dependencies(card_text, state):
    checker = HERE / "check_planning_dependencies.py"
    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory)
        card_path = root / "card.md"
        state_path = root / "planning_state.json"
        card_path.write_text(card_text, encoding="utf-8")
        state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(checker), "--state", str(state_path),
             "--card", str(card_path), "--chapter", "04"],
            capture_output=True, text=True
        )


def main():
    checks = []
    p = run(GOOD_CARD, "--retired", RETIRED)
    checks.append(("A 完整合格卡", p.returncode == 0, p.stdout))

    bad_comment = GOOD_CARD.replace("> 规划依据【必须填写】：", "> 规划依据【必须填写】：\n<!-- 翻页钩 规划依据 -->\n> 规划依据【必须填写】：")
    p = run(bad_comment.replace("> 翻页钩【必须填写】：", ""), "--retired", RETIRED)
    checks.append(("B 注释词面不得冒充正文字段且注释残留失败", p.returncode == 2 and "HTML 注释残留" in p.stdout and "翻页钩" in p.stdout, p.stdout))

    p = run(GOOD_CARD.replace("> 场景发动机【必须填写】：", ""), "--retired", RETIRED)
    checks.append(("C 缺场景发动机硬失败", p.returncode == 2 and "场景发动机" in p.stdout, p.stdout))

    p = run(GOOD_CARD.replace("世界观读单＝projects/001_空心纪元/worldbuilding/底盘表.md。", "世界观读单＝。"), "--retired", RETIRED)
    checks.append(("D 空字段硬失败", p.returncode == 2 and "世界观读单" in p.stdout, p.stdout))

    p = run(GOOD_CARD.replace("第04章", "第01章").replace("> 翻页钩【必须填写】", "> 开卷钩【仅第01章必须填写】：第一屏出现即将关闭的检修窗口与设备异常。\n> 翻页钩【必须填写】"))
    checks.append(("E 开卷章要求开卷钩", p.returncode == 0, p.stdout))

    p = run(GOOD_CARD.replace("第04章", "第01章"))
    checks.append(("F 开卷章缺钩硬失败", p.returncode == 2 and "开卷钩" in p.stdout, p.stdout))

    p = run(GOOD_CARD.replace("第04章", "第05章").replace("> 翻页钩", "> 开卷钩：不应存在\n> 翻页钩"))
    checks.append(("G 非开卷章禁止开卷钩", p.returncode == 2 and "非开卷章不得填写" in p.stdout, p.stdout))

    p = run(GOOD_CARD.replace("钟/期限＝轻钟：货车早晚两趟，下一趟在傍晚。", "钟/期限＝无钟/空白拍；结构理由：本章为封闭空间余波章；报作者：已报作者。"))
    checks.append(("H 已批准钟空白拍出口", p.returncode == 0, p.stdout))

    p = run(GOOD_CARD.replace("钟/期限＝轻钟：货车早晚两趟，下一趟在傍晚。", "钟/期限＝无钟/空白拍。"))
    checks.append(("I 无钟缺结构理由或报作者失败", p.returncode == 2 and "钟留空出口" in p.stdout, p.stdout))

    legacy_card = GOOD_CARD.replace("## 执行边界与创作自由", "## 其余自由")
    p = run(legacy_card)
    checks.append(("J 旧 schema「其余自由」不再被接受",
                   p.returncode == 2 and "执行边界与创作自由" in p.stdout, p.stdout))

    mixed_schema = GOOD_CARD + "\n## 其余自由\n\n旧 schema 内容。\n"
    p = run(mixed_schema)
    checks.append(("J3 新旧混合 schema 硬失败",
                   p.returncode == 2 and "未知章节标题" in p.stdout, p.stdout))

    unknown_heading = GOOD_CARD + "\n## 任意未定义段落\n\n额外内容。\n"
    p = run(unknown_heading)
    checks.append(("J4 新 schema 含任意未知二级标题硬失败",
                   p.returncode == 2 and "未知章节标题" in p.stdout, p.stdout))

    new_with_metadata = GOOD_CARD + '\\n<!-- planning-dependencies: {"artifact_id":"test","chapter":"04"} -->\\n'
    p = run(new_with_metadata)
    checks.append(("J2 新 schema 允许规划依赖机器元数据注释",
                   p.returncode == 0 and "[PASS] HTML 注释残留" in p.stdout, p.stdout))

    long_card = GOOD_CARD.replace(SUMMARY, SUMMARY + " " + SUMMARY)
    p = run(long_card)
    checks.append(("K 梗概越目标带但在硬界内仅 WARN", p.returncode == 0 and "[WARN] 梗概长度" in p.stdout, p.stdout))

    p = run(GOOD_CARD.replace(SUMMARY, "宋也修箱子。"))
    checks.append(("L 梗概低于硬界失败", p.returncode == 2 and "梗概长度" in p.stdout, p.stdout))

    p = run(GOOD_CARD, "--json", "--retired", RETIRED)
    try:
        valid_json = json.loads(p.stdout) and p.returncode == 0
    except json.JSONDecodeError:
        valid_json = False
    checks.append(("M JSON 输出", valid_json, p.stdout))

    p = run(GOOD_CARD.replace("> 规划依据【必须填写】：", "> 规划依据【必须填写】：伊莲仅用于负向测试。\n> 规划依据【必须填写】："), "--retired", RETIRED)
    checks.append(("N 废名仅红线段豁免", p.returncode == 2 and "废名出卡" in p.stdout, p.stdout))

    template_text = (HERE.parent / "templates" / "dispatch-sheet.md").read_text(encoding="utf-8")
    required = ["## 执行边界与创作自由", "场景发动机", "翻页钩", "开卷钩",
                "世界观锚点", "本章钟/期限", "B 档情绪事件", "人物档案集",
                "写破/不写破", "世界观读单", "勿引旧版", "非开卷章", "验收同级核"]
    template_ok = all(token in template_text for token in required)
    checks.append(("O 模板实例化契约字段齐全", template_ok, "模板字段与术语定义齐全" if template_ok else "模板缺字段"))

    p = run(GOOD_CARD.replace("> 规划依据【必须填写】：", ""))
    checks.append(("P 缺规划依据硬失败", p.returncode == 2 and "规划依据" in p.stdout, p.stdout))

    p = run(GOOD_CARD.replace("> 翻页钩【必须填写】：", ""))
    checks.append(("Q 缺翻页钩硬失败", p.returncode == 2 and "翻页钩" in p.stdout, p.stdout))

    p = run(GOOD_CARD + "\n必落事实清单\n")
    checks.append(("R 旧派工单标记硬失败", p.returncode == 2 and "旧制残留" in p.stdout, p.stdout))

    missing_section = GOOD_CARD.replace("## 出场\n\n- 宋也——黑帮货栈修理工\n- 黑帮技术人员——协助拆修\n\n", "")
    p = run(missing_section)
    checks.append(("S 缺少必需章节硬失败", p.returncode == 2 and "章节齐全" in p.stdout, p.stdout))

    empty_redline = re.sub(r"## 红线[^\n]*[\s\S]*?## 执行边界与创作自由",
                           "## 红线（≤4 行）\n\n\n## 执行边界与创作自由",
                           GOOD_CARD, count=1)
    p = run(empty_redline)
    checks.append(("T 空红线段硬失败", p.returncode == 2 and "红线" in p.stdout and "为空" in p.stdout, p.stdout))

    empty_cast = re.sub(r"## 出场\n[\s\S]*?## 红线",
                        "## 出场\n\n\n## 红线", GOOD_CARD, count=1)
    p = run(empty_cast)
    checks.append(("U 空出场段硬失败", p.returncode == 2 and "出场" in p.stdout and "为空" in p.stdout, p.stdout))

    unknown_empty = GOOD_CARD + "\n## 备注\n\n"
    p = run(unknown_empty)
    checks.append(("V 未定义的空二级标题也硬失败",
                   p.returncode == 2 and "未知章节标题" in p.stdout, p.stdout))

    p = run(GOOD_CARD.replace("宋也恢复", "宋也〈待填〉恢复", 1))
    checks.append(("W 正文占位符残留硬失败", p.returncode == 2 and "占位符未填" in p.stdout, p.stdout))

    comment_placeholder = GOOD_CARD + "\n<!-- 〈模板占位符〉 -->\n"
    p = run(comment_placeholder)
    checks.append(("X 注释内占位符仍按注释残留策略失败",
                   p.returncode == 2 and "HTML 注释残留" in p.stdout, p.stdout))

    # 正文跨行拼接不得把「伊」＋「莲」误判成连续废名。
    cross_line = GOOD_CARD.replace("- 宋也——黑帮货栈修理工", "- 伊\n- 莲——黑帮货栈修理工", 1)
    p = run(cross_line, "--retired", RETIRED)
    checks.append(("Y 废名不得跨行拼接误伤", p.returncode == 0, p.stdout))

    # Unicode 全角空格不计入有效梗概字数。
    fullwidth_summary = "宋也。" * 20 + "　" * 25
    p = run(GOOD_CARD.replace(SUMMARY, fullwidth_summary))
    checks.append(("Z 全角空格不计入梗概字数", p.returncode == 2 and "梗概长度" in p.stdout, p.stdout))

    p = run("\ufeff" + GOOD_CARD, "--retired", RETIRED)
    checks.append(("AA UTF-8 BOM 标题正常识别", p.returncode == 0, p.stdout))

    duplicate = GOOD_CARD + "\n## 红线\n\n1. 重复标题。\n"
    p = run(duplicate)
    checks.append(("AB 重复段头硬失败", p.returncode == 2 and "重复章节标题" in p.stdout, p.stdout))

    p = run(GOOD_CARD)
    checks.append(("AC 空废名词表显式 SKIP", p.returncode == 0 and "[SKIP] 废名出卡" in p.stdout, p.stdout))

    # 用真实模板实例化：删除普通说明注释，但保留唯一机器元数据块。
    template_text = (HERE.parent / "templates" / "dispatch-sheet.md").read_text(encoding="utf-8")
    template_text = re.sub(r"<!--[ \t]*(?!planning-dependencies:)[\s\S]*?-->", "", template_text)
    template_text = re.sub(r"^# 第NN章.*$", "# 第04章 模板实例化", template_text, flags=re.M)
    template_text = re.sub(r"^> 开卷钩[^\n]*\n", "", template_text, flags=re.M)
    template_text = re.sub(r"〈[^〉]*〉", "示例内容", template_text)
    template_text = re.sub(r"## 梗概\n[\s\S]*?(?=\n## 出场)",
                           "## 梗概\n\n" + SUMMARY + "\n", template_text, count=1)
    unfilled_template_text = template_text
    metadata = {
        "artifact_id": "chapter-card-04", "chapter": "04", "plan_version": 1,
        "dependencies_complete": True, "fact_dependencies": [],
        "dependency_audit": {
            "start_state": True, "core_events": True, "redlines": True, "end_state": True,
            "reviewed_by": "novel-chapter-planner", "source_ref": "synthetic-test-source"
        }
    }
    template_text = re.sub(
        r"<!--[ \t]*planning-dependencies:[\s\S]*?-->",
        "<!-- planning-dependencies: " + json.dumps(metadata, ensure_ascii=False) + " -->",
        template_text, count=1
    )
    p = run(template_text, "--retired", RETIRED)
    checks.append(("AD 模板实例化保留机器元数据并通过卡面闸", p.returncode == 0, p.stdout))

    synthetic_state = {
        "schema_version": 1, "plan_version": 1, "facts": [],
        "artifacts": [{**metadata, "status": "active"}]
    }
    p = run_planning_dependencies(unfilled_template_text, synthetic_state)
    checks.append(("AJ 未填写的模板元数据默认 fail-closed", p.returncode == 2 and "未声明依赖清单完整" in p.stdout, p.stdout))

    p = run_planning_dependencies(template_text, synthetic_state)
    checks.append(("AG 模板实例化卡通过规划依赖闸", p.returncode == 0 and "PASS" in p.stdout, p.stdout))

    without_marker = re.sub(r"<!--[ \t]*planning-dependencies:[\s\S]*?-->", "", template_text, count=1)
    p = run_planning_dependencies(without_marker, synthetic_state)
    checks.append(("AH 缺失机器元数据被规划依赖闸拒绝", p.returncode == 2 and "当前 0" in p.stdout, p.stdout))

    duplicate_marker = template_text + "\n" + re.search(
        r"<!--[ \t]*planning-dependencies:[\s\S]*?-->", template_text
    ).group(0)
    p = run_planning_dependencies(duplicate_marker, synthetic_state)
    checks.append(("AI 重复机器元数据被规划依赖闸拒绝", p.returncode == 2 and "当前 2" in p.stdout, p.stdout))

    # 多文件文本输出必须保留每个文件的结果，总退出码不能掩盖失败。
    bad_card = GOOD_CARD.replace("> 翻页钩【必须填写】：", "")
    p = run_many([GOOD_CARD, bad_card])
    checks.append(("AE 多文件逐文件保留结果且总 rc 非零",
                   p.returncode == 2 and "(rc=0)" in p.stdout and "(rc=2)" in p.stdout, p.stdout))

    p = run_many([GOOD_CARD, bad_card], json_output=True)
    try:
        payload = json.loads(p.stdout)
        multi_json_ok = (p.returncode == 2 and len(payload["files"]) == 2
                         and payload["files"][0]["rc"] == 0
                         and payload["files"][1]["rc"] == 2
                         and payload["overall_rc"] == 2)
    except (json.JSONDecodeError, KeyError, TypeError):
        multi_json_ok = False
    checks.append(("AF JSON 支持多文件并保留逐文件 rc", multi_json_ok, p.stdout))

    # 三张 v4 真实卡仍是旧 schema（「其余自由」）。schema 单一化后 checker 明确拒绝；
    # 不复制、不改写历史卡内容，只断言拒绝行为。新卡由新模板生成。
    repo_root = HERE.parents[2]
    real_cards = [
        repo_root / "projects/001_空心纪元/outline/章节卡_重写版v4/v4-01.md",
        repo_root / "projects/001_空心纪元/outline/章节卡_重写版v4/v4-02.md",
        repo_root / "projects/001_空心纪元/outline/章节卡_重写版v4/v4-03.md",
    ]
    real_results = []
    for card in real_cards:
        p = subprocess.run([sys.executable, str(CHECKER), "--retired", RETIRED, str(card)],
                           capture_output=True, text=True)
        real_results.append((card.name, p.returncode, p.stdout))
    real_ok = all(rc == 2 and "执行边界与创作自由" in output
                  for _, rc, output in real_results)
    checks.append(("历史 v4 旧 schema 卡被明确拒绝（不再兼容）",
                   real_ok, "\n".join(f"{name} rc={rc}\n{out}" for name, rc, out in real_results)))

    failed = 0
    for name, passed, output in checks:
        print(f"[{'PASS' if passed else 'FAIL'}] {name}")
        if not passed:
            failed += 1
            print(output)
    print(f"{len(checks)-failed}/{len(checks)} 通过")
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
