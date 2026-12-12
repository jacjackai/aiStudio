#!/usr/bin/env python3
"""Positive and negative tests for check_state_change_record.py."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECKER = Path(os.environ.get("STATE_CHANGE_CHECKER", str(HERE.parent / "check_state_change_record.py")))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class StateChangeRecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.project = self.root / "project"
        self.ledger = self.project / "ledger"
        self.records = self.ledger / "state_changes"
        self.records.mkdir(parents=True)
        self.body = self.project / "chapter-01.md"
        self.body.write_text("line one\nline two\nline three\n", encoding="utf-8")
        self.card = self.project / "chapter-01-card.md"
        self.card.write_text("frozen card\n", encoding="utf-8")
        self.registry = self.ledger / "emergence_registry.json"
        self.registry.write_text(json.dumps({"schema_version": 1, "entries": []}), encoding="utf-8")
        self.record = self.records / "chapter-01.md"
        self.write_record()

    def tearDown(self):
        self.tmp.cleanup()

    def write_record(self, prose_sha=None, disposition=""):
        prose_sha = prose_sha or digest(self.body)
        self.record.write_text(
            "<!-- state-change-metadata\n" +
            json.dumps({
                "format_version": 1, "chapter_id": "01", "prose_path": "chapter-01.md",
                "prose_sha256": prose_sha, "card_path": "chapter-01-card.md", "card_sha256": digest(self.card),
                "record_version": 1, "content_review_status": "passed",
                "record_check_status": "verified"
            }, ensure_ascii=False) + "\n-->\n\n" +
            "## 状态类别逐项判定\n\n| 类别 | 状态 |\n|---|---|\n" +
            "".join("| %s | %s |\n" % (key, "有变化" if key == "knowledge" and disposition else "无变化") for key in (
                "knowledge", "beliefs", "relationships", "objects_resources",
                "commitments_secrets", "place_time", "rules_facts")) +
            "\n## 变化条目\n\n| id | 类别 | 变化 | 正文行号 | 核对结果 |\n|---|---|---|---|---|\n" +
            ("| C1 | knowledge | 新知 | 2 | 已核实 |\n" if disposition else "") +
            "\n## 规划裁定\n\n| 变化条目 | 裁定 | 下一章原计划是否仍成立 | 受影响 artifact_id | 理由 |\n|---|---|---|---|---|\n" +
            "\n## 涌现处置\n\n| emergence_id | 处置 | 对应条目/裁定 | 理由 | 卡点责任人 |\n|---|---|---|---|---|\n" +
            (disposition or "") +
            "\n## 验收核对\n\n" +
            "双向核对结果：正文→记录齐全；记录→正文有据\n" +
            "依据正文 SHA-256：" + prose_sha + "\n核对时刻：2026-12-10T00:00:00Z\n核对人：fixture-acceptance\n结论：已核实\n",
            encoding="utf-8"
        )

    def run_checker(self):
        return subprocess.run([
            sys.executable, str(CHECKER), "--project-root", str(self.project),
            "--record", str(self.record), "--body", str(self.body), "--card", str(self.card),
            "--registry", str(self.registry), "--chapter", "01"
        ], capture_output=True, text=True)

    def test_valid_record_passes(self):
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)

    def test_missing_category_status_fails(self):
        data = self.record.read_text(encoding="utf-8").replace("| beliefs | 无变化 |", "| beliefs |  |")
        self.record.write_text(data, encoding="utf-8")
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("beliefs", cp.stdout)

    def test_missing_change_line_anchor_fails(self):
        self.write_record(disposition="| EM-01 | 已评估不影响 | - | 理由充分 | - |\n")
        data = self.record.read_text(encoding="utf-8").replace("| C1 | knowledge | 新知 | 2 | 已核实 |", "| C1 | knowledge | 新知 | - | 已核实 |")
        self.record.write_text(data, encoding="utf-8")
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("缺明确正文行号", cp.stdout)

    def test_out_of_range_line_fails(self):
        self.write_record(disposition="| EM-01 | 已评估不影响 | - | 理由充分 | - |\n")
        data = self.record.read_text(encoding="utf-8").replace("| C1 | knowledge | 新知 | 2 |", "| C1 | knowledge | 新知 | 99 | 已核实 |")
        self.record.write_text(data, encoding="utf-8")
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("超出正文范围", cp.stdout)

    def test_card_version_mismatch_fails(self):
        self.card.write_text("changed card\\n", encoding="utf-8")
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("卡片 SHA-256", cp.stdout)

    def test_body_version_mismatch_fails(self):
        self.body.write_text("changed\n", encoding="utf-8")
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("正文 SHA-256", cp.stdout)

    def test_emergence_without_disposition_fails(self):
        self.registry.write_text(json.dumps({"schema_version": 1, "entries": [
            {"emergence_id": "EM-01", "chapter_id": "01"}]}), encoding="utf-8")
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("闭环缺失", cp.stdout)

    def test_disposition_reference_must_exist(self):
        self.write_record(disposition="| EM-MISSING | 已评估不影响 | - | 有理由 | - |\n")
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("不存在于索引", cp.stdout)

    def test_state_or_planning_disposition_requires_existing_verified_change_id(self):
        self.registry.write_text(json.dumps({"schema_version": 1, "entries": [
            {"emergence_id": "EM-01", "chapter_id": "01"}]}), encoding="utf-8")

        cases = (
            ("state/nonexistent id", "状态变化", "SC-99", "已核实", "不存在的变化条目: SC-99"),
            ("state/disputed id", "状态变化", "C1", "有争议", "尚未核实: C1"),
            ("planning/nonexistent id", "规划变化", "SC-99", "已核实", "不存在的变化条目: SC-99"),
            ("planning/disputed id", "规划变化", "C1", "有争议", "尚未核实: C1"),
        )
        for label, kind, target, check_result, expected_error in cases:
            with self.subTest(label=label):
                self.write_record(disposition="| EM-01 | %s | %s | - | - |\\n" % (kind, target))
                if check_result == "有争议":
                    data = self.record.read_text(encoding="utf-8").replace(
                        "| C1 | knowledge | 新知 | 2 | 已核实 |",
                        "| C1 | knowledge | 新知 | 2 | 有争议 |")
                    data = data.replace(
                        "结论：已核实\\n",
                        "结论：已核实\\n有争议条目及理由：C1 尚有争议\\n")
                    self.record.write_text(data, encoding="utf-8")
                cp = self.run_checker()
                self.assertEqual(cp.returncode, 2, cp.stdout + cp.stderr)
                self.assertIn(expected_error, cp.stdout)

    def test_unresolved_requires_owner(self):
        self.registry.write_text(json.dumps({"schema_version": 1, "entries": [
            {"emergence_id": "EM-01", "chapter_id": "01"}]}), encoding="utf-8")
        self.write_record(disposition="| EM-01 | 未决 | - | 待补证 | - |\n")
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("卡在谁那里", cp.stdout)


    def test_category_without_verified_change_fails(self):
        self.write_record(disposition="| EM-01 | 已评估不影响 | - | 理由充分 | - |\n")
        data = self.record.read_text(encoding="utf-8").replace(
            "| C1 | knowledge | 新知 | 2 | 已核实 |",
            "| C1 | relationships | 新知 | 2 | 已核实 |")
        self.record.write_text(data, encoding="utf-8")
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("knowledge 标为有变化", cp.stdout)

    def test_planning_cannot_reference_disputed_change(self):
        self.write_record(disposition="| EM-01 | 已评估不影响 | - | 理由充分 | - |\n")
        data = self.record.read_text(encoding="utf-8").replace(
            "|---|---|---|---|---|\n\n## 涌现处置",
            "|---|---|---|---|---|\n| C1 | 暂缓 | 否 | card-02 | 待核 |\n\n## 涌现处置")
        data = data.replace("| C1 | knowledge | 新知 | 2 | 已核实 |",
                            "| C1 | knowledge | 新知 | 2 | 有争议 |")
        data = data.replace("结论：已核实\n", "结论：已核实\n有争议条目及理由：C1 尚有争议\n")
        self.record.write_text(data, encoding="utf-8")
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("规划裁定只能引用已核实", cp.stdout)

    def test_scene_and_date_digits_are_not_line_anchors(self):
        self.write_record(disposition="| EM-01 | 已评估不影响 | - | 理由充分 | - |\n")
        data = self.record.read_text(encoding="utf-8").replace(
            "| C1 | knowledge | 新知 | 2 | 已核实 |",
            "| C1 | knowledge | 新知 | 第3场，2026年 | 已核实 |")
        self.record.write_text(data, encoding="utf-8")
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("缺明确正文行号", cp.stdout)

    def test_dispute_text_requires_disputed_row(self):
        data = self.record.read_text(encoding="utf-8").replace(
            "结论：已核实\n", "结论：已核实\n有争议条目及理由：C1 有争议\n")
        self.record.write_text(data, encoding="utf-8")
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("争议说明非空", cp.stdout)

    def test_mutation_emergence_closure_is_detected(self):
        source = CHECKER.read_text(encoding="utf-8")
        original = 'if not disposition:\n            errors.append(("本章涌现 %s 没有处置（闭环缺失）" % eid, "规划席"))\n            continue'
        if original not in source:
            self.fail("closure guard source anchor not found; mutation test must not skip")
        broken = source.replace(
            original,
            'if False and not disposition:\n            errors.append(("本章涌现 %s 没有处置（闭环缺失）" % eid, "规划席"))\n            continue\n        if disposition is None:\n            continue',
            1)
        with tempfile.TemporaryDirectory() as directory:
            mutant = Path(directory) / "mutant.py"
            mutant.write_text(broken, encoding="utf-8")
            env = dict(os.environ, STATE_CHANGE_CHECKER=str(mutant))
            cp = subprocess.run([sys.executable, str(Path(__file__).resolve())],
                                env=env, capture_output=True, text=True)
            self.assertNotEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertIn("test_emergence_without_disposition_fails", cp.stderr + cp.stdout)

    def test_mutation_body_version_check_is_detected(self):
        source = CHECKER.read_text(encoding="utf-8")
        original = 'if meta["prose_sha256"] != sha256(body):'
        if original not in source:
            self.skipTest("body-version guard is already mutated; other assertions must catch it")
        broken = source.replace(original, 'if False and meta["prose_sha256"] != sha256(body):', 1)
        with tempfile.TemporaryDirectory() as directory:
            mutant = Path(directory) / "mutant.py"
            mutant.write_text(broken, encoding="utf-8")
            env = dict(os.environ, STATE_CHANGE_CHECKER=str(mutant))
            cp = subprocess.run([sys.executable, str(Path(__file__).resolve())],
                                env=env, capture_output=True, text=True)
            self.assertNotEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertIn("test_body_version_mismatch_fails", cp.stderr + cp.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
