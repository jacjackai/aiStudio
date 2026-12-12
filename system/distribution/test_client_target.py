import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).parent))
import client_target


class ClientTargetReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.home = base / "home"
        self.home.mkdir()
        self.root = base / "repo"
        skill = self.root / "system" / "skills" / "demo"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: demo\n---\n", encoding="utf-8")
        config = self.root / "system" / "distribution"
        config.mkdir(parents=True)
        (config / "clients.json").write_text(json.dumps({
            "schema_version": 1,
            "clients": {
                "test-client": {"kind": "directory", "path": "/ignored/static/path",
                                "default_mode": "copy"}
            }
        }), encoding="utf-8")
        # 安装路径先过仓库身份、载荷规格与真源登记（#85 阶段 3b），夹具必须齐这三样。
        (self.root / "AGENTS.md").write_text("# fixture repo\n", encoding="utf-8")
        (config / "packages.json").write_text(json.dumps({
            "schema_version": 1,
            "packages": {"demo": {
                "distribution": "client",
                "payload": ["SKILL.md"],
                "perm": {"policy": "source"},
                "prune": {"mode": "none"},
                "landings": [{"id": "test-client", "path": ".agents/skills",
                              "on_absent": "create"}]}}}), encoding="utf-8")
        truth = self.root / "system" / "skills" / "skill-edit-sync" / "scripts" / "truth_sources.conf"
        truth.parent.mkdir(parents=True)
        truth.write_text("truth demo system/skills/demo\n", encoding="utf-8")
        self.target = self.home / "client" / "skills"
        self.report_path = base / "client-report.json"
        self.write_report()

    def tearDown(self):
        self.tmp.cleanup()

    def report(self, **overrides):
        value = {
            "schema_version": 1,
            "client_id": "test-client",
            "client_version": "1.2.3",
            "platform": "TestOS 1",
            "reported_at": "2026-11-25T10:00:00Z",
            "discovery": {
                "kind": "directory",
                "path": str(self.target),
                "evidence": "runtime-observed",
                "source": "test-client runtime probe",
                "install_mode": "copy",
                "reload_required": True
            }
        }
        value.update(overrides)
        return value

    def write_report(self, value=None):
        self.report_path.write_text(json.dumps(value or self.report()), encoding="utf-8")

    def test_report_routes_install_to_reported_target_not_static_manifest_path(self):
        with patch("pathlib.Path.home", return_value=self.home):
            report, target = client_target.load_report(self.report_path, self.root)
            self.assertEqual(report["client_id"], "test-client")
            self.assertEqual(target, self.target.resolve())
            self.assertEqual(client_target.skillctl.install(
                self.root, target, None, "copy", False, False), 0)
            self.assertTrue((self.target / "demo" / "SKILL.md").is_file())

    def test_cli_dry_run_install_and_verify_use_report_target(self):
        args = ["--repo-root", str(self.root)]
        with patch("pathlib.Path.home", return_value=self.home):
            self.assertEqual(client_target.main(
                args + ["install", "--report", str(self.report_path), "--dry-run"]), 0)
            self.assertFalse(self.target.exists())
            self.assertEqual(client_target.main(
                args + ["install", "--report", str(self.report_path)]), 0)
            self.assertEqual(client_target.main(
                args + ["verify", "--report", str(self.report_path)]), 0)
            self.assertTrue((self.target / "demo" / "SKILL.md").is_file())

    def test_rejects_target_outside_user_home(self):
        data = self.report()
        data["discovery"]["path"] = str(Path(self.tmp.name) / "outside")
        self.write_report(data)
        with patch("pathlib.Path.home", return_value=self.home):
            with self.assertRaises(client_target.ClientReportError):
                client_target.load_report(self.report_path, self.root)

    def test_rejects_tilde_or_relative_target(self):
        data = self.report()
        data["discovery"]["path"] = "~/client/skills"
        self.write_report(data)
        with patch("pathlib.Path.home", return_value=self.home):
            with self.assertRaisesRegex(client_target.ClientReportError, "absolute"):
                client_target.load_report(self.report_path, self.root)

    def test_rejects_non_runtime_evidence(self):
        data = self.report()
        data["discovery"]["evidence"] = "official-doc"
        self.write_report(data)
        with patch("pathlib.Path.home", return_value=self.home):
            with self.assertRaisesRegex(client_target.ClientReportError, "runtime-observed"):
                client_target.load_report(self.report_path, self.root)

    def test_rejects_export_only_client(self):
        config = self.root / "system" / "distribution" / "clients.json"
        config.write_text(json.dumps({
            "schema_version": 1,
            "clients": {"test-client": {"kind": "bundle-export", "export_format": "zip"}}
        }), encoding="utf-8")
        with patch("pathlib.Path.home", return_value=self.home):
            with self.assertRaisesRegex(client_target.ClientReportError, "delivery"):
                client_target.load_report(self.report_path, self.root)

    def test_rejects_symlink_target(self):
        real = self.home / "real"
        real.mkdir()
        link = self.home / "link"
        link.symlink_to(real, target_is_directory=True)
        data = self.report()
        data["discovery"]["path"] = str(link)
        self.write_report(data)
        with patch("pathlib.Path.home", return_value=self.home):
            with self.assertRaisesRegex(client_target.ClientReportError, "symlink"):
                client_target.load_report(self.report_path, self.root)

    def test_rejects_invalid_timestamp(self):
        data = self.report()
        data["reported_at"] = "yesterday"
        self.write_report(data)
        with patch("pathlib.Path.home", return_value=self.home):
            with self.assertRaisesRegex(client_target.ClientReportError, "ISO-8601"):
                client_target.load_report(self.report_path, self.root)

    def test_rejects_timestamp_without_timezone(self):
        data = self.report()
        data["reported_at"] = "2026-11-25T10:00:00"
        self.write_report(data)
        with patch("pathlib.Path.home", return_value=self.home):
            with self.assertRaisesRegex(client_target.ClientReportError, "timezone"):
                client_target.load_report(self.report_path, self.root)


if __name__ == "__main__":
    unittest.main()
