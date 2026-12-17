#!/usr/bin/env python3
"""正文文本完整性闸：抓「生成事故」级别的字面损伤，不判文学质量。

查四类（双席审计 #5 A10 后续：此前 verify/check_names/check_terms 都拦不住）：
  R1 人名被夹杂打断：规范名中间插入了拉丁/下划线/数字串（如「陈好_statically静」）；
  R2 非法姓名组合：白名单姓氏 × 白名单名字片段拼出了不存在的人名（如「陈可可」）；
  R3 带下划线的拉丁 token（几乎必然是生成事故）；
  R4 与汉字零间隔相邻的拉丁词且不在允许清单（如「serum箱」）——允许清单来自
     pipeline_config.json 的 allowed_latin_tokens（存量正文里合法的技术码）。

只报硬证据，不做替换建议；rc 0=干净，1=有命中。--self-test 内置正反样本自检。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

CJK = r"\u4e00-\u9fff"
JUNK = r"[_A-Za-z0-9]"
# 两字以上的「名字片段」里排除的通用词（避免「何医生」这类正常称呼误报）
GENERIC_FRAGMENTS = {"医生", "大夫"}
REPLACEMENT_CHAR = "\ufffd"


def load_allowed(config_path: str) -> set[str]:
    if not config_path:
        return set()
    try:
        cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    raw = cfg.get("allowed_latin_tokens", "")
    if isinstance(raw, list):
        return {str(t).strip() for t in raw if str(t).strip()}
    return {t.strip() for t in str(raw).split(",") if t.strip()}


def check_text(
    text: str,
    roster: list[str],
    allowed: set[str],
) -> list[dict]:
    hits: list[dict] = []

    def line_of(pos: int) -> int:
        return text.count("\n", 0, pos) + 1

    # R1 人名被夹杂打断：规范名的任意切分点插入拉丁/下划线/数字串
    for name in roster:
        if len(name) < 3:
            continue  # 两字名的打断形态归 R4/R3 兜底
        for k in range(1, len(name)):
            pat = re.compile(re.escape(name[:k]) + JUNK + r"{1,20}" + re.escape(name[k:]))
            for m in pat.finditer(text):
                hits.append(
                    {"rule": "R1-broken-name", "msg": f"人名被夹杂打断：{m.group(0)!r}（规范名「{name}」）", "line": line_of(m.start())}
                )

    # R2 非法姓名组合：白名单姓氏 × 白名单名字片段（≥2 字）拼出 roster 里没有的组合
    surnames = sorted({n[0] for n in roster if len(n) >= 3})
    fragments = sorted(
        {
            n[1:]
            for n in roster
            if len(n) >= 3 and n[1:] not in GENERIC_FRAGMENTS
        }
    )
    for s in surnames:
        for f in fragments:
            combo = s + f
            if combo in roster:
                continue
            pat = re.compile(re.escape(s) + re.escape(f))
            for m in pat.finditer(text):
                hits.append(
                    {"rule": "R2-bad-combo", "msg": f"疑似写坏的人名：{combo}（不在人物名单里）", "line": line_of(m.start())}
                )

    # R3 带下划线的拉丁 token
    for m in re.finditer(r"[A-Za-z0-9]*_[A-Za-z0-9_]+", text):
        hits.append(
            {"rule": "R3-underscore", "msg": f"带下划线的异常 token：{m.group(0)!r}", "line": line_of(m.start())}
        )

    # R4 与汉字零间隔相邻的拉丁词且不在允许清单
    for m in re.finditer(r"(?<![%s])([A-Za-z][A-Za-z0-9-]{1,24})(?=[%s])|([%s])([A-Za-z][A-Za-z0-9-]{1,24})(?![-A-Za-z0-9])" % (CJK, CJK, CJK), text):
        token = m.group(1) or m.group(2)
        if token in allowed:
            continue
        hits.append(
            {"rule": "R4-latin-adjacent", "msg": f"拉丁词与汉字直接相邻且不在允许清单：{token!r}", "line": line_of(m.start())}
        )

    # R5 乱码替换字符
    for m in re.finditer(re.escape(REPLACEMENT_CHAR), text):
        hits.append({"rule": "R5-replacement-char", "msg": "存在乱码替换字符 U+FFFD", "line": line_of(m.start())})

    return hits


def self_test() -> int:
    roster = ["孙可可", "陈好静", "何欢", "宋也", "梅姨", "魏铭", "阿蔓", "罗医生"]
    allowed = {"ORIG-04"}
    good = "孙可可把扳手递给何欢，宋也盯着「ORIG-04」残码看了半天。"
    bad = (
        "「说人话。」陈好_statically静嚼着半块日块含糊道。\n"
        "serum箱绿灯还稳着。\n"
        "陈可可喘着气压低嗓子。\n"
        "数据里夹了一段 bad_token 没清干净。\uFFFD"
    )
    clean = check_text(good, roster, allowed)
    found = check_text(bad, roster, allowed)
    rules = {h["rule"] for h in found}
    problems = []
    if clean:
        problems.append(f"干净样本误报：{clean}")
    for need in ("R1-broken-name", "R4-latin-adjacent", "R2-bad-combo", "R3-underscore", "R5-replacement-char"):
        if need not in rules:
            problems.append(f"坏样本漏检：{need}")
    if problems:
        print("SELF-TEST FAIL")
        for p in problems:
            print(" -", p)
        return 1
    print("SELF-TEST OK（5 类全命中，干净样本零误报）")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="正文文本完整性闸（乱码人名/异常拉丁）")
    ap.add_argument("paths", nargs="*", help="正文 markdown 路径")
    ap.add_argument("--names", default="", help="逗号分隔规范人物名（白名单）")
    ap.add_argument("--config", default="", help="pipeline_config.json（读 allowed_latin_tokens）")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    ap.add_argument("--self-test", action="store_true", help="内置正反样本自检")
    args = ap.parse_args()

    if args.self_test:
        return self_test()
    if not args.paths:
        ap.error("需要至少一个正文路径（或 --self-test）")

    roster = [n.strip() for n in args.names.split(",") if n.strip()]
    allowed = load_allowed(args.config)
    reports = []
    for p in args.paths:
        try:
            text = Path(p).read_text(encoding="utf-8")
        except OSError as exc:
            reports.append({"file": p, "rc": 3, "hits": [{"rule": "read", "msg": str(exc), "line": 0}]})
            continue
        reports.append({"file": p, "rc": 0, "hits": check_text(text, roster, allowed)})

    overall = max((r["rc"] for r in reports), default=0)
    if any(r["hits"] for r in reports):
        overall = max(overall, 1)
    if args.json:
        print(json.dumps({"files": reports, "overall_rc": overall}, ensure_ascii=False, indent=2))
        return overall
    for r in reports:
        print(f"== {r['file']} (rc={1 if r['hits'] else 0}) ==")
        if not r["hits"]:
            print("[PASS] 文本完整性：人名/拉丁串/乱码均干净")
        for h in r["hits"]:
            print(f"[FAIL] L{h['line']} {h['rule']}: {h['msg']}")
    return overall


if __name__ == "__main__":
    sys.exit(main())
