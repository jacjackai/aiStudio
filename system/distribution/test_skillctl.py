import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).with_name("skillctl.py")
spec = importlib.util.spec_from_file_location("skillctl", SCRIPT)
skillctl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(skillctl)


class SkillCtlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "repo"
        (self.root / "skills" / "demo").mkdir(parents=True)
        (self.root / "skills" / "demo" / "SKILL.md").write_text("---\nname: demo\n---\n", encoding="utf-8")
        (self.root / "skills" / "demo" / "templates").mkdir()
        (self.root / "skills" / "demo" / "templates" / "sample.md").write_text("template", encoding="utf-8")
        (self.root / "skills" / "demo" / "install.sh").write_text("legacy installer", encoding="utf-8")
        (self.root / "system" / "distribution").mkdir(parents=True)
        (self.root / "system" / "distribution" / "clients.json").write_text(
            '{"schema_version":1,"clients":{"test":{"kind":"directory","path":"' +
            str(Path(self.tmp.name) / "installed") + '","default_mode":"copy"}}}',
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_digest_excludes_legacy_installer_but_includes_templates(self):
        digest, count = skillctl.package_digest(self.root / "skills" / "demo")
        self.assertEqual(count, 2)
        self.assertEqual(len(digest), 64)

    def test_copy_install_and_verify(self):
        target = Path(self.tmp.name) / "installed"
        self.assertEqual(skillctl.install(self.root, target, None, "copy", False, False), 0)
        self.assertEqual(skillctl.verify(self.root, target, None), 0)
        (target / "demo" / "templates" / "sample.md").write_text("tampered", encoding="utf-8")
        self.assertEqual(skillctl.verify(self.root, target, None), 1)

    def test_force_replacement_keeps_backup(self):
        target = Path(self.tmp.name) / "installed"
        (target / "demo").mkdir(parents=True)
        (target / "demo" / "user-note.txt").write_text("preserve in backup", encoding="utf-8")
        self.assertEqual(skillctl.install(self.root, target, None, "copy", True, False), 0)
        backups = list((target.parent / "skill-backups").glob("demo.*"))
        self.assertEqual(len(backups), 1)
        self.assertTrue((backups[0] / "user-note.txt").is_file())
        self.assertEqual(skillctl.verify(self.root, target, None), 0)

    def test_backup_is_not_discoverable_as_a_second_skill(self):
        """A backup must not look like a skill to directory-scanning clients.

        Office Raccoon and other Agent-Skills clients treat any immediate
        subdirectory containing SKILL.md as a skill. A non-hidden backup would
        therefore surface a stale duplicate of the same skill name.
        """
        target = Path(self.tmp.name) / "installed"
        self.assertEqual(skillctl.install(self.root, target, None, "copy", False, False), 0)
        self.assertEqual(skillctl.install(self.root, target, None, "copy", True, False), 0)
        visible = sorted(p.relative_to(target).as_posix() for p in target.rglob("SKILL.md"))
        self.assertEqual(visible, ["demo/SKILL.md"],
                         "only the live skill may be discoverable inside the skills root")
        backups = list((target.parent / "skill-backups").glob("demo.*"))
        self.assertEqual(len(backups), 1, "the backup must exist outside the scanned tree")

    def test_install_refuses_destination_inside_repository(self):
        target = self.root / "skills" / "deployed"
        with self.assertRaises(skillctl.DistributionError):
            skillctl.install(self.root, target, None, "copy", False, True)

    def test_existing_target_fails_closed(self):
        target = Path(self.tmp.name) / "installed"
        (target / "demo").mkdir(parents=True)
        with self.assertRaises(skillctl.DistributionError):
            skillctl.install(self.root, target, None, "copy", False, True)

    def test_symlink_install_and_verify(self):
        target = Path(self.tmp.name) / "linked"
        self.assertEqual(skillctl.install(self.root, target, None, "symlink", False, False), 0)
        self.assertEqual(skillctl.verify(self.root, target, None), 0)

    def test_export_zip(self):
        output = Path(self.tmp.name) / "bundles"
        self.assertEqual(skillctl.export_packages(self.root, output, None, "zip", False, False), 0)
        self.assertTrue((output / "demo.zip").is_file())
        with zipfile.ZipFile(output / "demo.zip") as zf:
            names = zf.namelist()
            self.assertIn("demo/SKILL.md", names)
            self.assertIn("demo/templates/sample.md", names)
            self.assertIn("demo/.gpt-novel-deps.json", names)
            import json as _json
            manifest = _json.loads(zf.read("demo/.gpt-novel-deps.json"))
            self.assertEqual(manifest["schema_version"], 1)
            self.assertEqual(manifest["skill"], "demo")
            self.assertEqual(manifest["resources"], [])

    def _make_fetched(self, extra_skill=None):
        """Build a fake `fetch` output directory with a valid manifest."""
        import hashlib
        import json as _json
        dest = Path(self.tmp.name) / "fetched"
        dest.mkdir()
        src = self.root / "skills" / "demo"
        skillctl.copy_package(src, dest / "demo")
        if extra_skill:
            (dest / extra_skill).mkdir()
            (dest / extra_skill / "SKILL.md").write_text("---\nname: x\n---\n", encoding="utf-8")
        meta = {}
        for pkg in sorted(dest.iterdir()):
            if not pkg.is_dir() or pkg.name.startswith("."):
                continue
            dg, ct = skillctl.package_digest(pkg)
            meta[pkg.name] = {"files": ct, "sha256": dg}
        (dest / ".fetch-manifest.json").write_text(_json.dumps({
            "source": {"repo": "owner/name", "ref": "deadbeef",
                       "resolved_commit": "deadbeef"},
            "subdir": "skills", "skills": meta,
        }), encoding="utf-8")
        return dest

    def test_install_from_fetched_packages_uses_the_fetched_source(self):
        """The GitHub-fetched packages — not the local repo — must be what installs."""
        dest = self._make_fetched()
        target = Path(self.tmp.name) / "installed"
        # Diverge the local repo copy; install must still deploy the fetched bytes.
        (self.root / "skills" / "demo" / "templates" / "sample.md").write_text(
            "LOCAL-DIVERGED", encoding="utf-8")
        self.assertEqual(
            skillctl.install(self.root, target, None, "copy", False, False, source=dest), 0)
        self.assertEqual(
            (target / "demo" / "templates" / "sample.md").read_text(encoding="utf-8"), "template")

    def test_install_from_rejects_tampered_fetch_manifest(self):
        import json as _json
        dest = self._make_fetched()
        m = dest / ".fetch-manifest.json"
        data = _json.loads(m.read_text(encoding="utf-8"))
        data["skills"]["demo"]["sha256"] = "0" * 64
        m.write_text(_json.dumps(data), encoding="utf-8")
        target = Path(self.tmp.name) / "installed"
        with self.assertRaises(skillctl.DistributionError):
            skillctl.install(self.root, target, None, "copy", False, False, source=dest)

    def test_install_from_requires_a_manifest(self):
        bare = Path(self.tmp.name) / "bare"
        bare.mkdir()
        with self.assertRaises(skillctl.DistributionError):
            skillctl.install(self.root, Path(self.tmp.name) / "installed", None,
                             "copy", False, False, source=bare)

    def test_verify_from_fetched_source(self):
        dest = self._make_fetched()
        target = Path(self.tmp.name) / "installed"
        self.assertEqual(
            skillctl.install(self.root, target, None, "copy", False, False, source=dest), 0)
        self.assertEqual(skillctl.verify(self.root, target, None, source=dest), 0)

    def test_verify_distinguishes_behind_from_drifted(self):
        """verify must name the failure mode, not just report inequality."""
        installed = Path(self.tmp.name) / "installed"
        self.assertEqual(skillctl.install(self.root, installed, None, "copy", False, False), 0)
        self.assertEqual(skillctl.verify(self.root, installed, None), 0)

        # Drop a file from the deployed copy -> the copy is strictly behind.
        (installed / "demo" / "templates" / "sample.md").unlink()
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = skillctl.verify(self.root, installed, None)
        self.assertEqual(rc, 1)
        self.assertIn("BEHIND", buf.getvalue())
        self.assertIn("behind=1", buf.getvalue())

        # Change a file's content -> the copy has drifted, not merely fallen behind.
        (installed / "demo" / "templates").mkdir(exist_ok=True)
        (installed / "demo" / "templates" / "sample.md").write_text("different", encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = skillctl.verify(self.root, installed, None)
        self.assertEqual(rc, 1)
        self.assertIn("DRIFTED", buf.getvalue())
        self.assertIn("drifted=1", buf.getvalue())

    def test_verify_reports_missing(self):
        installed = Path(self.tmp.name) / "installed"
        installed.mkdir()
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = skillctl.verify(self.root, installed, None)
        self.assertEqual(rc, 1)
        self.assertIn("MISSING", buf.getvalue())
        self.assertIn("missing=1", buf.getvalue())

    def test_fetch_requires_explicit_repo_and_ref(self):
        dest = Path(self.tmp.name) / "fetched"
        with self.assertRaises(skillctl.DistributionError):
            skillctl.fetch_remote("", "main", dest)
        with self.assertRaises(skillctl.DistributionError):
            skillctl.fetch_remote("owner/repo", "", dest)

    def test_office_raccoon_is_a_copy_deployable_directory(self):
        """office-raccoon must resolve to a real local directory, not export-only."""
        clients = {
            "schema_version": 1,
            "clients": {
                "office-raccoon": {
                    "kind": "directory",
                    "path": str(Path(self.tmp.name) / "installed"),
                    "default_mode": "copy",
                }
            },
        }
        manifest = self.root / "system" / "distribution" / "clients.json"
        import json as _json
        manifest.write_text(_json.dumps(clients), encoding="utf-8")
        loaded = skillctl.load_clients(self.root)
        self.assertEqual(loaded["office-raccoon"]["kind"], "directory")
        self.assertEqual(loaded["office-raccoon"]["default_mode"], "copy")
        # A directory-kind client must be installable and verifiable end to end.
        target = Path(loaded["office-raccoon"]["path"])
        self.assertEqual(skillctl.install(self.root, target, None, "copy", False, False), 0)
        self.assertEqual(skillctl.verify(self.root, target, None), 0)


if __name__ == "__main__":
    unittest.main()
