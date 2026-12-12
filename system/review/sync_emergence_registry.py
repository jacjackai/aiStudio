#!/usr/bin/env python3
"""sync_emergence_registry.py — 把审稿记录里列出的涌现登记进项目涌现索引。

审稿席在 review-record 的 `emergences` 里逐项列出审稿时发现的涌现（无则写 []）。本脚本把每一项
登记为索引里的候选条目（draft_candidate），并核对登记结果；正文路径、正文版本和项目标识由脚本
按文件实际内容填写，不靠人工计算。

本脚本只新增候选，或按新的审稿记录更新尚未评估的候选；不给出结论，不改已评估的条目。

用法：
    python3 system/review/sync_emergence_registry.py --record <review_record.json> \
        --registry <ledger/emergence_registry.json> --project-root <项目根> \
        --prose <本章正文文件> --chapter <NN>

退出码：
    0  审稿记录里的每一项都已在索引中，且绑定的正文版本与当前正文一致
    2  无法登记或登记后仍不一致（不写入索引）
    3  参数、文件或运行环境错误
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
SCOPES = {"chapter", "volume", "work"}
SUGGESTIONS = {"ACCEPT", "REJECT", "HOLD", None}
UNASSESSED = {"draft_candidate", "under_assessment"}


def fail(msg):
    print(f"[BLOCKED] {msg}", file=sys.stderr)
    return 2


def load_json(path, label):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"[FATAL] {label} 无法读取: {exc}")


def entry_key(entry):
    return entry.get("emergence_id") if isinstance(entry, dict) else None


def sync(record, registry, prose_ref, prose_version, chapter, review_id):
    """返回 (错误列表, 新登记数, 更新数)。直接修改传入的 registry。"""
    errors = []
    items = record.get("emergences")
    if not isinstance(items, list):
        return ["审稿记录缺少 emergences 数组"], 0, 0
    entries = registry.setdefault("entries", [])
    added = updated = 0
    for i, item in enumerate(items):
        where = f"emergences[{i}]"
        errors_before = len(errors)
        if not isinstance(item, dict) or set(item) != {"emergence_id", "summary", "source_locator", "impact_scope", "initial_suggestion"}:
            errors.append(f"{where}: 字段须为 emergence_id／summary／source_locator／impact_scope／initial_suggestion")
            continue
        eid = item["emergence_id"]
        if not isinstance(eid, str) or not ID_RE.fullmatch(eid) or ".." in eid:
            errors.append(f"{where}: emergence_id 格式非法")
            continue
        if not all(isinstance(item[k], str) and item[k].strip() for k in ("summary", "source_locator")):
            errors.append(f"{eid}: summary 与 source_locator 必须为非空字符串")
        if item["impact_scope"] not in SCOPES:
            errors.append(f"{eid}: impact_scope 须为 chapter／volume／work")
        if item["initial_suggestion"] not in SUGGESTIONS:
            errors.append(f"{eid}: initial_suggestion 须为 ACCEPT／REJECT／HOLD 或 null")
        if len(errors) > errors_before:
            continue

        existing = next((e for e in entries if entry_key(e) == eid), None)
        if existing is None:
            entries.append({
                "emergence_id": eid,
                "project_id": registry.get("project_id"),
                "chapter_id": chapter,
                "prose_ref": prose_ref,
                "prose_version": prose_version,
                "source_locator": item["source_locator"],
                "assessment_record_path": None,
                "assessment_record_version": None,
                "lifecycle_status": "draft_candidate",
                "verdict": None,
                "impact_scope": item["impact_scope"],
                "related_fact_ids": [],
                "related_entities": [],
                "review_status": "not_reviewed",
                "recheck_trigger": None,
                "evidence_needed": None,
                "summary": item["summary"],
                "discovery_review_id": review_id,
            })
            added += 1
            print(f"[登记] {eid}: {item['summary']}")
            continue
        if existing.get("chapter_id") != chapter or existing.get("prose_ref") != prose_ref:
            errors.append(f"{eid}: 编号已被其他章或其他正文的条目占用，不得复用")
            continue
        if existing.get("prose_version") == prose_version:
            continue
        if existing.get("lifecycle_status") in UNASSESSED and existing.get("verdict") is None:
            existing["prose_version"] = prose_version
            existing["source_locator"] = item["source_locator"]
            existing["discovery_review_id"] = review_id
            updated += 1
            print(f"[更新] {eid}: 尚未评估的候选按新正文版本重新绑定")
            continue

    # 登记完后逐项核对：每一项都必须在索引中，且绑定当前正文版本。
    for item in items:
        if not isinstance(item, dict):
            continue
        eid = item.get("emergence_id")
        existing = next((e for e in entries if entry_key(e) == eid), None)
        if existing is None:
            continue  # 上面已记为错误
        if existing.get("prose_version") != prose_version:
            errors.append(f"{eid}: 已评估的条目绑定的是旧正文版本，须由评估席复评后才能通过")
    return errors, added, updated


def write_atomic(path, data):
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main():
    ap = argparse.ArgumentParser(description="按审稿记录登记项目涌现索引")
    for field in ("record", "registry", "project-root", "prose", "chapter"):
        ap.add_argument("--" + field, required=True)
    args = ap.parse_args()

    record = load_json(args.record, "审稿记录")
    registry = load_json(args.registry, "涌现登记索引")
    if not isinstance(record, dict) or record.get("review_scope") != "manuscript_review":
        return fail("只有 manuscript_review 的审稿记录可以登记涌现")
    if record.get("chapter") != str(args.chapter).zfill(2):
        return fail("审稿记录的章号与要登记的章号不一致")
    if not isinstance(registry, dict) or not isinstance(registry.get("entries"), list) \
            or not isinstance(registry.get("project_id"), str) or not registry["project_id"]:
        return fail("涌现登记索引格式不对：需要 project_id 与 entries 数组")

    root = Path(args.project_root).resolve()
    prose = Path(args.prose).resolve()
    try:
        prose_ref = prose.relative_to(root).as_posix()
    except ValueError:
        return fail("正文文件不在项目目录内")
    if not prose.is_file():
        return fail(f"正文文件不存在: {prose}")
    prose_version = hashlib.sha256(prose.read_bytes()).hexdigest()
    if record.get("body_state") != "present" or record.get("body_sha256") != prose_version:
        return fail("审稿记录绑定的正文版本与当前正文不一致，须先重新审查")

    before = json.dumps(registry, ensure_ascii=False, sort_keys=True)
    errors, added, updated = sync(record, registry, prose_ref, prose_version,
                                  record["chapter"], record.get("review_id"))
    if errors:
        for error in errors:
            print(f"[BLOCKED] {error}", file=sys.stderr)
        return 2
    if json.dumps(registry, ensure_ascii=False, sort_keys=True) != before:
        write_atomic(Path(args.registry), registry)
    print(f"PASS: 审稿记录列出 {len(record['emergences'])} 项涌现；新登记 {added} 项，更新 {updated} 项")
    return 0


if __name__ == "__main__":
    sys.exit(main())
