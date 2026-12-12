#!/usr/bin/env python3
"""The only supported writer for a project's state snapshot table.

Order of operations (fail-closed):

1. run check_state_change_record.py on the same inputs and require rc=0;
2. require record_check_status=verified and merge only 已核实 change items;
3. verify project ownership (snapshot path inside project root, project_id
   matches the project directory);
4. build stable snapshot_id keys and refuse to overwrite a different row
   that reuses an existing key;
5. write a temporary file in the same directory and os.replace() it, so a
   failure never leaves a half-written snapshot.

Exit codes: 0 pass/no-op, 2 validation failure, 3 file/IO failure,
4 idempotency conflict (same key, different content).

A legacy bare-array snapshot is upgraded once: every row is preserved
verbatim and tagged kind=seed. Seed rows are never rewritten afterwards.
"""

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

META_RE = re.compile(r"<!--\s*state-change-metadata\s*(\{.*?\})\s*-->", re.S)
CATEGORIES = (
    "knowledge", "beliefs", "relationships", "objects_resources",
    "commitments_secrets", "place_time", "rules_facts",
)
HEX64 = re.compile(r"^[0-9a-f]{64}$")
CHANGE_SECTION_RE = re.compile(r"## 变化条目\s*(.*?)(?=\n## |\Z)", re.S)


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fail(message, code=2):
    print("[FAIL] %s" % message)
    return code


def fatal(message, code=3):
    print("[FATAL] %s" % message, file=sys.stderr)
    return code


def project_id_for(project_root):
    """Canonical repo-relative project id: projects/<dir>."""
    if project_root.parent.name != "projects":
        return None
    return "projects/" + project_root.name


def snapshot_key(project_id, chapter_id, source_record, prose_sha256,
                 record_version, item_id):
    # Frozen derivation (contract): compact JSON array, UTF-8, ensure_ascii=false.
    raw = json.dumps(
        [project_id, chapter_id, source_record, prose_sha256,
         int(record_version), item_id],
        ensure_ascii=False, separators=(",", ":"),
    )
    return "SN-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def read_record_rows(record_path):
    """Parse the change table of a record already accepted by the checker."""
    raw = record_path.read_text(encoding="utf-8")
    match = META_RE.search(raw)
    if not match:
        return None, {}
    meta = json.loads(match.group(1))
    section = CHANGE_SECTION_RE.search(raw)
    rows = {}
    if section:
        for line in section.group(1).splitlines():
            if not line.strip().startswith("|"):
                continue
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) < 5 or cells[0].lower() in ("id", "---"):
                continue
            item_id = cells[0]
            if item_id:
                rows[item_id] = {
                    "category": cells[1],
                    "description": cells[2],
                    "locator": cells[3],
                    "check": cells[4],
                }
    return meta, rows


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def is_text(value, allow_empty=False):
    if not isinstance(value, str):
        return False
    return allow_empty or bool(value.strip())


SEED_FIELDS = {
    "kind": lambda v: v == "seed",
    "id": lambda v: is_text(v),
    "chapter": lambda v: is_int(v) and v >= 0,
    "event": lambda v: isinstance(v, str),
    "first_occurrence": lambda v: isinstance(v, bool),
    "closed": lambda v: isinstance(v, bool),
    "expected_next": lambda v: isinstance(v, str),
    "actual_next": lambda v: v is None or isinstance(v, str),
    "present": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
    "objects": lambda v: isinstance(v, dict) and all(
        isinstance(k, str) and isinstance(x, str) for k, x in v.items()),
    "situation": lambda v: isinstance(v, str),
    "constraints": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
    "evidence_line": lambda v: is_int(v) and v >= 1,
    "note": lambda v: isinstance(v, str),
}

CHANGE_FIELDS = {
    "kind", "snapshot_id", "chapter_id", "item_id", "category",
    "description", "locator", "prose_sha256", "record_version",
    "source_record", "source_change_ids",
}


