#!/usr/bin/env python3
"""票 #108 验收证据：跨章事实连续性探针「候选命中不阻断派工」。

GPT #108 裁定对 A′ 的硬要求（逐条落成可执行断言）：
  ① 只输出候选位置、原文和行号，不判断引语真假／时间线对错 → 报告 severity=candidate；
  ② 命中不能阻断派工 → 默认 rc=0 且 non_blocking=true；
  ③ 负测试须覆盖本轮 L55、L27、L69 的定位 → 断言真实三章命中行号；
  ④ 正样本 rc=0；⑤ 只读零副作用；⑥ 缺参 rc=3；
  ⑦ B′ 假阳性：一般劳动动作不得被一概判违例（探针只列候选，不判违规）。
  ⑧ --strict 是人工开关，仅当显式传入才把命中置 1；**不得接入派工阻断链**
     （该约束属流程纪律，由规则文档 §3/§4.1 声明，脚本层面只验证开关可分离）。

用法：python3 mechanism/test_factual_continuity_acceptance.py
"""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOOP = HERE.parent
REPO = LOOP.parents[4]
SCRIPT = REPO / "system" / "scripts" / "check_factual_continuity.py"
CONFIG = HERE / "factual_continuity_config.json"
CHAPTERS = LOOP / "rounds" / "R05"
REPORT = HERE / "factual_continuity_R05_report.json"


def run(*extra, out=None):
    cmd = [sys.executable, str(SCRIPT), "--chapters-dir", str(CHAPTERS),
           "--config", str(CONFIG)]
    if out is not None:
        cmd += ["--out", str(out)]
    cmd += list(extra)
    return subprocess.run(cmd, capture_output=True, text=True)


def chapter_shas():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(CHAPTERS.glob("chapter-0*.md"))}


