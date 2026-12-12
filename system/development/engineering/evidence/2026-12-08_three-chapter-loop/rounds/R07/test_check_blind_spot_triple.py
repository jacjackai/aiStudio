#!/usr/bin/env python3
"""票 #109 第 2 问：盲区登记三要素核查器的负测试（探针席独立验收）。

测的是「目标本身」：三要素缺一能否被报出、真实文件能否 PASS、
默认非阻断／--strict 可分离、只读零副作用。不测等价物、不测顺带行为。
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE / "check_blind_spot_triple.py"
REAL_REGISTRY = HERE / "blind-spot-triple-registry.md"
ROOT = next((p for p in HERE.parents if (p / "AGENTS.md").is_file()),
            HERE.parents[6])
REAL_RULES = ROOT / "system" / "external-model-mechanism-verdict-recheck.md"


class TripleRegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.registry = self.d / "registry.md"
        self.rules = self.d / "rules.md"
        self.registry.write_text(REAL_REGISTRY.read_text(encoding="utf-8"),
                                 encoding="utf-8")
        self.rules.write_text(REAL_RULES.read_text(encoding="utf-8"),
                              encoding="utf-8")
        self.out = self.d / "report.json"

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, extra=None):
        cmd = [sys.executable, str(TOOL), "--registry", str(self.registry),
               "--rules", str(self.rules), "--out", str(self.out)]
        return subprocess.run(cmd + (extra or []), capture_output=True,
                              text=True, cwd=str(ROOT))

    def report(self):
        return json.loads(self.out.read_text(encoding="utf-8"))

    def codes(self):
        return [f["code"] for f in self.report()["findings"]]

    def patch_row1(self, cell_index, value):
        """把第 1 条登记的某一列替换掉：3=范围 4=理由 5=触发。"""
        lines = REAL_REGISTRY.read_text(encoding="utf-8").splitlines()
        for i, ln in enumerate(lines):
            if ln.startswith("| 1 |"):
                cells = ln.split("|")
                cells[cell_index] = " " + value + " "
                lines[i] = "|".join(cells)
                break
        else:
            self.fail("未找到第 1 条登记行")
        self.registry.write_text("\n".join(lines), encoding="utf-8")

    def test_01_real_files_pass(self):
        r = self.run_tool()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rep = self.report()
        self.assertEqual(rep["verdict"], "PASS")
        self.assertEqual(rep["findings"], [])
        self.assertEqual(rep["rows_scanned"], 11)
        self.assertTrue(rep["non_blocking"])

    def test_02_missing_scope(self):
        self.patch_row1(3, "")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("A_TRIPLE_MISSING", self.codes())

    def test_03_missing_reason(self):
        self.patch_row1(4, "")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("A_TRIPLE_MISSING", self.codes())

    def test_04_missing_trigger(self):
        self.patch_row1(5, "")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("A_TRIPLE_MISSING", self.codes())

    def test_05_placeholder_reason_rejected(self):
        self.patch_row1(4, "暂未做")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("A_PLACEHOLDER_REASON", self.codes())

    def test_05b_vague_trigger_rejected(self):
        self.patch_row1(5, "以后再看")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("A_TRIGGER_NOT_CONCRETE", self.codes())

    def test_06_row_missing(self):
        text = REAL_REGISTRY.read_text(encoding="utf-8")
        lines = [ln for ln in text.splitlines() if not ln.startswith("| 8 |")]
        self.registry.write_text("\n".join(lines), encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("A_ROW_MISSING", self.codes())

    def test_07_general_anchor_missing(self):
        # 通用层该锚点出现多次；只删一处仍会被其余命中，故全删才是真实的「锚点消失」
        self.rules.write_text(
            REAL_RULES.read_text(encoding="utf-8").replace(
                "重新评估的触发条件", ""),
            encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("B_GENERAL_ANCHOR_MISSING", self.codes())

    def test_08_strict_separable(self):
        self.registry.write_text("无表格", encoding="utf-8")
        r_default = self.run_tool()
        r_strict = self.run_tool(["--strict"])
        self.assertEqual(r_default.returncode, 0)
        self.assertEqual(r_strict.returncode, 1)
        self.assertTrue(self.report()["strict"])

    def test_09_readonly_zero_side_effect(self):
        before = (self.registry.read_bytes(), self.rules.read_bytes())
        self.run_tool()
        self.run_tool(["--strict"])
        after = (self.registry.read_bytes(), self.rules.read_bytes())
        self.assertEqual(before, after)

    def test_10_missing_input_rc3(self):
        r = subprocess.run(
            [sys.executable, str(TOOL), "--registry", str(self.d / "nope.md"),
             "--rules", str(self.rules)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 3)

    def test_11_report_schema(self):
        self.run_tool()
        rep = self.report()
        self.assertEqual(set(rep["summary"]["by_prefix"]), {"A", "B", "C"})
        self.assertTrue(rep["readonly"])
        self.assertTrue(all("sha256" in v for v in rep["inputs"].values()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
