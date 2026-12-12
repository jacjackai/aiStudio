#!/usr/bin/env python3
"""章节卡 v2 checker 回归；全部使用合成卡，不读取项目正文。"""
import json
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
CHECKER = HERE.parent / "check_dispatch.py"
RETIRED = "废名甲,废名甲,废名乙,废名丙,废名丁,废名戊,废名己,废名庚"

SUMMARY = (
    "组织甲把扣来的对象甲交给角色甲恢复。他先核对箱体编号和扣车清单，确认布条结仍压在把手内侧，"
    "才拆开外壳检查线路。门禁记录显示他的权限只够查看本地一层，维护日志却留着早已废弃的旧中继地址。"
    "那条预告送达的时间比车队抵达还早。角色甲把记录抄下，决定交班前再查一次，预告是谁发的仍没有答案。角色甲决定次日继续追查下去。"
)

GOOD_CARD = f"""# 第04章　合成样本

> 规划依据：承接上一章的对象甲单抬，兑现权限异常线索；边界＝本章只确认本地权限缺口，不揭示预告来源。
> 场景发动机：角色甲想恢复对象甲；组织甲只给有限权限；他必须选择先修设备还是先查日志；章末权限缺口与预告时间矛盾不可逆地进入调查记录。

## 梗概

{SUMMARY}

## 出场

- 角色甲——组织甲货栈修理工
- 组织甲技术人员——协助拆修

## 红线

1. 废名不出现：废名甲、废名乙、废名丙、废名丁、废名戊、废名己、废名庚；无色情描写。
2. 不提前揭示预告发送者。

## 执行边界与创作自由

本卡约束分三类：必须满足＝红线和固定事实；只规定结果＝规划推进结果，不规定台词动作；背景参考＝样例仅解释语境，不照抄场景。除此之外由写手自定。

**世界观锚点**
- 配给点数过环扣转与实物交易并存；旧帆布袋为常见器物。

**资料指针**
- 人物档案集＝fixtures/synthetic/characters/；写手只读出场名单中的人物卡。
- 写破/不写破＝由本卡红线与规划依据裁定；写手照卡执行。
- 世界观读单＝fixtures/synthetic/worldbuilding/world.md。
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
    checker = HERE.parent / "check_planning_dependencies.py"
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

    bad_comment = re.sub(r"^> 场景发动机[^\n]*\n", "", GOOD_CARD, flags=re.M)
    bad_comment = bad_comment.replace("> 规划依据", "<!-- 场景发动机 规划依据 -->\n> 规划依据", 1)
    p = run(bad_comment, "--retired", RETIRED)
    checks.append(("B 注释词面不得冒充正文字段且注释残留失败",
                   p.returncode == 2 and "HTML 注释残留" in p.stdout and "[FAIL] 场景发动机" in p.stdout, p.stdout))

    p = run(GOOD_CARD.replace("> 场景发动机：", ""), "--retired", RETIRED)
    checks.append(("C 缺场景发动机硬失败", p.returncode == 2 and "场景发动机" in p.stdout, p.stdout))

    p = run(GOOD_CARD.replace("世界观读单＝fixtures/synthetic/worldbuilding/world.md。", "世界观读单＝。"), "--retired", RETIRED)
    checks.append(("D 空字段硬失败", p.returncode == 2 and "世界观读单" in p.stdout, p.stdout))

    p = run(GOOD_CARD.replace("第04章", "第01章"), "--retired", RETIRED)
    checks.append(("E 第01章与第04章同标准", p.returncode == 0, p.stdout))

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

    p = run(GOOD_CARD.replace(SUMMARY, "角色甲修箱子。"))
    checks.append(("L 梗概低于硬界失败", p.returncode == 2 and "梗概长度" in p.stdout, p.stdout))

    p = run(GOOD_CARD, "--json", "--retired", RETIRED)
    try:
        valid_json = json.loads(p.stdout) and p.returncode == 0
    except json.JSONDecodeError:
        valid_json = False
    checks.append(("M JSON 输出", valid_json, p.stdout))

    p = run(GOOD_CARD.replace("> 规划依据：", "> 规划依据：废名甲仅用于负向测试。\n> 规划依据："), "--retired", RETIRED)
    checks.append(("N 废名仅红线段豁免", p.returncode == 2 and "废名出卡" in p.stdout, p.stdout))

    template_text = (HERE.parents[1] / "skills" / "novel-chapter-collab" / "templates" / "dispatch-sheet.md").read_text(encoding="utf-8")
    required = ["## 执行边界与创作自由", "场景发动机",
                "世界观锚点", "人物档案集",
                "写破/不写破", "世界观读单", "勿引旧版", "验收同级核"]
    template_body = re.sub(r"<!--[\s\S]*?-->", "", template_text)
    banned = [tok for tok in ("翻页钩", "开卷钩", "钟/期限", "B 档情绪事件") if tok in template_body]
    template_ok = all(token in template_text for token in required) and not banned
    checks.append(("O 模板实例化契约字段齐全且不含退役字段", template_ok,
                   "模板字段与术语定义齐全，无退役字段" if template_ok else
                   "模板缺字段或残留退役字段：" + "／".join(banned)))

    p = run(GOOD_CARD.replace("> 规划依据：", ""))
    checks.append(("P 缺规划依据硬失败", p.returncode == 2 and "规划依据" in p.stdout, p.stdout))

    p = run(GOOD_CARD + "\n必落事实清单\n")
    checks.append(("R 旧派工单标记硬失败", p.returncode == 2 and "旧制残留" in p.stdout, p.stdout))

    missing_section = GOOD_CARD.replace("## 出场\n\n- 角色甲——组织甲货栈修理工\n- 组织甲技术人员——协助拆修\n\n", "")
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

    p = run(GOOD_CARD.replace("角色甲恢复", "角色甲〈待填〉恢复", 1))
    checks.append(("W 正文占位符残留硬失败", p.returncode == 2 and "占位符未填" in p.stdout, p.stdout))

    comment_placeholder = GOOD_CARD + "\n<!-- 〈模板占位符〉 -->\n"
    p = run(comment_placeholder)
    checks.append(("X 注释内占位符仍按注释残留策略失败",
                   p.returncode == 2 and "HTML 注释残留" in p.stdout, p.stdout))

    # 正文跨行拼接不得把「伊」＋「莲」误判成连续废名。
    cross_line = GOOD_CARD.replace("- 角色甲——组织甲货栈修理工", "- 伊\n- 莲——组织甲货栈修理工", 1)
    p = run(cross_line, "--retired", RETIRED)
    checks.append(("Y 废名不得跨行拼接误伤", p.returncode == 0, p.stdout))

    # Unicode 全角空格不计入有效梗概字数。
    fullwidth_summary = "角色。" * 20 + "　" * 25
    p = run(GOOD_CARD.replace(SUMMARY, fullwidth_summary))
    checks.append(("Z 全角空格不计入梗概字数", p.returncode == 2 and "梗概长度" in p.stdout, p.stdout))

    p = run("\ufeff" + GOOD_CARD, "--retired", RETIRED)
    checks.append(("AA UTF-8 BOM 标题正常识别", p.returncode == 0, p.stdout))

    duplicate = GOOD_CARD + "\n## 红线\n\n1. 重复标题。\n"
    p = run(duplicate)
    checks.append(("AB 重复段头硬失败", p.returncode == 2 and "重复章节标题" in p.stdout, p.stdout))

    p = run(GOOD_CARD)
    checks.append(("AC 空废名词表显式 SKIP", p.returncode == 0 and "[SKIP] 废名出卡" in p.stdout, p.stdout))

    # 用真实模板实例化：先提取机器元数据，再剥离普通 HTML 注释并恢复 marker。
    # 不用负向断言正则；[ \\t]* 可回退到零长度，从而误删带前导空格的合法 marker。
    template_text = (HERE.parents[1] / "skills" / "novel-chapter-collab" / "templates" / "dispatch-sheet.md").read_text(encoding="utf-8")
    marker_match = re.search(r"<!--\s*planning-dependencies:[\s\S]*?-->", template_text)
    assert marker_match, "模板必须包含 planning-dependencies 机器元数据块"
    preserved_marker = marker_match.group(0)
    template_text = re.sub(r"<!--[\s\S]*?-->", "", template_text)
    template_text = template_text.replace(
        "# 第NN章", preserved_marker + "\n\n# 第NN章", 1
    )
    template_text = re.sub(r"^# 第NN章.*$", "# 第04章 模板实例化", template_text, flags=re.M)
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

    # 幕间五问自动黄字提醒：满 4 章或有未决涌现时输出 [WARN]，且不阻塞派工 (rc=0)
    with tempfile.TemporaryDirectory() as arc_dir:
        arc_root = pathlib.Path(arc_dir)
        arc_meta = {**metadata, "chapter": "06", "artifact_id": "chapter-card-06"}
        arc_card = re.sub(
            r"<!--[ \t]*planning-dependencies:[\s\S]*?-->",
            "<!-- planning-dependencies: " + json.dumps(arc_meta, ensure_ascii=False) + " -->",
            template_text, count=1
        )
        arc_card_path = arc_root / "card06.md"
        arc_card_path.write_text(arc_card, encoding="utf-8")
        arc_state_path = arc_root / "planning_state.json"
        arc_state_path.write_text(json.dumps({
            "schema_version": 1, "plan_version": 1,
            "last_arc_checkpoint_chapter": 1, "arc_checkpoint_interval": 4,
            "facts": [], "artifacts": [{**arc_meta, "status": "active"}]
        }, ensure_ascii=False), encoding="utf-8")
        checker = HERE.parent / "check_planning_dependencies.py"
        p_arc = subprocess.run(
            [sys.executable, str(checker), "--state", str(arc_state_path),
             "--card", str(arc_card_path), "--chapter", "06"],
            capture_output=True, text=True
        )
        checks.append(("AU 满间隔出卡输出幕间巡检 WARN 且不阻断",
                       p_arc.returncode == 0 and "[WARN] 距离上次幕间巡检" in p_arc.stdout and "PASS" in p_arc.stdout,
                       p_arc.stdout))

        em_path = arc_root / "emergence_registry.json"
        em_path.write_text(json.dumps({
            "schema_version": 1, "project_id": "demo",
            "entries": [{"emergence_id": "EM-CH05-001", "status": "pending"}]
        }, ensure_ascii=False), encoding="utf-8")
        p_em = subprocess.run(
            [sys.executable, str(checker), "--state", str(arc_state_path),
             "--card", str(arc_card_path), "--chapter", "06"],
            capture_output=True, text=True
        )
        checks.append(("AV 存在待处理涌现时输出幕间巡检 WARN 且不阻断",
                       p_em.returncode == 0 and "EM-CH05-001" in p_em.stdout and "PASS" in p_em.stdout,
                       p_em.stdout))

    # 多文件文本输出必须保留每个文件的结果，总退出码不能掩盖失败。
    bad_card = re.sub(r"^> 场景发动机[^\n]*\n", "", GOOD_CARD, flags=re.M)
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

    # 全书常驻行核对：给出 --config 才执行；规则取自 prefill_card_constants.py，这里只造配置与卡。
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "prefill_card_constants", HERE.parent / "prefill_card_constants.py")
    prefill = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prefill)
    OLD_LINE = "1. 废名不出现：废名甲、废名乙、废名丙、废名丁、废名戊、废名己、废名庚；无色情描写。"
    assert OLD_LINE in GOOD_CARD, "合成卡红线行变了，本组用例需要同步"
    with tempfile.TemporaryDirectory() as directory:
        config = pathlib.Path(directory) / "pipeline_config.json"
        config.write_text(json.dumps({"forbid_names": "废名甲,废名乙", "banned_words": "禁词甲"},
                                     ensure_ascii=False), encoding="utf-8")
        names, words, version = prefill.load_config(config)
        def card_with(line):
            return GOOD_CARD.replace(OLD_LINE, f"1. 全书常驻：{line}\n2. 无色情描写。")
        good_constants = card_with(prefill.build(names, words, version))

        p = run(GOOD_CARD)
        checks.append(("AK 未给 --config 时显式 SKIP",
                       p.returncode == 0 and "[SKIP] 全书常驻常量" in p.stdout, p.stdout))

        p = run(good_constants, "--config", str(config))
        checks.append(("AL 全书常驻行与配置一致时通过",
                       p.returncode == 0 and "[PASS] 全书常驻常量" in p.stdout, p.stdout))

        p = run(card_with("废名旧名＝废名甲、废名乙"), "--config", str(config))
        checks.append(("AM 手抄的常量行硬失败",
                       p.returncode == 2 and "[FAIL] 全书常驻常量" in p.stdout, p.stdout))

        p = run(card_with("〈废名旧名清单〉"), "--config", str(config))
        checks.append(("AN 未生成的占位行硬失败",
                       p.returncode == 2 and "[FAIL] 全书常驻常量" in p.stdout, p.stdout))

        p = run(card_with("废名甲、废名乙；无色情描写"), "--config", str(config))
        checks.append(("AO 常量行混入其他内容硬失败",
                       p.returncode == 2 and "[FAIL] 全书常驻常量" in p.stdout, p.stdout))

        p = run(GOOD_CARD, "--config", str(config))
        checks.append(("AP 红线段没有全书常驻行时硬失败",
                       p.returncode == 2 and "[FAIL] 全书常驻常量" in p.stdout, p.stdout))

        # 配置改了名字之后，原来一致的行变为过期。
        config.write_text(json.dumps({"forbid_names": "废名甲,废名乙,废名丙", "banned_words": "禁词甲"},
                                     ensure_ascii=False), encoding="utf-8")
        p = run(good_constants, "--config", str(config))
        checks.append(("AQ 配置变更后旧常量行硬失败",
                       p.returncode == 2 and "[FAIL] 全书常驻常量" in p.stdout, p.stdout))

        bad_config = pathlib.Path(directory) / "bad.json"
        bad_config.write_text('{"forbid_names": "", "banned_words": ""}', encoding="utf-8")
        p = run(good_constants, "--config", str(bad_config))
        checks.append(("AR 配置无法生成常量时报文件错误 rc=3",
                       p.returncode == 3 and "[FAIL] 全书常驻常量" in p.stdout, p.stdout))

        p = run(good_constants, "--config", str(pathlib.Path(directory) / "absent.json"))
        checks.append(("AS 配置文件不存在时报文件错误 rc=3", p.returncode == 3, p.stdout))

        p = run(good_constants, "--json", "--config", str(config))
        try:
            item = [c for c in json.loads(p.stdout)["checks"] if c["check"] == "全书常驻常量"]
            json_ok = p.returncode == 2 and item and item[0]["verdict"] == "FAIL"
        except (json.JSONDecodeError, KeyError, TypeError):
            json_ok = False
        checks.append(("AT JSON 输出包含该项核对", json_ok, p.stdout))

    # 历史项目卡不属于新系统验收输入；本测试不读取旧项目目录。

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
