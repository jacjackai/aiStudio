#!/usr/bin/env python3
"""Tests for collab_bootstrap idempotence / dry-run / G9 warning
(NUC-COLLAB-SKILL-001 issue #7). gh is replaced by a fake recorder.

Run: python3 test_collab_bootstrap.py   (stdlib unittest, no network)
"""
import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent

spec = importlib.util.spec_from_file_location("collab_bootstrap", HERE / "collab_bootstrap.py")
boot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(boot)

CFG = {
    "version": 3,
    "repo": "OWNER/NAME",
    "repo_path": "/tmp/x",
    "plan_label": "qoder-plan",
    "registry": {"issue": None, "label": "coordination"},
    "seats": [
        {"id": "p1", "roles": ["planner"], "kind": "web_model",
         "address": {"type": "url", "value": "https://x.example/c/a"},
         "wakeup": {"type": "web_recruit"}},
        {"id": "e1", "roles": ["executor"], "kind": "cli_agent",
         "address": {"type": "github_inbox", "value": "issues:plan_label"},
         "wakeup": {"type": "github_comment"}},
    ],
}


class FakeGh:
    """Scriptable gh replacement: records calls, counts mutations."""

    def __init__(self, labels=None, registry_issues=None, registry_issue=None,
                 auth_ok=True):
        self.calls = []
        self.labels = labels or []
        self.registry_issues = registry_issues or []
        self.registry_issue = registry_issue
        self.auth_ok = auth_ok
        self.label_creates = 0
        self.issue_creates = 0

    def __call__(self, args, repo, timeout=60):
        self.calls.append(list(args))
        if args[:2] == ["auth", "status"]:
            return ("", None) if self.auth_ok else (None, "not logged in")
        if args[:2] == ["label", "list"]:
            return json.dumps([{"name": n} for n in self.labels]), None
        if args[:2] == ["issue", "list"]:
            return json.dumps(self.registry_issues), None
        if args[:2] == ["issue", "view"]:
            if self.registry_issue:
                return json.dumps(self.registry_issue), None
            return None, "issue not found"
        if args[:2] == ["label", "create"]:
            self.label_creates += 1
            return "", None
        if args[:2] == ["issue", "create"]:
            self.issue_creates += 1
            return "https://github.com/OWNER/NAME/issues/1\n", None
        return "", None


def run_main(cfg, fake, apply=False, online=False):
    with tempfile.TemporaryDirectory() as td:
        cfg_path = Path(td) / "config.json"
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        out = io.StringIO()
        argv = ["collab_bootstrap.py", "--config", str(cfg_path)]
        if apply:
            argv.append("--apply")
        if online:
            argv.append("--online")
        saved_argv, saved_gh = sys.argv, boot.gh
        boot.gh = fake
        sys.argv = argv
        try:
            with contextlib.redirect_stdout(out):
                rc = boot.main()
        finally:
            sys.argv, boot.gh = saved_argv, saved_gh
        return rc, out.getvalue()


class Bootstrap(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        subprocess.run(["git", "init", "-q", self._tmp.name], check=True,
                       capture_output=True)
        self.cfg = json.loads(json.dumps(CFG))
        self.cfg["repo_path"] = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_dry_run_creates_nothing(self):
        fake = FakeGh(labels=[])
        rc, out = run_main(self.cfg, fake, apply=False)
        self.assertEqual(rc, 0, out)
        self.assertEqual(fake.label_creates, 0)
        self.assertEqual(fake.issue_creates, 0)
        self.assertIn("DRY   将创建 label `qoder-plan`", out)
        self.assertIn("DRY   将创建 label `coordination`", out)

    def test_apply_creates_missing_labels_once(self):
        fake = FakeGh(labels=[])
        rc, out = run_main(self.cfg, fake, apply=True)
        self.assertEqual(rc, 0, out)
        self.assertEqual(fake.label_creates, 2, out)
        self.assertIn("CREATE label `qoder-plan`", out)

    def test_idempotent_second_run_skips(self):
        fake = FakeGh(labels=["qoder-plan", "coordination"])
        rc, out = run_main(self.cfg, fake, apply=True)
        self.assertEqual(rc, 0, out)
        self.assertEqual(fake.label_creates, 0)
        self.assertIn("SKIP  label `qoder-plan` 已存在", out)
        self.assertIn("SKIP  label `coordination` 已存在", out)

    def test_existing_registry_issue_found_by_search(self):
        fake = FakeGh(labels=["qoder-plan", "coordination"],
                      registry_issues=[{"number": 3,
                                        "title": "[REGISTRY] Seat registry — OWNER/NAME"}])
        rc, out = run_main(self.cfg, fake, apply=True)
        self.assertEqual(rc, 0, out)
        self.assertEqual(fake.issue_creates, 0)
        self.assertIn("registry issue 已存在: #3", out)

    def test_configured_registry_issue_checked_not_created(self):
        cfg = json.loads(json.dumps(self.cfg))
        cfg["registry"]["issue"] = 3
        fake = FakeGh(labels=["qoder-plan", "coordination"],
                      registry_issue={"number": 3, "title": "[REGISTRY] t",
                                      "state": "OPEN"})
        rc, out = run_main(cfg, fake, apply=True)
        self.assertEqual(rc, 0, out)
        self.assertEqual(fake.issue_creates, 0)
        self.assertIn("#3（OPEN）", out)

    def test_multiple_registry_candidates_is_conflict_not_overwrite(self):
        fake = FakeGh(labels=["qoder-plan", "coordination"],
                      registry_issues=[{"number": 3, "title": "[REGISTRY] a"},
                                       {"number": 5, "title": "[REGISTRY] b"}])
        rc, out = run_main(self.cfg, fake, apply=True)
        self.assertEqual(rc, 3, out)
        self.assertEqual(fake.issue_creates, 0)
        self.assertIn("不自动选", out)

    def test_missing_registry_template_blocks_apply(self):
        fake = FakeGh(labels=["qoder-plan", "coordination"])
        saved = boot.REGISTRY_TEMPLATE
        boot.REGISTRY_TEMPLATE = Path("/nonexistent/template.md")
        try:
            rc, out = run_main(self.cfg, fake, apply=True)
        finally:
            boot.REGISTRY_TEMPLATE = saved
        self.assertEqual(rc, 3, out)
        self.assertEqual(fake.issue_creates, 0)

    def test_g9_warning_always_printed(self):
        fake = FakeGh(labels=["qoder-plan", "coordination"])
        _, out = run_main(self.cfg, fake, apply=False)
        self.assertIn("G9", out)
        self.assertIn("≠ 席位身份认证", out)

    def test_bad_config_rejected_before_any_mutation(self):
        bad = json.loads(json.dumps(CFG))
        bad["seats"] = []
        fake = FakeGh(labels=[])
        rc, out = run_main(bad, fake, apply=True)
        self.assertEqual(rc, 2, out)
        self.assertEqual(fake.label_creates, 0)
        self.assertEqual(fake.issue_creates, 0)

    def test_auth_failure_aborts_when_online(self):
        fake = FakeGh(labels=[], auth_ok=False)
        rc, out = run_main(self.cfg, fake, apply=True, online=True)
        self.assertEqual(rc, 2, out)
        self.assertEqual(fake.label_creates, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
