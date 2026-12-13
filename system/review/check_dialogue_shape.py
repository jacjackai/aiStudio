#!/usr/bin/env python3
"""check_dialogue_shape.py — 对话形状定位器（2026-11-11，SKILL §2.05 对话研讨配套，反思产物）

定位非判官。机检只报形状信号（润滑剂／礼貌层／功能句占比），语义判断（像不像人、
是否审讯场豁免）归人工。设计哲学与 check_ghost_reference.py 一致。

背景：对话功能性病（SKILL §2.05 判据）——对话把情节信息、人物立场、场景任务
全部交代清楚，却不像两个活人在说话。本脚本检测其可机检信号：

  1. 润滑剂：口语润滑词命中（哎呀/呗/算了/嗨/哟/没事儿/得了/多谢/……）
  2. 礼貌层：礼貌词命中（谢谢/多谢/麻烦/劳驾/不好意思/抱歉/有劳/请）
  3. 功能句：对话句中不含任何润滑/礼貌/情感标点信号的比例

判定（仅关系建立场人工启用本检时参考）：
  对话轮数 ≥6 且润滑 0 且礼貌 0 → 标「非人对话候选」，人工回原文核查；
  反转尺豁免类型（审讯盘问／敌对谈判／紧急行动／熟人默契／冷战／有意保持
  距离／动作完成人际互动）由人工判断，脚本不识别、只输出提示。

词表为保守子集（宁漏勿误）；口语感≠语气词（重复/打断/反问/改口/没说完的话
无法词表化，不在机检范围，验收时人工看）。

用法：check_dialogue_shape.py <章节.md...> [--min-rounds 6] [--json]
rc：0=无候选；1=有候选（人工核查）；3=文件错
"""
import argparse
import json
import re
import sys

LUBE_WORDS = [
    "哎呀", "哎哟", "呗", "算了", "嗨", "哟", "没事儿", "得了",
    "得嘞", "多谢", "诶", "嗯哪", "行吧", "好嘞", "成吧", "行了", "好吧", "得了吧",
]
POLITE_WORDS = [
    "谢谢", "多谢", "麻烦", "劳驾", "不好意思", "抱歉", "有劳", "请",
]
QUOTE_RE = re.compile(r'[“「『]([^”」』]*)[”」』]')
# X是X 形态（X 1—3 字）：昨天是昨天／以前是以前／走了是走了——禅机候选的形状家族
ZEN_XSHI = re.compile(r'(.{1,3})是\1')


def extract_dialogue_lines(text):
    """按中文引号逐条抽取对话句，返回 [(行号, 台词)]。行号取引号起始行。"""
    lines = text.splitlines()
    # 建字符→行号映射
    out = []
    for no, line in enumerate(lines, 1):
        for m in QUOTE_RE.finditer(line):
            out.append((no, m.group(1)))
    return out


def analyze(path, min_rounds):
    try:
        text = open(path, encoding="utf-8").read()
    except OSError as e:
        return None, str(e)
    dialogue = extract_dialogue_lines(text)
    lube_hits, polite_hits = [], []
    for no, say in dialogue:
        for w in LUBE_WORDS:
            if w in say:
                lube_hits.append((no, w, say[:40]))
        for w in POLITE_WORDS:
            if w in say:
                polite_hits.append((no, w, say[:40]))
    rounds = len(dialogue)
    candidate = rounds >= min_rounds and not lube_hits and not polite_hits

    # v2 三型病检测（2026-11-11 作者校准）——定位非判官，豁免由人工判断
    def strip_punct(s):
        return re.sub(r'[？?！!。，,、\s]', '', s)

    echo = []
    for i in range(len(dialogue) - 1):
        a = strip_punct(dialogue[i][1])
        b = strip_punct(dialogue[i + 1][1])
        if a and b and a == b:
            echo.append({"lines": [dialogue[i][0], dialogue[i + 1][0]], "echo": a[:20]})

    telegram_runs, cur = [], []
    for no, say in dialogue:
        core = strip_punct(say)
        if len(core) <= 5:
            cur.append({"line": no, "text": say[:30]})
        else:
            if len(cur) >= 4:
                telegram_runs.append(cur)
            cur = []
    if len(cur) >= 4:
        telegram_runs.append(cur)

    zen_candidates = []
    for no, say in dialogue:
        # 形态级扩展（2026-11-13，T-20261113-01-rweval 写手席提案）：按句读分句后再判；
        # 修正 rw16-S5 漏检根因——「昨天是昨天」只有一个「是」，旧条件 count("是")>=2
        # 抓不到 X是X 形状，补 fullmatch(r'(.{1,3})是\1') 形态匹配（rw03-S1／rw16-S5 同族；
        # 逐字禁句仍归 check_regression.py 回归清单，本脚本只定位候选）
        for clause in re.split(r'[，,；;、。]', say):
            core = strip_punct(clause)
            if (core and len(core) <= 8
                    and ("不是" in core or "就是" in core
                         or core.count("是") >= 2
                         or ZEN_XSHI.fullmatch(core))):
                zen_candidates.append({"line": no, "text": say[:40]})
                break

    # v3 问句开启密度（2026-11-12 作者点名病型：通过提问推动对话）
    # 相邻两轮：前一轮以「？」结尾（发问），统计发问轮占比与最长连续发问串
    q_turns = 0
    max_q_run, cur_run = 0, 0
    q_positions = []
    for i, (no, say) in enumerate(dialogue):
        if say.strip().endswith("？"):
            q_turns += 1
            cur_run += 1
            if cur_run > max_q_run:
                max_q_run = cur_run
            if cur_run >= 3:
                q_positions.append(no)
        else:
            cur_run = 0
    q_ratio = round(q_turns / rounds, 2) if rounds else 0

    return {
        "file": path,
        "rounds": rounds,
        "lube_count": len(lube_hits),
        "polite_count": len(polite_hits),
        "lube_samples": lube_hits[:5],
        "polite_samples": polite_hits[:5],
        "candidate": candidate,
        "echo": echo,
        "telegram_runs": telegram_runs,
        "zen_candidates": zen_candidates,
        "question_ratio": q_ratio,
        "max_question_run": max_q_run,
        "question_run_positions": q_positions[:5],
        "hint": "非人对话候选——人工回原文核查；豁免类型（审讯/紧急/熟人默契/冷战/"
                "有意保持距离/动作完成人际互动）由人工判断" if candidate else "",
    }, None


