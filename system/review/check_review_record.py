#!/usr/bin/env python3
"""Fail-closed reviewer record gate. Semantic review remains the review skill's job."""
import argparse, hashlib, json, re, subprocess, sys
from datetime import datetime
from pathlib import Path

MARKER = re.compile(r"<!--\s*planning-dependencies:\s*(.*?)\s*-->", re.S)
BLOCK = re.compile(r"\x60\x60\x60review-record\s*\n(.*?)\n\x60\x60\x60", re.S)
REVIEWER = "novel-chapter-review"
SCOPES = {"dispatch_preflight", "manuscript_review"}
VERDICTS = {"PASS", "REVIEW_BLOCKED", "REVIEW_REQUIRED", "UNCERTAIN"}
SOURCE_FIELDS = {"source_comment_id", "source_ref", "source_actor"}
REQUIRED = {
    "schema_version", "review_id", "artifact_id", "chapter", "reviewer",
    "verdict", "review_scope", "source_comment_id", "source_ref", "source_actor",
    "plan_version", "artifact_state_sha256", "card_sha256", "body_state",
    "body_sha256", "reviewed_at", "evidence_refs", "emergences"
}
# 审稿时发现的涌现，逐项列出；无涌现写 []。管线据此登记项目涌现索引。
EMERGENCE_FIELDS = {"emergence_id", "summary", "source_locator", "impact_scope", "initial_suggestion"}
EMERGENCE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")

def stop(msg):
    raise ValueError(msg)

def read_json(path, label):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc: stop(f"{label} 不可读/无效: {exc}")

def sha(data):
    return hashlib.sha256(data).hexdigest()

def artifact_sha(artifact):
    return sha(json.dumps(artifact, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))

def verify_source(record, repo, ticket, allow):
    cid = record["source_comment_id"]
    try:
        p = subprocess.run(["gh", "api", f"repos/{repo}/issues/comments/{cid}"], capture_output=True, text=True, check=False)
    except OSError as exc: stop(f"gh 不可用，来源无法验证: {exc}")
    if p.returncode: stop(f"审查来源评论不可验证（gh rc={p.returncode}）")
    try: comment = json.loads(p.stdout)
    except json.JSONDecodeError: stop("gh 返回的来源评论 JSON 无效")
    if not comment.get("issue_url", "").endswith(f"/issues/{ticket}"): stop("审查来源评论不属于配置的章节 Issue")
    actor = (comment.get("user") or {}).get("login", "")
    if actor not in allow or record["source_actor"] != actor: stop("审查来源作者不在 allowlist 或 source_actor 不匹配")
    if record["source_ref"] != comment.get("html_url"): stop("source_ref 与 GitHub 评论 URL 不匹配")
    match = BLOCK.search(comment.get("body", ""))
    if not match: stop("GitHub 审查评论缺少 review-record JSON 块")
    try: payload = json.loads(match.group(1))
    except json.JSONDecodeError: stop("GitHub review-record JSON 块无效")
    expected = {k: v for k, v in record.items() if k not in SOURCE_FIELDS}
    if payload != expected: stop("落盘记录与 GitHub 审查评论中的结构化记录不一致")

