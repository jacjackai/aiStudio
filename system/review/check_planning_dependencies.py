#!/usr/bin/env python3
"""Fail-closed fact/dependency gate for chapter dispatch."""
import argparse, hashlib, json, re, sys
from pathlib import Path

MARKER = re.compile(r"<!--\s*planning-dependencies:\s*(.*?)\s*-->", re.S)
STATUSES = {"draft_candidate", "accepted_fact", "accepted_interpretation", "uncertain_interpretation", "rejected"}
CLAIM_TYPES = {"event", "observation", "interpretation", "character_belief"}
RELATIONS = {"requires", "context"}


def validate(state):
    if not isinstance(state, dict) or state.get("schema_version") != 1:
        raise ValueError("planning_state schema_version 必须为 1")
    if not isinstance(state.get("plan_version"), int) or state["plan_version"] < 1:
        raise ValueError("plan_version 必须为正整数")
    facts, artifacts = state.get("facts"), state.get("artifacts")
    if not isinstance(facts, list) or not isinstance(artifacts, list):
        raise ValueError("facts 与 artifacts 必须为数组")
    fids = [x.get("fact_id") for x in facts if isinstance(x, dict)]
    aids = [x.get("artifact_id") for x in artifacts if isinstance(x, dict)]
    if len(fids) != len(facts) or any(not x for x in fids) or len(set(fids)) != len(fids):
        raise ValueError("facts.fact_id 缺失或重复")
    if len(aids) != len(artifacts) or any(not x for x in aids) or len(set(aids)) != len(aids):
        raise ValueError("artifacts.artifact_id 缺失或重复")
    for fact in facts:
        if fact.get("claim_type") not in CLAIM_TYPES or fact.get("status") not in STATUSES:
            raise ValueError(f"{fact['fact_id']}: claim_type/status 非法")
        if (fact.get("claim_type") == "interpretation" and fact.get("status") == "accepted_fact") or (fact.get("claim_type") != "interpretation" and fact.get("status") == "uncertain_interpretation"):
            raise ValueError(f"{fact['fact_id']}: interpretation 类型与状态不匹配")
        if not isinstance(fact.get("claim"), str) or not fact["claim"].strip() or not isinstance(fact.get("source_ref"), str) or not fact["source_ref"].strip():
            raise ValueError(f"{fact['fact_id']}: claim/source_ref 必须为非空字符串")
    for artifact in artifacts:
        if artifact.get("status") not in {"active", "stale"}:
            raise ValueError(f"{artifact['artifact_id']}: status 必须为 active/stale")
        if not isinstance(artifact.get("fact_dependencies"), list) or artifact.get("dependencies_complete") is not True:
            raise ValueError(f"{artifact['artifact_id']}: 依赖清单缺失或未声明完整")
        audit = artifact.get("dependency_audit")
        audit_fields = ("start_state", "core_events", "redlines", "end_state")
        if not isinstance(audit, dict) or any(audit.get(k) is not True for k in audit_fields) or not isinstance(audit.get("reviewed_by"), str) or not audit.get("reviewed_by") or not isinstance(audit.get("source_ref"), str) or not audit.get("source_ref"):
            raise ValueError(f"{artifact['artifact_id']}: dependency_audit 四项核对及审计来源必须完整")
    return {x["fact_id"]: x for x in facts}, {x["artifact_id"]: x for x in artifacts}