def main():
    ap = argparse.ArgumentParser(description="对话形状定位器（定位非判官）")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--min-rounds", type=int, default=6,
                    help="对话轮数下限（低于此不判候选，默认 6）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    total_cand = 0
    report = []
    for p in a.paths:
        r, err = analyze(p, a.min_rounds)
        if err:
            report.append({"file": p, "error": err})
            continue
        report.append(r)
        if r["candidate"]:
            total_cand += 1
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for r in report:
            if "error" in r:
                print(f"[ERR] {r['file']}: {r['error']}")
                continue
            tag = "★非人对话候选" if r["candidate"] else "通过"
            print(f"== {r['file']}：{tag}")
            print(f"   对话 {r['rounds']} 轮｜润滑 {r['lube_count']}｜礼貌 {r['polite_count']}")
            print(f"   问句占比 {r.get('question_ratio', 0)}｜最长连续发问 {r.get('max_question_run', 0)} 轮")
            if r.get("echo"):
                print(f"   乒乓回声 {len(r['echo'])} 处: {r['echo'][:2]}")
            if r.get("telegram_runs"):
                print(f"   电报串 {len(r['telegram_runs'])} 段")
            if r.get("zen_candidates"):
                print(f"   禅机候选 {len(r['zen_candidates'])} 处")
            qr = r.get("question_ratio", 0)
            if qr >= 0.45 or r.get("max_question_run", 0) >= 4:
                print(f"   ★问句驱动信号：问句占比 {qr}｜最长连续发问 {r.get('max_question_run', 0)} 轮（人工核：是否通过提问推动对话）")
            if r["candidate"]:
                print(f"   {r['hint']}")
    return 1 if total_cand else 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        import tempfile
        dead = tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, encoding='utf-8')
        dead.write('# 样本\n\n“你叫什么？”\n\n“我搬东西。”\n\n“还有呢？”\n\n“清点。”\n\n“会调酒吗？”\n\n“不会。”\n\n“住哪里？”\n\n“没定。”\n')
        dead.close()
        live = tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, encoding='utf-8')
        live.write('# 样本\n\n“哟，干完了，多谢多谢。”\n\n“没事儿，没事儿，那我现在先走了。”\n\n“哎，等会儿，水还没喝完。麻烦把水喝了。”\n\n“哎呀，谢谢。”\n')
        live.close()
        fam = tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, encoding='utf-8')
        # X是X 形态族样本（rw03-S1「以前是以前」／rw16-S5「昨天是昨天」，T-20261113-01-rweval）：
        # 单分句与多分句变体都必须进 zen_candidates——逐字禁句抓不住的家族由形态定位兜底
        fam.write('# 样本\n\n“昨天是昨天。”\n\n“以前是以前，往后是往后。”\n\n“会调酒吗？”\n\n“不会。”\n')
        fam.close()
        sys.argv = ['check_dialogue_shape.py', dead.name, live.name]
        rc = main()
        fam_r, fam_err = analyze(fam.name, 6)
        zen_texts = [c["text"] for c in (fam_r or {}).get("zen_candidates", [])]
        fam_ok = (not fam_err
                  and any('昨天是昨天' in t for t in zen_texts)
                  and any('以前是以前' in t for t in zen_texts))
        print(f'SELF-TEST rc={rc}（期望 1：死样本判候选、活样本通过）'
              f'｜X是X 形态族 zen 命中={"OK" if fam_ok else "MISS: " + repr(zen_texts)}',
              file=sys.stderr)
        sys.exit(0 if (rc == 1 and fam_ok) else 1)
    sys.exit(main())