def check(args):
    state = read_json(args.state, "planning_state")
    config = read_json(args.config, "pipeline_config")
    record = read_json(args.record, "review_record")
    if not isinstance(state, dict) or type(state.get("plan_version")) is not int: stop("planning_state.plan_version 非法")
    if not isinstance(record, dict) or set(record) != REQUIRED:
        keys = set(record) if isinstance(record, dict) else set()
        stop(f"review_record 字段集合错误 missing={sorted(REQUIRED-keys)} extra={sorted(keys-REQUIRED)}")
    if record["schema_version"] != 1: stop("schema_version 必须为 1")
    if record["reviewer"] != REVIEWER: stop("reviewer 未授权")
    if record["review_scope"] not in SCOPES or record["review_scope"] != args.scope: stop("review_scope 与当前生命周期检查点不匹配")
    if record["verdict"] not in VERDICTS: stop("verdict 非法")
    if record["verdict"] != "PASS": stop(f"reviewer verdict={record['verdict']}，fail-closed")
    if record["chapter"] != str(args.chapter).zfill(2): stop("review chapter 与派工章号不一致")
    if not isinstance(record["artifact_id"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", record["artifact_id"]) or ".." in record["artifact_id"]:
        stop("artifact_id 格式非法，拒绝路径穿越")
    if type(record["plan_version"]) is not int: stop("plan_version 必须为整数")
    card_bytes = Path(args.card).read_bytes()
    card_text = card_bytes.decode("utf-8")
    matches = list(MARKER.finditer(card_text))
    if len(matches) != 1: stop(f"章节卡必须且只能包含一个 planning-dependencies 块（当前 {len(matches)}）")
    try: meta = json.loads(matches[0].group(1))
    except json.JSONDecodeError as exc: stop(f"章节卡元数据 JSON 无效: {exc}")
    if record["artifact_id"] != meta.get("artifact_id"): stop("artifact_id 与当前章节卡不一致")
    if record["plan_version"] != state["plan_version"] or record["plan_version"] != meta.get("plan_version"): stop("plan_version 与当前台账/卡片不一致")
    artifacts = state.get("artifacts")
    if not isinstance(artifacts, list): stop("planning_state.artifacts 缺失")
    found = [a for a in artifacts if isinstance(a, dict) and a.get("artifact_id") == record["artifact_id"]]
    if len(found) != 1: stop("artifact_id 缺失或重复")
    artifact = found[0]
    if artifact.get("status") != "active" or artifact.get("plan_version") != record["plan_version"]: stop("artifact 非 active 或 plan_version 不匹配")
    if record["artifact_state_sha256"] != artifact_sha(artifact): stop("artifact 状态 hash 不匹配，旧审查记录失效")
    if record["card_sha256"] != sha(card_bytes): stop("card_sha256 不匹配，旧 PASS 不得复用")
    body_path = Path(args.body)
    exists = body_path.is_file()
    body = body_path.read_bytes() if exists else None
    if record["body_state"] != ("present" if exists else "absent"): stop("body_state 与当前正文存在状态不匹配")
    if exists:
        if record["body_sha256"] != sha(body): stop("body_sha256 不匹配，必须重新审查")
    elif record["body_sha256"] is not None: stop("正文不存在时 body_sha256 必须为 null")
    if args.scope == "manuscript_review" and not exists: stop("manuscript_review 必须绑定已交付正文")
    if not isinstance(record["source_comment_id"], int) or record["source_comment_id"] <= 0: stop("source_comment_id 必须为正整数")
    if not isinstance(record["evidence_refs"], list): stop("evidence_refs 必须为数组")
    emergences = record["emergences"]
    if not isinstance(emergences, list): stop("emergences 必须为数组（无涌现写 []）")
    seen_ids = set()
    for item in emergences:
        if not isinstance(item, dict) or set(item) != EMERGENCE_FIELDS: stop("emergences 条目字段须为 emergence_id／summary／source_locator／impact_scope／initial_suggestion")
        eid = item["emergence_id"]
        if not isinstance(eid, str) or not EMERGENCE_ID.fullmatch(eid) or ".." in eid: stop("emergence_id 格式非法（ASCII 字母数字及 ._-）")
        if eid in seen_ids: stop(f"emergences 内 emergence_id 重复: {eid}")
        seen_ids.add(eid)
        for field in ("summary", "source_locator"):
            if not isinstance(item[field], str) or not item[field].strip(): stop(f"emergence {eid} 的 {field} 必须为非空字符串")
        if item["impact_scope"] not in {"chapter", "volume", "work"}: stop(f"emergence {eid} 的 impact_scope 须为 chapter／volume／work")
        if item["initial_suggestion"] not in {"ACCEPT", "REJECT", "HOLD", None}: stop(f"emergence {eid} 的 initial_suggestion 须为 ACCEPT／REJECT／HOLD 或 null")
    if emergences and args.scope != "manuscript_review": stop("dispatch_preflight 尚无正文，emergences 必须为空")
    for field in ("review_id", "source_ref", "source_actor", "reviewed_at"):
        if not isinstance(record[field], str) or not record[field].strip(): stop(f"{field} 必须为非空字符串")
    for field in ("artifact_state_sha256", "card_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}", str(record[field])): stop(f"{field} 必须为 64 位小写 SHA-256")
    if record["body_sha256"] is not None and not re.fullmatch(r"[0-9a-f]{64}", str(record["body_sha256"])): stop("body_sha256 格式非法")
    try: datetime.fromisoformat(record["reviewed_at"].replace("Z", "+00:00"))
    except (TypeError, ValueError): stop("reviewed_at 必须为 ISO-8601")
    allow = config.get("reviewer_github_logins")
    if not isinstance(allow, list) or not allow or not all(isinstance(x, str) and x for x in allow): stop("reviewer_github_logins 未配置")
    verify_source(record, args.repo, args.ticket, set(allow))
    print(f"PASS — {args.scope} reviewer record valid: {record['review_id']}")
    return 0

def main():
    ap = argparse.ArgumentParser(description="章节 reviewer verdict gate")
    for field in ("state", "card", "body", "record", "config", "repo", "ticket", "chapter", "scope"):
        ap.add_argument("--" + field, required=True)
    args = ap.parse_args()
    try: return check(args)
    except (OSError, UnicodeDecodeError, ValueError, TypeError, KeyError) as exc:
        print(f"[BLOCKED] {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