def check(state, card, chapter, emergence_entries=None):
    facts, artifacts = validate(state)
    matches = list(MARKER.finditer(card))
    if len(matches) != 1:
        return [f"章节卡必须且只能包含一个 planning-dependencies 元数据块（当前 {len(matches)} 个）"], []
    try:
        meta = json.loads(matches[0].group(1))
    except json.JSONDecodeError as exc:
        return [f"planning-dependencies JSON 无效: {exc}"], []
    required = {"artifact_id", "chapter", "plan_version", "dependencies_complete", "fact_dependencies", "dependency_audit"}
    missing = sorted(required - set(meta))
    if missing:
        return ["元数据缺字段: " + ", ".join(missing)], []
    problems, warnings = [], []
    if str(meta["chapter"]).zfill(2) != str(chapter).zfill(2):
        problems.append("卡片章号与派工章号不一致")
    if meta["dependencies_complete"] is not True:
        problems.append("章节卡未声明依赖清单完整")
    artifact = artifacts.get(meta["artifact_id"])
    if artifact is None:
        problems.append(f"planning_state 缺少 artifact_id={meta['artifact_id']}")
    else:
        if artifact.get("status") == "stale":
            problems.append(f"章节卡已标记 STALE: {meta['artifact_id']}")
        if artifact.get("chapter") is not None and str(artifact["chapter"]).zfill(2) != str(chapter).zfill(2):
            problems.append("planning_state artifact 的 chapter 与派工章号不一致")
        if artifact.get("fact_dependencies") != meta["fact_dependencies"]:
            problems.append("卡片依赖声明与 planning_state 登记不一致")
        if artifact.get("dependency_audit") != meta["dependency_audit"]:
            problems.append("卡片依赖审计与 planning_state 登记不一致")
        if meta["plan_version"] != artifact.get("plan_version"):
            problems.append("卡片 plan_version 与 planning_state artifact 登记不一致")
        review = artifact.get("compatibility_review") or {}
        if review.get("method") == "planner_revalidation":
            actual_card_hash = hashlib.sha256(card.encode("utf-8")).hexdigest()
            if review.get("validated_card_sha256") != actual_card_hash:
                problems.append("STALE 恢复后的章节卡内容已变化，必须重新规划复核")
        if artifact.get("plan_version") != state["plan_version"]:
            if review.get("status") != "compatible" or review.get("reviewed_against_version") != state["plan_version"]:
                problems.append("规划版本已变化且未完成兼容性复核")
    audit = meta["dependency_audit"]
    audit_fields = ("start_state", "core_events", "redlines", "end_state")
    if not isinstance(audit, dict) or any(audit.get(k) is not True for k in audit_fields) or not audit.get("reviewed_by") or not audit.get("source_ref"):
        problems.append("dependency_audit 必须核对起始状态、承重事件、红线、结束状态并记录审计来源")
    dep_ids = [x.get("fact_id") for x in meta["fact_dependencies"] if isinstance(x, dict)]
    if len(dep_ids) != len(set(dep_ids)):
        problems.append("事实依赖 fact_id 不得重复")
    for dep in meta["fact_dependencies"]:
        if not isinstance(dep, dict) or dep.get("relation") not in RELATIONS or not dep.get("fact_id"):
            problems.append(f"非法事实依赖项: {dep!r}")
            continue
        fact = facts.get(dep["fact_id"])
        if fact is None:
            problems.append(f"依赖事实不存在: {dep['fact_id']}")
            continue
        status, relation = fact["status"], dep["relation"]
        if status in {"accepted_fact", "accepted_interpretation"}:
            continue
        if relation == "requires":
            problems.append(f"依赖 {dep['fact_id']}={status}，required 事实尚未接受")
        elif status == "rejected":
            warnings.append(f"context 引用已拒绝事实 {dep['fact_id']}，不得作为正向事实")
        else:
            warnings.append(f"context 引用未确认事实 {dep['fact_id']}={status}，不得写成客观事实")

    last_cp = state.get("last_arc_checkpoint_chapter")
    interval = state.get("arc_checkpoint_interval", 4)
    if (
        isinstance(last_cp, int) and not isinstance(last_cp, bool)
        and isinstance(interval, int) and not isinstance(interval, bool) and interval > 0
    ):
        try:
            chapter_num = int(str(chapter).lstrip("0") or "0")
        except ValueError:
            chapter_num = 0
        completed_before = max(0, chapter_num - 1)
        chapters_since = max(0, completed_before - last_cp)
        if chapters_since >= interval:
            warnings.append(
                f"距离上次幕间巡检（第 {last_cp:02d} 章）已推进 {chapters_since} 章（阈值 {interval} 章），建议先跑一次「幕间五问巡检」校准下批章节卡"
            )

    if isinstance(emergence_entries, list):
        pending = [
            e for e in emergence_entries
            if isinstance(e, dict)
            and str(e.get("status", "pending")).lower() not in {"accepted", "rejected", "resolved", "closed"}
        ]
        if pending:
            first_id = pending[0].get("emergence_id") or pending[0].get("id") or "未编号涌现"
            warnings.append(
                f"存在 {len(pending)} 条待处理重大涌现（如 {first_id}），建议先跑一次「幕间五问巡检」确认后续走向"
            )

    return problems, warnings


def main():
    ap = argparse.ArgumentParser(description="章节派工事实依赖闸")
    ap.add_argument("--state", required=True)
    ap.add_argument("--card", required=True)
    ap.add_argument("--chapter", required=True)
    ap.add_argument("--emergence", default="")
    args = ap.parse_args()
    try:
        state_path = Path(args.state)
        state = json.loads(state_path.read_text(encoding="utf-8"))
        card = Path(args.card).read_text(encoding="utf-8")
        emergence_entries = None
        em_path = Path(args.emergence) if args.emergence else state_path.with_name("emergence_registry.json")
        if em_path.is_file():
            em_data = json.loads(em_path.read_text(encoding="utf-8"))
            if isinstance(em_data, dict):
                emergence_entries = em_data.get("entries")
        problems, warnings = check(state, card, args.chapter, emergence_entries=emergence_entries)
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
        print(f"[BLOCKED] {exc}", file=sys.stderr)
        return 3
    for item in warnings:
        print(f"[WARN] {item}")
    for item in problems:
        print(f"[BLOCKED] {item}")
    if problems:
        print("BLOCKED")
        return 2
    print("PASS — 事实依赖与规划版本可派工")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
