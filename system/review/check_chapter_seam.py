#!/usr/bin/env python3
"""check_chapter_seam.py — 章间接缝定位器（2026-12-14，反思 loop 产物）

背景：全书机检只兜「本章 vs 物件账」，没有任何一道检查比对「上一章结尾 →
本章开头」的接缝。人工复盘实检出三类同型病：画外补全（人物未在上章结尾
清点里、本章开场直接冒出来）、回放式开场（把上一章结尾已完成的动作再演
一遍）、接缝用词漂移。机检层无法判语义，本脚本只做**定位器**：报出候选
供人工回原文核查，不是判官，不阻断任何流程。

查项：
  1. 重演候选：上一章结尾 N 字与本章开头 M 字（去空白后）的共享 4 字串
     数量与覆盖率，附命中样例。回放式开场会高分命中；合法的「一拍重叠
     回放」（如第三章→第四章的摔钥匙回响）也会命中，由人工判收。
  2. 画外人物候选：--roster 名册内的名字，出现在本章开头但上一章结尾
     未出现。真回归登场也是合法的，候选仅供回查。
  3. 时间锚对照：两侧各自抽出的时间锚词（白天/黑夜/相对时长），并列
     打印供人工对照矛盾；脚本不做矛盾判定。

用法：
  python3 check_chapter_seam.py <上一章.md> <本章.md> \
      [--tail-chars 600] [--head-chars 600] [--roster 名1,名2,...] [--json]
rc：0=无候选；1=有候选（人工核查）；3=文件错
本脚本为纯定位器：任何命中都不构成 FAIL，不得据此阻断派工或写正文。
"""
import argparse
import json
import re
import sys

DEFAULT_TAIL_CHARS = 600
DEFAULT_HEAD_CHARS = 600
MIN_NAME_LEN = 2
OVERLAP_CANDIDATE_MIN_SHARED = 6

TIME_ANCHOR_RE = re.compile(
    r"第?二天|次日|翌日|当晚|当天|入夜|深夜|半夜|凌晨|午夜|黄昏|傍晚|"
    r"清晨|清早|早晨|早上|上午|正午|中午|午后|下午|"
    r"天亮之前|天一?擦?亮|天一?擦?黑|早市|宵禁|"
    r"\d+个?(?:小时|钟头|时辰|分钟)(?:之?后|之前)|半个?小时|一个?钟头|片刻之?后"
)

FOUR_GRAM_RE = re.compile(r"[\u4e00-\u9fff]{4}")


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError as e:
        print(f"文件错: {e}", file=sys.stderr)
        return None


def strip_ws(text):
    return re.sub(r"\s+", "", text)


def tail_slice(text, limit):
    """结尾切片：整段尾部原样截取，去空白后供比对。"""
    return text[-limit:] if limit > 0 else text


def head_slice(text, limit):
    """开头切片：剥掉首行章标题（# 第NN章 …），再截取前 limit 字。"""
    lines = text.splitlines()
    if lines and lines[0].lstrip().startswith("#"):
        lines = lines[1:]
    body = "\n".join(lines).strip()
    return body[:limit] if limit > 0 else body


def shared_four_grams(prev_slice, head_slice_):
    """返回（共享 4 字串列表按长度排序、头段覆盖率）。"""
    prev_ws = strip_ws(prev_slice)
    head_ws = strip_ws(head_slice_)
    prev_grams = {prev_ws[i : i + 4] for i in range(len(prev_ws) - 3)}
    head_grams = [head_ws[i : i + 4] for i in range(len(head_ws) - 3)]
    head_set = set(head_grams)
    shared = prev_grams & head_set
    coverage = (len(shared) / len(head_set)) if head_set else 0.0
    ordered = sorted(shared, key=lambda g: -len(re.findall(re.escape(g), head_ws)))
    return ordered, coverage


def find_offstage(roster, tail_text, head_text, head_full_lines):
    """名册内名字：出现在本章开头、但上一章结尾未出现 → 画外候选。"""
    tail_ws = strip_ws(tail_text)
    hits = []
    for name in roster:
        name = name.strip()
        if len(name) < MIN_NAME_LEN:
            continue
        if name in strip_ws(head_text) and name not in tail_ws:
            lines = [
                idx + 1
                for idx, line in enumerate(head_full_lines)
                if name in line
            ]
            hits.append({"name": name, "lines": lines[:5]})
    return hits


def find_time_anchors(text):
    seen = []
    for m in TIME_ANCHOR_RE.finditer(text):
        word = m.group(0)
        if word not in seen:
            seen.append(word)
    return seen[:8]


def main():
    ap = argparse.ArgumentParser(description="章间接缝定位器（定位非判官）")
    ap.add_argument("prev", help="上一章 markdown 路径")
    ap.add_argument("current", help="本章 markdown 路径")
    ap.add_argument("--tail-chars", type=int, default=DEFAULT_TAIL_CHARS)
    ap.add_argument("--head-chars", type=int, default=DEFAULT_HEAD_CHARS)
    ap.add_argument("--roster", default="", help="逗号分隔人物名册（可选）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    prev_text = read_text(a.prev)
    cur_text = read_text(a.current)
    if prev_text is None or cur_text is None:
        return 3

    prev_tail = tail_slice(prev_text, a.tail_chars)
    cur_head = head_slice(cur_text, a.head_chars)
    shared_grams, coverage = shared_four_grams(prev_tail, cur_head)
    overlap_candidate = len(shared_grams) >= OVERLAP_CANDIDATE_MIN_SHARED

    roster = [w for w in a.roster.split(",") if w.strip()]
    cur_head_lines = cur_head.splitlines()
    offstage = find_offstage(roster, prev_tail, cur_head, cur_head_lines)

    report = {
        "prev": a.prev,
        "current": a.current,
        "tail_chars": a.tail_chars,
        "head_chars": a.head_chars,
        "replay": {
            "shared_gram_count": len(shared_grams),
            "head_coverage": round(coverage, 4),
            "candidate": overlap_candidate,
            "examples": shared_grams[:8],
        },
        "offstage": offstage,
        "time_anchors": {
            "prev_tail": find_time_anchors(prev_tail),
            "current_head": find_time_anchors(cur_head),
        },
        "candidate": overlap_candidate or bool(offstage),
    }

    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        replay = report["replay"]
        print(
            f"重演候选：共享 {replay['shared_gram_count']} 个 4 字串"
            f"（头段覆盖 {replay['head_coverage']:.1%}）"
            f"{' ← 回放/重演候选，人工判收' if replay['candidate'] else ''}"
        )
        if replay["examples"]:
            print("  样例：" + "、".join(replay["examples"]))
        if offstage:
            names = "、".join(f"{h['name']}@L{h['lines'][0]}" if h["lines"] else h["name"] for h in offstage)
            print(f"画外人物候选：{names}（上章结尾清点未出现，人工判收）")
        else:
            print("画外人物候选：无")
        anchors = report["time_anchors"]
        print(f"时间锚对照：上章结尾[{ '、'.join(anchors['prev_tail']) or '—' }] vs 本章开头[{ '、'.join(anchors['current_head']) or '—' }]")

    return 1 if report["candidate"] else 0


if __name__ == "__main__":
    sys.exit(main())
