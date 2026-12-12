#!/usr/bin/env python3
"""跨章事实连续性探针（非阻断机检，R06 机制增量）。

定位：审阅席／工程席的客观事实一致性报告。它检查的是「正文里引用的原话是否
真的存在」「跨章相对时间是否自洽」「红线词的形态变体」「人物知情来源是否
冲突」「规划状态记录与正文是否漂移」——全部是字符串级可核事实，不含文学判断。

边界（硬性）：
  - 不增加写手交付物、不写进章节卡、不阻断派工、不自动判罚；
  - 命中一律标 candidate，语义判断归人，须回原文核后才可定性；
  - 与「评审侧特异性探针」（三条文学观察角度）互不替代；本探针属交付质量
    控制族，与交付一致性前置闸同族，串联使用不合并。

取值全部来自 --config（项目层提供），本文件不含任何作品专属值。

用法：
  python3 check_factual_continuity.py --chapters-dir DIR --config CFG.json \
      [--out REPORT.json] [--strict]

退出码：0=报告生成（默认，命中不影响退出码）；1=--strict 且有命中；
        2=配置/章节文件缺失或格式错误；3=参数错误。
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

TOOL = "check_factual_continuity"
PROBE_NAMES = {
    "P1": "叙述者回顾引语回查",
    "P2": "跨章相对时间词一致性",
    "P3": "红线词形态变体",
    "P4": "人物知情来源一致性",
    "P5": "规划状态记录与正文一致性",
}
DEFAULT_QUOTE_PAIRS = [["“", "”"], ["「", "」"], ["『", "』"], ["\"", "\""]]
# 只收「前置型」回顾触发词：必须出现在引号之前的近邻窗口内。
# 后置型（「丢下这句」「像是这句已经说完了」）不是回顾引语，不收。
REVIEW_TRIGGERS = ("想起", "记得", "那一声", "那句", "嘴里那句", "说的那句",
                   "那句话", "那句没头没尾", "没头没尾的")
REVIEW_WINDOW = 14
RELATIVE_WORDS = ("昨天", "昨夜", "昨儿", "前天", "前日", "前儿",
                  "今天", "今早", "今儿", "当日", "当天")


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def die(code, msg):
    print(f"[{TOOL}] {msg}", file=sys.stderr)
    sys.exit(code)


class _Parser(argparse.ArgumentParser):
    """参数错误固定 rc=3（票 #108 负测试要求），与文件缺失 rc=2 分开。"""

    def error(self, message):
        self.print_usage(sys.stderr)
        die(3, f"参数错误: {message}")


def load_config(path):
    try:
        cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as e:
        die(2, f"配置读取/解析失败: {e}")
    if not isinstance(cfg, dict):
        die(2, "配置顶层必须是对象")
    for key in ("chapter_files",):
        if key not in cfg or not isinstance(cfg[key], list) or not cfg[key]:
            die(2, f"配置缺少非空数组 {key}")
    cfg.setdefault("quote_pairs", DEFAULT_QUOTE_PAIRS)
    cfg.setdefault("banned_compounds", [])
    cfg.setdefault("root_tokens", None)
    cfg.setdefault("root_exclude_words", [])
    cfg.setdefault("event_anchors", [])
    cfg.setdefault("prior_knowledge_markers", [])
    cfg.setdefault("recognition_markers", [])
    cfg.setdefault("state_record", None)
    cfg.setdefault("state_assertions", [])
    cfg.setdefault("rapport_markers", [])
    cfg.setdefault("rapport_chapters", [])
    return cfg


def read_chapters(chapters_dir, files):
    out = []
    for i, name in enumerate(files, 1):
        p = Path(chapters_dir) / name
        if not p.is_file():
            die(2, f"章节文件不存在: {p}")
        text = p.read_text(encoding="utf-8")
        out.append({"chapter": i, "file": name, "sha256": sha256(text),
                    "text": text, "lines": text.splitlines()})
    return out


