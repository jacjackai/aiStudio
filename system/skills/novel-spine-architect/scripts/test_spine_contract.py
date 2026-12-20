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
        self.assertIn("串读翻页钩链", text)
        self.assertNotIn("scripts/check_hooks.py", text)
        self.assertNotIn("同型不三连", text)

    def test_fifth_question_has_semantic_criteria(self):
        # 旧「第五问语义判据」段已随 2026-12-12 精简删除；语义判据现行落在四步工作流第 4 步
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("是否自然逼出下一拍的麻烦", text)
        self.assertIn("靠巧合脱身", text)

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

    def test_documented_card_gate_command_actually_loads_config(self):
        """Run the SKILL.md command and assert the constants check really compares config."""
        import importlib.util
        import json
        import re

        # 卡闸命令的文档真源 2026-12-12 起在 novel-chapter-collab §1.1（spine 精简时整节移交）
        collab = SKILL.parents[2] / "system" / "skills" / "novel-chapter-collab" / "SKILL.md"
        collab_text = collab.read_text(encoding="utf-8")
        self.assertIn("check_dispatch.py --config", collab_text)
        self.assertIn("prefill_card_constants.py", collab_text)
        repo = SKILL.parents[2]
        constants_tool = repo / "system" / "review" / "prefill_card_constants.py"
        spec = importlib.util.spec_from_file_location("prefill_card_constants_under_test", constants_tool)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        with tempfile.TemporaryDirectory() as tmp:
            project = pathlib.Path(tmp) / "projects" / "demo"
            (project / "ledger").mkdir(parents=True)
            config = project / "ledger" / "pipeline_config.json"
            config.write_text(json.dumps(
                {"forbid_names": "旧名甲,旧名乙", "banned_words": "禁词丙"},
                ensure_ascii=False), encoding="utf-8")
            names, words, version = module.load_config(config)
            constant_line = module.build(names, words, version)
            card = project / "card-01.md"
            card.write_text(
                "## 梗概\n\n" + "字" * 180 + "\n\n## 出场\n\n必须：主角\n\n"
                "## 红线\n\n1. 全书常驻：" + constant_line + "\n\n"
                "## 执行边界与创作自由\n\n必须满足：无\n只规定结果：无\n背景参考：无\n",
                encoding="utf-8")
            argv = [
                sys.executable,
                str(repo / "system" / "review" / "check_dispatch.py"),
                str(card),
                "--config",
                str(project / "ledger" / "pipeline_config.json"),
            ]
            cp = subprocess.run(argv, capture_output=True, text=True)
            self.assertIn("[PASS] 全书常驻常量", cp.stdout, cp.stdout + cp.stderr)
            self.assertIn("配置版本 %s" % version, cp.stdout)
            self.assertNotIn("未提供 --config", cp.stdout)

            # Negative: a changed config must be reported as a mismatch, not a pass.
            config.write_text(json.dumps(
                {"forbid_names": "旧名甲,旧名乙", "banned_words": "禁词丙,禁词丁"},
                ensure_ascii=False), encoding="utf-8")
            cp = subprocess.run(argv, capture_output=True, text=True)
            self.assertIn("[FAIL] 全书常驻常量", cp.stdout, cp.stdout + cp.stderr)
            self.assertIn("不一致", cp.stdout)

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
