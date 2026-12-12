#!/usr/bin/env python3
"""交付一致性前置闸 · 失败退出路径负测试（GPT #106 裁定条件 3）。

验证：①所有应 FAIL 的畸变都返回 rc=2、verdict=FAIL，且不会「静默通过」；
②参数/文件缺失返回 rc=3；③正常票返回 rc=0；
④闸门只读——运行前后所有输入文件 SHA-256 不变（零副作用）。

只测 `system/review/check_ticket_consistency.py`（生产闸），不依赖任何 /tmp 真实票。
"""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[6]
GATE = REPO / "system" / "review" / "check_ticket_consistency.py"

BASE_03 = [
    "段落一：旧版开场。",
    "旧对白 A。",
    "旧对白 B。",
    "旧收束：她认得这话。",
    "段落五：收尾。",
]
CUR_03 = [
    "段落一：旧版开场。",
    "新对白 A：明儿一早来。",
    "新对白 B：门没开,你来了也是干等。",
    "新收束：她应了一声,把箱盖合上。",
    "段落五：收尾。",
]


def make_fixture(root: Path):
    base, cur = root / "base", root / "cur"
    base.mkdir()
    cur.mkdir()
    for n in (1, 2):
        (base / f"chapter-{n:02d}.md").write_text(f"# 第{n:02d}章\n\n固定正文 {n}。\n", encoding="utf-8")
        (cur / f"chapter-{n:02d}.md").write_text(f"# 第{n:02d}章\n\n固定正文 {n}。\n", encoding="utf-8")
    (base / "chapter-03.md").write_text("# 第03章\n\n" + "\n".join(BASE_03) + "\n", encoding="utf-8")
    (cur / "chapter-03.md").write_text("# 第03章\n\n" + "\n".join(CUR_03) + "\n", encoding="utf-8")
    return base, cur


def diff_block(minus=None, plus=None):
    minus = BASE_03[1:4] if minus is None else minus
    plus = CUR_03[1:4] if plus is None else plus
    lines = ["```diff", "--- a/chapter-03.md", "+++ b/chapter-03.md"]
    lines += ["-" + x for x in minus] + ["+" + x for x in plus]
    lines.append("```")
    return "\n".join(lines)


def ticket(full_03=None, diff=None, section="## 三章全文", heads=(1, 2, 3)):
    full_03 = CUR_03 if full_03 is None else full_03
    diff = diff_block() if diff is None else diff
    out = ["# 审阅票", "", "## 唯一改动", "", diff, "", section, ""]
    chapters = {1: ["# 第01章", "", "固定正文 1。"],
                2: ["# 第02章", "", "固定正文 2。"],
                3: ["# 第03章", ""] + list(full_03)}
    for n in heads:
        out.append(f"### 第{n:02d}章")
        out.append("```")
        out += chapters[n]
        out.append("```")
        out.append("")
    return "\n".join(out)


def run_gate(root: Path, ticket_path: Path, extra=None):
    cmd = [sys.executable, str(GATE), "--ticket", str(ticket_path),
           "--chapters-dir", str(root / "cur"), "--baseline-dir", str(root / "base"),
           "--json"]
    if extra:
        cmd += extra
    return subprocess.run(cmd, capture_output=True, text=True)


def file_hashes(root: Path):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        make_fixture(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, content):
        p = self.root / name
        p.write_text(content, encoding="utf-8")
        return p

    def test_01_positive(self):
        t = self._write("ok.md", ticket())
        r = run_gate(self.root, t)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(r.stdout)["verdict"], "PASS")

    def test_02_stale_full_text(self):
        t = self._write("stale.md", ticket(full_03=BASE_03))
        r = run_gate(self.root, t)
        self.assertEqual(r.returncode, 2)
        d = json.loads(r.stdout)
        self.assertEqual(d["verdict"], "FAIL")
        self.assertTrue(any("逐字节一致" in c["check"] and not c["pass"] for c in d["checks"]))
        self.assertTrue(any("全文段未包含" in p for p in d["problems"]))

    def test_03_missing_section(self):
        t = self._write("nosec.md", ticket(section="## 别的段落"))
        r = run_gate(self.root, t)
        self.assertEqual(r.returncode, 2)
        self.assertIn("缺少全文段标题", r.stdout)

    def test_04_wrong_chapter_count(self):
        t = self._write("twoheads.md", ticket(heads=(1, 2)))
        r = run_gate(self.root, t)
        self.assertEqual(r.returncode, 2)
        self.assertIn("章节标题数应为 3", r.stdout)

    def test_05_bad_minus_line(self):
        t = self._write("badminus.md", ticket(diff=diff_block(minus=["凭空冒出的一行。"] + BASE_03[1:3])))
        r = run_gate(self.root, t)
        self.assertEqual(r.returncode, 2)
        self.assertIn("不属于基线版", r.stdout)

    def test_06_bad_plus_line(self):
        t = self._write("badplus.md", ticket(diff=diff_block(plus=["凭空冒出的一行。"] + CUR_03[1:3])))
        r = run_gate(self.root, t)
        self.assertEqual(r.returncode, 2)
        self.assertIn("不属于当前版", r.stdout)

    def test_07_plus_line_absent_from_full(self):
        # diff 声明的新行没有出现在全文段（全文仍是旧版，但 diff 的 + 行本身合法）
        t = self._write("absent.md", ticket(full_03=BASE_03,
                                            diff=diff_block(minus=BASE_03[1:4], plus=CUR_03[1:4])))
        r = run_gate(self.root, t)
        self.assertEqual(r.returncode, 2)
        self.assertIn("全文段未包含", r.stdout)

    def test_08_missing_ticket_returns_3(self):
        r = run_gate(self.root, self.root / "does-not-exist.md")
        self.assertEqual(r.returncode, 3)
        self.assertIn("参数路径不存在", r.stdout)

    def test_09_read_only_zero_side_effects(self):
        t = self._write("ok.md", ticket())
        before = file_hashes(self.root)
        for _ in range(3):
            run_gate(self.root, t)
        after = file_hashes(self.root)
        self.assertEqual(before, after, "闸门运行改动了输入文件")


if __name__ == "__main__":
    unittest.main(verbosity=2)
