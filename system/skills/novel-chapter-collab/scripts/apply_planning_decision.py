#!/usr/bin/env python3
"""Apply evidence-backed ACCEPT/REJECT/HOLD and target STALE propagation."""
import argparse, json, os, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path

PLACEHOLDERS = {"x", "todo", "tbd", "none", "null", "n/a", "placeholder", "待补", "待填写"}


def _verified_evidence(state, ref, field):
    if not isinstance(ref, str) or not ref.strip() or ref.strip().lower() in PLACEHOLDERS:
        raise ValueError(f"{field} 必须是非占位的证据 ID")
    registry = state.get("evidence_registry")
    if not isinstance(registry, list):
        raise ValueError("planning_state 缺少 evidence_registry，不能证明证据可追溯")
    matches = [x for x in registry if isinstance(x, dict) and x.get("evidence_id") == ref]
    if len(matches) != 1:
        raise ValueError(f"{field} 未能唯一解析到 evidence_registry: {ref}")
    item = matches[0]
    if item.get("status") != "verified" or not isinstance(item.get("source_ref"), str) or not item["source_ref"].strip() or not isinstance(item.get("locator"), str) or not item["locator"].strip() or not isinstance(item.get("description"), str) or not item["description"].strip():
        raise ValueError(f"{field} 对应证据记录不完整或未经核验: {ref}")
    return item


