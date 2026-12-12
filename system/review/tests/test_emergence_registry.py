#!/usr/bin/env python3
"""Positive, negative, and mutation tests for check_emergence_registry.py."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_CHECKER = HERE.parent / "check_emergence_registry.py"
CHECKER = Path(os.environ.get("EMERGENCE_CHECKER", str(DEFAULT_CHECKER)))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class EmergenceRegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.project = self.root / "projects" / "project"
        self.ledger = self.project / "ledger"
        self.assessments = self.ledger / "emergence_assessments"
        self.manuscript = self.project / "manuscript"
        self.characters = self.project / "characters"
        for path in (self.assessments, self.manuscript, self.characters):
            path.mkdir(parents=True, exist_ok=True)
        self.prose = self.manuscript / "chapter-01.md"
        self.prose.write_text("Chapter one, version A.\n", encoding="utf-8")
        (self.characters / "hero.md").write_text("# Hero\n", encoding="utf-8")
        (self.ledger / "planning_state.json").write_text(
            json.dumps({"schema_version": 1, "facts": [{"fact_id": "F009"}],
                        "rebuild_log": []}), encoding="utf-8")
        self.entry = {
            "emergence_id": "EM-20261210-CH01-001",
            "project_id": "projects/project",
            "chapter_id": "01",
            "prose_ref": "manuscript/chapter-01.md",
            "prose_version": digest(self.prose),
            "source_locator": "paragraph p-01-003; supporting lines 12-15",
            "assessment_record_path": "ledger/emergence_assessments/EM-20261210-CH01-001.md",
            "assessment_record_version": None,
            "lifecycle_status": "confirmed",
            "verdict": "ACCEPT",
            "impact_scope": "chapter",
            "related_fact_ids": ["F009"],
            "related_entities": [{"entity_id": "CHAR-HERO", "source_ref": "characters/hero.md"}],
            "review_status": "confirmed",
            "recheck_trigger": None,
            "evidence_needed": None,
        }
        self.write_assessment()
        self.write_registry()

    def tearDown(self):
        self.tmp.cleanup()

    def metadata(self):
        return {
            "emergence_id": self.entry["emergence_id"],
            "prose_ref": self.entry["prose_ref"],
            "prose_version": self.entry["prose_version"],
            "lifecycle_status": self.entry["lifecycle_status"],
            "verdict": self.entry["verdict"],
            "review_status": self.entry["review_status"],
        }

    def write_assessment(self, metadata_override=None):
        meta = metadata_override if metadata_override is not None else self.metadata()
        body = "<!-- emergence-metadata\n" + json.dumps(meta, ensure_ascii=False, indent=2)
        body += "\n-->\n\n# Assessment\n\nEvidence and rationale.\n"
        self.assessment_path = self.assessments / "EM-20261210-CH01-001.md"
        self.assessment_path.write_text(body, encoding="utf-8")
        self.entry["assessment_record_version"] = digest(self.assessment_path)

    def write_registry(self, entries=None):
        registry = {"schema_version": 1, "project_id": "projects/project",
                    "entries": entries if entries is not None else [self.entry]}
        self.registry_path = self.ledger / "emergence_registry.json"
        self.registry_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8")

    def run_checker(self):
        return subprocess.run(
            [sys.executable, str(CHECKER), "--registry", str(self.registry_path),
             "--project-root", str(self.project)],
            capture_output=True, text=True)

    def test_valid_registry_passes(self):
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)

    def test_duplicate_id_fails(self):
        self.write_registry([self.entry, dict(self.entry)])
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 1)
        self.assertIn("duplicate emergence_id", cp.stdout)

    def test_missing_assessment_path_fails(self):
        self.entry["assessment_record_path"] = "ledger/emergence_assessments/missing.md"
        self.write_registry()
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 1)

    def test_prose_version_mismatch_fails(self):
        self.prose.write_text("Chapter one, version B.\n", encoding="utf-8")
        self.write_registry()
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 1)
        self.assertIn("prose version mismatch", cp.stdout)

    def test_assessment_file_hash_mismatch_fails(self):
        self.assessment_path.write_text(self.assessment_path.read_text() + "\nEdited.\n",
                                        encoding="utf-8")
        self.write_registry()
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 1)
        self.assertIn("assessment record version mismatch", cp.stdout)

    def test_assessment_metadata_verdict_mismatch_fails(self):
        wrong = self.metadata()
        wrong["verdict"] = "REJECT"
        self.write_assessment(metadata_override=wrong)
        self.write_registry()
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 1)
        self.assertIn("metadata verdict differs", cp.stdout)

    def test_hold_without_recheck_trigger_fails(self):
        self.entry["verdict"] = "HOLD"
        self.entry["recheck_trigger"] = None
        self.write_assessment()
        self.write_registry()
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 1)
        self.assertIn("HOLD requires", cp.stdout)

    def test_dangling_fact_reference_fails(self):
        self.entry["related_fact_ids"] = ["F404"]
        self.write_registry()
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 1)
        self.assertIn("non-active related fact", cp.stdout)

    def test_dangling_entity_source_fails(self):
        self.entry["related_entities"] = [{"entity_id": "CHAR-MISSING",
                                           "source_ref": "characters/missing.md"}]
        self.write_registry()
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 1)
        self.assertIn("does not exist", cp.stdout)

    def test_stale_entry_requires_review_and_can_bind_old_prose(self):
        self.entry["lifecycle_status"] = "stale"
        self.entry["review_status"] = "review_required"
        self.prose.write_text("Chapter one, revised version.\n", encoding="utf-8")
        self.write_assessment()
        self.write_registry()
        cp = self.run_checker()
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)

    def test_registry_copied_into_another_project_fails(self):
        other = self.root / "projects" / "project-b"
        shutil.copytree(self.project, other)
        cp = subprocess.run(
            [sys.executable, str(CHECKER),
             "--registry", str(other / "ledger" / "emergence_registry.json"),
             "--project-root", str(other)],
            capture_output=True, text=True)
        self.assertEqual(cp.returncode, 1, cp.stdout + cp.stderr)
        self.assertIn("does not match project root", cp.stdout)

    def test_registry_outside_project_root_fails(self):
        outside = self.root / "elsewhere"
        outside.mkdir()
        shutil.copy(self.registry_path, outside / "emergence_registry.json")
        cp = subprocess.run(
            [sys.executable, str(CHECKER),
             "--registry", str(outside / "emergence_registry.json"),
             "--project-root", str(self.project)],
            capture_output=True, text=True)
        self.assertEqual(cp.returncode, 1, cp.stdout + cp.stderr)
        self.assertIn("outside the project root", cp.stdout)

    def test_mutation_of_project_ownership_guard_is_caught(self):
        source = DEFAULT_CHECKER.read_text(encoding="utf-8")
        original = "if project_id != expected_id:"
        self.assertIn(original, source)
        with tempfile.TemporaryDirectory() as d:
            broken = Path(d) / "broken_checker.py"
            broken.write_text(source.replace(original, "if False and project_id != expected_id:", 1),
                              encoding="utf-8")
            env = dict(os.environ, EMERGENCE_CHECKER=str(broken))
            cp = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()),
                 "EmergenceRegistryTests.test_registry_copied_into_another_project_fails"],
                env=env, capture_output=True, text=True)
            self.assertNotEqual(cp.returncode, 0,
                                "mutation escaped: the ownership test passed against a broken checker")

    def test_mutation_of_hold_guard_is_caught(self):
        source = DEFAULT_CHECKER.read_text(encoding="utf-8")
        original = 'if verdict == "HOLD" and not (isinstance(entry.get("recheck_trigger"), str)'
        mutated = 'if False and verdict == "HOLD" and not (isinstance(entry.get("recheck_trigger"), str)'
        self.assertIn(original, source)
        with tempfile.TemporaryDirectory() as d:
            broken = Path(d) / "broken_checker.py"
            broken.write_text(source.replace(original, mutated, 1), encoding="utf-8")
            env = dict(os.environ, EMERGENCE_CHECKER=str(broken))
            cp = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()),
                 "EmergenceRegistryTests.test_hold_without_recheck_trigger_fails"],
                env=env, capture_output=True, text=True)
            self.assertNotEqual(cp.returncode, 0,
                                "mutation escaped: the HOLD-trigger test passed against a broken checker")


if __name__ == "__main__":
    unittest.main(verbosity=2)
