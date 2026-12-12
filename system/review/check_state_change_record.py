#!/usr/bin/env python3
"""Fail-closed checker for one chapter's character-state change record."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

META_RE = re.compile(r"<!--\s*state-change-metadata\s*(\{.*?\})\s*-->", re.S)
HEX64 = re.compile(r"^[0-9a-f]{64}$")
CATEGORIES = (
    "knowledge", "beliefs", "relationships", "objects_resources",
    "commitments_secrets", "place_time", "rules_facts",
)
STATUSES = {"有变化", "无变化", "不确定", "不适用"}
DISPOSITIONS = {
    "状态变化", "规划变化", "已评估不影响", "未决",
}


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--record", required=True, type=Path)
    parser.add_argument("--body", required=True, type=Path)
    parser.add_argument("--card", required=True, type=Path, help="frozen chapter card whose SHA-256 is bound in the record")
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--chapter", required=True)
    parser.add_argument("--allow-pending", action="store_true", help="permit pending acceptance status for isolated reconstruction evidence only")
    args = parser.parse_args()

    root = args.project_root.resolve()
    record = args.record.resolve()
    body = args.body.resolve()
    card = args.card.resolve()
    registry_path = args.registry.resolve()
    if not root.is_dir():
        print("[FATAL] project-root 目录不存在: %s" % root, file=sys.stderr)
        return 3
    required_files = ((record, "记录", "规划席"), (body, "正文", "规划席"), (registry_path, "涌现索引", "审稿席"))
    for path, label, owner in required_files:
        if not path.is_file():
            print("[FATAL] %s文件不存在: %s；处理席位：%s" % (label, path, owner), file=sys.stderr)
            return 3
    try:
        prose = body.read_text(encoding="utf-8")
        lines = len(prose.splitlines())
        raw = record.read_text(encoding="utf-8")
        match = META_RE.search(raw)
        if not match:
            print("[FAIL] 记录头缺少 state-change-metadata JSON 块；处理席位：规划席")
            return 2
        try:
            meta = json.loads(match.group(1))
        except json.JSONDecodeError as exc:
            print("[FAIL] 记录头 JSON 格式错误: %s；处理席位：规划席" % exc)
            return 2
        registry = load_json(registry_path)
    except (OSError, UnicodeError, ValueError) as exc:
        print("[FATAL] 文件读取或 JSON 解析失败: %s；处理席位：工程／验收席" % exc, file=sys.stderr)
        return 3

    errors = []
    required = (
        "format_version", "chapter_id", "prose_path", "prose_sha256",
        "card_path", "card_sha256", "record_version", "content_review_status",
        "record_check_status",
    )
    for key in required:
        if key not in meta or meta[key] in (None, ""):
            errors.append(("记录头缺少必填字段 %s" % key, "规划席"))
    if meta.get("format_version") != 1:
        errors.append(("format_version 必须为 1", "规划席"))
    if meta.get("chapter_id") != args.chapter:
        errors.append(("chapter_id 与目标章不一致", "规划席"))
    if not isinstance(meta.get("record_version"), int) or isinstance(meta.get("record_version"), bool) or meta.get("record_version", 0) < 1:
        errors.append(("record_version 必须为正整数", "规划席"))
    for key in ("prose_sha256", "card_sha256"):
        value = meta.get(key)
        if not isinstance(value, str) or (not HEX64.fullmatch(value) and not (args.allow_pending and value == "__WORKBUDDY_FILL__")):
            errors.append(("%s 必须是 64 位 SHA-256（占位符仅允许用于隔离重建）" % key, "规划席"))
    if isinstance(meta.get("prose_sha256"), str) and HEX64.fullmatch(meta["prose_sha256"]):
        if meta["prose_sha256"] != sha256(body):
            errors.append(("正文 SHA-256 与当前正文不一致", "规划席"))
    try:
        expected_prose_path = body.relative_to(root).as_posix()
        if meta.get("prose_path") != expected_prose_path:
            errors.append(("prose_path 与实际正文路径不一致", "规划席"))
    except ValueError:
        errors.append(("正文路径不在 project-root 内", "规划席"))
    if not card.is_file():
        print("[FATAL] 章节卡文件不存在: %s；处理席位：规划席" % card, file=sys.stderr)
        return 3
    try:
        expected_card_path = card.relative_to(root).as_posix()
        if meta.get("card_path") != expected_card_path:
            errors.append(("card_path 与实际冻结卡路径不一致", "规划席"))
    except ValueError:
        errors.append(("章节卡路径不在 project-root 内", "规划席"))
    if isinstance(meta.get("card_sha256"), str) and HEX64.fullmatch(meta["card_sha256"]):
        if meta["card_sha256"] != sha256(card):
            errors.append(("卡片 SHA-256 与当前冻结卡不一致", "规划席"))
    elif not (args.allow_pending and meta.get("card_sha256") == "__WORKBUDDY_FILL__"):
        errors.append(("卡片 SHA-256 无法核对", "规划席"))
    if meta.get("content_review_status") != "passed":
        errors.append(("content_review_status 必须为 passed", "审稿席"))
    if meta.get("record_check_status") not in ("verified", "pending"):
        errors.append(("record_check_status 必须为 verified/pending；有争议不得派工", "验收席"))

    status_section = re.search(r"## 状态类别逐项判定\s*(.*?)(?=\n## |\Z)", raw, re.S)
    seen_categories = {}
    if not status_section:
        errors.append(("缺少状态类别逐项判定", "规划席"))
    else:
        for line in status_section.group(1).splitlines():
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and cells[0] in CATEGORIES:
                seen_categories[cells[0]] = cells[1]
        for category in CATEGORIES:
            if seen_categories.get(category) not in STATUSES:
                errors.append(("状态类别 %s 必须明确选择四种状态之一" % category, "规划席"))

    change_section = re.search(r"## 变化条目\s*(.*?)(?=\n## |\Z)", raw, re.S)
    change_rows = {}
    category_rows = {}
    if not change_section:
        errors.append(("缺少变化条目表", "规划席"))
    else:
        for line in change_section.group(1).splitlines():
            if not line.strip().startswith("|"):
                continue
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) < 5 or cells[0].lower() in ("id", "---"):
                continue
            item_id, category, description, locator, check_result = cells[:5]
            if not item_id or item_id in change_rows:
                errors.append(("变化条目 ID 缺失或重复: %s" % item_id, "规划席"))
                continue
            if category not in CATEGORIES:
                errors.append(("变化条目 %s 的状态类别非法" % item_id, "规划席"))
            if check_result not in ("已核实", "有争议", "待裁定"):
                errors.append(("变化条目 %s 的核对结果必须为已核实／有争议／待裁定" % item_id, "验收席"))
            change_rows[item_id] = {"category": category, "check": check_result}
            category_rows.setdefault(category, []).append(item_id)
            anchors = re.findall(r"(?<![\w])(?:L\d+|第\d+行|\d+)(?![\w])", locator)
            numbers = [int(re.search(r"\d+", anchor).group(0)) for anchor in anchors]
            if not numbers:
                errors.append(("变化条目 %s 缺明确正文行号（如 L15／第15行／单独数字）" % item_id, "规划席"))
            elif any(number < 1 or number > lines for number in numbers):
                errors.append(("变化条目 %s 行号超出正文范围（正文共 %d 行）" % (item_id, lines), "规划席"))

    for category in CATEGORIES:
        status = seen_categories.get(category)
        rows = category_rows.get(category, [])
        verified_rows = [item_id for item_id in rows if change_rows[item_id]["check"] == "已核实"]
        if status == "有变化" and not rows:
            errors.append(("状态类别 %s 标为有变化，但没有对应变化条目" % category, "规划席"))
        if status == "有变化" and not verified_rows and not args.allow_pending:
            errors.append(("状态类别 %s 标为有变化，但没有已核实变化条目" % category, "规划席"))
        if status == "无变化" and rows:
            errors.append(("状态类别 %s 标为无变化，却存在变化条目" % category, "规划席"))

    planning_section = re.search(r"## 规划裁定\s*(.*?)(?=\n## |\Z)", raw, re.S)
    if planning_section:
        for line in planning_section.group(1).splitlines():
            if not line.strip().startswith("|"):
                continue
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) < 5 or cells[0].lower() in ("变化条目", "---"):
                continue
            for item_id in re.findall(r"[A-Za-z][A-Za-z0-9_-]*", cells[0]):
                if item_id not in change_rows:
                    errors.append(("规划裁定引用不存在的变化条目: %s" % item_id, "规划席"))
                elif change_rows[item_id]["check"] != "已核实":
                    errors.append(("规划裁定只能引用已核实变化条目: %s" % item_id, "规划席"))
    else:
        errors.append(("缺少规划裁定", "规划席"))

    try:
        entries = registry.get("entries", [])
        if not isinstance(entries, list):
            raise ValueError("registry.entries 必须是数组")
    except (AttributeError, ValueError) as exc:
        print("[FATAL] 涌现索引结构错误: %s" % exc, file=sys.stderr)
        return 3
    chapter_entries = {}
    for item in entries:
        if isinstance(item, dict) and str(item.get("chapter_id", "")).zfill(2) == str(args.chapter).zfill(2):
            chapter_entries[item.get("emergence_id")] = item

    disposition_section = re.search(r"## 涌现处置\s*(.*?)(?=\n## |\Z)", raw, re.S)
    dispositions = {}
    if disposition_section:
        rows = re.findall(r"^\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|", disposition_section.group(1), re.M)
        for row in rows:
            eid = row[0].strip()
            if eid.lower() in ("emergence_id", "---"):
                continue
            dispositions[eid] = {
                "kind": row[1].strip(), "target": row[2].strip(),
                "reason": row[3].strip(), "owner": row[4].strip(),
            }
    else:
        errors.append(("缺少涌现处置表", "规划席"))
    known_ids = {item.get("emergence_id") for item in entries if isinstance(item, dict)}
    for eid in dispositions:
        if eid not in known_ids:
            errors.append(("记录引用的涌现编号不存在于索引: %s" % eid, "规划席"))
    for eid in chapter_entries:
        disposition = dispositions.get(eid)
        if not disposition:
            errors.append(("本章涌现 %s 没有处置（闭环缺失）" % eid, "规划席"))
            continue
        if disposition["kind"] not in DISPOSITIONS:
            errors.append(("涌现 %s 处置类型非法" % eid, "规划席"))
        if disposition["kind"] in ("状态变化", "规划变化"):
            target = disposition["target"]
            if target in ("", "-", "无"):
                errors.append(("涌现 %s 的处置缺少对应变化条目／规划裁定" % eid, "规划席"))
            else:
                # A disposition must point to an actual change row, not merely contain
                # arbitrary non-empty text. Accept the repository's SC-* IDs and any
                # exact ID already declared in the change table.
                referenced_ids = set(re.findall(
                    r"(?<![A-Za-z0-9_-])SC-[A-Za-z0-9][A-Za-z0-9_-]*(?![A-Za-z0-9_-])",
                    target,
                ))
                for item_id in change_rows:
                    if re.search(r"(?<![A-Za-z0-9_-])" + re.escape(item_id) + r"(?![A-Za-z0-9_-])", target):
                        referenced_ids.add(item_id)
                if not referenced_ids:
                    errors.append(("涌现 %s 的处置必须引用变化条目编号" % eid, "规划席"))
                for item_id in sorted(referenced_ids):
                    if item_id not in change_rows:
                        errors.append(("涌现 %s 引用了不存在的变化条目: %s" % (eid, item_id), "规划席"))
                    elif change_rows[item_id]["check"] != "已核实":
                        errors.append(("涌现 %s 引用的变化条目尚未核实: %s" % (eid, item_id), "规划席"))
        if disposition["kind"] == "已评估不影响" and disposition["reason"] in ("", "-", "无"):
            errors.append(("涌现 %s 标为不影响但未写理由" % eid, "规划席"))
        if disposition["kind"] == "未决" and disposition["owner"] in ("", "-", "无"):
            errors.append(("涌现 %s 未决但未写明卡在谁那里" % eid, "规划席"))

    audit = re.search(r"## 验收核对\s*(.*?)(?=\n## |\Z)", raw, re.S)
    if not audit:
        errors.append(("缺少验收核对", "验收席"))
    else:
        audit_text = audit.group(1)
        for label in ("双向核对结果", "依据正文 SHA-256", "核对时刻", "核对人", "结论"):
            if not re.search(re.escape(label) + r"\s*[：:]\s*\S", audit_text):
                errors.append(("验收核对缺少 %s" % label, "验收席"))
        dispute_match = re.search(r"有争议条目及理由\s*[：:]\s*(.*)", audit_text)
        dispute_text = dispute_match.group(1).strip() if dispute_match else ""
        dispute_open = bool(dispute_text and dispute_text not in ("无", "-", "无争议"))
        has_disputed_rows = any(row["check"] in ("有争议", "待裁定") for row in change_rows.values())
        if dispute_open and not has_disputed_rows:
            errors.append(("争议说明非空，但变化条目没有有争议／待裁定行", "验收席"))
        if has_disputed_rows and not dispute_open:
            errors.append(("存在有争议／待裁定变化条目，但争议说明为空", "验收席"))
        if "正文→记录" not in audit_text or "记录→正文" not in audit_text:
            errors.append(("验收核对必须分别记录正文→记录和记录→正文两个方向", "验收席"))
        if "依据正文 SHA-256" in audit_text and meta.get("prose_sha256") not in audit_text:
            errors.append(("验收核对依据正文 SHA-256 与记录头不一致", "验收席"))
        conclusion_verified = re.search(r"结论\s*[：:]\s*(已核实|verified)", audit_text)
        if meta.get("record_check_status") == "verified" and not conclusion_verified:
            errors.append(("记录头标记 verified，但验收核对结论不是已核实", "验收席"))
        if meta.get("record_check_status") == "pending" and not re.search(r"结论\s*[：:]\s*(pending|待核)", audit_text):
            errors.append(("记录头标记 pending，但验收核对结论不是 pending", "验收席"))
        if meta.get("record_check_status") != "verified" and not args.allow_pending:
            errors.append(("记录核对状态尚未 verified", "验收席"))

    if errors:
        for message, owner in errors:
            print("[FAIL] %s；处理席位：%s" % (message, owner))
        print("FAIL: %d state-change record issue(s)" % len(errors))
        return 2
    print("PASS: state-change record, prose binding, emergence closure, and acceptance audit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
