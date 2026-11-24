#!/usr/bin/env python3
"""check_dispatch.py — 章节卡 v2 卡面完整性闸。

只检查字段结构、非空、条件必填、格式、旧制残留和占位符；
不判断梗概、情绪、世界观或场景设计的语义质量。
rc：0=通过（WARN/SKIP 不判退）；2=卡片不通过；3=文件错误；4=用法错误。
"""
import argparse
import json
import re
import sys

REQUIRED_SECTIONS = ["梗概", "出场", "红线"]
FREEDOM_SECTION = "执行边界与创作自由"
ALLOWED_SECTIONS = frozenset((*REQUIRED_SECTIONS, FREEDOM_SECTION))
LEGACY_MARKERS = [
    "必落事实清单", "按簇预算", "不可改动项",
    "明确交给写手的部分", "落名声明", "事实 ID",
]
SOFT_LO, SOFT_HI = 150, 250
HARD_LO, HARD_HI = 80, 600


def strip_ws(text):
    """按 Unicode 空白口径计数，包含全角空格。"""
    return re.sub(r"\s+", "", text, flags=re.UNICODE)


def strip_html_comments(text):
    """删除注释内容并保留换行，避免注释词面冒充卡面字段。"""
    return re.sub(r"<!--[\s\S]*?-->", lambda m: re.sub(r"[^\n]", "", m.group(0)), text)


def normalize_heading(heading):
    """去掉标题尾部的说明性括注，使模板标题和闸的规范名一致。"""
    return re.sub(r"\s*[（(][^）)]*[）)]\s*$", "", heading.strip()).strip()


def split_sections(text):
    sections, current, duplicates = {}, "_preamble", []
    for line in text.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            raw_heading = m.group(1)
            current = normalize_heading(raw_heading)
            if current in sections:
                duplicates.append(raw_heading)
            else:
                sections[current] = []
        else:
            sections.setdefault(current, []).append(line)
    return {k: "\n".join(v) for k, v in sections.items()}, duplicates


def field_value(text, pattern):
    m = re.search(pattern, text, re.M)
    return m.group(1).strip() if m else ""


def has_content(value):
    return bool(value and re.search(r"\w", value, re.UNICODE))


def aggregate_rc(reports):
    # 保留逐文件 rc；文件读取错误优先于卡片内容失败。
    if any(report["rc"] == 3 for report in reports):
        return 3
    if any(report["rc"] == 2 for report in reports):
        return 2
    return 0


