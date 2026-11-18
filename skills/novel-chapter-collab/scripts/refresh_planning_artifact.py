#!/usr/bin/env python3
"""Revalidate a replanned stale chapter card against a signed-off review record."""
import argparse, hashlib, json, os, re, sys, tempfile
from pathlib import Path
import check_planning_dependencies as gate

MARKER = gate.MARKER


def refresh(state, card_text, artifact_id, reviewer, source_ref, review_record):
    facts, artifacts = gate.validate(state)
    artifact = artifacts.get(artifact_id)
    if artifact is None:
        raise ValueError("planning_state 中不存在 artifact_id=" + artifact_id)
    if artifact.get("artifact_type") != "chapter_card":
        raise ValueError("该入口只处理 chapter_card 制品")
    if artifact.get("status") != "stale":
        raise ValueError("只允许重新验证 STALE 卡片")
    if reviewer != "novel-chapter-planner":
        raise ValueError("chapter_card 只能由 novel-chapter-planner 重新验证")
    if not isinstance(review_record, dict):
        raise ValueError("必须提供独立规划复核记录")
    expected_hash = hashlib.sha256(card_text.encode("utf-8")).hexdigest()
    required_record = {
        "artifact_id": artifact_id,
        "reviewer": reviewer,
        "source_ref": source_ref,
        "plan_version": state["plan_version"],
        "card_sha256": expected_hash,
        "verdict": "REPLAN_PASS",
    }
    for key, expected in required_record.items():
        if review_record.get(key) != expected:
            raise ValueError("规划复核记录不匹配或缺失: " + key)
    review_ref = review_record.get("review_record_ref")
    if not isinstance(review_ref, str) or not review_ref.strip():
        raise ValueError("规划复核记录缺少 review_record_ref")
    registered = [x for x in state.get("evidence_registry", []) if isinstance(x, dict) and x.get("evidence_id") == review_ref]
    if len(registered) != 1:
        raise ValueError("review_record_ref 未能唯一解析到 evidence_registry")
    registered = registered[0]
    if (registered.get("status") != "verified" or registered.get("evidence_type") != "planner_revalidation"
            or registered.get("artifact_id") != artifact_id or registered.get("reviewer") != reviewer
            or registered.get("source_ref") != source_ref or registered.get("plan_version") != state["plan_version"]
            or registered.get("card_sha256") != expected_hash or registered.get("verdict") != "REPLAN_PASS"
            or not isinstance(registered.get("locator"), str) or not registered["locator"].strip()
            or not isinstance(registered.get("description"), str) or not registered["description"].strip()):
        raise ValueError("登记的规划复核证据与本次卡片/版本/审查者不匹配")
    matches = list(MARKER.finditer(card_text))
    if len(matches) != 1:
        raise ValueError("章节卡必须且只能包含一个 planning-dependencies 元数据块")
    meta = json.loads(matches[0].group(1))
    if meta.get("artifact_id") != artifact_id:
        raise ValueError("卡片 artifact_id 与指定 artifact_id 不一致")
    if meta.get("dependencies_complete") is not True:
        raise ValueError("依赖清单未声明完整")
    audit = meta.get("dependency_audit")
    fields = ("start_state", "core_events", "redlines", "end_state")
    if not isinstance(audit, dict) or any(audit.get(k) is not True for k in fields):
        raise ValueError("dependency_audit 四项核对必须全部通过")
    meta["plan_version"] = state["plan_version"]
    meta["dependency_audit"]["reviewed_by"] = reviewer
    meta["dependency_audit"]["source_ref"] = source_ref
    updated_card = card_text[:matches[0].start()] + "<!-- planning-dependencies: " + json.dumps(meta, ensure_ascii=False) + " -->" + card_text[matches[0].end():]
    validated_card_hash = hashlib.sha256(updated_card.encode("utf-8")).hexdigest()
    updated_state = json.loads(json.dumps(state))
    target = next(x for x in updated_state["artifacts"] if x["artifact_id"] == artifact_id)
    target.update({
        "status": "active",
        "plan_version": updated_state["plan_version"],
        "fact_dependencies": meta["fact_dependencies"],
        "dependencies_complete": True,
        "dependency_audit": meta["dependency_audit"],
        "compatibility_review": {
            "status": "compatible",
            "reviewed_against_version": updated_state["plan_version"],
            "method": "planner_revalidation",
            "reviewed_by": reviewer,
            "source_ref": source_ref,
            "review_record_ref": review_record["review_record_ref"],
            "reviewed_card_sha256": expected_hash,
            "validated_card_sha256": validated_card_hash,
        }
    })
    target.pop("stale_reason", None)
    problems, warnings = gate.check(updated_state, updated_card, str(meta["chapter"]))
    if problems:
        raise ValueError("重验证失败: " + "; ".join(problems))
    return updated_state, updated_card, warnings


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        raise


def main():
    parser = argparse.ArgumentParser(description="凭独立规划复核记录重新验证 STALE 章节卡")
    parser.add_argument("--state", required=True)
    parser.add_argument("--card", required=True)
    parser.add_argument("--artifact-id", required=True)
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--source-ref", required=True)
    parser.add_argument("--review-record", required=True, help="JSON: REPLAN_PASS + card_sha256 + 当前 plan_version")
    args = parser.parse_args()
    state_path, card_path = Path(args.state), Path(args.card)
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        card = card_path.read_text(encoding="utf-8")
        review_record = json.loads(Path(args.review_record).read_text(encoding="utf-8"))
        new_state, new_card, warnings = refresh(state, card, args.artifact_id, args.reviewer, args.source_ref, review_record)
        atomic_write(card_path, new_card)
        atomic_write(state_path, json.dumps(new_state, ensure_ascii=False, indent=2) + "\n")
    except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as exc:
        print("[BLOCKED] " + str(exc), file=sys.stderr)
        return 3
    for warning in warnings:
        print("[WARN] " + warning)
    print("[ACTIVE] " + args.artifact_id + " plan_version=" + str(new_state["plan_version"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
