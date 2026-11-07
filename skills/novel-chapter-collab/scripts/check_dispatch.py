#!/usr/bin/env python3
"""派工前完整性闸：只检派工单产物结构，缺项即不投写手席。

口径（issue #24 续轮裁决 6707710717，2026-11-07）：
最小检查项限定为四条——
  1. 六节标题齐全（模板 templates/dispatch-sheet.md 的六节）；
  2. 必落事实逐项有编号（第 2 节表格每行首格非占位；至少一行事实）；
  3. 第 5 节明确填写（允许「无（不授权合并）」，不接受留空或占位）；
  4. 第 6 节落名声明不超过三行（按模板表格数据行计数；无表格＝未按声明栏填写）。

边界：不判内容质量，不检查事实 ID 的语义正确性，不做自动拆章建议，
不是针对写手正文的闸。它是拦截旧格式（如「六拍不可增删」清单）的上游护栏。
HTML 注释视为填写说明，不计入内容。

rc: 0=完整性通过  2=有缺项（不投写手席）  3=参数或文件错误
"""
import argparse
import json
import pathlib
import re
import sys

SECTIONS = [
    "章号／推进器／总字数预算",
    "必落事实清单",
    "按簇预算",
    "不可改动项",
    "明确交给写手的部分",
    "本章落名声明",
]

# 首生产运行命中（v9-03 派工单 6707735848）：规划席把「按簇预算」写成「按事实簇预算」，同义放行
ALIASES = {"按事实簇预算": "按簇预算"}

HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*$")
NUM_PREFIX = re.compile(r"^(?:\d+|[一二三四五六七八九十]+)[.、．:：]?\s*")
SEP_CELL = re.compile(r"^:?-+:?$")
COMMENT = re.compile(r"<!--.*?-->", re.S)


def norm_heading(text):
    s = NUM_PREFIX.sub("", text.strip()).replace("/", "／")
    return re.sub(r"\s+", "", s)


def split_sections(text):
    """返回 {规范节名: 该节内容行列表}；同名节取首次出现。"""
    lines = text.splitlines()
    heads = []
    for i, ln in enumerate(lines):
        m = HEADING.match(ln)
        if m:
            heads.append((i, norm_heading(m.group(1))))
    out = {}
    for k, (i, name) in enumerate(heads):
        name = ALIASES.get(name, name)
        if name not in SECTIONS or name in out:
            continue
        end = heads[k + 1][0] if k + 1 < len(heads) else len(lines)
        out[name] = lines[i + 1:end]
    return out


def visible(lines):
    return COMMENT.sub("", "\n".join(lines)).strip()


def is_placeholder(s):
    s = s.strip()
    if not s or s in {"…", "...", "TBD", "tbd", "待补", "待定", "示例"}:
        return True
    if re.fullmatch(r"<[^>]*>", s):
        return True
    return not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", s)


def table_rows(lines):
    """返回 (数据行列表, 是否出现过表格)。首行视为表头，分隔行跳过。"""
    rows, has_table, in_table = [], False, False
    for ln in lines:
        s = ln.strip()
        if s.startswith("|") and s.endswith("|") and len(s) > 1:
            cells = [c.strip() for c in s[1:-1].split("|")]
            if not in_table:
                in_table, has_table = True, True
                continue
            if all(SEP_CELL.fullmatch(c) for c in cells if c) and any(cells):
                continue
            rows.append(cells)
        else:
            in_table = False
    return rows, has_table


def check(path):
    text = pathlib.Path(path).read_text(encoding="utf-8")
    secs = split_sections(text)
    results = []

    missing = [name for name in SECTIONS if name not in secs]
    results.append({
        "check": "1 六节标题齐全",
        "ok": not missing,
        "detail": "缺节：" + "、".join(missing) if missing else "六节齐全",
    })

    if SECTIONS[1] in secs:
        rows, has_table = table_rows(secs[SECTIONS[1]])
        problems = []
        if not has_table or not rows:
            problems.append("清单为空（无表格数据行）")
        for n, cells in enumerate(rows, 1):
            first = cells[0] if cells else ""
            if is_placeholder(first):
                problems.append(f"第{n}行事实缺编号（首格「{first}」为占位）")
        results.append({
            "check": "2 必落事实逐项有编号",
            "ok": not problems,
            "detail": "；".join(problems) if problems else f"{len(rows)} 项事实均有编号",
        })

    if SECTIONS[4] in secs:
        body = visible(secs[SECTIONS[4]])
        ok = not is_placeholder(body)
        results.append({
            "check": "3 第5节明确填写",
            "ok": ok,
            "detail": "已填写" if ok else "留空或占位（须写「无（不授权合并）」或逐项列出授权）",
        })

    if SECTIONS[5] in secs:
        rows, has_table = table_rows(secs[SECTIONS[5]])
        if not has_table:
            ok, detail = False, "落名声明未按模板表格填写（姓名｜谁在哪一句叫出）"
        elif len(rows) > 3:
            ok, detail = False, f"落名声明 {len(rows)} 行，超过三行上限"
        else:
            ok, detail = True, f"落名声明 {len(rows)} 行（≤3）"
        results.append({"check": "4 第6节落名声明≤3行", "ok": ok, "detail": detail})

    return results


def main():
    ap = argparse.ArgumentParser(description="派工前完整性闸（issue #24 裁决 6707710717，只检结构四查）")
    ap.add_argument("sheets", nargs="+", help="已填写的派工单 markdown（可多份）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    all_results, failed = {}, 0
    for sheet in args.sheets:
        p = pathlib.Path(sheet)
        if not p.is_file():
            print(f"ERR 文件不存在: {sheet}", file=sys.stderr)
            return 3
        try:
            results = check(p)
        except (OSError, UnicodeDecodeError) as e:
            print(f"ERR 读取失败: {sheet}: {e}", file=sys.stderr)
            return 3
        all_results[str(p)] = results
        failed += sum(1 for r in results if not r["ok"])

    if args.json:
        print(json.dumps(all_results, ensure_ascii=False, indent=2))
    else:
        for name, results in all_results.items():
            print(f"== {name}")
            for r in results:
                print(f"  [{'PASS' if r['ok'] else 'FAIL'}] {r['check']}：{r['detail']}")
        print("RESULT: " + ("PASS（可投写手席）" if not failed else f"FAIL（{failed} 项缺，不投写手席）"))
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())