#!/usr/bin/env python3
"""正文文本完整性闸：抓「生成事故」级别的字面损伤，不判文学质量。

查六类（双席审计 #5 A10 后续＋验收 FAIL P1-4 返工；R6 2026-12-20 作者定）：
  R1 人名被夹杂打断：规范名中间插入了拉丁/下划线/数字串（如「陈好_statically静」「何123欢」）；
  R2 非法姓名组合：白名单姓氏 × 三字以上人物名的名字片段拼出了不存在的人名（如「陈可可」）；
  R3 带下划线的拉丁 token（几乎必然是生成事故；允许清单可豁免）；
  R4 与汉字零间隔相邻的拉丁词且不在允许清单（如「serum箱」）——允许清单来自
     pipeline_config.json 的 allowed_latin_tokens（存量正文里合法的技术码）。
     单字符拉丁（如「X射线」「A型」的 X/A）按设计不报：中文常用单字母词太多，报了全是误报。
  R5 乱码替换字符 U+FFFD。边界声明：只认替换字符这一种形态，不识别无替换字符的 mojibake——
     那需要编码探测，超出本闸范围。
  R6 引号体例：全书对话与引述统一用「」（内层『』）。弯引号“”、弯单引号‘’、英文直引号 "
     都算体例外；「」或『』数目不配对也算（微调/返修的半截稿常先断在引号上，直引号混入
     还会让对话形状定位数出 0 轮）。

失败关闭：--config 给了但读不了/解析失败＝检查失败（rc 3），不允许静默按「无允许清单」放行——
否则存量正文里的合法技术码会被批量误报（验收 FAIL C1）。

只报硬证据，不做替换建议；rc 0=干净，1=有命中，3=读取/配置失败。--self-test 内置正反样本自检。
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


def load_allowed(config_path: str) -> tuple[set[str], str | None]:
    """返回（允许清单，错误原因）。给了 config 但读不了＝错误，调用方按检查失败处理。"""
    if not config_path:
        return set(), None
    try:
        cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except OSError as exc:
        return set(), f"配置读取失败：{exc}"
    except json.JSONDecodeError as exc:
        return set(), f"配置 JSON 损坏：{exc}"
    if not isinstance(cfg, dict):
        return set(), "配置顶层不是 JSON 对象"
    raw = cfg.get("allowed_latin_tokens", "")
    if isinstance(raw, list):
        return {str(t).strip() for t in raw if str(t).strip()}, None
    return {t.strip() for t in str(raw).split(",") if t.strip()}, None


def check_text(
    text: str,
    roster: list[str],
    allowed: set[str],
) -> list[dict]:
    hits: list[dict] = []

    def line_of(pos: int) -> int:
        return text.count("\n", 0, pos) + 1

    # R1 人名被夹杂打断：规范名的任意切分点插入拉丁/下划线/数字串（两字名也查——
    # 「何123欢」既不含下划线（R3 漏）也不是字母词（R4 漏），必须在这里抓）
    for name in roster:
        for k in range(1, len(name)):
            pat = re.compile(re.escape(name[:k]) + JUNK + r"{1,20}" + re.escape(name[k:]))
            for m in pat.finditer(text):
                hits.append(
                    {"rule": "R1-broken-name", "msg": f"人名被夹杂打断：{m.group(0)!r}（规范名「{name}」）", "line": line_of(m.start())}
                )

    # R2 非法姓名组合：白名单姓氏 × 三字以上人物名的名字片段（≥2 字）拼出 roster 里没有的组合。
    # 已知边界：对普通文本里的巧合组合可能误报，靠真实语料回归（现行 01–15 章零命中）兜住。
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

    # R3 带下划线的拉丁 token（允许清单可豁免合法的技术名/变量名）
    for m in re.finditer(r"[A-Za-z0-9]*_[A-Za-z0-9_]+", text):
        token = m.group(0)
        if token in allowed:
            continue
        hits.append(
            {"rule": "R3-underscore", "msg": f"带下划线的异常 token：{token!r}", "line": line_of(m.start())}
        )

    # R4 与汉字零间隔相邻的拉丁词且不在允许清单。
    # 分支 1＝拉丁后接汉字（捕获组 1），分支 2＝汉字后接拉丁（捕获组 2=汉字、3=拉丁）——
    # 必须 group(1) or group(3)，取错会把汉字当 token（验收 FAIL P1-4 的原始 bug）。
    pat = re.compile(
        r"(?<![%s])([A-Za-z][A-Za-z0-9-]{1,24})(?=[%s])|([%s])([A-Za-z][A-Za-z0-9-]{1,24})(?![-A-Za-z0-9])"
        % (CJK, CJK, CJK)
    )
    for m in pat.finditer(text):
        token = m.group(1) or m.group(3)
        if token in allowed:
            continue
        hits.append(
            {"rule": "R4-latin-adjacent", "msg": f"拉丁词与汉字直接相邻且不在允许清单：{token!r}", "line": line_of(m.start())}
        )

    # R5 乱码替换字符（窄规则：只认 U+FFFD 这一形态）
    for m in re.finditer(re.escape(REPLACEMENT_CHAR), text):
        hits.append({"rule": "R5-replacement-char", "msg": "存在乱码替换字符 U+FFFD", "line": line_of(m.start())})

    # R6 引号体例（2026-12-20 作者定：全书统一「」，内层『』）
    offenders = {"“": "弯双引号", "”": "弯双引号", "‘": "弯单引号", "’": "弯单引号", '"': "英文直引号"}
    found_marks = [(ch, text.count(ch)) for ch in sorted(offenders) if text.count(ch) > 0]
    if found_marks:
        detail = "、".join(f"{offenders[ch]}{ch}×{n}" for ch, n in found_marks)
        first_pos = min(text.find(ch) for ch, _ in found_marks)
        hits.append(
            {"rule": "R6-quote-style", "msg": f"引号体例：全书统一「」（内层『』），发现 {detail}", "line": line_of(first_pos)}
        )
    for pair in ("「」", "『』"):
        open_n, close_n = text.count(pair[0]), text.count(pair[1])
        if open_n != close_n:
            hits.append(
                {"rule": "R6-quote-style", "msg": f"引号体例：{pair[0]}{pair[1]}不配对（{pair[0]}×{open_n}、{pair[1]}×{close_n}）", "line": line_of(text.find(pair[0]))}
            )

    return hits


def self_test() -> int:
    roster = ["孙可可", "陈好静", "何欢", "宋也", "梅姨", "魏铭", "阿蔓", "罗医生"]
    allowed = {"ORIG-04", "RELAY_04"}
    cases: list[tuple[str, str, set[str], bool]] = [
        # (说明, 文本, 应命中的规则集, 应命中?)
        ("干净样本", "孙可可把扳手递给何欢，宋也盯着「ORIG-04」残码看了半天。", set(), False),
        ("R1 三字名夹拉丁", "陈好_statically静没说话。", {"R1-broken-name", "R3-underscore", "R4-latin-adjacent"}, True),
        ("R1 两字名夹数字", "何123欢也在场。", {"R1-broken-name"}, True),
        ("R2 非法组合", "陈可可喘着气。", {"R2-bad-combo"}, True),
        ("R2 负样本（何医生不报）", "何医生说没问题。", set(), False),
        ("R3 允许清单豁免", "设备号 RELAY_04 在清单里。", set(), False),
        ("R3 非法下划线", "数据里夹了一段 bad_token 没清干净。", {"R3-underscore"}, True),
        ("R4 拉丁后接汉字", "serum箱绿灯还稳着。", {"R4-latin-adjacent"}, True),
        ("R4 汉字后接拉丁·不在清单", "屏上跳出DIAG红字。", {"R4-latin-adjacent"}, True),
        ("R4 汉字后接拉丁·在清单", "残码ORIG-04直接贴着汉字也放行。", set(), False),
        ("R5 替换字符", "这句话中间有个\ufffd乱码。", {"R5-replacement-char"}, True),
        ("R6 弯双引号", "他说“别动”。", {"R6-quote-style"}, True),
        ("R6 英文直引号", '屏幕上闪出"停"字。', {"R6-quote-style"}, True),
        ("R6 弯单引号", "她心里念着‘快走’。", {"R6-quote-style"}, True),
        ("R6 「」不配对", "他开口：「还没说完", {"R6-quote-style"}, True),
        ("R6 正样本（「」加内层『』不报）", "她低声说：「把『备录』收好。」", set(), False),
    ]
    problems: list[str] = []
    for label, sample, want, should_hit in cases:
        found = {h["rule"] for h in check_text(sample, roster, allowed)}
        if should_hit and not (want & found):
            problems.append(f"{label}：漏检（期望 {sorted(want)}，实际 {sorted(found)}）")
        if not should_hit and found:
            problems.append(f"{label}：误报（{sorted(found)}）")
        if should_hit and found - want:
            # 允许多抓同源的伴生规则（如 R1 常伴 R3/R4），但不允许抓到样本外的规则
            extra_noise = found - want - {"R3-underscore", "R4-latin-adjacent", "R1-broken-name"}
            if extra_noise:
                problems.append(f"{label}：意外规则 {sorted(extra_noise)}")
    if problems:
        print("SELF-TEST FAIL")
        for p in problems:
            print(" -", p)
        return 1
    print(f"SELF-TEST OK（{len(cases)} 条正反样本全过）")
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

    allowed, config_error = load_allowed(args.config)
    if config_error:
        # 失败关闭：配置读不了不许静默按「无允许清单」放行——存量合法码会被批量误报
        print(f"[FAIL] 配置失败：{config_error}")
        return 3

    roster = [n.strip() for n in args.names.split(",") if n.strip()]
    reports = []
    for p in args.paths:
        try:
            text = Path(p).read_text(encoding="utf-8")
        except OSError as exc:
            reports.append({"file": p, "hits": [{"rule": "read", "msg": str(exc), "line": 0}]})
            continue
        reports.append({"file": p, "hits": check_text(text, roster, allowed)})

    overall = 1 if any(r["hits"] for r in reports) else 0
    if args.json:
        payload = {
            "files": [
                {"file": r["file"], "rc": 1 if r["hits"] else 0, "hits": r["hits"]}
                for r in reports
            ],
            "overall_rc": overall,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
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