def validate_seed(entry):
    errors = []
    for key, check in SEED_FIELDS.items():
        if key not in entry:
            errors.append("seed entry missing %s" % key)
        elif not check(entry[key]):
            errors.append("seed entry %s has invalid type/value: %r" % (key, entry[key]))
    return errors


def validate_change(entry):
    errors = ["change entry has unknown field %s" % key
              for key in sorted(set(entry) - CHANGE_FIELDS)]
    for key in CHANGE_FIELDS:
        if key not in entry:
            errors.append("change entry missing %s" % key)
    if entry.get("category") not in CATEGORIES:
        errors.append("change entry has invalid category: %r" % entry.get("category"))
    if not isinstance(entry.get("snapshot_id"), str) or not re.fullmatch(
            r"SN-[0-9a-f]{16}", entry.get("snapshot_id") or ""):
        errors.append("change entry snapshot_id must match SN-<16 hex>")
    for key in ("chapter_id", "item_id", "description", "locator", "source_record"):
        if key in entry and not is_text(entry[key]):
            errors.append("change entry %s must be a non-empty string" % key)
    if not isinstance(entry.get("prose_sha256"), str) or not HEX64.fullmatch(entry.get("prose_sha256") or ""):
        errors.append("change entry prose_sha256 must be a lowercase SHA-256")
    version = entry.get("record_version")
    if not is_int(version) or version < 1:
        errors.append("change entry record_version must be a positive integer")
    ids = entry.get("source_change_ids")
    if not isinstance(ids, list) or not ids:
        errors.append("change entry source_change_ids must be a non-empty string array")
    elif any(not is_text(item) for item in ids):
        errors.append("change entry source_change_ids must contain non-empty strings")
    elif len(set(ids)) != len(ids):
        errors.append("change entry source_change_ids must not contain duplicates")
    return errors


def validate_entry(entry):
    """Runtime equivalent of system/contracts/state-snapshot.schema.json."""
    if not isinstance(entry, dict):
        return ["entry must be an object"]
    kind = entry.get("kind")
    if kind == "seed":
        return validate_seed(entry)
    if kind == "change":
        return validate_change(entry)
    return ["entry.kind must be seed or change"]


def load_snapshot(path, project_id):
    """Return (document, upgraded_from_legacy)."""
    if not path.is_file():
        return {"schema_version": 1, "project_id": project_id, "entries": []}, False
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        entries = []
        for row in data:
            if not isinstance(row, dict):
                raise ValueError("legacy snapshot rows must be objects")
            upgraded = dict(row)
            upgraded.setdefault("kind", "seed")
            entries.append(upgraded)
        return {"schema_version": 1, "project_id": project_id, "entries": entries}, True
    if not isinstance(data, dict):
        raise ValueError("snapshot root must be an object or a legacy array")
    return data, False


def validate_document(document, project_id):
    errors = []
    if not isinstance(document, dict):
        return ["snapshot root must be an object"]
    unknown = sorted(set(document) - {"schema_version", "project_id", "entries"})
    errors.extend("snapshot has unknown top-level field %s" % key for key in unknown)
    version = document.get("schema_version")
    if not is_int(version) or version != 1:
        errors.append("schema_version must be the integer 1")
    if document.get("project_id") != project_id:
        errors.append("snapshot project_id %r does not match project directory %r"
                      % (document.get("project_id"), project_id))
    entries = document.get("entries")
    if not isinstance(entries, list):
        return errors + ["entries must be an array"]
    seen = set()
    for index, entry in enumerate(entries):
        for error in validate_entry(entry):
            errors.append("entries[%d]: %s" % (index, error))
        if isinstance(entry, dict):
            key = entry.get("snapshot_id")
            # Only validated string keys are hashable; malformed types were already
            # reported by validate_entry and must not crash the checker.
            if isinstance(key, str) and key:
                if key in seen:
                    errors.append("entries[%d]: duplicate snapshot_id %s" % (index, key))
                seen.add(key)
    return errors


