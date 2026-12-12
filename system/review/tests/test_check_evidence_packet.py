#!/usr/bin/env python3
"""check_evidence_packet.py 负测试（R06 同源证据包前置闸）。

覆盖：正例 PASS；清单缺节／独立性泄漏／章节不同源／preflight 四道留痕缺失
各自 FAIL；缺文件 rc=3；只读零副作用。
"""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "check_evidence_packet.py"

CFG = {
    "required_sections": ["五问评分卡", "世界观设定摘要", "章节卡", "人物设定摘要",
                          "人物状态变化记录", "第04章", "规划闭环证据", "待审三章正文"],
    "forbidden_patterns": [r"\b\d{2,3}/100\b", r"GPT\s*\d{2}", r"GLM\s*\d{2}"],
    "chapter_section_regex": r"^### 第0([123])章（待审正文）\s*$",
    "chapter_files": {"1": "chapter-01.md", "2": "chapter-02.md", "3": "chapter-03.md"},
}
PREFLIGHT = {
    "observed_tiers": ["T2", "T1", "T0"],
    "selected_tier": "T2 极致",
    "selected_tier_is_highest": True,
    "thinking_enabled": True,
    "thinking_evidence": "快照显示 button [pressed]",
    "isolated_session": True,
    "session_evidence": "新开会话，无历史判词",
}
CH = {1: "第一章正文。\n", 2: "第二章正文。\n", 3: "第三章正文。\n"}


def packet_text(ch=None, drop=None, inject=None):
    ch = ch or CH
    s = """# 独立审阅材料

## 1. 五问评分卡
## 2. 世界观设定摘要
## 3. 章节卡
## 4. 人物设定摘要
## 5. 人物状态变化记录
## 6. 第04章章节卡
## 7. 规划闭环证据
## 8. 待审三章正文

"""
    for n in (1, 2, 3):
        s += f"### 第0{n}章（待审正文）\n\n```\n{ch[n]}```\n\n"
    if drop:
        s = s.replace(drop, "")
    if inject:
        s += "\n" + inject + "\n"
    return s


def make_env(root, packet=None, cfg=None, preflight=None, chapters=None):
    root = Path(root)
    chapters = chapters or CH
    for n in (1, 2, 3):
        (root / f"chapter-0{n}.md").write_text(chapters[n], encoding="utf-8")
    (root / "cfg.json").write_text(json.dumps(cfg if cfg is not None else CFG,
                                              ensure_ascii=False), encoding="utf-8")
    (root / "preflight.json").write_text(
        json.dumps(preflight if preflight is not None else PREFLIGHT, ensure_ascii=False),
        encoding="utf-8")
    (root / "packet.md").write_text(packet if packet is not None else packet_text(chapters),
                                    encoding="utf-8")
    return str(root / "packet.md"), str(root / "cfg.json"), str(root / "preflight.json")


def run(root, extra=None):
    pk, cfg, pf = make_env(root) if extra is None else extra
    out = Path(root) / "report.json"
    cp = subprocess.run(
        [sys.executable, str(SCRIPT), "--packet", pk, "--chapters-dir", str(root),
         "--config", cfg, "--preflight", pf, "--out", str(out)],
        capture_output=True, text=True)
    rep = json.loads(out.read_text(encoding="utf-8")) if out.exists() and out.stat().st_size else None
    return cp, rep


def shas(root):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in Path(root).iterdir() if p.is_file() and p.name != "report.json"}


class GateTests(unittest.TestCase):

    def test_clean_packet_pass(self):
        with tempfile.TemporaryDirectory() as d:
            cp, rep = run(d)
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertEqual(rep["verdict"], "PASS")
            self.assertTrue(rep["read_only"])
            self.assertEqual(len(rep["packet_sha256"]), 64)
            self.assertTrue(all(len(v["local_sha256"]) == 64 and v["identical"]
                                for v in rep["checks"]["C_chapter_identity"]["chapters"].values()))

    def _fail_case(self, packet=None, cfg=None, preflight=None):
        with tempfile.TemporaryDirectory() as d:
            pk, c, pf = make_env(d, packet=packet, cfg=cfg, preflight=preflight)
            cp, rep = run(d, extra=(pk, c, pf))
            self.assertEqual(cp.returncode, 2, cp.stdout + cp.stderr)
            self.assertEqual(rep["verdict"], "FAIL")

    def test_missing_required_section_fails(self):
        self._fail_case(packet=packet_text(drop="## 7. 规划闭环证据\n"))

    def test_score_leak_fails(self):
        self._fail_case(packet=packet_text(inject="既有判词：GPT 90，90/100"))

    def test_negative_declaration_is_not_a_leak(self):
        """『本材料不含任何既有评分』是声明，不是分数泄漏（R06 实测误报回归）。"""
        with tempfile.TemporaryDirectory() as d:
            pk, c, pf = make_env(
                d, packet=packet_text(inject="本材料不含任何既有评分、外部意见或结论。"))
            cp, rep = run(d, extra=(pk, c, pf))
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertEqual(rep["verdict"], "PASS")

    def test_chapter_not_identical_fails(self):
        ch = dict(CH); ch[2] = "第二章正文被改过。\n"
        self._fail_case(packet=packet_text(ch=ch))

    def test_preflight_missing_field_fails(self):
        pf = dict(PREFLIGHT); pf.pop("thinking_evidence")
        self._fail_case(preflight=pf)

    def test_preflight_not_highest_tier_fails(self):
        pf = dict(PREFLIGHT); pf["selected_tier_is_highest"] = False
        self._fail_case(preflight=pf)

    def test_preflight_thinking_off_fails(self):
        pf = dict(PREFLIGHT); pf["thinking_enabled"] = False
        self._fail_case(preflight=pf)

    def test_preflight_not_isolated_fails(self):
        pf = dict(PREFLIGHT); pf["isolated_session"] = False
        self._fail_case(preflight=pf)

    def test_missing_packet_rc3(self):
        with tempfile.TemporaryDirectory() as d:
            pk, c, pf = make_env(d)
            Path(pk).unlink()
            cp = subprocess.run(
                [sys.executable, str(SCRIPT), "--packet", pk, "--chapters-dir", d,
                 "--config", c, "--preflight", pf], capture_output=True, text=True)
            self.assertEqual(cp.returncode, 3)

    def test_read_only_zero_side_effect(self):
        with tempfile.TemporaryDirectory() as d:
            pk, c, pf = make_env(d)
            before = shas(d)
            cp = subprocess.run(
                [sys.executable, str(SCRIPT), "--packet", pk, "--chapters-dir", d,
                 "--config", c, "--preflight", pf,
                 "--out", str(Path(d) / "report.json")], capture_output=True, text=True)
            after = shas(d)
            self.assertEqual(cp.returncode, 0)
            self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main(verbosity=2)