def find_quoted(line, pairs):
    """返回 [(start, end, inner)]，按出现顺序；只接受成对且非空的引号。"""
    res = []
    for op, cl in pairs:
        if not op or not cl:
            continue
        pos = 0
        while True:
            s = line.find(op, pos)
            if s < 0:
                break
            e = line.find(cl, s + len(op))
            if e < 0:
                break
            inner = line[s + len(op):e]
            if inner:
                res.append((s, e + len(cl), inner))
            pos = e + len(cl)
    return sorted(res, key=lambda x: x[0])


def norm(s):
    return re.sub(r"[\s…。，、！？；：,.!?;:\-—]", "", s)


def probe_p1(chapters, cfg):
    """回顾引语：触发词在引号前近邻窗口内，且被引原话在此前全部对白中找不到。

    「此前」= 之前各章的全部对白 ∪ 本章行号更早的全部对白。
    同章更晚的对白不算来源（不能拿后文去追认前文引用）。
    """
    findings = []
    prior_dialogue = []  # (chapter, line, normalized)
    for ch in chapters:
        chapter_dialogue = []
        for ln, line in enumerate(ch["lines"], 1):
            for s, e, inner in find_quoted(line, cfg["quote_pairs"]):
                chapter_dialogue.append((ch["chapter"], ln, norm(inner)))
        for ln, line in enumerate(ch["lines"], 1):
            for s, e, inner in find_quoted(line, cfg["quote_pairs"]):
                prefix = line[max(0, s - REVIEW_WINDOW):s]
                if not any(t in prefix for t in REVIEW_TRIGGERS):
                    continue
                q = norm(inner)
                if not q:
                    continue
                pool = [d for _, _, d in prior_dialogue]
                pool += [d for c, l, d in chapter_dialogue
                         if c == ch["chapter"] and l < ln]
                if any(q in d or d in q for d in pool):
                    continue
                findings.append({
                    "probe": "P1", "id": "GHOST_QUOTE", "chapter": ch["chapter"],
                    "line": ln, "excerpt": line.strip()[:120],
                    "quoted": inner, "severity": "candidate",
                    "note": "回顾引语在前文人物对白中找不到对应原话；须回原文核："
                            "①是否转述压缩（语义全等但字面不同）②原话是否出自书信/内心独白/旁白等非对白载体"
                            "③是否概括而非逐字引用。三类均属已知误报，不得据此改正文",
                })
        prior_dialogue += chapter_dialogue
    return findings


def probe_p2(chapters, cfg):
    """跨章相对时间词：事件锚点在某章被赋予与章距不符的相对时间词。"""
    findings = []
    for anchor in cfg["event_anchors"]:
        kws = anchor.get("keywords") or []
        origin = anchor.get("origin_chapter")
        relmap = anchor.get("relative_words") or {}
        if not kws or not isinstance(origin, int):
            continue
        for ch in chapters:
            diff = ch["chapter"] - origin
            expected = relmap.get(str(diff), [])
            if diff < 0:
                continue
            for ln, line in enumerate(ch["lines"], 1):
                if not any(k in line for k in kws):
                    continue
                actual = [w for w in RELATIVE_WORDS if w in line]
                if not actual:
                    continue
                if expected and not any(w in expected for w in actual):
                    findings.append({
                        "probe": "P2", "id": "TIME_WORD_MISMATCH", "chapter": ch["chapter"],
                        "line": ln, "excerpt": line.strip()[:120],
                        "event": kws, "diff": diff, "actual": actual,
                        "expected": expected, "severity": "candidate",
                        "note": "事件与相对时间词的章距不符；须回原文核："
                                "①事件是否确指同一件②多线交替/插叙下章距不等于叙事时间距"
                                "（映射失效）③对白中的未来时间词（如『三天后见』）不是叙事锚点。"
                                "章距映射仅为单线顺叙的近似，不得据此改正文",
                    })
    return findings