def apply(state, decision):
    if state.get("schema_version") != 1:
        raise ValueError("planning_state schema_version 必须为 1")
    verdict = decision.get("verdict")
    if verdict not in {"ACCEPT", "REJECT", "HOLD"}:
        raise ValueError("verdict 必须为 ACCEPT/REJECT/HOLD")
    for key in ("decision_id", "rationale", "source_ref", "evidence_refs"):
        if not decision.get(key):
            raise ValueError(f"{key} 必填")
    evidence_refs = decision.get("evidence_refs")
    if not isinstance(evidence_refs, list) or not evidence_refs or any(not isinstance(x, str) for x in evidence_refs) or len(evidence_refs) != len(set(evidence_refs)):
        raise ValueError("evidence_refs 必须是非空、无重复的证据 ID 字符串数组")
    _verified_evidence(state, decision["source_ref"], "source_ref")
    for evidence_ref in evidence_refs:
        _verified_evidence(state, evidence_ref, "evidence_refs")
    constraints = decision.get("author_constraint_changes", [])
    if not isinstance(constraints, list):
        raise ValueError("author_constraint_changes 必须为数组")
    if constraints:
        auth = decision.get("authorization_ref")
        approval = next((x for x in state.get("author_approvals", []) if x.get("approval_id") == auth), None)
        if not approval or approval.get("status") != "approved" or approval.get("actor_role") != "author":
            raise ValueError("变更作者硬约束必须引用作者本人明确批准的 authorization_ref")
        approved_ids = set(approval.get("constraint_ids", []))
        registry = {x.get("constraint_id"): x for x in state.get("author_constraints", [])}
        for change in constraints:
            cid = change.get("constraint_id")
            if cid not in approved_ids:
                raise ValueError(f"authorization_ref 未授权修改该硬约束: {cid}")
            item = registry.get(cid)
            if item is None:
                raise ValueError(f"作者硬约束不存在: {cid}")
            if change.get("action") == "retire":
                item["status"] = "retired"
            elif change.get("action") == "update" and change.get("text") and change.get("source_ref"):
                item.update(text=change["text"], source_ref=change["source_ref"], status="active")
            else:
                raise ValueError(f"作者硬约束变更格式非法: {change!r}")
    facts = {x.get("fact_id"): x for x in state.get("facts", [])}
    fact_id = decision.get("fact_id")
    if fact_id and fact_id not in facts:
        raise ValueError(f"事实不存在: {fact_id}")
    raw_changed = decision.get("changed_fact_ids", [])
    if verdict == "ACCEPT" and (not isinstance(raw_changed, list) or not raw_changed or len(raw_changed) != len(set(raw_changed))):
        raise ValueError("ACCEPT 必须提供无重复的 changed_fact_ids 数组")
    changed = set(raw_changed) if verdict == "ACCEPT" else set()
    if verdict == "HOLD" and not fact_id:
        raise ValueError("HOLD 必须绑定 fact_id")
    if changed - set(facts):
        raise ValueError("changed_fact_ids 不存在: " + ", ".join(sorted(changed - set(facts))))
    if decision["decision_id"] in {x.get("decision_id") for x in state.get("decisions", [])}:
        raise ValueError("decision_id 重复: " + str(decision["decision_id"]))
    if fact_id:
        fact = facts[fact_id]
        if fact.get("status") in {"accepted_fact", "accepted_interpretation"} and verdict in {"HOLD", "REJECT"}:
            raise ValueError("routine HOLD/REJECT 不得降级已接受事实；须走显式 canon revision")
    if verdict == "ACCEPT":
        if not fact_id or fact_id not in changed:
            raise ValueError("ACCEPT 的 fact_id 必须包含在 changed_fact_ids 中")
        for changed_id in changed:
            fact = facts[changed_id]
            if fact.get("status") in {"accepted_fact", "accepted_interpretation"}:
                raise ValueError(f"事实已接受，不得重复 ACCEPT：{changed_id}")
            fact["status"] = "accepted_interpretation" if fact.get("claim_type") == "interpretation" else "accepted_fact"
            fact["decision_ref"] = decision["decision_id"]
            fact["evidence_refs"] = decision["evidence_refs"]
    elif fact_id:
        fact = facts[fact_id]
        fact["status"] = "rejected" if verdict == "REJECT" else (
            "uncertain_interpretation" if fact.get("claim_type") == "interpretation" else "draft_candidate")
        fact["decision_ref"] = decision["decision_id"]
        fact["evidence_refs"] = decision["evidence_refs"]
    before = state["plan_version"]
    if verdict == "ACCEPT":
        state["plan_version"] += 1
        for artifact in state.get("artifacts", []):
            deps = {x.get("fact_id") for x in artifact.get("fact_dependencies", [])}
            overlap = deps & changed
            if overlap:
                artifact["status"] = "stale"
                artifact["stale_reason"] = {"decision_id": decision["decision_id"], "changed_fact_ids": sorted(overlap)}
            elif artifact.get("dependencies_complete") is True:
                artifact["compatibility_review"] = {
                    "status": "compatible", "reviewed_against_version": state["plan_version"],
                    "method": "dependency_exclusion", "decision_ref": decision["decision_id"]}
            else:
                artifact["status"] = "stale"
                artifact["stale_reason"] = {"decision_id": decision["decision_id"], "reason": "dependency declaration incomplete"}
    state.setdefault("decisions", []).append({
        "decision_id": decision["decision_id"], "verdict": verdict, "fact_id": fact_id,
        "changed_fact_ids": sorted(changed), "source_ref": decision["source_ref"],
        "evidence_refs": decision["evidence_refs"], "rationale": decision["rationale"],
        "actor_role": decision.get("actor_role", "planner"),
        "authorization_ref": decision.get("authorization_ref"),
        "plan_version_before": before, "plan_version_after": state["plan_version"],
        "recorded_at": datetime.now(timezone.utc).isoformat()})
    return state


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=False, indent=2)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    except Exception:
        try: os.unlink(temp)
        except OSError: pass
        raise


def main():
    ap = argparse.ArgumentParser(description="更新规划事实并定向传播 STALE")
    ap.add_argument("--state", required=True)
    ap.add_argument("--decision", required=True)
    args = ap.parse_args()
    path = Path(args.state)
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        decision = json.loads(Path(args.decision).read_text(encoding="utf-8"))
        result = apply(state, decision)
        atomic_write(path, result)
    except (OSError, json.JSONDecodeError, ValueError, KeyError, TypeError) as exc:
        print(f"[BLOCKED] {exc}", file=sys.stderr)
        return 3
    stale = [x["artifact_id"] for x in result.get("artifacts", []) if x.get("status") == "stale"]
    print(f"[{decision['verdict']}] plan_version={result['plan_version']} stale={','.join(stale) or 'NONE'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