def check_card(path, retired):
    result = {"file": path, "checks": [], "rc": 0}

    def fail(check, msg):
        result["checks"].append({"check": check, "verdict": "FAIL", "msg": msg})
        result["rc"] = 2

    def ok(check, msg=""):
        result["checks"].append({"check": check, "verdict": "PASS", "msg": msg})

    def warn(check, msg):
        result["checks"].append({"check": check, "verdict": "WARN", "msg": msg})

    def skip(check, msg):
        result["checks"].append({"check": check, "verdict": "SKIP", "msg": msg})

    try:
        with open(path, encoding="utf-8-sig") as f:
            raw = f.read()
    except OSError as e:
        return {"file": path, "checks": [{"check": "read", "verdict": "FAIL", "msg": str(e)}], "rc": 3}

    # 章节卡中的 planning-dependencies 是下游规划依赖闸读取的机器元数据，
    # 属于合法注释；其他模板/说明注释仍必须在出卡时删除。
    unapproved_comments = re.sub(
        r"<!--[ \t]*planning-dependencies:[\s\S]*?-->",
        "",
        raw,
    )
    if "<!--" in unapproved_comments or "-->" in unapproved_comments:
        fail("HTML 注释残留", "出卡必须删除模板/说明 HTML 注释；planning-dependencies 机器元数据允许保留")
    else:
        ok("HTML 注释残留", "无非元数据注释（规划依赖元数据按契约保留）")

    # 所有后续字段判定只针对剥离注释后的正文。
    text = strip_html_comments(raw)
    lines = text.splitlines()
    sections, duplicate_headings = split_sections(text)

    unknown_headings = sorted(set(sections) - ALLOWED_SECTIONS - {"_preamble"})
    if unknown_headings:
        fail("未知章节标题", "不允许的二级标题：" + "／".join(unknown_headings))
    else:
        ok("未知章节标题", "无")

    title = re.search(r"^#\s+(.+)$", text, re.M)
    chapter = None
    if title and (cm := re.search(r"第\s*0*(\d+)\s*章", title.group(1))):
        chapter = int(cm.group(1))
        ok("标题行", title.group(1).strip())
    else:
        fail("标题行", "标题须含可识别章号：# 第NN章 …")

    sections, duplicate_headings = split_sections(text)
    if duplicate_headings:
        fail("重复章节标题", "同名二级标题不得静默合并：" + "／".join(duplicate_headings))
    else:
        ok("重复章节标题", "无")

    for name in REQUIRED_SECTIONS:
        if name not in sections:
            fail("章节齐全", f"缺少章节 {name}")
        elif not has_content(sections[name]):
            fail(f"章节「{name}」非空", f"必需章节「{name}」存在但内容为空")
        else:
            ok(f"章节「{name}」", "存在且非空")

    summary = sections.get("梗概", "")
    count = len(strip_ws(summary))
    if summary and HARD_LO <= count <= HARD_HI:
        if SOFT_LO <= count <= SOFT_HI:
            ok("梗概长度", f"{count} 字，处于目标带 150—250")
        else:
            warn("梗概长度", f"{count} 字，偏离目标带 150—250；硬界 80—600 内，不判退")
    else:
        fail("梗概长度", f"{count} 字，硬界 80—600")

    legacy = [m for m in LEGACY_MARKERS if m in text]
    if legacy:
        fail("旧制残留", "命中旧派工单制标记：" + "／".join(legacy))
    else:
        ok("旧制残留", "无")

    # 空词表不是静默漏检：明确记录本次未执行废名检查。
    if retired:
        redline_lines, in_redline = set(), False
        for idx, line in enumerate(lines):
            m = re.match(r"^##\s+(.+?)\s*$", line)
            if m:
                in_redline = normalize_heading(m.group(1)) == "红线"
                if in_redline:
                    redline_lines.add(idx)
            elif in_redline:
                redline_lines.add(idx)
        outside_lines = [line for i, line in enumerate(lines) if i not in redline_lines]
        # 只在单行内折叠空白；绝不把相邻行拼接成一个伪命中。
        outside = [strip_ws(line) for line in outside_lines]
        hits = sorted({word for word in retired if word and any(word in line for line in outside)})
        if hits:
            fail("废名出卡", "红线段之外命中：" + "／".join(hits))
        else:
            ok("废名出卡", "无")
    else:
        skip("废名出卡", "未提供 --retired 词表；本次未执行废名检查")

    placeholders = list(re.finditer("〈", text))
    if placeholders:
        line_no = text[:placeholders[0].start()].count("\n") + 1
        fail("占位符未填", f"正文残留 {len(placeholders)} 处尖括号占位符（首处 L{line_no}）")
    else:
        ok("占位符未填", "无")

    for label, pattern in [
        ("规划依据", r"^>\s*规划依据(?:【[^】]*】)?：(.+)$"),
        ("场景发动机", r"^>\s*场景发动机(?:【[^】]*】)?：(.+)$"),
        ("翻页钩", r"^>\s*翻页钩(?:【[^】]*】)?：(.+)$"),
    ]:
        if has_content(field_value(text, pattern)):
            ok(label, "字段存在且非空")
        else:
            fail(label, "卡头字段缺失或为空（只检查结构，不判断语义质量）")

    opening = field_value(text, r"^>\s*开卷钩(?:【[^】]*】)?：(.+)$")
    if chapter == 1:
        if has_content(opening):
            ok("开卷钩", "开卷章字段存在且非空")
        else:
            fail("开卷钩", "第 01 章必须填写开卷钩")
    elif chapter is not None:
        if has_content(opening):
            fail("开卷钩", "非开卷章不得填写开卷钩行；章内可见利害/反常写入规划依据")
        else:
            ok("开卷钩", "非开卷章，未填写开卷钩行")
    else:
        fail("开卷钩条件", "无法识别章号，不能判定开卷钩是否适用")

    fixed_fields = [
        ("世界观锚点", r"^\*\*世界观锚点[^\n]*\*\*\s*\n-\s*(.+)$"),
        ("钟/期限", r"^-\s*本章钟/期限＝(.+)$"),
        ("到点后果", r"^-\s*到点后果＝(.+)$"),
        ("B档情绪事件", r"^\*\*B 档情绪事件[^\n]*\*\*：\s*\n-\s*(.+)$"),
        ("人物档案集", r"^-\s*人物档案集＝(.+)$"),
        ("写破/不写破", r"^-\s*写破/不写破＝(.+)$"),
        ("世界观读单", r"^-\s*世界观读单＝(.+)$"),
        ("勿引旧版", r"^-\s*勿引旧版＝(.+)$"),
    ]
    for label, pattern in fixed_fields:
        if has_content(field_value(text, pattern)):
            ok(label, "字段存在且非空")
        else:
            fail(label, "固定字段缺失或为空")

    clock = field_value(text, r"^-\s*本章钟/期限＝(.+)$")
    if has_content(clock) and re.search(r"(无钟|空白拍|不设钟)", clock):
        if re.search(r"(结构理由|结构原因)", clock) and re.search(r"(报作者|告知作者)", clock):
            ok("钟留空出口", "已注明结构理由并报作者")
        else:
            fail("钟留空出口", "无钟/空白拍必须同时写明结构理由并注明报作者")

    if FREEDOM_SECTION in sections:
        freedom = sections[FREEDOM_SECTION]
        if freedom and all(x in freedom for x in ("必须满足", "只规定结果", "背景参考")):
            ok("执行边界", "三类边界齐全")
        else:
            fail("执行边界", "须说明必须满足／只规定结果／背景参考三类边界")
    else:
        fail("章节齐全", f"缺少章节 {FREEDOM_SECTION}")

    return result


def main():
    ap = argparse.ArgumentParser(description="章节卡 v2 卡面完整性闸")
    ap.add_argument("paths", nargs="+", help="章节卡 markdown 路径")
    ap.add_argument("--retired", default="", help="逗号分隔废名词表（红线段内豁免）")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    args = ap.parse_args()
    retired = [w.strip() for w in args.retired.split(",") if w.strip()]
    reports = [check_card(path, retired) for path in args.paths]
    overall = aggregate_rc(reports)

    if args.json:
        if len(reports) == 1:
            payload = reports[0]
        else:
            payload = {"files": reports, "overall_rc": overall}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for report in reports:
            print(f"== {report['file']} (rc={report['rc']}) ==")
            for item in report["checks"]:
                print(f"[{item['verdict']}] {item['check']}: {item['msg']}")
            print("PASS" if report["rc"] == 0 else "FAIL")
        if len(reports) > 1:
            print(f"OVERALL rc={overall} ({len(reports)} files)")
    return overall


if __name__ == "__main__":
    sys.exit(main())