def probe_p3(chapters, cfg):
    """红线词形态变体：出现词根但未出现完整禁用复合词。

    GLM 机制风险四问（R06）裁定：词根**必须由项目层显式配置**，
    不得保留「未配置就自动拆全部汉字」的 fallback——中文单字歧义无边界
    （如「手机」拆成「手＋机」，「他伸手扳动机括」同句共现即命中；
    「机」还会波及「天机」「机锋」「机缘」），candidate 量会压垮人工核。
    未显式配置 root_tokens 时 P3 停用并在报告登记 skipped_probes，
    保持非阻断、零写手负担、规则 §2 与实现一致。
    """
    findings = []
    compounds = cfg["banned_compounds"] or []
    roots = set(cfg["root_tokens"]) if cfg.get("root_tokens") else set()
    if not roots:
        return findings  # 不自动拆字；由 main 登记 skipped_probes
    excludes = cfg["root_exclude_words"] or []

    def has_unexcluded_occurrence(line, root):
        """排除词按「词根每次出现的局部窗口」降噪，不做整行一刀切。"""
        for m in re.finditer(re.escape(root), line):
            ctx = line[max(0, m.start() - 5):m.end() + 5]
            if not any(ex in ctx for ex in excludes):
                return True
        return False

    for ch in chapters:
        for ln, line in enumerate(ch["lines"], 1):
            if any(c in line for c in compounds):
                continue
            present = [r for r in roots
                       if r in line and has_unexcluded_occurrence(line, r)]
            if not present:
                continue
            snippets = []
            for r in present:
                m = re.search(r".{0,6}" + re.escape(r) + r".{0,6}", line)
                snippets.append(m.group(0) if m else r)
            findings.append({
                "probe": "P3", "id": "ROOT_VARIANT_CANDIDATE", "chapter": ch["chapter"],
                "line": ln, "excerpt": line.strip()[:120],
                "roots": present, "snippets": snippets, "severity": "candidate",
                "note": "出现红线复合词的词根但未出现完整复合词；由人按红线原意判是否擦边。"
                        "词根由项目层显式配置、不自动拆全部汉字（中文单字歧义无边界，"
                        "如『伸手扳动机括』『天机』『机缘』均属已知误报）；本条不自动改正文",
            })
    return findings


def probe_p4(chapters, cfg):
    """知情来源：同章内「早已知情」与「当场认出/愣住」并存。"""
    findings = []
    priors = cfg["prior_knowledge_markers"] or []
    recogs = cfg["recognition_markers"] or []
    if not priors or not recogs:
        return findings
    for ch in chapters:
        prior_lines = [ln for ln, l in enumerate(ch["lines"], 1)
                       if any(p in l for p in priors)]
        recog_lines = [ln for ln, l in enumerate(ch["lines"], 1)
                       if any(r in l for r in recogs)]
        if not prior_lines or not recog_lines:
            continue
        for pl in prior_lines:
            for rl in recog_lines:
                if abs(pl - rl) <= 40:
                    findings.append({
                        "probe": "P4", "id": "KNOWLEDGE_SOURCE_CONFLICT", "chapter": ch["chapter"],
                        "line": pl, "excerpt": ch["lines"][pl - 1].strip()[:120],
                        "recognition_line": rl, "severity": "candidate",
                        "note": "同章内出现早已知情与当场认出；须回原文核："
                                "①两者指向是否同一信息（知情『密道位置』≠认出『刺客是故人之子』，可并存）"
                                "②『认出』是否只是知情的执行（一眼认出暗门）而非新知。"
                                "对象或语义方向不同即为已知误报，不得据此改正文",
                    })
                    break
    return findings


