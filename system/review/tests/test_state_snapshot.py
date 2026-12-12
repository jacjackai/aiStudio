#!/usr/bin/env python3
"""Contract tests for update_state_snapshot.py (the only supported snapshot writer)."""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
WRITER = Path(os.environ.get("SNAPSHOT_WRITER", str(HERE.parent / "update_state_snapshot.py")))
CHECKER = HERE.parent / "check_state_change_record.py"
PROJECT_ID = "projects/book-a"

SEED = {
    "id": "S-E0", "chapter": 0, "event": "一卷终局承接（入卷状态）",
    "first_occurrence": True, "closed": True, "expected_next": "any",
    "actual_next": None, "present": ["孙可可", "何欢"],
    "situation": "九人队伍北行官道", "objects": {"手电": "可可怀里"},
    "constraints": ["手电松着就先让它松着"], "evidence_line": 5, "note": "种子行",
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_writer_module():
    spec = importlib.util.spec_from_file_location("update_state_snapshot_under_test", WRITER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StateSnapshotWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.project = self.root / "projects" / "book-a"
        self.ledger = self.project / "ledger"
        self.records = self.ledger / "state_changes"
        self.outline = self.project / "outline"
        self.records.mkdir(parents=True)
        self.outline.mkdir(parents=True)
        self.body = self.project / "chapter-01.md"
        self.body.write_text("line one\nline two\nline three\nline four\n", encoding="utf-8")
        self.card = self.project / "chapter-01-card.md"
        self.card.write_text("frozen card\n", encoding="utf-8")
        self.registry = self.ledger / "emergence_registry.json"
        self.registry.write_text(json.dumps(
            {"schema_version": 1, "project_id": PROJECT_ID, "entries": []},
            ensure_ascii=False), encoding="utf-8")
        self.record = self.records / "chapter-01.md"
        self.snapshot = self.outline / "state-snapshot.json"
        self.write_record()

    def tearDown(self):
        self.tmp.cleanup()

    def write_record(self, changes=None, dispute=""):
        changes = changes if changes is not None else [
            ("C1", "knowledge", "得知渡口已封", "2", "已核实"),
            ("C2", "beliefs", "不再信任老陈", "3", "已核实"),
        ]
        prose_sha = digest(self.body)
        changed_categories = {row[1] for row in changes}
        self.record.write_text(
            "<!-- state-change-metadata\n" +
            json.dumps({
                "format_version": 1, "chapter_id": "01", "prose_path": "chapter-01.md",
                "prose_sha256": prose_sha, "card_path": "chapter-01-card.md",
                "card_sha256": digest(self.card), "record_version": 1,
                "content_review_status": "passed", "record_check_status": "verified",
            }, ensure_ascii=False) + "\n-->\n\n" +
            "## 状态类别逐项判定\n\n| 类别 | 状态 |\n|---|---|\n" +
            "".join("| %s | %s |\n" % (key, "有变化" if key in changed_categories else "无变化")
                    for key in ("knowledge", "beliefs", "relationships", "objects_resources",
                                "commitments_secrets", "place_time", "rules_facts")) +
            "\n## 变化条目\n\n| id | 类别 | 人物／状态变化 | 正文行号 | 核对结果 |\n|---|---|---|---|---|\n" +
            "".join("| %s | %s | %s | %s | %s |\n" % row for row in changes) +
            "\n## 规划裁定\n\n| 变化条目 | 裁定 | 下一章原计划是否仍成立 | 受影响 artifact_id | 理由 |\n|---|---|---|---|---|\n" +
            "\n## 涌现处置\n\n| emergence_id | 处置 | 对应条目／裁定 | 理由 | 卡点责任人 |\n|---|---|---|---|---|\n" +
            "\n## 验收核对\n\n" +
            "双向核对结果：正文→记录齐全；记录→正文有据\n" +
            "依据正文 SHA-256：" + prose_sha + "\n" +
            "核对时刻：2026-12-10T00:00:00Z\n核对人：fixture-acceptance\n结论：已核实\n" +
            ("有争议条目及理由：%s\n" % dispute if dispute else ""),
            encoding="utf-8",
        )

    def run_checker(self):
        return subprocess.run([
            sys.executable, str(CHECKER), "--project-root", str(self.project),
            "--record", str(self.record), "--body", str(self.body), "--card", str(self.card),
            "--registry", str(self.registry), "--chapter", "01",
        ], capture_output=True, text=True)

    def run_writer(self, *extra):
        return subprocess.run([
            sys.executable, str(WRITER), "--project-root", str(self.project),
            "--record", str(self.record), "--body", str(self.body), "--card", str(self.card),
            "--registry", str(self.registry), "--chapter", "01", *extra,
        ], capture_output=True, text=True)

    def load_snapshot(self):
        return json.loads(self.snapshot.read_text(encoding="utf-8"))

    def test_fixture_record_passes_checker(self):
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)

    def test_writes_versioned_root_with_one_entry_per_verified_item(self):
        cp = self.run_writer()
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        document = self.load_snapshot()
        self.assertEqual(document["schema_version"], 1)
        self.assertEqual(document["project_id"], PROJECT_ID)
        self.assertEqual(len(document["entries"]), 2)
        self.assertEqual({entry["item_id"] for entry in document["entries"]}, {"C1", "C2"})
        for entry in document["entries"]:
            self.assertEqual(entry["kind"], "change")
            self.assertEqual(entry["chapter_id"], "01")
            self.assertEqual(entry["source_record"], "ledger/state_changes/chapter-01.md")
            self.assertEqual(entry["prose_sha256"], digest(self.body))
            self.assertRegex(entry["snapshot_id"], r"^SN-[0-9a-f]{16}$")

    def test_unverified_item_is_refused_and_file_is_untouched(self):
        self.write_record(changes=[
            ("C1", "knowledge", "得知渡口已封", "2", "有争议"),
            ("C2", "knowledge", "渡口账本对不上", "3", "已核实"),
        ], dispute="C1 尚无定论")
        check = self.run_checker()
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        cp = self.run_writer()
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("未核实", cp.stdout)
        self.assertFalse(self.snapshot.exists(), "writer must not create the snapshot on refusal")

    def test_second_run_is_a_byte_identical_noop(self):
        self.assertEqual(self.run_writer().returncode, 0)
        first = self.snapshot.read_bytes()
        cp = self.run_writer()
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertIn("no-op", cp.stdout)
        self.assertEqual(self.snapshot.read_bytes(), first)
        self.assertEqual(len(self.load_snapshot()["entries"]), 2)

    def test_same_key_with_different_content_is_a_conflict(self):
        self.assertEqual(self.run_writer().returncode, 0)
        document = self.load_snapshot()
        document["entries"][0]["description"] = "被改过的内容"
        self.snapshot.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
        tampered = self.snapshot.read_bytes()
        cp = self.run_writer()
        self.assertEqual(cp.returncode, 4, cp.stdout + cp.stderr)
        self.assertIn("同键异内容", cp.stdout)
        self.assertEqual(self.snapshot.read_bytes(), tampered)

    def test_legacy_array_is_upgraded_and_seed_row_preserved(self):
        self.snapshot.write_text(json.dumps([SEED], ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
        cp = self.run_writer()
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        document = self.load_snapshot()
        self.assertIsInstance(document, dict)
        self.assertEqual(document["project_id"], PROJECT_ID)
        legacy = document["entries"][0]
        self.assertEqual(legacy["kind"], "seed")
        for key, value in SEED.items():
            self.assertEqual(legacy[key], value, "seed field %s must be preserved verbatim" % key)
        self.assertEqual(len(document["entries"]), 3)

    def test_snapshot_outside_project_root_is_rejected(self):
        cp = self.run_writer("--snapshot", str(self.root / "elsewhere" / "snapshot.json"))
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("不在 project-root 内", cp.stdout)
        self.assertFalse((self.root / "elsewhere" / "snapshot.json").exists())

    def test_mismatched_project_id_in_existing_snapshot_is_rejected(self):
        self.snapshot.write_text(json.dumps({
            "schema_version": 1, "project_id": "projects/book-b", "entries": [],
        }, ensure_ascii=False) + "\n", encoding="utf-8")
        before = self.snapshot.read_bytes()
        cp = self.run_writer()
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("不符", cp.stdout)
        self.assertEqual(self.snapshot.read_bytes(), before)

    def test_project_root_outside_projects_dir_is_rejected(self):
        other = self.root / "loose-project"
        (other / "ledger" / "state_changes").mkdir(parents=True)
        (other / "outline").mkdir()
        cp = subprocess.run([
            sys.executable, str(WRITER), "--project-root", str(other), "--check",
        ], capture_output=True, text=True)
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("projects/", cp.stdout)

    def test_snapshot_symlink_escaping_project_root_is_rejected(self):
        outside = self.root / "outside.json"
        outside.write_text(json.dumps({"schema_version": 1, "project_id": PROJECT_ID,
                                       "entries": []}), encoding="utf-8")
        link = self.outline / "state-snapshot.json"
        link.symlink_to(outside)
        cp = self.run_writer()
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("不在 project-root 内", cp.stdout)
        self.assertEqual(outside.read_text(encoding="utf-8"),
                         json.dumps({"schema_version": 1, "project_id": PROJECT_ID,
                                     "entries": []}, ensure_ascii=False))

    def test_atomic_write_refuses_when_target_changed_after_read(self):
        module = load_writer_module()
        self.snapshot.write_text("{\"schema_version\":1}\n", encoding="utf-8")
        stale = self.snapshot.read_bytes()
        self.snapshot.write_text("{\"schema_version\":2}\n", encoding="utf-8")
        with self.assertRaises(module.ConcurrentWriteError):
            module.atomic_write(self.snapshot, {"schema_version": 3}, stale)
        self.assertEqual(self.snapshot.read_text(encoding="utf-8"), "{\"schema_version\":2}\n")

    def test_end_to_end_record_to_snapshot_reader(self):
        self.assertEqual(self.run_writer().returncode, 0)
        document = self.load_snapshot()
        consolidated = {}
        for entry in document["entries"]:
            if entry["kind"] == "change":
                consolidated.setdefault(entry["chapter_id"], []).append(entry["item_id"])
        self.assertEqual(consolidated, {"01": ["C1", "C2"]})

    def test_seed_with_wrong_type_is_rejected_without_writing(self):
        broken = dict(SEED, chapter="zero", first_occurrence="yes")
        self.snapshot.write_text(json.dumps([broken], ensure_ascii=False), encoding="utf-8")
        before = self.snapshot.read_bytes()
        cp = self.run_writer()
        self.assertEqual(cp.returncode, 2, cp.stdout + cp.stderr)
        self.assertIn("chapter has invalid type/value", cp.stdout)
        self.assertEqual(self.snapshot.read_bytes(), before)

    def test_seed_missing_field_is_rejected_without_writing(self):
        broken = dict(SEED)
        del broken["note"]
        self.snapshot.write_text(json.dumps([broken], ensure_ascii=False), encoding="utf-8")
        before = self.snapshot.read_bytes()
        cp = self.run_writer()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("missing note", cp.stdout)
        self.assertEqual(self.snapshot.read_bytes(), before)

    def test_change_with_unknown_field_is_rejected(self):
        self.assertEqual(self.run_writer().returncode, 0)
        document = self.load_snapshot()
        document["entries"][0]["extra"] = "x"
        self.snapshot.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        before = self.snapshot.read_bytes()
        cp = self.run_writer()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("unknown field extra", cp.stdout)
        self.assertEqual(self.snapshot.read_bytes(), before)

    def test_unhashable_snapshot_id_is_reported_not_crashing(self):
        self.assertEqual(self.run_writer().returncode, 0)
        document = self.load_snapshot()
        document["entries"][0]["snapshot_id"] = []
        self.snapshot.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        before = self.snapshot.read_bytes()
        check = subprocess.run([sys.executable, str(WRITER), "--project-root", str(self.project),
                                "--check"], capture_output=True, text=True)
        self.assertEqual(check.returncode, 2, check.stdout + check.stderr)
        self.assertNotIn("Traceback", check.stderr)
        self.assertIn("snapshot_id must match", check.stdout)
        cp = self.run_writer()
        self.assertEqual(cp.returncode, 2, cp.stdout + cp.stderr)
        self.assertNotIn("Traceback", cp.stderr)
        self.assertEqual(self.snapshot.read_bytes(), before)

    def test_boolean_schema_version_is_rejected(self):
        original = {"schema_version": True, "project_id": PROJECT_ID, "entries": []}
        self.snapshot.write_text(json.dumps(original), encoding="utf-8")
        before = self.snapshot.read_bytes()
        check = subprocess.run([sys.executable, str(WRITER), "--project-root", str(self.project),
                                "--check"], capture_output=True, text=True)
        self.assertEqual(check.returncode, 2, check.stdout + check.stderr)
        self.assertIn("integer 1", check.stdout)
        cp = self.run_writer()
        self.assertEqual(cp.returncode, 2, cp.stdout + cp.stderr)
        self.assertEqual(self.snapshot.read_bytes(), before)

    def test_duplicate_source_change_ids_is_rejected(self):
        self.assertEqual(self.run_writer().returncode, 0)
        document = self.load_snapshot()
        document["entries"][0]["source_change_ids"] = ["C1", "C1"]
        self.snapshot.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        before = self.snapshot.read_bytes()
        cp = self.run_writer()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("duplicates", cp.stdout)
        self.assertEqual(self.snapshot.read_bytes(), before)

    def test_writer_waits_for_lock_and_detects_concurrent_change(self):
        module = load_writer_module()
        self.snapshot.write_text(json.dumps({
            "schema_version": 1, "project_id": PROJECT_ID, "entries": [],
        }, ensure_ascii=False), encoding="utf-8")
        argv = [sys.executable, str(WRITER), "--project-root", str(self.project),
                "--record", str(self.record), "--body", str(self.body),
                "--card", str(self.card), "--registry", str(self.registry),
                "--chapter", "01"]
        with module.exclusive_lock(self.snapshot.resolve()):
            proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            time.sleep(1.0)
            self.assertIsNone(proc.poll(), "writer must wait while another process holds the lock")
            self.snapshot.write_text(self.snapshot.read_text(encoding="utf-8") + "\n",
                                     encoding="utf-8")
        out, err = proc.communicate(timeout=30)
        self.assertNotEqual(proc.returncode, 0, out + err)
        self.assertIn("并发写入冲突", out)

    def test_two_concurrent_writers_keep_a_single_copy(self):
        argv = [sys.executable, str(WRITER), "--project-root", str(self.project),
                "--record", str(self.record), "--body", str(self.body),
                "--card", str(self.card), "--registry", str(self.registry),
                "--chapter", "01"]
        procs = [subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for _ in range(2)]
        for proc in procs:
            out, err = proc.communicate(timeout=30)
            self.assertEqual(proc.returncode, 0, out + err)
        self.assertEqual(len(self.load_snapshot()["entries"]), 2)

    def test_check_mode_reports_contract_state(self):
        cp = subprocess.run([sys.executable, str(WRITER), "--project-root", str(self.project),
                             "--check"], capture_output=True, text=True)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertIn("schema_version=1", cp.stdout)


class StateSnapshotMutationTests(unittest.TestCase):
    """Prove the unverified-item guard is load-bearing, not decorative."""

    def test_removing_unverified_guard_is_detected(self):
        source = WRITER.read_text(encoding="utf-8")
        anchor = 'if unverified:\n        return fail('
        if anchor not in source:
            self.fail("unverified guard source anchor not found; mutation test must not skip")
        broken = source.replace(anchor, 'if False and unverified:\n        return fail(', 1)
        with tempfile.TemporaryDirectory() as directory:
            mutant = Path(directory) / "mutant.py"
            mutant.write_text(broken, encoding="utf-8")
            env = dict(os.environ, SNAPSHOT_WRITER=str(mutant))
            cp = subprocess.run([sys.executable, str(Path(__file__).resolve())],
                                env=env, capture_output=True, text=True)
            self.assertNotEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertIn("test_unverified_item_is_refused_and_file_is_untouched",
                          cp.stderr + cp.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
