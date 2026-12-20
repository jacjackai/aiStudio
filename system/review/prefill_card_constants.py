#!/usr/bin/env python3
"""prefill_card_constants.py — 章节卡「全书常驻」红线的常量生成与核对闸。

依据：票 #111 复核裁定（作者 2026-12-09 采纳）——废名与禁词的唯一机器真源是项目的
`ledger/pipeline_config.json`（`forbid_names` / `banned_words`），卡面红线里的这两项
由脚本生成并标注配置版本，不再由规划席手抄。

脚本只拥有「N. 全书常驻：」这一行里来自配置的内容。配置之外的全书常驻约束
（例如「无色情描写」）不属于脚本，必须写在红线段的另一行。

用法：
    python3 system/review/prefill_card_constants.py <卡.md>... [--config <pipeline_config.json>]
    python3 system/review/prefill_card_constants.py <卡.md>... --check
    python3 system/review/prefill_card_constants.py <卡.md>... --overwrite-unknown

退出码：
    0  全部一致（写入模式下含已写入的卡）
    2  --check 模式：有卡的常量与当前配置不一致（不写任何文件）
    3  拒绝处理（配置缺失或缺键、卡面没有「全书常驻」行；未给 --overwrite-unknown 时，
        该行含脚本无法识别的内容也拒绝）
拒绝处理时不写任何文件。

--overwrite-unknown（编排器流水线专用，作者 2026-12-20 定「红线第 1 行由程序写死」）：
    「全书常驻」行含无法识别内容时不再拒绝，直接按配置覆盖，被丢弃的原内容打进说明留痕。
    席位流程（chapter_pipeline.sh 等）不带这个旗子，行为不变。
"""
import argparse
import hashlib
import json
import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
MARK = "〔脚本生成"
CONFIG_LABEL = "ledger/pipeline_config.json"
LINE_RE = re.compile(r"^(\s*\d+\.\s*全书常驻\s*[：:])(.*)$")
HEADING_RE = re.compile(r"^##\s+(.+?)\s*$")
PLACEHOLDER_RE = re.compile(r"^〈\s*废名旧名清单\s*〉$")


def normalize_heading(heading):
    """与 check_dispatch.py 同口径：去掉标题尾部的说明性括注。"""
    return re.sub(r"\s*[（(][^）)]*[）)]\s*$", "", heading.strip()).strip()


def load_config(path):
    """返回 (names, words, version)。缺键或格式不对一律抛 ValueError。"""
    try:
        raw = pathlib.Path(path).read_bytes()
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"无法读取配置 {path}：{exc}") from exc

    def split(key):
        if key not in data or not isinstance(data[key], str):
            raise ValueError(f"配置缺少字符串键 {key}：{path}")
        return [x.strip() for x in re.split(r"[,，]", data[key]) if x.strip()]

    names, words = split("forbid_names"), split("banned_words")
    if not names:
        raise ValueError(f"配置 forbid_names 为空：{path}；空词表不能生成常量")
    return names, words, hashlib.sha256(raw).hexdigest()[:8]


def build(names, words, version):
    text = "废名旧名＝" + "、".join(names)
    if words:
        text += "；禁词＝" + "、".join(words)
    return f"{text}{MARK}，来源 {CONFIG_LABEL}，配置版本 {version}〕"


def find_line(lines):
    """返回红线段里「N. 全书常驻：」行的下标；找不到返回 None。"""
    in_redline = False
    for idx, line in enumerate(lines):
        heading = HEADING_RE.match(line)
        if heading:
            in_redline = normalize_heading(heading.group(1)) == "红线"
        elif in_redline and LINE_RE.match(line):
            return idx
    return None


def plan_card(card, names, words, version, overwrite_unknown=False):
    """返回 (状态, 新行文本或 None, 说明)。状态：same / write / refuse。"""
    path = pathlib.Path(card)
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, ValueError) as exc:
        return "refuse", None, f"无法读取：{exc}"

    keep_nl = text.endswith("\r\n")
    lines = text.split("\n")
    idx = find_line(lines)
    if idx is None:
        return "refuse", None, "红线段没有「N. 全书常驻：」行"

    prefix, content = LINE_RE.match(lines[idx]).groups()
    current = content.strip()
    generated = build(names, words, version)
    if current == generated:
        return "same", None, f"与配置一致（配置版本 {version}）"
    if MARK in current or PLACEHOLDER_RE.match(current):
        new_line = prefix + generated + ("\r" if keep_nl else "")
        return "write", new_line, f"已按配置生成（配置版本 {version}）"
    if overwrite_unknown:
        new_line = prefix + generated + ("\r" if keep_nl else "")
        return "write", new_line, f"已按配置覆盖（丢弃无法识别的原内容：{current}；配置版本 {version}）"
    return "refuse", None, (
        f"第 {idx + 1} 行「全书常驻」含脚本无法识别的内容：{current}。"
        "脚本只生成配置里的废名和禁词；请把配置之外的约束移到红线段的另一行，"
        "把本行写成〈废名旧名清单〉后重新运行。"
    )


def main():
    ap = argparse.ArgumentParser(description="章节卡全书常驻红线常量生成与核对")
    ap.add_argument("cards", nargs="+")
    ap.add_argument("--config", help="pipeline_config.json 路径；缺省在仓库 projects/*/ledger/ 下自动查找")
    ap.add_argument("--check", action="store_true", help="只核对不写入；不一致时退出码 2")
    ap.add_argument(
        "--overwrite-unknown",
        action="store_true",
        help="「全书常驻」行含无法识别内容时按配置覆盖并留痕（流水线专用；默认拒绝）",
    )
    args = ap.parse_args()

    if args.config:
        config_path = pathlib.Path(args.config)
    else:
        found = sorted(REPO.glob("projects/*/ledger/pipeline_config.json"))
        if len(found) != 1:
            print(f"[拒绝] 自动查找配置得到 {len(found)} 份，请用 --config 指定")
            return 3
        config_path = found[0]
    try:
        names, words, version = load_config(config_path)
    except ValueError as exc:
        print(f"[拒绝] {exc}")
        return 3

    results = []
    for card in args.cards:
        results.append((card,) + plan_card(card, names, words, version, args.overwrite_unknown))

    # 先全部判定，再写入：任何一张卡被拒绝时，所有卡都不写。
    if any(state == "refuse" for _, state, _, _ in results):
        for card, state, _, note in results:
            print(f"[拒绝] {card}：{note}")
        return 3

    rc = 0
    for card, state, new_line, note in results:
        if state == "same":
            print(f"[一致] {card}：{note}")
            continue
        if args.check:
            print(f"[过期] {card}：与当前配置不一致（{note}）")
            rc = 2
            continue
        path = pathlib.Path(card)
        text = path.read_bytes().decode("utf-8")
        lines = text.split("\n")
        lines[find_line(lines)] = new_line
        path.write_bytes("\n".join(lines).encode("utf-8"))
        print(f"[写入] {card}：{note}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
