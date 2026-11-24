#!/usr/bin/env python3
"""Current planning-contract regression suite for novel-spine-architect.

The historical card checker suite was retired with the old card schema.
Card structure remains owned and tested by novel-chapter-collab.
"""
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SKILL = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
TEMPLATES = SKILL / "templates"


class PlanningContractTests(unittest.TestCase):
    def test_spine_template_does_not_lock_chapter_count(self):
        text = (TEMPLATES / "spine-v2.md").read_text(encoding="utf-8")
        self.assertIn("章数：不设默认值", text)
        self.assertNotIn("默认 28", text)
        self.assertIn("作者确认", text)

    def test_spine_template_opening_entry_is_cross_genre(self):
        text = (TEMPLATES / "spine-v2.md").read_text(encoding="utf-8")
        self.assertNotIn("开局即伤口", text)
        self.assertNotIn("主角亲历", text)
        self.assertIn("开卷入口", text)
        self.assertIn("主角或视角人物", text)
        self.assertIn("利害或可见反常", text)
        self.assertIn("不要求伤害事件", text)
        self.assertIn("开卷入口明确", text)
        self.assertIn("利害或反常与题材承诺相符", text)

    def test_hook_review_is_manual_and_semantic(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("人工串读与语义复核", text)
        self.assertNotIn("scripts/check_hooks.py", text)
        self.assertNotIn("同型不三连", text)

    def test_fifth_question_has_semantic_criteria(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for phrase in ("下一章的具体问题", "为什么读者此刻必须知道",
                       "不翻页会损失什么阅读体验", "已经发生的事件产生"):
            self.assertIn(phrase, text)

    def test_required_planning_templates_exist(self):
        required = (
            "three-layer-foundation.md",
            "beat-inventory.md",
            "promise-allocation.md",
            "volume-pacing-band.md",
            "deviation-and-boundary-review.md",
        )
        for name in required:
            with self.subTest(name=name):
                self.assertTrue((TEMPLATES / name).is_file())

    def test_card_template_is_only_a_pointer(self):
        text = (TEMPLATES / "card-v2.md").read_text(encoding="utf-8")
        self.assertIn("唯一现行卡面规范", text)
        self.assertNotIn("## 卡面", text)

    def test_reference_index_exists(self):
        text = (SKILL / "references" / "README.md").read_text(encoding="utf-8")
        for name in ("genre-packs.md", "anti-patterns.md",
                     "blood-flesh-checklist.md", "error-doctrine.md"):
            self.assertIn(name, text)

    def test_dependency_preflight_fails_closed_then_passes(self):
        checker = SCRIPTS / "check_dependencies.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            failed = subprocess.run(
                [sys.executable, str(checker), "--repo-root", str(root)],
                capture_output=True, text=True
            )
            self.assertEqual(failed.returncode, 2)
            self.assertIn("dependencies are incomplete", failed.stdout)

            manifest = (SKILL / "dependencies.json").read_text(encoding="utf-8")
            import json
            for dep in json.loads(manifest)["dependencies"]:
                target = root / dep["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("dependency fixture", encoding="utf-8")

            passed = subprocess.run(
                [sys.executable, str(checker), "--repo-root", str(root)],
                capture_output=True, text=True
            )
            self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
            self.assertIn("contract v1 satisfied", passed.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