class ConcurrentWriteError(Exception):
    pass


def lock_path(path):
    return path.with_name("." + path.name + ".lock")


@contextlib.contextmanager
def exclusive_lock(path):
    """Cross-process advisory lock shared by every supported writer."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path(path), "a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def atomic_write(path, document, expected_bytes):
    payload = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    with exclusive_lock(path):
        # Re-read under the lock: compare-then-replace is only safe while every
        # supported writer holds the same advisory lock.
        current = path.read_bytes() if path.is_file() else None
        if current != expected_bytes:
            raise ConcurrentWriteError(
                "快照表在本次读取后被另一进程改写，拒绝覆盖: %s" % path)
        handle = tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=str(path.parent),
            prefix="." + path.name + ".", suffix=".tmp", delete=False,
        )
        try:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.replace(handle.name, path)
        except BaseException:
            handle.close()
            try:
                os.unlink(handle.name)
            except OSError:
                pass
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--record", type=Path, help="accepted record; required unless --check")
    parser.add_argument("--body", type=Path, help="chapter prose; required unless --check")
    parser.add_argument("--card", type=Path, help="frozen card; required unless --check")
    parser.add_argument("--registry", type=Path, help="emergence registry; required unless --check")
    parser.add_argument("--chapter", help="chapter id; required unless --check")
    parser.add_argument("--snapshot", type=Path, help="default: <project-root>/outline/state-snapshot.json")
    parser.add_argument("--check", action="store_true", help="read-only structure check, no write")
    args = parser.parse_args()

    root = args.project_root.resolve()
    if not root.is_dir():
        return fatal("project-root 目录不存在: %s" % root)
    snapshot = (args.snapshot or root / "outline" / "state-snapshot.json").resolve()
    try:
        snapshot.relative_to(root)
    except ValueError:
        return fail("快照表路径不在 project-root 内: %s" % snapshot)

    project_id = project_id_for(root)
    if project_id is None:
        return fail("项目根必须位于 projects/ 下，才能派生规范 project_id: %s" % root)
    prev_project_id = None
    try:
        if snapshot.is_file():
            existing = json.loads(snapshot.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                prev_project_id = existing.get("project_id")
    except (OSError, UnicodeError, ValueError) as exc:
        return fatal("快照表现有内容无法解析: %s" % exc)
    if prev_project_id and prev_project_id != project_id:
        return fail("快照表 project_id %r 与项目目录 %r 不符"
                    % (prev_project_id, project_id))

    if args.check:
        try:
            document, _ = load_snapshot(snapshot, project_id)
        except (OSError, UnicodeError, ValueError) as exc:
            return fatal("快照表读取失败: %s" % exc)
        errors = validate_document(document, project_id)
        if errors:
            for error in errors:
                print("[FAIL] %s" % error)
            print("FAIL: %d snapshot issue(s)" % len(errors))
            return 2
        print("PASS: state snapshot %s (schema_version=%s, entries=%d)"
              % (snapshot, document.get("schema_version"), len(document["entries"])))
        return 0

    for name in ("record", "body", "card", "registry", "chapter"):
        if getattr(args, name) in (None, ""):
            print("用法错误: --%s 必需（或改用 --check）" % name, file=sys.stderr)
            return 5

    checker = Path(__file__).resolve().parent / "check_state_change_record.py"
    check = subprocess.run(
        [sys.executable, str(checker),
         "--project-root", str(root), "--record", str(args.record),
         "--body", str(args.body), "--card", str(args.card),
         "--registry", str(args.registry), "--chapter", args.chapter],
        capture_output=True, text=True,
    )
    if check.returncode != 0:
        sys.stdout.write(check.stdout)
        sys.stderr.write(check.stderr)
        return fail("源记录未通过严格校验，拒绝写入快照表（rc=%d）" % check.returncode, check.returncode or 2)

    try:
        meta, rows = read_record_rows(args.record)
    except (OSError, UnicodeError, ValueError) as exc:
        return fatal("记录读取失败: %s" % exc)
    if meta is None:
        return fail("记录头缺少 state-change-metadata")
    if meta.get("record_check_status") != "verified":
        return fail("record_check_status 不是 verified，拒绝写入快照表")
    prose_sha = meta.get("prose_sha256")
    if not isinstance(prose_sha, str) or not HEX64.fullmatch(prose_sha):
        return fail("prose_sha256 不是完整 SHA-256，拒绝写入快照表")
    if args.body and sha256_file(args.body) != prose_sha:
        return fail("正文 SHA-256 与记录头不一致，拒绝写入快照表")
    chapter_id = str(meta.get("chapter_id", ""))
    if chapter_id != args.chapter:
        return fail("chapter_id 与 --chapter 不一致")

    verified = {item_id: row for item_id, row in rows.items() if row["check"] == "已核实"}
    unverified = {item_id: row for item_id, row in rows.items() if row["check"] != "已核实"}
    if unverified:
        return fail("存在未核实变化条目 %s，拒绝写入快照表" % ", ".join(sorted(unverified)))

    try:
        source_record = args.record.resolve().relative_to(root).as_posix()
    except ValueError:
        return fail("记录路径不在 project-root 内")

    new_entries = []
    for item_id, row in verified.items():
        new_entries.append({
            "kind": "change",
            "snapshot_id": snapshot_key(project_id, chapter_id, source_record,
                                        prose_sha, meta["record_version"], item_id),
            "chapter_id": chapter_id,
            "item_id": item_id,
            "category": row["category"],
            "description": row["description"],
            "locator": row["locator"],
            "source_record": source_record,
            "prose_sha256": prose_sha,
            "record_version": meta["record_version"],
            "source_change_ids": [item_id],
        })

    concurrent_conflict = False
    for attempt in range(3):
        try:
            original_bytes = snapshot.read_bytes() if snapshot.is_file() else None
            document, upgraded = load_snapshot(snapshot, project_id)
        except (OSError, UnicodeError, ValueError) as exc:
            return fatal("快照表读取失败: %s" % exc)

        errors = validate_document(document, project_id)
        if errors:
            for error in errors:
                print("[FAIL] %s" % error)
            return fail("现有快照表不符合契约，先修表再写入（contract: system/contracts/state-snapshot.schema.json）")

        existing = {entry.get("snapshot_id"): entry
                    for entry in document["entries"] if isinstance(entry, dict)}
        conflicts = []
        appended = []
        for entry in new_entries:
            key = entry["snapshot_id"]
            if key in existing:
                if existing[key] == entry:
                    continue
                conflicts.append(key)
                continue
            appended.append(entry)
            existing[key] = entry
        if conflicts:
            return fail("同键异内容，拒绝覆盖: %s" % ", ".join(sorted(conflicts)), 4)

        if not appended and not upgraded:
            print("PASS: no-op, snapshot already up to date (%d entries)" % len(document["entries"]))
            return 0

        if concurrent_conflict:
            # Another writer changed the table while we held a stale view and our
            # entries are still not present: merging would silently discard its
            # ordering/ownership, so refuse.
            return fail("并发写入冲突：快照表已被另一写入者改写，请重新运行", 4)

        document["entries"].extend(appended)
        try:
            atomic_write(snapshot, document, original_bytes)
        except ConcurrentWriteError:
            # Re-read only to see whether our update already landed (identical
            # concurrent run). A differing table must not be overwritten.
            concurrent_conflict = True
            continue
        except OSError as exc:
            return fatal("快照表写入失败: %s" % exc)
        print("PASS: snapshot updated (+%d entries, total %d)%s"
              % (len(appended), len(document["entries"]),
                 "；legacy 数组已升级并保留 %d 条 seed 行" % (len(document["entries"]) - len(appended)) if upgraded else ""))
        return 0

    return fail("并发写入冲突：快照表在 3 次重试后仍被改写，请重新运行", 4)


if __name__ == "__main__":
    sys.exit(main())