def probe_p5(chapters_dir, chapters, cfg):
    """规划状态记录与正文：强断言与正文关系行为标记并存。"""
    findings = []
    rec = cfg["state_record"]
    assertions = cfg["state_assertions"] or []
    markers = cfg["rapport_markers"] or []
    target_chapters = set(cfg["rapport_chapters"] or [])
    if not rec or not assertions or not markers:
        return findings
    p = Path(rec) if Path(rec).is_absolute() else Path(chapters_dir) / rec
    if not p.is_file():
        return findings
    state_text = p.read_text(encoding="utf-8")
    hit_assertions = [a for a in assertions if a in state_text]
    if not hit_assertions:
        return findings
    for ch in chapters:
        if target_chapters and ch["chapter"] not in target_chapters:
            continue
        for ln, line in enumerate(ch["lines"], 1):
            hits = [m for m in markers if m in line]
            if hits:
                findings.append({
                    "probe": "P5", "id": "STATE_TEXT_DIVERGENCE", "chapter": ch["chapter"],
                    "line": ln, "excerpt": line.strip()[:120],
                    "state_assertions": hit_assertions, "markers": hits,
                    "severity": "candidate",
                    "note": "状态记录的强断言与正文关系行为标记并存；须回原文核："
                            "①是否演戏/伪装/不可靠叙述等设计性矛盾（作者笔误与叙事诡计不可由机检分辨）"
                            "②是否规划席滞后而非正文错③表面恢复轻松与深层裂痕未修复可并存。"
                            "记录服从正文而非正文服从记录；不得据此改正文或压成单一标签",
                })
    return findings


def main():
    ap = _Parser(description="跨章事实连续性探针（非阻断）")
    ap.add_argument("--chapters-dir", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--strict", action="store_true",
                    help="有命中时退出码置 1（默认不启用，保持非阻断）")
    a = ap.parse_args()

    cfg_path = Path(a.config)
    if not cfg_path.is_file():
        die(2, f"配置文件不存在: {cfg_path}")
    cfg = load_config(str(cfg_path))
    chapters = read_chapters(a.chapters_dir, cfg["chapter_files"])

    findings = []
    findings += probe_p1(chapters, cfg)
    findings += probe_p2(chapters, cfg)
    findings += probe_p3(chapters, cfg)
    findings += probe_p4(chapters, cfg)
    findings += probe_p5(a.chapters_dir, chapters, cfg)
    findings.sort(key=lambda f: (f["chapter"], f["line"], f["probe"]))

    by_probe = {}
    for f in findings:
        by_probe[f["probe"]] = by_probe.get(f["probe"], 0) + 1
    # GLM 机制风险裁定：未显式配置词根时 P3 停用，报告如实登记跳过原因，
    # 不再隐式自动拆字。只有真的跳过才写该字段，避免扰动既有报告结构。
    skipped = []
    if not (cfg.get("root_tokens") or []) and (cfg.get("banned_compounds") or []):
        skipped.append({
            "probe": "P3",
            "reason": "root_tokens 未显式配置；按规则 §2 不自动拆全部汉字，P3 停用（须由项目层补词根）",
        })
    report = {
        "tool": TOOL,
        "config": str(cfg_path),
        "config_sha256": sha256(cfg_path.read_text(encoding="utf-8")),
        "chapters": [{"chapter": c["chapter"], "file": c["file"],
                      "sha256": c["sha256"]} for c in chapters],
        "probe_names": PROBE_NAMES,
        "findings": findings,
        "summary": {"total": len(findings), "by_probe": by_probe},
        "non_blocking": True,
        "strict": a.strict,
    }
    if skipped:
        report["skipped_probes"] = skipped
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    print(f"[{TOOL}] PASS(报告生成) 命中 {len(findings)} 条 " +
          " ".join(f"{k}={v}" for k, v in sorted(by_probe.items())))
    for f in findings:
        print(f"  [candidate] {f['probe']}/{f['id']} 第{f['chapter']:02d}章 L{f['line']}: "
              f"{f['excerpt'][:70]}")
    if a.strict and findings:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
