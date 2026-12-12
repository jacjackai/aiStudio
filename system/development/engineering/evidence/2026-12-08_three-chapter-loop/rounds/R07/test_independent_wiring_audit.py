#!/usr/bin/env python3
"""票 #109 第 3 问：独立调用链审计的负测试（探针席独立验收）。

重点测「测的是不是目标」：报告缺前缀能否报出、真实仓库扫描零接入、
四态派工链零阻断、默认非阻断／--strict 可分离、只读零副作用。
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE / "independent_wiring_audit.py"
REPORT = HERE / "independent-wiring-audit.json"
ROOT = next((p for p in HERE.parents if (p / "AGENTS.md").is_file()),
            HERE.parents[6])

spec = importlib.util.spec_from_file_location("independent_wiring_audit", TOOL)
iwa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iwa)


class WiringAuditTest(unittest.TestCase):
    def test_01_report_consistency_catches_missing_prefix(self):
        broken = [{"state": "S1", "checks": ["A 配置", "F 上游"],
                   "by_prefix": {"A": 0}}]
        self.assertEqual(
            [f["code"] for f in iwa.report_consistency(broken)],
            ["REPORT_BY_PREFIX_INCOMPLETE"])

    def test_02_report_consistency_clean(self):
        clean = [{"state": "S1", "checks": ["A 配置", "F 上游"],
                  "by_prefix": {"A": 0, "F": 0}}]
        self.assertEqual(iwa.report_consistency(clean), [])

    def test_03_real_repo_call_chain_clean(self):
        findings, scanned, tests = iwa.scan_call_chain()
        self.assertGreater(scanned, 100)
        self.assertGreater(tests, 0)
        self.assertEqual(findings, [])
        self.assertEqual(iwa.dispatch_invariant(), [])

    def test_04_dispatch_invariant_detects_reference(self):
        # 用假脚本验证判据本身能报出「派工链引用体检工具」
        with tempfile.TemporaryDirectory() as td:
            fake = Path(td) / "check_dispatch.py"
            fake.write_text("# fake\nrep = json.load(open('mechanism_verdict_R06_report.json'))\n",
                            encoding="utf-8")
            orig = iwa.PIPELINE_SCRIPTS
            iwa.PIPELINE_SCRIPTS = (fake, fake)
            try:
                codes = [f["code"] for f in iwa.dispatch_invariant()]
            finally:
                iwa.PIPELINE_SCRIPTS = orig
            self.assertIn("DISPATCH_REFERENCES_VERDICT_TOOL", codes)

    def test_05_four_states_no_dispatch_block(self):
        with tempfile.TemporaryDirectory() as td:
            states = iwa.three_states(Path(td))
        self.assertEqual(len(states), 4)
        self.assertTrue(all(s["dispatch_rc"] == 0 for s in states),
                        "四态派工闸必须恒为 0（合规卡基线）")
        self.assertTrue(all(s["pipeline_sha_unchanged"] for s in states))
        self.assertEqual(states[0]["verdict_rc"], 0)
        self.assertEqual(states[1]["verdict_rc"], 0)
        self.assertEqual(states[2]["verdict_rc"], 0)
        self.assertEqual(states[3]["verdict_rc"], 1)
        self.assertEqual(states[2]["findings"], 1)
        self.assertEqual(states[3]["findings"], 1)
        self.assertTrue(all(s["non_blocking"] for s in states))

    def test_06_default_vs_strict_separable(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "r.json"
            d = subprocess.run([sys.executable, str(TOOL), "--out", str(out)],
                               capture_output=True, text=True, cwd=str(ROOT))
            s = subprocess.run([sys.executable, str(TOOL), "--out", str(out),
                                "--strict"], capture_output=True, text=True,
                               cwd=str(ROOT))
            rep = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(d.returncode, 0)
        # strict 的 rc 只取决于本次是否有 finding，不锁死「当前仓库必有几条」
        self.assertEqual(s.returncode, 1 if rep["summary"]["total"] else 0)
        self.assertTrue(rep["non_blocking"])
        self.assertTrue(rep["strict"])

    def test_07_readonly_zero_side_effect(self):
        watched = [iwa.DISPATCH, ROOT / "system/review/acceptance_check.py",
                   iwa.PROBE, iwa.RULES, iwa.VERDICT_TOOL]
        before = [iwa.sha256(p) for p in watched]
        with tempfile.TemporaryDirectory() as td:
            iwa.three_states(Path(td))
        after = [iwa.sha256(p) for p in watched]
        self.assertEqual(before, after)

    def test_08_archived_report_schema(self):
        rep = json.loads(REPORT.read_text(encoding="utf-8"))
        self.assertTrue(rep["non_blocking"])
        self.assertTrue(rep["readonly"])
        self.assertEqual(rep["call_chain"]["strict_in_pipeline"], 0)
        self.assertEqual(rep["call_chain"]["findings_intercept"], 0)
        self.assertEqual(len(rep["three_states"]), 4)
        self.assertTrue(all(s["dispatch_rc"] == 0
                            for s in rep["three_states"]))
        self.assertIn("by_code", rep["summary"])
        self.assertIn("production_files_scanned", rep["call_chain"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
