#!/usr/bin/env python3
"""check_full_condition_coverage 负测试：锁死「不得只做一问就宣布全条件完成」。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

MECH = Path(__file__).resolve().parent
ROOT = MECH.parent                       # evidence 根
REPO = ROOT.parents[4]                    # 仓库根
SCRIPT = MECH / "check_full_condition_coverage.py"

_spec = importlib.util.spec_from_file_location("cov", SCRIPT)
cov = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cov)

NOW = "2026-12-09T07:30:00+08:00"
DEADLINE = "2026-12-09T09:00:00+08:00"
AFTER = "2026-12-09T09:05:00+08:00"


def evaluate(**kw):
    base = dict(repo=REPO, now=NOW, deadline=DEADLINE,
                closeout_written=False, author_override=False,
                override_source="none", heartbeat_ticks=0)
    base.update(kw)
    return cov.evaluate(ROOT, **base)


class TestFullConditionCoverage(unittest.TestCase):

    def test_01_live_repo_all_eight_covered_before_deadline(self):
        r = evaluate()
        self.assertEqual(r["verdict"], "TIMEBOX_PENDING")
        self.assertEqual(r["missing_conditions"], [])
        self.assertEqual(r["conditions_total"], 8)
        self.assertEqual(r["conditions_covered"], 8)
        self.assertEqual(r["rc"], 0)
        self.assertTrue(r["non_blocking"])

    def test_02_by_condition_covers_all_ids(self):
        # 不变量：汇总键集合必须等于全部条件 id（复用 by_prefix 漏 F 的教训）
        r = evaluate()
        self.assertTrue(r["by_condition_covers_all_ids"])
        self.assertEqual(set(r["by_condition"]), set(cov.ALL_IDS))

    def test_03_missing_one_question_is_incomplete(self):
        orig = cov.CONDITIONS
        try:
            cov.CONDITIONS = [
                (cid, name, [("__missing__.md", "")] if cid == "C4" else probes)
                for cid, name, probes in orig
            ]
            r = evaluate(now=AFTER, closeout_written=True, author_override=True,
                         override_source="hook", heartbeat_ticks=30)
            self.assertEqual(r["verdict"], "INCOMPLETE")
            self.assertIn("C4", r["missing_conditions"])
        finally:
            cov.CONDITIONS = orig

    def test_04_only_q3_covered_still_incomplete(self):
        # hook 点名的核心反例：只做了 Q3，不能宣称全条件完成
        orig = cov.CONDITIONS
        try:
            cov.CONDITIONS = [
                (cid, name, probes if cid == "C4" else [("__missing__.md", "")])
                for cid, name, probes in orig
            ]
            r = evaluate(now=AFTER, closeout_written=True, author_override=True,
                         override_source="hook", heartbeat_ticks=30)
            self.assertEqual(r["verdict"], "INCOMPLETE")
            self.assertEqual(r["conditions_covered"], 1)
            self.assertEqual(len(r["missing_conditions"]), 7)
        finally:
            cov.CONDITIONS = orig

    def test_05_four_states_subtest(self):
        states = [
            ("未到点无收口", dict(now=NOW), "TIMEBOX_PENDING"),
            ("到点无收口", dict(now=AFTER), "CLOSEOUT_MISSING"),
            ("到点有收口无作者确认", dict(now=AFTER, closeout_written=True),
             "PENDING_AUTHOR_CLOSURE"),
            ("全齐+hook override", dict(now=AFTER, closeout_written=True,
                                        author_override=True, override_source="hook",
                                        heartbeat_ticks=30), "CLOSED"),
        ]
        for label, kw, want in states:
            with self.subTest(state=label):
                r = evaluate(**kw)
                self.assertEqual(r["verdict"], want)
                self.assertEqual(r["rc"], 0)
                self.assertIsNone(r["violation"])

    def test_06_plain_message_override_never_valid(self):
        r = evaluate(now=AFTER, closeout_written=True, author_override=True,
                     override_source="message", heartbeat_ticks=30)
        self.assertEqual(r["verdict"], "PENDING_AUTHOR_CLOSURE")
        self.assertEqual(r["violation"], "INVALID_OVERRIDE_SOURCE")
        self.assertFalse(r["timebox"]["override_valid"])

    def test_07_before_deadline_plain_message_still_keep_watching(self):
        r = evaluate(now=NOW, author_override=True, override_source="message")
        self.assertEqual(r["verdict"], "TIMEBOX_PENDING")
        self.assertEqual(r["violation"], "INVALID_OVERRIDE_SOURCE")

    def test_08_premature_closeout_is_flagged(self):
        r = evaluate(now=NOW, closeout_written=True, heartbeat_ticks=0)
        self.assertEqual(r["verdict"], "TIMEBOX_PENDING")
        self.assertEqual(r["violation"], "PREMATURE_CLOSEOUT")

    def test_09_hook_override_before_deadline_still_needs_closeout(self):
        r = evaluate(now=NOW, author_override=True, override_source="hook")
        self.assertEqual(r["verdict"], "CLOSEOUT_MISSING")
        self.assertIsNone(r["violation"])

    def test_10_missing_external_model_absence_registry_blocks(self):
        orig = cov.CONDITIONS
        try:
            cov.CONDITIONS = [
                (cid, name, [("__missing__.md", "")] if cid == "C7" else probes)
                for cid, name, probes in orig
            ]
            r = evaluate(now=AFTER, closeout_written=True, author_override=True,
                         override_source="hook", heartbeat_ticks=30)
            self.assertEqual(r["verdict"], "INCOMPLETE")
            self.assertIn("C7", r["missing_conditions"])
        finally:
            cov.CONDITIONS = orig

    def test_11_cli_always_rc0_and_zero_side_effects(self):
        targets = [ROOT / "RESULT.md", ROOT / "loop-state.json", SCRIPT,
                   REPO / "system/COLLAB.md"]
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in targets}
        out = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(ROOT), "--repo", str(REPO),
             "--now", NOW, "--deadline", DEADLINE,
             "--closeout-written", "true", "--author-override", "true",
             "--override-source", "message"],
            capture_output=True, text=True,
        )
        self.assertEqual(out.returncode, 0)
        rep = json.loads(out.stdout)
        self.assertEqual(rep["rc"], 0)
        self.assertTrue(rep["non_blocking"])
        self.assertEqual(rep["violation"], "INVALID_OVERRIDE_SOURCE")
        after = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in targets}
        self.assertEqual(before, after, "CLI 产生了文件副作用")

    def test_12_report_is_json_serializable_and_advisory(self):
        r = evaluate()
        s = json.dumps(r, ensure_ascii=False)
        self.assertIn('"non_blocking": true', s)
        self.assertTrue(r["author_closure_external"])
        self.assertIn("note", r)
        self.assertTrue(r["timebox"]["before_deadline"])

    def test_13_simultaneous_violations_all_retained(self):
        # 修复锁死：两个 violation 同时出现时不得互相覆盖
        r = evaluate(now=NOW, closeout_written=True, author_override=True,
                     override_source="message", heartbeat_ticks=0)
        self.assertEqual(r["verdict"], "TIMEBOX_PENDING")
        self.assertEqual(r["violation"], "INVALID_OVERRIDE_SOURCE")
        self.assertEqual(r["violations"],
                         ["INVALID_OVERRIDE_SOURCE", "PREMATURE_CLOSEOUT"])

    def test_14_invalid_override_never_closes_even_after_deadline(self):
        # 修复锁死：无效的普通消息 override 不得让 verdict 落到 CLOSED
        r = evaluate(now=AFTER, closeout_written=True, author_override=True,
                     override_source="message", heartbeat_ticks=30)
        self.assertNotEqual(r["verdict"], "CLOSED")
        self.assertEqual(r["verdict"], "PENDING_AUTHOR_CLOSURE")
        self.assertFalse(r["timebox"]["override_valid"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