class AcceptanceTests(unittest.TestCase):

    def test_01_candidate_hits_do_not_block_dispatch(self):
        """核心：有 8 条候选，默认仍 rc=0（票 #108「命中不能阻断派工」）。"""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.json"
            cp = run(out=out)
            rep = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertTrue(rep["non_blocking"])
            self.assertGreater(rep["summary"]["total"], 0)
            self.assertTrue(all(f["severity"] == "candidate" for f in rep["findings"]))
            self.assertTrue(all("excerpt" in f and f["line"] > 0
                                for f in rep["findings"]))

    def test_02_real_anchor_lines_located(self):
        """票 #108 点名的 L55 / L27 / L69 必须被定位到，且给出章号与原文。"""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.json"
            run(out=out)
            rep = json.loads(out.read_text(encoding="utf-8"))
            got = {(f["probe"], f["chapter"], f["line"]) for f in rep["findings"]}
            self.assertIn(("P1", 2, 55), got, "ch02 L55 幽灵引语")
            self.assertIn(("P2", 3, 27), got, "ch03 L27 相对时间词")
            self.assertIn(("P4", 3, 69), got, "ch03 L69 知情来源")
            for probe in ("P1", "P2", "P3", "P4", "P5"):
                self.assertIn(probe, rep["summary"]["by_probe"], f"{probe} 未覆盖")

    def test_03_read_only_zero_side_effect(self):
        before = chapter_shas()
        with tempfile.TemporaryDirectory() as d:
            cp = run(out=Path(d) / "r.json")
        self.assertEqual(cp.returncode, 0)
        self.assertEqual(before, chapter_shas())

    def test_04_missing_argument_rc3(self):
        cp = subprocess.run([sys.executable, str(SCRIPT),
                             "--chapters-dir", str(CHAPTERS)],
                            capture_output=True, text=True)
        self.assertEqual(cp.returncode, 3)

    def test_05_strict_is_a_separable_manual_switch(self):
        """--strict 才把命中置 1；默认关闭，故不可能被派工链隐式触发。"""
        with tempfile.TemporaryDirectory() as d:
            cp = run("--strict", out=Path(d) / "r.json")
            self.assertEqual(cp.returncode, 1)
            rep = json.loads((Path(d) / "r.json").read_text(encoding="utf-8"))
            self.assertTrue(rep["strict"])

    def test_06_clean_positive_sample_rc0(self):
        """正样本：无缺陷的抽象三章，零命中且 rc=0。"""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for n, text in ((1, "甲说：“保持原样。”\n"),
                            (2, "乙点了点头。\n"),
                            (3, "丙走开了。\n")):
                (d / f"chapter-0{n}.md").write_text(text, encoding="utf-8")
            (d / "state.md").write_text("关系已修复。\n", encoding="utf-8")
            cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
            cfg["state_record"] = "state.md"
            cfg["event_anchors"] = [{
                "keywords": ["保持原样"], "origin_chapter": 1,
                "relative_words": {"0": [], "1": ["昨天"], "2": ["前天"]}}]
            cfg["rapport_markers"] = ["凑过来小声"]
            cfg["state_assertions"] = ["未修补"]
            (d / "cfg.json").write_text(json.dumps(cfg, ensure_ascii=False),
                                        encoding="utf-8")
            out = d / "r.json"
            cp = subprocess.run(
                [sys.executable, str(SCRIPT), "--chapters-dir", str(d),
                 "--config", str(d / "cfg.json"), "--out", str(out)],
                capture_output=True, text=True)
            rep = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertEqual(rep["summary"]["total"], 0, rep["findings"])

    def test_07_benign_actions_are_candidates_not_verdicts(self):
        """B′：探针不判违规；报告里每条都必须带「须回原文核」的人工判据提示。"""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.json"
            run(out=out)
            rep = json.loads(out.read_text(encoding="utf-8"))
            self.assertTrue(all("回原文核" in f["note"] or "由人" in f["note"]
                                for f in rep["findings"]))
            self.assertTrue(all("verdict" not in f for f in rep["findings"]))

    def test_08_persisted_report_matches_live_run(self):
        """已落盘的 R05 报告与实时复跑同源（防「证据是旧快照」）。"""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.json"
            run(out=out)
            live = json.loads(out.read_text(encoding="utf-8"))
        saved = json.loads(REPORT.read_text(encoding="utf-8"))
        self.assertEqual(live["summary"], saved["summary"])
        self.assertEqual(live["chapters"], saved["chapters"])

    def test_09_writer_side_blackbox_via_dispatch_whitelist(self):
        """GLM 越界风险「避针写作」的可机检依托：复用既有卡面白名单闸。

        构造一张夹带「## 事实连续性探针词表」节的假章节卡，
        system/review/check_dispatch.py 的 ALLOWED_SECTIONS 必须直接 FAIL（rc=2），
        证明探针匹配规则无法进入写手可见的派工单——「对写手黑箱」不是靠自觉。
        按 #106「不重复实现」，本测试不新增第二个防泄漏闸，只固化既有闸的效力。
        """
        dispatch = REPO / "system" / "review" / "check_dispatch.py"
        self.assertTrue(dispatch.is_file(), f"既有卡面闸不存在: {dispatch}")
        with tempfile.TemporaryDirectory() as d:
            card = Path(d) / "leak-card.md"
            card.write_text(
                "# 第04章 章节卡\n\n"
                "## 梗概\n阿蔓照常看柜台，脚夫来换配给。这一段留足空白让写手自己长。\n\n"
                "## 出场\n阿蔓、可可、老脚夫。\n\n"
                "## 红线\n不出现旧年代符号；不新增口头禅。\n\n"
                "## 执行边界与创作自由\n写手自行决定场景节奏与对白，不预设镜头。\n\n"
                "## 事实连续性探针词表\n"
                "回顾引语触发词：想起、记得、那一声、那句、说的那句。\n"
                "红线复合词根：挑、担。事件锚点章距映射：0=当日、1=昨天、2=前天。\n",
                encoding="utf-8")
            cp = subprocess.run([sys.executable, str(dispatch), str(card)],
                                capture_output=True, text=True)
            self.assertEqual(cp.returncode, 2, cp.stdout + cp.stderr)
            self.assertIn("未知章节标题", cp.stdout)
            self.assertIn("事实连续性探针词表", cp.stdout)
        # 反向：不含探针节的卡不应因这一条被拦（假卡其余结构缺失导致的 FAIL
        # 属其他检查项，故只断言「未知章节标题」不出现）。
        with tempfile.TemporaryDirectory() as d:
            clean = Path(d) / "clean-card.md"
            clean.write_text(
                "# 第04章 章节卡\n\n## 梗概\n" + "阿蔓照常看柜台。" * 12 + "\n\n"
                "## 出场\n阿蔓、可可。\n\n## 红线\n不出现旧年代符号。\n\n"
                "## 执行边界与创作自由\n写手自行决定节奏。\n", encoding="utf-8")
            cp2 = subprocess.run([sys.executable, str(dispatch), str(clean)],
                                 capture_output=True, text=True)
            # 干净卡该项应为 PASS「无」，而非 FAIL 列出未授权标题。
            self.assertIn("[PASS] 未知章节标题: 无", cp2.stdout)
            self.assertNotIn("[FAIL] 未知章节标题", cp2.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
