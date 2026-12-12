#!/usr/bin/env python3
"""全条件覆盖守卫（只读 advisory，恒 rc=0，非阻断，零写文件）。

Stop hook 两次回执驱动的 workflow 改进：
  ① 带 deadline 的活跃目标被普通中途消息提前清除（06:41 误收尾）；
  ② 只交付 Q3 一问的对比示例就宣称「完成」，其余条件项无证据（07:20）。
本工具把作者硬指令拆成 C1—C8 八个可落盘核验的条件项，加上 C9（时间盒）
与 C10（作者/hook closure）两个外部条件，输出「不得宣称全条件完成」的 advisory。

硬边界：不写文件、不改配置、不接派工链、不成为阻断闸、不对写手可见。
与 check_deadline_goal_guard.py 互补：那个管「时间与 override」，本工具管「条件项覆盖度」。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

# 每个条件项：id / 名称 / 探针列表 [(相对路径, 锚点字面串)]
# 探针全部命中才算 covered；锚点须是文件内真实存在的字面串，避免「声明式通过」。
# 以 "REPO:" 开头的路径相对仓库根解析，其余相对 evidence 根解析。
CONDITIONS = [
    ("C1", "三章成稿", [
        ("rounds/R05/chapter-01.md", "秋穗"),
        ("rounds/R05/chapter-02.md", "阿萍"),
        ("rounds/R05/chapter-03.md", "何欢"),
        ("RESULT.md", "## 三、R05 原始评审快照"),
    ]),
    ("C2", "Q1 世界观", [
        ("mechanism/机制改进提案_五问反思.md", "Q1 世界观正确吗"),
        ("rounds/R05/score.json", '"Q1"'),
    ]),
    ("C3", "Q2 人物行为", [
        ("mechanism/机制改进提案_五问反思.md", "Q2 人物行为符合设定吗"),
        ("rounds/R05/diff-r04-r05.md", ""),
    ]),
    ("C4", "Q3 对话真实性", [
        ("mechanism/机制改进提案_五问反思.md", "Q3 对话符合真实世界吗"),
        ("mechanism/dialogue-revision-10-pairs.md", "### ①"),
    ]),
    ("C5", "Q4 写手涌现", [
        ("mechanism/机制改进提案_五问反思.md", "Q4 写手写手自己发挥了吗"),
        ("RESULT.md", "§8.1"),
    ]),
    ("C6", "Q5 大纲随涌现变化", [
        ("mechanism/机制改进提案_五问反思.md", "Q5 涌现被下一章承接"),
        ("rounds/R03/sandbox/closed-loop-evidence.json", '"all_pass": true'),
    ]),
    ("C7", "GPT/GLM/DS/Grok 外部模型闭环", [
        ("rounds/R05/score.json", '"gpt"'),
        ("rounds/R06/third-model-mechanism-risk.md", "DeepSeek"),
        ("rounds/R06/third-model-mechanism-risk.md", "Grok"),
        ("rounds/R06/third-model-mechanism-risk.md", "缺席"),
    ]),
    ("C8", "workflow/机制改进", [
        ("RESULT.md", "## 六、机制改动清单"),
        ("REPO:system/COLLAB.md", "带截止时间的活跃目标不可被普通中途消息提前清除"),
        ("mechanism/check_deadline_goal_guard.py", "KEEP_WATCHING"),
    ]),
]

ALL_IDS = [c[0] for c in CONDITIONS]


def _parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def evaluate(root: Path, *, now: str, deadline: str,
             repo: Path | None = None,
             closeout_written: bool = False,
             author_override: bool = False,
             override_source: str = "none",
             heartbeat_ticks: int = 0) -> dict:
    """纯函数：只读核验，返回 advisory dict。不写任何文件。"""
    root = Path(root)
    if repo is None:
        # evidence 根 → 仓库根：…/system/development/engineering/evidence/<本次>
        repo = root.parents[4] if len(root.parents) >= 5 else root
    repo = Path(repo)

    by_condition = {}
    missing = []
    for cid, name, probes in CONDITIONS:
        hits, misses = [], []
        for rel, anchor in probes:
            f = (repo / rel[5:]) if rel.startswith("REPO:") else (root / rel)
            ok = f.is_file() and (
                anchor == "" or anchor in f.read_text(encoding="utf-8", errors="replace")
            )
            (hits if ok else misses).append(rel)
        covered = not misses
        by_condition[cid] = {
            "name": name, "covered": covered, "hit": hits, "miss": misses,
        }
        if not covered:
            missing.append(cid)

    t_now, t_dl = _parse_iso(now), _parse_iso(deadline)
    before_deadline = t_now < t_dl
    violation = None

    # 反伪造：普通中途消息永非 hook 级 override（06:41 教训）
    override_valid = author_override and override_source == "hook"
    violations = []
    if author_override and not override_valid:
        violations.append("INVALID_OVERRIDE_SOURCE")
    # 反伪造：未到点却出现收口段且无真实心跳＝提前伪造到点证据
    if before_deadline and closeout_written and heartbeat_ticks < 1:
        violations.append("PREMATURE_CLOSEOUT")
    # 同时存在时保留全量，主 violation 取更根本的一条，避免后者覆盖前者
    violation = violations[0] if violations else None

    if missing:
        verdict = "INCOMPLETE"
        reason = "以下条件项缺真实落盘证据：" + ", ".join(missing)
    elif before_deadline and not override_valid:
        verdict = "TIMEBOX_PENDING"
        reason = "C1—C8 证据齐备，但未到 deadline 且无 hook 级 override，值守须继续"
    elif not closeout_written:
        verdict = "CLOSEOUT_MISSING"
        reason = "到点（或有有效 override）但收口段未产出"
    elif not override_valid:
        verdict = "PENDING_AUTHOR_CLOSURE"
        reason = "收口段已产出，但无有效 hook 级 override、最终达标口径仍归作者确认，exit 不得擅置 true"
    else:
        verdict = "CLOSED"
        reason = "全条件证据齐备、到点收口、且获 hook 级 override"

    return {
        "tool": "check_full_condition_coverage",
        "non_blocking": True,
        "rc": 0,
        "verdict": verdict,
        "reason": reason,
        "violation": violation,
        "violations": violations,
        "missing_conditions": missing,
        "by_condition": by_condition,
        "conditions_total": len(ALL_IDS),
        "conditions_covered": len(ALL_IDS) - len(missing),
        "by_condition_covers_all_ids": set(by_condition) == set(ALL_IDS),
        "timebox": {
            "now": now,
            "deadline": deadline,
            "before_deadline": before_deadline,
            "closeout_written": closeout_written,
            "heartbeat_ticks": heartbeat_ticks,
            "override_valid": override_valid,
            "override_source": override_source,
        },
        "author_closure_external": True,
        "note": "纯 advisory；不得把本输出接成禁派条件，不得据 rc=0 宣称阻断性通过。",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="全条件覆盖守卫（只读 advisory）")
    ap.add_argument("--root", required=True, help="evidence 根目录")
    ap.add_argument("--repo", default=None, help="仓库根目录（默认由 --root 推导）")
    ap.add_argument("--now", required=True, help="当前 ISO 时刻")
    ap.add_argument("--deadline", required=True, help="值守截止 ISO 时刻")
    ap.add_argument("--closeout-written", choices=["true", "false"], default="false")
    ap.add_argument("--author-override", choices=["true", "false"], default="false")
    ap.add_argument("--override-source", choices=["none", "hook", "message"], default="none")
    ap.add_argument("--heartbeat-ticks", type=int, default=0)
    a = ap.parse_args(argv)
    rep = evaluate(
        Path(a.root), repo=Path(a.repo) if a.repo else None,
        now=a.now, deadline=a.deadline,
        closeout_written=(a.closeout_written == "true"),
        author_override=(a.author_override == "true"),
        override_source=a.override_source,
        heartbeat_ticks=a.heartbeat_ticks,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0  # 恒 rc=0，非阻断


if __name__ == "__main__":
    sys.exit(main())
