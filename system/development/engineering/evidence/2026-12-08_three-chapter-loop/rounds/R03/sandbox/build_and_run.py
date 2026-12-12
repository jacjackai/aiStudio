#!/usr/bin/env python3
"""
R03 · 隔离环境下的真实规划闭环测试（回应 GPT R02 判词 Q5b 唯一阻断项）

证明链条：
  ① 正文涌现（01—03 章）
  ② 规划席据「人物状态变化记录」记录状态变化
  ③ 规划席裁定 MODIFY / KEEP / INVALIDATE（决策不上升）
  ④ 真实规划产物更新：新事实入账、plan_version 1→2、下游卡标 STALE、失效传播
  ⑤ refresh_planning_artifact.py 凭独立规划复核记录重验证 STALE 卡 → active
  ⑥ check_planning_dependencies.py 派工闸 PASS（下一章可派工）

全程只调用 system/review/*.py 的真实实现；state 与 card 均为沙盒副本。
projects/001_空心纪元/ledger/planning_state.json 仅被只读一次用于算 SHA，
前后比对证明零写入 001 canon。

运行：在仓库根目录执行 `python3 <本脚本>`。
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO = Path.cwd()
CANON = REPO / "projects/001_空心纪元/ledger/planning_state.json"
SB = REPO / "system/development/engineering/evidence/2026-12-08_three-chapter-loop/rounds/R03/sandbox"
GATE = REPO / "system/review/check_planning_dependencies.py"
REFRESH = REPO / "system/review/refresh_planning_artifact.py"

assert REFRESH.exists() and GATE.exists() and CANON.exists(), \
    "请在仓库根目录 /Users/jack/myProject/gpt-novel 下运行本脚本"
SB.mkdir(parents=True, exist_ok=True)

SRC = "R03/character-state-change-01to03.md#section4-planning-verdict"
REVIEW_REF = "EV-R03-REVAL-04"
ARTIFACT = "chapter-card-04"
REVIEWER = "novel-chapter-planner"


def sha_bytes(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def sha_text(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def jload(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def jdump(p, obj):
    Path(p).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(cmd, label, expect_rc):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO))
    rec = {
        "label": label,
        "cmd": " ".join(str(x) for x in cmd),
        "rc": r.returncode,
        "expect_rc": expect_rc,
        "stdout": r.stdout.strip(),
        "stderr": r.stderr.strip(),
    }
    EV["steps"].append(rec)
    ok = r.returncode == expect_rc
    print(f"[STEP] {label}: rc={r.returncode} (expect {expect_rc}) {'OK' if ok else 'FAIL'}")
    if r.stdout.strip():
        print("       out:", r.stdout.strip().replace("\n", " | ")[:300])
    if r.stderr.strip():
        print("       err:", r.stderr.strip().replace("\n", " | ")[:300])
    if not ok:
        raise AssertionError(f"{label} 返回码不符：{r.returncode} != {expect_rc}")
    return rec


EV = {
    "test": "R03-closed-loop-real-planning-pipeline",
    "purpose": "回应 GPT R02 判词 Q5b：证明真实规划产物更新/失效传播/下一章派工闭环可执行（隔离环境，不写 001 canon）",
    "isolation": {
        "sandbox": str(SB.relative_to(REPO)),
        "state_path": str((SB / "planning_state.json").relative_to(REPO)),
        "card_path": str((SB / "第04章.md").relative_to(REPO)),
        "canon_path": str(CANON.relative_to(REPO)),
        "canon_write": "NONE — 仅只读算 SHA",
    },
    "real_scripts": [
        "system/review/check_planning_dependencies.py",
        "system/review/refresh_planning_artifact.py",
    ],
    "steps": [],
    "assertions": [],
}

canon_sha_before = sha_bytes(CANON)
EV["canon_sha_before"] = canon_sha_before

# ---------------------------------------------------------------- 阶段 A：构造沙盒
print("\n=== 阶段 A：构造隔离沙盒（复制 state → 注入涌现演化）===")

state = jload(CANON)

# ① 正文涌现产生的新事实（来自 R03 人物状态变化记录 §1/§2）
emergent_facts = [
    {
        "fact_id": "E-R03-01",
        "claim_type": "observation",
        "status": "accepted_fact",
        "claim": "涌现：可可发现药箱贴条上的码与卸货口新秤旁的码相同，形成「把两件没头没尾的事连起来」的观察动机",
        "source_ref": "R03/chapter-03.md@何欢贴条段",
        "evidence_refs": ["chapter-03:L95/L97"],
        "decision_ref": "DEC-R03-04",
    },
    {
        "fact_id": "E-R03-02",
        "claim_type": "event",
        "status": "accepted_fact",
        "claim": "涌现：可可顶了阿萍后未道歉，两人关系出现第一道裂（关系债，尚未偿还）",
        "source_ref": "R03/chapter-01.md@认地方段",
        "evidence_refs": ["chapter-01:认地方"],
        "decision_ref": "DEC-R03-04",
    },
]
existing_ids = {f["fact_id"] for f in state["facts"]}
for f in emergent_facts:
    assert f["fact_id"] not in existing_ids, "测试事实 id 与 canon 冲突"
state["facts"].extend(emergent_facts)

# ② 涌现改变规划 → plan_version 提升
state["plan_version"] = 2

# ③ 失效传播：所有既有卡 + 新下游卡标 STALE
for a in state["artifacts"]:
    a["status"] = "stale"
    a["stale_reason"] = "R03 涌现驱动大纲演化：plan_version 1→2，须规划席逐张重验证"

# ④ 新增下游卡 chapter-card-04（拍5 原计划 + 涌现 MODIFY）
meta = {
    "artifact_id": ARTIFACT,
    "chapter": "04",
    "plan_version": 1,
    "dependencies_complete": True,
    "fact_dependencies": [
        {"fact_id": "E-R03-01", "relation": "requires"},
        {"fact_id": "E-R03-02", "relation": "requires"},
        {"fact_id": "F003", "relation": "context"},
    ],
    "dependency_audit": {
        "start_state": True,
        "core_events": True,
        "redlines": True,
        "end_state": True,
        "reviewed_by": REVIEWER,
        "source_ref": SRC,
    },
}
card_text = (
    "# 第04章（隔离沙盒 · STALE 待重验证）\n\n"
    "<!-- planning-dependencies: " + json.dumps(meta, ensure_ascii=False) + " -->\n\n"
    "> 本卡是 R03 隔离闭环测试输入：由 01—03 章涌现（关系债 E-R03-02、观察动机 E-R03-01）\n"
    "> 触发 plan_version 1→2 后标 STALE，须凭独立规划复核记录重验证。\n\n"
    "## 必落事实（原计划，拍5）\n"
    "- 梅姨面上应酬、底下绕路接黑帮第一招（软刀子）。\n"
    "- 期限钟摆上桌：过秤权通牒，刻度＝货车早晚两趟可倒数。\n"
    "- 马尔科出场，为灭口拍立可追溯接触。\n"
    "- 黑帮第一招从「不流血」升级为「摆上桌的规矩」，但仍不点组织与头目名。\n\n"
    "## 【MODIFY 1｜来自 E3】保护状态：关系尚未修复\n"
    "- 必须保持：可可欠阿萍一句软话，关系尚未修复；禁止写成「像没事人一样有说有笑」。\n"
    "- 不规定镜头：偿还方式由写手决定。\n\n"
    "## 【MODIFY 2｜来自 E2】保护状态：观察动机已形成\n"
    "- 必须保持：可可已形成「把两件没头没尾的事连起来」的观察动机。\n"
    "- 不规定镜头：是否看药箱上的码由写手决定。\n\n"
    "## 【KEEP｜E1 灰鸟】不写进卡\n"
    "- 灰鸟不列入本章出场，按后续事件决定是否改变剧情。\n\n"
    "## 红线（沿用）\n"
    "不透组织与头目；期限钟须读者可见；「账」「名单」零出现；母女零透；\n"
    "梅姨不碰杂活；无旧年代符号。\n"
)
pre_card_sha = sha_text(card_text)
card_path = SB / "第04章.md"
card_path.write_text(card_text, encoding="utf-8")

state["artifacts"].append({
    "artifact_id": ARTIFACT,
    "artifact_type": "chapter_card",
    "chapter": "04",
    "path": "sandbox/第04章.md",
    "status": "stale",
    "plan_version": 1,
    "dependencies_complete": True,
    "fact_dependencies": meta["fact_dependencies"],
    "dependency_audit": meta["dependency_audit"],
    "compatibility_review": {"status": "compatible", "reviewed_against_version": 1},
    "stale_reason": "涌现驱动：新增 MODIFY×2 / KEEP×1，原拍5 计划部分失效",
})

# ⑤ 规划席裁定入账（决策不上升：规划席自己签，不上交作者）
state["decisions"].append({
    "decision_id": "DEC-R03-04",
    "actor_role": "novel-chapter-planner",
    "status": "accepted",
    "verdict_map": [
        {"change": "E3 可可欠阿萍一句软话（关系债）", "verdict": "MODIFY", "target": ARTIFACT},
        {"change": "E2 可可形成观察动机", "verdict": "MODIFY", "target": ARTIFACT},
        {"change": "E1 灰鸟", "verdict": "KEEP", "target": None},
        {"change": "ch02「规矩清清楚楚让人踏实」过早判断", "verdict": "INVALIDATE", "target": None},
    ],
    "source_ref": "R03/character-state-change-01to03.md §4 规划裁定",
    "note": "涌现驱动大纲演化：plan_version 1→2，chapter-card-04 标 STALE 后凭复核记录重验证",
})

# ⑥ 独立规划复核证据登记（refresh 要求 evidence_registry 唯一 verified 条目）
state["evidence_registry"].append({
    "evidence_id": REVIEW_REF,
    "status": "verified",
    "evidence_type": "planner_revalidation",
    "artifact_id": ARTIFACT,
    "reviewer": REVIEWER,
    "source_ref": SRC,
    "plan_version": 2,
    "card_sha256": pre_card_sha,
    "verdict": "REPLAN_PASS",
    "locator": "R03/character-state-change-01to03.md §4 + R03/cards/第04章_涌现重构示例.md",
    "description": "规划席据 01—03 章涌现裁定 MODIFY×2/KEEP×1/INVALIDATE×1，重验证第04章卡符合 plan_version=2",
})

state_path = SB / "planning_state.json"
jdump(state_path, state)

review_record = {
    "artifact_id": ARTIFACT,
    "reviewer": REVIEWER,
    "source_ref": SRC,
    "plan_version": 2,
    "card_sha256": pre_card_sha,
    "verdict": "REPLAN_PASS",
    "review_record_ref": REVIEW_REF,
}
review_path = SB / "review_record.json"
jdump(review_path, review_record)

EV["constructed"] = {
    "plan_version": 2,
    "emergent_facts": [f["fact_id"] for f in emergent_facts],
    "stale_artifacts": [a["artifact_id"] for a in state["artifacts"] if a["status"] == "stale"],
    "verdict_map": state["decisions"][-1]["verdict_map"],
    "pre_card_sha256": pre_card_sha,
    "evidence_ref": REVIEW_REF,
}
print(f"       plan_version=2, 新事实 2 条, STALE 卡 {len(state['artifacts'])} 张, 裁定 4 项")

# ---------------------------------------------------------------- 阶段 B：前置闸（必须 BLOCKED）
print("\n=== 阶段 B：前置派工闸（期望 BLOCKED = 失效传播真实生效）===")
pre = run(
    ["python3", str(GATE), "--state", str(state_path), "--card", str(card_path), "--chapter", "04"],
    "前置闸 check_planning_dependencies（STALE／版本未复核，应 BLOCKED）",
    expect_rc=2,
)
blocked_lines = [x for x in (pre["stdout"] + "\n" + pre["stderr"]).splitlines() if "BLOCKED" in x]
EV["assertions"].append({"name": "前置闸因 STALE 阻断", "pass": any("STALE" in x for x in blocked_lines), "detail": blocked_lines})
EV["assertions"].append({"name": "前置闸因规划版本变化未复核阻断", "pass": any("兼容性复核" in x or "规划版本" in x for x in blocked_lines), "detail": blocked_lines})

# ---------------------------------------------------------------- 阶段 C：真实重验证
print("\n=== 阶段 C：refresh_planning_artifact.py 真实重验证 ===")
act = run(
    ["python3", str(REFRESH),
     "--state", str(state_path), "--card", str(card_path),
     "--artifact-id", ARTIFACT, "--reviewer", REVIEWER,
     "--source-ref", SRC, "--review-record", str(review_path)],
    "refresh_planning_artifact（STALE → ACTIVE）",
    expect_rc=0,
)
EV["assertions"].append({"name": "refresh 输出 [ACTIVE] 且 plan_version=2", "pass": "[ACTIVE]" in act["stdout"] and "plan_version=2" in act["stdout"]})

# ---------------------------------------------------------------- 阶段 D：后置闸（必须 PASS）
print("\n=== 阶段 D：后置派工闸（期望 PASS = 下一章可派工）===")
post = run(
    ["python3", str(GATE), "--state", str(state_path), "--card", str(card_path), "--chapter", "04"],
    "后置闸 check_planning_dependencies（应 PASS）",
    expect_rc=0,
)
EV["assertions"].append({"name": "后置闸 PASS 可派工", "pass": post["stdout"].startswith("PASS")})

# ---------------------------------------------------------------- 阶段 E：落账与零污染核验
print("\n=== 阶段 E：state 落账与 001 canon 零写入核验 ===")
after = jload(state_path)
a4 = next(a for a in after["artifacts"] if a["artifact_id"] == ARTIFACT)
card_meta_after = json.loads(
    __import__("re").search(r"<!--\s*planning-dependencies:\s*(.*?)\s*-->",
                            card_path.read_text(encoding="utf-8"), __import__("re").S).group(1)
)
post_card_sha = sha_text(card_path.read_text(encoding="utf-8"))
canon_sha_after = sha_bytes(CANON)

EV["after"] = {
    "plan_version": after["plan_version"],
    "emergent_facts_present": all(any(f["fact_id"] == fid and f["status"] == "accepted_fact" for f in after["facts"]) for fid in ["E-R03-01", "E-R03-02"]),
    "chapter-card-04_status": a4["status"],
    "stale_reason_cleared": "stale_reason" not in a4,
    "compatibility_review": a4.get("compatibility_review"),
    "card_meta_plan_version": card_meta_after["plan_version"],
    "card_meta_dependency_audit": card_meta_after["dependency_audit"],
    "validated_card_sha256_matches": a4["compatibility_review"]["validated_card_sha256"] == post_card_sha,
    "other_cards_still_stale": [a["artifact_id"] for a in after["artifacts"] if a["status"] == "stale"],
    "decisions": len(after["decisions"]),
}

EV["assertions"].extend([
    {"name": "plan_version 提升至 2", "pass": after["plan_version"] == 2},
    {"name": "涌现事实两条入账且为 accepted_fact", "pass": EV["after"]["emergent_facts_present"]},
    {"name": "chapter-card-04 恢复 active", "pass": a4["status"] == "active"},
    {"name": "STALE 原因已清除", "pass": EV["after"]["stale_reason_cleared"]},
    {"name": "compatibility_review.method=planner_revalidation", "pass": a4["compatibility_review"]["method"] == "planner_revalidation"},
    {"name": "validated_card_sha256 与实际卡片一致（内容未漂移）", "pass": EV["after"]["validated_card_sha256_matches"]},
    {"name": "卡片 plan_version 与 state 同步为 2", "pass": card_meta_after["plan_version"] == 2},
    {"name": "其余历史卡仍 STALE（失效传播真实、逐张推进）", "pass": len(EV["after"]["other_cards_still_stale"]) == 3},
    {"name": "001 canon 零写入（前后 SHA 一致）", "pass": canon_sha_before == canon_sha_after,
     "detail": {"before": canon_sha_before, "after": canon_sha_after}},
])

EV["canon_sha_after"] = canon_sha_after
EV["all_pass"] = all(x["pass"] for x in EV["assertions"])
EV["assertion_count"] = len(EV["assertions"])
EV["passed_count"] = sum(1 for x in EV["assertions"] if x["pass"])

jdump(SB / "closed-loop-evidence.json", EV)

print("\n=== 断言汇总 ===")
for x in EV["assertions"]:
    print(f"  {'PASS' if x['pass'] else 'FAIL'}  {x['name']}")
print(f"\n总计 {EV['passed_count']}/{EV['assertion_count']} 通过；all_pass={EV['all_pass']}")
print(f"001 canon SHA before/after: {canon_sha_before[:12]}… / {canon_sha_after[:12]}…")
print(f"证据已写：{SB / 'closed-loop-evidence.json'}")

if not EV["all_pass"]:
    sys.exit(1)
