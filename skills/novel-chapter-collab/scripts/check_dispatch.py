#!/usr/bin/env python3
"""check_dispatch.py — 章节卡 v2 卡面完整性闸（2026-11-09 章节卡改制，issue #20 评论 6730450117）

旧派工单六节制（必落事实清单／按簇预算／不可改动项／明确交给写手的部分／落名声明）
已退役：卡面命中旧制章节名直接 rc 2，防旧格式回流。现行派工件＝章节卡
（模板 templates/dispatch-sheet.md；项目样张 projects/<书>/outline/章节卡_v9-*.md）。

查项：
  1. 标题行：首个 `# ` 行含「第」与「章」
  2. 四段齐全：## 梗概 / ## 出场 / ## 红线 / ## 其余自由
  3. 梗概长度：去空白 80—600 字；越软带 150—250 打 WARN 不判退
  4. 旧制残留：命中旧派工单章节标题任一 → rc 2
  5. 废名出卡：--retired 词表在红线段之外命中 → rc 2
     （红线段内的废名清单是给写手的禁令，豁免）
  6. 规划依据：卡内无「规划依据」（承接→兑现→决策）→ WARN 不判退
     （2026-11-09 系统化：规划人出卡前须产出整体评价与走向判断，
     判断写进卡头「规划依据」，见章节卡模板 v2 使用规则 1—2 条）
  7. 翻页钩：卡内无「翻页钩」→ WARN 不判退
     （2026-11-10 复盘采纳：每卡必须声明「读者读完迫切想要的下一件事」，
     缺失＝阅读欲未设计，见血肉增强包提案）

用法：check_dispatch.py <卡文件.md...> [--retired 词1,词2] [--json]
rc：0=通过；2=不通过；3=文件错；4=用法错
只检卡面结构与旧制残留，不判梗概好坏——故事判断归规划人与作者。
"""
import argparse
import json
import re
import sys

REQUIRED_SECTIONS = ["梗概", "出场", "红线", "其余自由"]
LEGACY_MARKERS = [
    "必落事实清单", "按簇预算", "不可改动项",
    "明确交给写手的部分", "落名声明", "事实 ID",
]
SOFT_LO, SOFT_HI = 150, 250
HARD_LO, HARD_HI = 80, 600


def strip_ws(text: str) -> str:
    return re.sub(r"(?a:\s)", "", text)


def split_sections(text: str) -> dict:
    sections = {}
    current = "_preamble"
    for line in text.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            current = m.group(1)
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    return {k: "\n".join(v) for k, v in sections.items()}


def get_section_line_indices(text: str, keyword: str) -> set:
    """返回属于匹配 keyword 的 ## 段落的所有 0-based 行号（含标题行）。"""
    indices = set()
    in_section = False
    for idx, line in enumerate(text.splitlines()):
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            in_section = keyword in m.group(1)
            if in_section:
                indices.add(idx)
            continue
        if in_section:
            indices.add(idx)
    return indices


def check_card(path: str, retired: list) -> dict:
    result = {"file": path, "checks": [], "rc": 0}

    def fail(check, msg):
        result["checks"].append({"check": check, "verdict": "FAIL", "msg": msg})
        result["rc"] = 2

    def ok(check, msg=""):
        result["checks"].append({"check": check, "verdict": "PASS", "msg": msg})

    def warn(check, msg):
        result["checks"].append({"check": check, "verdict": "WARN", "msg": msg})

    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        return {"file": path, "checks": [{"check": "read", "verdict": "FAIL", "msg": str(e)}], "rc": 3}

    lines = text.splitlines()

    # 1. 标题行
    title = re.search(r"^#\s+(.+)$", text, re.M)
    if title and "第" in title.group(1) and "章" in title.group(1):
        ok("标题行", title.group(1).strip())
    else:
        fail("标题行", "缺 `# 第NN章 …` 标题行")

    # 2. 四段齐全
    sections = split_sections(text)
    for name in REQUIRED_SECTIONS:
        hit = [k for k in sections if name in k]
        if hit:
            ok(f"章节「{name}」")
        else:
            fail("章节齐全", f"缺 `## {name}`")

    # 3. 梗概长度
    gaiyao = next((v for k, v in sections.items() if "梗概" in k), "")
    n = len(strip_ws(gaiyao))
    if gaiyao and HARD_LO <= n <= HARD_HI:
        if not (SOFT_LO <= n <= SOFT_HI):
            warn("梗概长度", f"{n} 字，越软带 150—250（不判退）")
        else:
            ok("梗概长度", f"{n} 字")
    else:
        fail("梗概长度", f"{n} 字，硬界 80—600")

    # 4. 旧制残留
    legacy = [m for m in LEGACY_MARKERS if m in text]
    if legacy:
        fail("旧制残留", "命中旧派工单制标记：" + "／".join(legacy))
    else:
        ok("旧制残留", "无")

    # 5. 废名出卡（红线段豁免）
    if retired:
        redline_idx = get_section_line_indices(text, "红线")
        outside_lines = [l for i, l in enumerate(lines) if i not in redline_idx]
        outside = strip_ws("\n".join(outside_lines))
        hits = sorted({w for w in retired if w and w in outside})
        if hits:
            fail("废名出卡", "红线段之外命中：" + "／".join(hits))
        else:
            ok("废名出卡", "无")

    # 6. 规划依据（WARN 不判退）
    if "规划依据" in text:
        ok("规划依据", "在")
    else:
        warn("规划依据", "卡内未见——规划人四步例行第③④步（整体评价与走向判断）应落进卡头引用块")

    # 7. 翻页钩（WARN 不判退）
    if "翻页钩" in text:
        ok("翻页钩", "在")
    else:
        warn("翻页钩", "卡内未见——每卡必须声明「读者读完迫切想要的下一件事」，缺失＝阅读欲未设计")

    # 8. 占位符未填闸（2026-11-17 复审发现：空模板占位文字被当内容计字，rc0 PASS——fail-closed 修复）：
    # 模板约定「尖括号占位填写后删除」，剥注释块后正文任何 `〈` ＝占位符未填＝FAIL
    body_no_comments = re.sub(r"<!--[\s\S]*?-->", "", text)
    ph = [m.start() for m in re.finditer("〈", body_no_comments)]
    if ph:
        first_line = body_no_comments[: ph[0]].count("\n") + 1
        fail("占位符未填", f"正文残留 {len(ph)} 处 `〈…〉` 占位符（首处 L{first_line}）——尖括号占位须填写后删除，模板注释块内不计")
    else:
        ok("占位符未填", "无")

    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="章节卡 v2 卡面完整性闸")
    ap.add_argument("paths", nargs="+", help="章节卡 markdown 路径")
    ap.add_argument("--retired", default="", help="逗号分隔废名词表（红线段内豁免）")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    args = ap.parse_args()
    if args.json and len(args.paths) != 1:
        print("--json 只支持单个文件", file=sys.stderr)
        return 4
    retired = [w.strip() for w in args.retired.split(",") if w.strip()]
    overall = 0
    reports = []
    for p in args.paths:
        r = check_card(p, retired)
        reports.append(r)
        overall = max(overall, r["rc"])
    if args.json:
        print(json.dumps(reports[0], ensure_ascii=False, indent=2))
    else:
        for r in reports:
            print(f"== {r['file']} ==")
            for c in r["checks"]:
                print(f"[{c['verdict']}] {c['check']}: {c['msg']}")
            print("PASS" if r["rc"] == 0 else "FAIL")
    return overall


if __name__ == "__main__":
    sys.exit(main())
