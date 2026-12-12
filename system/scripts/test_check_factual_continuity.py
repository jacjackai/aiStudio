#!/usr/bin/env python3
"""check_factual_continuity.py 的负测试与回归测试。

覆盖：五类探针能各自命中构造缺陷；干净样本零命中；误报回归
（直接对白/后置「这句」不得判幽灵引语；同章更早对白可作来源；
排除词按局部窗口降噪；章距正确的时间词不报）；退出码与报告结构。
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("check_factual_continuity.py")


def base_config():
    return {
        "chapter_files": ["c1.md", "c2.md", "c3.md"],
        "quote_pairs": [["“", "”"], ["「", "」"]],
        "banned_compounds": ["挑担"],
        "root_tokens": ["挑", "担"],
        "root_exclude_words": ["担心", "挑出"],
        "event_anchors": [{
            "keywords": ["那件事"],
            "origin_chapter": 1,
            "relative_words": {"0": [], "1": ["昨天"], "2": ["前天"]}
        }],
        "prior_knowledge_markers": ["才知道"],
        "recognition_markers": ["愣住"],
        "state_record": "state.md",
        "state_assertions": ["未修补"],
        "rapport_markers": ["凑过来小声"],
        "rapport_chapters": [2]
    }


def write_case(root, c1, c2, c3, state="关系未修补。", cfg=None):
    root = Path(root)
    (root / "c1.md").write_text(c1, encoding="utf-8")
    (root / "c2.md").write_text(c2, encoding="utf-8")
    (root / "c3.md").write_text(c3, encoding="utf-8")
    (root / "state.md").write_text(state, encoding="utf-8")
    cfg = cfg if cfg is not None else base_config()
    (root / "cfg.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    return str(root / "cfg.json")


def run(root, *extra):
    out = Path(root) / "report.json"
    cp = subprocess.run(
        [sys.executable, str(SCRIPT), "--chapters-dir", str(root),
         "--config", str(Path(root) / "cfg.json"), "--out", str(out)] + list(extra),
        capture_output=True, text=True)
    report = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
    return cp, report


class ProbeTests(unittest.TestCase):

    def test_five_probes_all_fire(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = write_case(
                d,
                "甲说：“那件事我记得。”\n乙看了他一眼。\n",
                "甲想起乙昨天说的那句“规矩清清楚楚”。\n乙凑过来小声说了句。\n",
                "他把担子放上去，挑起担子走了。\n他跟昨天那句“那件事我记得”放在一处。\n"
                "他愣住了。他想说我是昨天才知道的。\n")
            self.assertTrue(Path(cfg).is_file())
            cp, rep = run(d)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            ids = {(f["probe"], f["id"]) for f in rep["findings"]}
            self.assertIn(("P1", "GHOST_QUOTE"), ids)
            self.assertIn(("P2", "TIME_WORD_MISMATCH"), ids)
            self.assertIn(("P3", "ROOT_VARIANT_CANDIDATE"), ids)
            self.assertIn(("P4", "KNOWLEDGE_SOURCE_CONFLICT"), ids)
            self.assertIn(("P5", "STATE_TEXT_DIVERGENCE"), ids)
            self.assertTrue(rep["non_blocking"])
            self.assertEqual(len(rep["chapters"]), 3)
            self.assertTrue(all(len(c["sha256"]) == 64 for c in rep["chapters"]))

    def test_clean_sample_zero_findings(self):
        with tempfile.TemporaryDirectory() as d:
            write_case(
                d,
                "甲说：“那件事我记得。”\n乙看了他一眼。\n",
                "甲想起乙昨天说的那句“那件事我记得”。\n他没有别的动作。\n",
                "他跟前天那句“那件事我记得”放在一处。\n他挑出错来，随后走开。\n",
                state="关系已修复。")
            cp, rep = run(d)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            self.assertEqual(rep["summary"]["total"], 0, rep["findings"])

    def test_direct_dialogue_and_postposed_trigger_no_false_positive(self):
        """直接对白 + 后置「这句」不得被判成回顾幽灵引语。"""
        with tempfile.TemporaryDirectory() as d:
            write_case(
                d,
                "甲说：“那件事我记得。”\n",
                "“另一句话。”乙丢下这句，像是这句已经说完了。\n",
                "他走开了。\n", state="无。")
            cp, rep = run(d)
            p1 = [f for f in rep["findings"] if f["probe"] == "P1"]
            self.assertEqual(p1, [])

    def test_same_chapter_earlier_dialogue_counts_as_source(self):
        """同章更早已出现的对白是合法来源（回归曾误报的那一类）。"""
        with tempfile.TemporaryDirectory() as d:
            write_case(
                d,
                "甲先说：“我们可可。”\n乙那一声“我们可可”让他停了一下。\n",
                "他走开了。\n", "他走开了。\n", state="无。")
            cp, rep = run(d)
            p1 = [f for f in rep["findings"] if f["probe"] == "P1"]
            self.assertEqual(p1, [])

    def test_root_exclusion_is_local_window(self):
        """排除词只降噪它所在的局部窗口，不掩盖同行的真命中。"""
        with tempfile.TemporaryDirectory() as d:
            write_case(
                d, "甲说了句话。\n", "乙说了句话。\n",
                "他挑出错来，又把担子放上去。\n", state="无。")
            cp, rep = run(d)
            p3 = [f for f in rep["findings"] if f["probe"] == "P3"]
            self.assertTrue(p3, "同行的『担子』仍应被报出")

    def test_correct_relative_time_not_reported(self):
        with tempfile.TemporaryDirectory() as d:
            write_case(
                d, "甲说：“那件事我记得。”\n",
                "他想起昨天那句“那件事我记得”。\n",
                "他走开了。\n", state="无。")
            cp, rep = run(d)
            p2 = [f for f in rep["findings"] if f["probe"] == "P2"]
            self.assertEqual(p2, [])

    def test_strict_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            write_case(
                d, "甲说：“那件事我记得。”\n",
                "甲想起乙昨天说的那句“规矩清清楚楚”。\n",
                "他走开了。\n", state="无。")
            cp, rep = run(d, "--strict")
            self.assertEqual(cp.returncode, 1)

    def test_missing_chapter_and_missing_config(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = write_case(d, "甲。\n", "乙。\n", "丙。\n")
            (Path(d) / "c2.md").unlink()
            cp, _ = run(d)
            self.assertEqual(cp.returncode, 2)
            (Path(d) / "c2.md").write_text("乙。\n", encoding="utf-8")
            (Path(d) / "cfg.json").unlink()
            cp2 = subprocess.run(
                [sys.executable, str(SCRIPT), "--chapters-dir", d,
                 "--config", cfg], capture_output=True, text=True)
            self.assertEqual(cp2.returncode, 2)

    def test_empty_config_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            write_case(d, "甲。\n", "乙。\n", "丙。\n", cfg={})
            cp, _ = run(d)
            self.assertEqual(cp.returncode, 2)

    def test_missing_argument_rc3(self):
        """票 #108 负测试要求：缺参 rc=3，与文件缺失 rc=2 分开。"""
        with tempfile.TemporaryDirectory() as d:
            write_case(d, "甲。\n", "乙。\n", "丙。\n")
            cp = subprocess.run(
                [sys.executable, str(SCRIPT), "--chapters-dir", d],
                capture_output=True, text=True)
            self.assertEqual(cp.returncode, 3)

    def test_benign_word_not_flagged(self):
        """B′ 假阳性：一般动作／常见词不得被词根探针报成候选。"""
        with tempfile.TemporaryDirectory() as d:
            write_case(d, "他有点担心。\n", "乙说了句话。\n",
                       "他挑出错来，随后走开。\n", state="无。")
            cp, rep = run(d)
            p3 = [f for f in rep["findings"] if f["probe"] == "P3"]
            self.assertEqual(p3, [])

    def test_anchor_lines_are_located(self):
        """票 #108 要求：负测试须证明输出的是具体定位行，不是只给词频/rc。"""
        with tempfile.TemporaryDirectory() as d:
            write_case(
                d,
                "甲说：“那件事我记得。”\n",
                "甲想起乙昨天说的那句“规矩清清楚楚”。\n乙凑过来小声说了句。\n",
                "他跟昨天那句“那件事我记得”放在一处。\n他愣住了。\n"
                "他想说我是昨天才知道的。\n")
            cp, rep = run(d)
            located = {(f["probe"], f["chapter"], f["line"]) for f in rep["findings"]}
            self.assertIn(("P1", 2, 1), located)
            self.assertIn(("P2", 3, 1), located)
            self.assertIn(("P4", 3, 3), located)
            self.assertTrue(all("excerpt" in f and f["excerpt"] for f in rep["findings"]))

    # ---- GLM 机制风险四问（R06）驱动的回归：P3 单字歧义与误报排除清单 ----

    def test_p3_no_auto_split_when_root_tokens_absent(self):
        """GLM 误报风险①：未显式配置词根时 P3 停用，绝不自动拆全部汉字。

        反例取自 GLM 判词：红线词「手机」若被自动拆成「手＋机」，
        「他伸手扳动机括」「天机」「机缘」都会命中，candidate 量压垮人工核。
        规则 §2 明令禁止自动拆字，此处把它固定为可回归断言。
        """
        with tempfile.TemporaryDirectory() as d:
            cfg = base_config()
            cfg["banned_compounds"] = ["手机"]
            del cfg["root_tokens"]              # 项目层未给词根
            cfg["root_exclude_words"] = []
            write_case(
                d,
                "他伸手扳动机括，说起天机与机缘。\n",
                "乙说了句话。\n",
                "他挑起担子走了。\n",
                state="无。", cfg=cfg)
            cp, rep = run(d)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            self.assertEqual([f for f in rep["findings"] if f["probe"] == "P3"], [],
                             "自动拆字已被禁用，『手/机』单字不得再产生 P3 候选")
            self.assertTrue(rep["non_blocking"])
            skipped = rep.get("skipped_probes", [])
            self.assertTrue(any(s["probe"] == "P3" and "root_tokens" in s["reason"]
                                for s in skipped), "跳过原因须如实登记，不得静默")

    def test_p3_explicit_roots_still_fire(self):
        """显式配置词根时 P3 仍照常工作（删 fallback 不得误伤既有能力）。"""
        with tempfile.TemporaryDirectory() as d:
            write_case(d, "甲说了句话。\n", "乙说了句话。\n",
                       "他把担子放上去。\n", state="无。")
            cp, rep = run(d)
            p3 = [f for f in rep["findings"] if f["probe"] == "P3"]
            self.assertTrue(p3, "显式 root_tokens=[挑,担] 下『担子』仍应被报出")
            self.assertNotIn("skipped_probes", rep)

    def test_candidate_notes_carry_false_positive_checklist(self):
        """GLM 误报风险②—⑤：每条候选须带人工核排除清单，且不得据此改正文。"""
        with tempfile.TemporaryDirectory() as d:
            cfg = write_case(
                d,
                "甲说：“那件事我记得。”\n",
                "甲想起乙昨天说的那句“规矩清清楚楚”。\n乙凑过来小声说了句。\n",
                "他把担子放上去。\n他跟昨天那句“那件事我记得”放在一处。\n"
                "他愣住了。他想说我是昨天才知道的。\n")
            cp, rep = run(d)
            notes = {f["probe"]: f["note"] for f in rep["findings"]}
            self.assertIn("转述压缩", notes.get("P1", ""))
            self.assertIn("章距不等于叙事时间距", notes.get("P2", ""))
            self.assertIn("不自动拆全部汉字", notes.get("P3", ""))
            self.assertIn("同一信息", notes.get("P4", ""))
            self.assertIn("记录服从正文", notes.get("P5", ""))
            self.assertTrue(all("不得据此改正文" in n or "本条不自动改正文" in n
                                for n in notes.values()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
