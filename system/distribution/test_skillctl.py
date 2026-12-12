import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).with_name("skillctl.py")
spec = importlib.util.spec_from_file_location("skillctl", SCRIPT)
skillctl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(skillctl)

RACCOON_REL = "Library/Application Support/office-raccoon/agent/skills"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(root):
    """目录下全部文件的 相对路径 → (sha256, 权限位)：拒绝路径用它证明「一个字节都没动」。"""
    out = {}
    for f in sorted(root.rglob("*")):
        if f.is_symlink():
            out[f.relative_to(root).as_posix()] = ("symlink", 0)
        elif f.is_file():
            out[f.relative_to(root).as_posix()] = (sha(f.read_bytes()), f.stat().st_mode & 0o777)
    return out


class SkillCtlTests(unittest.TestCase):
    """客户端分发路线（install/verify/export/fetch）——载荷集合同样只认 packages.json。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "repo"
        demo = self.root / "system" / "skills" / "demo"
        (demo / "templates").mkdir(parents=True)
        (demo / "SKILL.md").write_text("---\nname: demo\n---\n", encoding="utf-8")
        (demo / "templates" / "sample.md").write_text("template", encoding="utf-8")
        (demo / "install.sh").write_text("legacy installer", encoding="utf-8")
        (demo / "drafts").mkdir()
        (demo / "drafts" / "scratch.md").write_text("not payload", encoding="utf-8")
        (self.root / "system" / "distribution").mkdir(parents=True)
        (self.root / "AGENTS.md").write_text("# repo\n", encoding="utf-8")
        self.write_clients({"test": {"kind": "directory",
                                     "path": str(self.base / "installed"),
                                     "default_mode": "copy",
                                     "landing": "agents",
                                     "expected_packages": ["demo"]}})
        self.write_spec({"demo": {
            "payload": ["SKILL.md", "templates"],
            "keep": ["install.sh"],
            "landings": [{"id": "agents", "path": ".agents/skills", "on_absent": "create"}]}})
        self.write_registry("truth demo system/skills/demo\n")

    def tearDown(self):
        self.tmp.cleanup()

    # ---- fixtures ----

    def write_clients(self, clients):
        (self.root / "system" / "distribution" / "clients.json").write_text(
            json.dumps({"schema_version": 1, "clients": clients}), encoding="utf-8")

    def write_spec(self, packages):
        (self.root / "system" / "distribution" / "packages.json").write_text(
            json.dumps({"schema_version": 1, "packages": packages}), encoding="utf-8")

    def write_registry(self, body):
        reg = self.root / "system" / "skills" / "skill-edit-sync" / "scripts"
        reg.mkdir(parents=True, exist_ok=True)
        (reg / "truth_sources.conf").write_text(body, encoding="utf-8")

    # ---- 原有行为 ----

    def test_digest_is_the_declared_payload_not_the_directory(self):
        digest, count = skillctl.package_digest(self.root, "demo")
        self.assertEqual(count, 2, "drafts/ 不在 PAYLOAD 里，不进摘要（G1）")
        self.assertEqual(len(digest), 64)

    def test_copy_install_and_verify(self):
        target = self.base / "installed"
        self.assertEqual(skillctl.install(self.root, target, None, "copy", False, False), 0)
        self.assertEqual(skillctl.verify(self.root, target, None), 0)
        (target / "demo" / "templates" / "sample.md").write_text("tampered", encoding="utf-8")
        self.assertEqual(skillctl.verify(self.root, target, None), 1)

    def test_force_replacement_keeps_backup(self):
        target = self.base / "installed"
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
        target = self.base / "installed"
        self.assertEqual(skillctl.install(self.root, target, None, "copy", False, False), 0)
        self.assertEqual(skillctl.install(self.root, target, None, "copy", True, False), 0)
        visible = sorted(p.relative_to(target).as_posix() for p in target.rglob("SKILL.md"))
        self.assertEqual(visible, ["demo/SKILL.md"],
                         "only the live skill may be discoverable inside the skills root")
        backups = list((target.parent / "skill-backups").glob("demo.*"))
        self.assertEqual(len(backups), 1, "the backup must exist outside the scanned tree")

    def test_install_refuses_destination_inside_repository(self):
        with self.assertRaises(skillctl.DistributionError):
            skillctl.install(self.root, self.root / "system" / "skills" / "deployed", None, "copy", False, True)

    def test_existing_target_fails_closed(self):
        target = self.base / "installed"
        (target / "demo").mkdir(parents=True)
        with self.assertRaises(skillctl.DistributionError):
            skillctl.install(self.root, target, None, "copy", False, True)

    def test_symlink_install_and_verify(self):
        target = self.base / "linked"
        self.write_registry("truth demo system/skills/demo\nruntime demo drafts\n")
        self.assertEqual(skillctl.install(self.root, target, None, "symlink", False, False), 0)
        self.assertEqual(skillctl.verify(self.root, target, None), 0)

    def test_verify_client_flags_unregistered_extra_and_accepts_keep(self):
        """G4：verify 必须和 sync/check 同一口径——载荷外条目除登记豁免外一律判漂移。"""
        target = self.base / "installed"
        self.assertEqual(skillctl.install(self.root, target, None, "copy", False, False), 0)
        self.assertFalse((target / "demo" / "install.sh").exists(),
                         "keep 只登记保留，不改变「干净安装不下发非载荷件」")
        digest, count = skillctl.package_digest(self.root, "demo")
        self.assertEqual(count, 2, "keep 文件不进 PAYLOAD 摘要")

        (target / "demo" / "install.sh").write_text("legacy installer", encoding="utf-8")
        self.assertEqual(
            skillctl.verify(self.root, target, None, client_key="test"), 0,
            "已登记 keep 的安装位既有文件可保留")

        stray = target / "demo" / "notes" / "stray.md"
        stray.parent.mkdir()
        stray.write_text("hand edit", encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = skillctl.verify(self.root, target, None, client_key="test")
        out = buf.getvalue()
        self.assertEqual(rc, 1, out)
        self.assertIn("未登记文件", out)
        self.assertIn("notes/stray.md", out)
        self.assertIn("drifted=1", out)

    def test_verify_symlink_branch_applies_the_same_extra_scan(self):
        """软链根分支不能因为 resolved 对上就整体 PASS（G4）。"""
        target = self.base / "linked"
        self.assertEqual(skillctl.install(self.root, target, None, "symlink", False, False), 0)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = skillctl.verify(self.root, target, None)
        out = buf.getvalue()
        self.assertEqual(rc, 1, out)
        self.assertIn("drafts/scratch.md", out)
        self.assertIn("drifted=1", out)
        self.assertNotIn("install.sh", out, "install.sh 已登记 keep，不应被算作额外件")

    def test_export_zip(self):
        output = self.base / "bundles"
        self.assertEqual(skillctl.export_packages(self.root, output, None, "zip", False, False), 0)
        self.assertTrue((output / "demo.zip").is_file())
        with zipfile.ZipFile(output / "demo.zip") as zf:
            names = zf.namelist()
            self.assertIn("demo/SKILL.md", names)
            self.assertIn("demo/templates/sample.md", names)
            self.assertNotIn("demo/drafts/scratch.md", names)
            self.assertNotIn("demo/install.sh", names)
            self.assertIn("demo/.gpt-novel-deps.json", names)
            manifest = json.loads(zf.read("demo/.gpt-novel-deps.json"))
            self.assertEqual(manifest["schema_version"], 1)
            self.assertEqual(manifest["skill"], "demo")
            self.assertEqual(manifest["resources"], [])

    def _make_fetched(self):
        """Reproduce what `fetch` writes: packages plus a manifest carrying the payload set."""
        dest = self.base / "fetched"
        dest.mkdir()
        plan = skillctl.build_plan(self.root, "demo")
        skillctl.copy_plan(plan, dest / "demo")
        digest, count = skillctl.files_digest(plan["skill_dir"], plan["rels"])
        (dest / ".fetch-manifest.json").write_text(json.dumps({
            "schema_version": 2,
            "source": {"repo": "owner/name", "ref": "deadbeef", "resolved_commit": "deadbeef"},
            "subdir": "system/skills",
            "skills": {"demo": {"files": count, "sha256": digest,
                                "payload": plan["rels"],
                                "modes": {rel: format(mode, "04o")
                                          for rel, mode in plan["modes"].items()}}},
        }), encoding="utf-8")
        return dest

    def test_install_from_fetched_packages_uses_the_fetched_source(self):
        """The GitHub-fetched packages — not the local repo — must be what installs."""
        dest = self._make_fetched()
        target = self.base / "installed"
        (self.root / "system" / "skills" / "demo" / "templates" / "sample.md").write_text(
            "LOCAL-DIVERGED", encoding="utf-8")
        self.assertEqual(
            skillctl.install(self.root, target, None, "copy", False, False, source=dest), 0)
        self.assertEqual(
            (target / "demo" / "templates" / "sample.md").read_text(encoding="utf-8"), "template")

    def test_install_from_rejects_tampered_fetch_manifest(self):
        dest = self._make_fetched()
        m = dest / ".fetch-manifest.json"
        data = json.loads(m.read_text(encoding="utf-8"))
        data["skills"]["demo"]["sha256"] = "0" * 64
        m.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(skillctl.DistributionError):
            skillctl.install(self.root, self.base / "installed", None,
                             "copy", False, False, source=dest)

    def test_install_from_requires_a_manifest(self):
        bare = self.base / "bare"
        bare.mkdir()
        with self.assertRaises(skillctl.DistributionError):
            skillctl.install(self.root, self.base / "installed", None,
                             "copy", False, False, source=bare)

    def test_install_from_rejects_a_manifest_without_the_payload_set(self):
        """G1：清单里没有正向载荷集合＝无法安装，不许从目录内容反推。"""
        dest = self._make_fetched()
        m = dest / ".fetch-manifest.json"
        data = json.loads(m.read_text(encoding="utf-8"))
        del data["skills"]["demo"]["payload"]
        m.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(skillctl.DistributionError):
            skillctl.install(self.root, self.base / "installed", None,
                             "copy", False, False, source=dest)

    def test_verify_from_fetched_source(self):
        dest = self._make_fetched()
        target = self.base / "installed"
        self.assertEqual(
            skillctl.install(self.root, target, None, "copy", False, False, source=dest), 0)
        self.assertEqual(skillctl.verify(self.root, target, None, source=dest), 0)

    def test_verify_distinguishes_behind_from_drifted(self):
        """verify must name the failure mode, not just report inequality."""
        installed = self.base / "installed"
        self.assertEqual(skillctl.install(self.root, installed, None, "copy", False, False), 0)
        self.assertEqual(skillctl.verify(self.root, installed, None), 0)

        (installed / "demo" / "templates" / "sample.md").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = skillctl.verify(self.root, installed, None)
        self.assertEqual(rc, 1)
        self.assertIn("BEHIND", buf.getvalue())
        self.assertIn("behind=1", buf.getvalue())

        (installed / "demo" / "templates").mkdir(exist_ok=True)
        (installed / "demo" / "templates" / "sample.md").write_text("different", encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = skillctl.verify(self.root, installed, None)
        self.assertEqual(rc, 1)
        self.assertIn("DRIFTED", buf.getvalue())
        self.assertIn("drifted=1", buf.getvalue())

    def test_verify_reports_missing(self):
        (self.base / "installed").mkdir()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = skillctl.verify(self.root, self.base / "installed", None)
        self.assertEqual(rc, 1)
        self.assertIn("MISSING", buf.getvalue())
        self.assertIn("missing=1", buf.getvalue())

    def test_fetch_requires_explicit_repo_and_ref(self):
        with self.assertRaises(skillctl.DistributionError):
            skillctl.fetch_remote("", "main", self.base / "fetched")
        with self.assertRaises(skillctl.DistributionError):
            skillctl.fetch_remote("owner/repo", "", self.base / "fetched")

    def test_office_raccoon_is_a_copy_deployable_directory(self):
        """office-raccoon must resolve to a real local directory, not export-only."""
        self.write_clients({"office-raccoon": {"kind": "directory",
                                               "path": str(self.base / "installed"),
                                               "default_mode": "copy"}})
        loaded = skillctl.load_clients(self.root)
        self.assertEqual(loaded["office-raccoon"]["kind"], "directory")
        self.assertEqual(loaded["office-raccoon"]["default_mode"], "copy")
        target = Path(loaded["office-raccoon"]["path"])
        self.assertEqual(skillctl.install(self.root, target, None, "copy", False, False), 0)
        self.assertEqual(skillctl.verify(self.root, target, None), 0)

    def _add_package(self, name, landing="agents", path=".agents/skills"):
        pkg = self.root / "system" / "skills" / name
        pkg.mkdir(parents=True)
        (pkg / "SKILL.md").write_text(f"---\nname: {name}\n---\n", encoding="utf-8")
        spec_path = self.root / "system" / "distribution" / "packages.json"
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        data["packages"][name] = {
            "payload": ["SKILL.md"],
            "landings": [{"id": landing, "path": path, "on_absent": "create"}]}
        self.write_spec(data["packages"])

    def test_verify_only_requires_expected_packages(self):
        """非期望包既不是安装候选，也不参与 verify 的通过与否。"""
        self._add_package("other", landing="elsewhere", path=".elsewhere/skills")
        target = self.base / "installed"
        self.assertEqual(skillctl.install(self.root, target, ["demo"], "copy", False, False), 0)
        self.assertEqual(
            skillctl.verify(self.root, target, None, client_key="test"), 0,
            "other 未列入期望且不在该 landing，缺它也应当通过")

    def test_expected_package_must_declare_client_landing(self):
        self._add_package("other", landing="elsewhere", path=".elsewhere/skills")
        self.write_clients({"test": {"kind": "directory",
                                     "path": str(self.base / "installed"),
                                     "default_mode": "copy",
                                     "landing": "agents",
                                     "expected_packages": ["demo", "other"]}})
        with self.assertRaises(skillctl.DistributionError) as ctx:
            skillctl.client_expected_packages(self.root, "test",
                                              skillctl.load_clients(self.root))
        self.assertIn("期望但未声明", str(ctx.exception))

    def test_package_declaring_client_landing_must_be_expected(self):
        self._add_package("extra", landing="agents", path=".agents/skills")
        with self.assertRaises(skillctl.DistributionError) as ctx:
            skillctl.client_expected_packages(self.root, "test",
                                              skillctl.load_clients(self.root))
        self.assertIn("未列入期望", str(ctx.exception))

    def test_verify_refuses_inconsistent_expected_packages(self):
        self._add_package("extra", landing="agents", path=".agents/skills")
        target = self.base / "installed"
        self.assertEqual(skillctl.install(self.root, target, ["demo"], "copy", False, False), 0)
        with self.assertRaises(skillctl.DistributionError):
            skillctl.verify(self.root, target, None, client_key="test")

    def test_verify_rejects_skill_outside_expected_packages(self):
        self._add_package("other", landing="elsewhere", path=".elsewhere/skills")
        target = self.base / "installed"
        self.assertEqual(skillctl.install(self.root, target, ["demo"], "copy", False, False), 0)
        with self.assertRaises(skillctl.DistributionError) as ctx:
            skillctl.verify(self.root, target, ["other"], client_key="test")
        self.assertIn("not in test expected_packages", str(ctx.exception))

    def test_verify_with_client_still_reports_drift(self):
        target = self.base / "installed"
        self.assertEqual(skillctl.install(self.root, target, ["demo"], "copy", False, False), 0)
        self.assertEqual(skillctl.verify(self.root, target, None, client_key="test"), 0)
        (target / "demo" / "templates" / "sample.md").write_text("tampered", encoding="utf-8")
        self.assertEqual(skillctl.verify(self.root, target, None, client_key="test"), 1)

    def test_unregistered_package_is_not_discoverable_for_install(self):
        """G1：未在 packages.json 登记的目录，连客户端分发的候选都不是。"""
        ghost = self.root / "system" / "skills" / "ghost"
        ghost.mkdir(parents=True)
        (ghost / "SKILL.md").write_text("---\nname: ghost\n---\n", encoding="utf-8")
        with self.assertRaises(skillctl.DistributionError):
            skillctl.repo_plans(self.root, ["ghost"])
        self.assertEqual(skillctl.package_spec.client_packages(self.root).keys(), {"demo"})


class SyncEngineTests(unittest.TestCase):
    """统一同步引擎（#85 阶段 3b-2）：G1 正向载荷、G4 摘要口径、G5 truth 门、G6 保留件。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "repo"
        self.home = self.base / "home"
        (self.home / ".agents" / "skills").mkdir(parents=True)
        demo = self.root / "system" / "skills" / "demo"
        (demo / "scripts").mkdir(parents=True)
        (demo / "SKILL.md").write_text("---\nname: demo\n---\n", encoding="utf-8")
        (demo / "scripts" / "run.py").write_text("print(1)\n", encoding="utf-8")
        (demo / "scripts" / "test_run.py").write_text("test\n", encoding="utf-8")
        (demo / "drafts").mkdir()
        (demo / "drafts" / "scratch.md").write_text("not payload\n", encoding="utf-8")
        (demo / "install.sh").write_text("thin shell\n", encoding="utf-8")
        (self.root / "AGENTS.md").write_text("# repo\n", encoding="utf-8")
        (self.root / "system" / "distribution").mkdir(parents=True)
        (self.root / "system" / "distribution" / "clients.json").write_text(
            json.dumps({"schema_version": 1, "clients": {}}), encoding="utf-8")
        self.write_registry("truth demo system/skills/demo\n"
                            "truth orphan system/skills/orphan\n")
        self.spec = {"distribution": "client",
                     "payload": ["SKILL.md", "scripts"],
                     "deny": ["scripts/test_run.py"],
                     "keep": ["scripts/keepme.conf"],
                     "perm": {"policy": "modes",
                              "modes": {"SKILL.md": "0600", "scripts/run.py": "0755"}},
                     "prune": {"mode": "stale", "items": []},
                     "landings": [
                         {"id": "agents", "path": ".agents/skills", "on_absent": "create"},
                         {"id": "raccoon", "path": RACCOON_REL, "on_absent": "skip"}]}
        self.write_spec({"demo": self.spec,
                         "orphan": {"distribution": "none"}})

    def tearDown(self):
        self.tmp.cleanup()

    def write_spec(self, packages):
        (self.root / "system" / "distribution" / "packages.json").write_text(
            json.dumps({"schema_version": 1, "packages": packages}), encoding="utf-8")

    def write_registry(self, body):
        reg = self.root / "system" / "skills" / "skill-edit-sync" / "scripts"
        reg.mkdir(parents=True, exist_ok=True)
        (reg / "truth_sources.conf").write_text(body, encoding="utf-8")

    def run_sync(self, name="demo", home=None, **kwargs):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = skillctl.sync_package(self.root, name, home or self.home, **kwargs)
        return rc, out.getvalue()

    def run_check(self, name="demo", home=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = skillctl.check_package(self.root, name, home or self.home)
        return rc, out.getvalue()

    # ---- G1 正向载荷 ----

    def test_payload_is_the_whitelist_minus_the_migrated_delta(self):
        plan = skillctl.build_plan(self.root, "demo")
        self.assertEqual(plan["rels"], ["SKILL.md", "scripts/run.py"])

    def test_sync_writes_only_declared_payload(self):
        rc, out = self.run_sync()
        self.assertEqual(rc, 0, out)
        pos = self.home / ".agents" / "skills" / "demo"
        self.assertTrue((pos / "scripts" / "run.py").is_file())
        self.assertFalse((pos / "scripts" / "test_run.py").exists(), "deny 掉的开发件不得下发")
        self.assertFalse((pos / "drafts").exists(), "PAYLOAD 之外的目录不是载荷")
        self.assertFalse((pos / "install.sh").exists(), "装机脚本不是客户端载荷")

    def test_perm_policy_modes_is_applied_verbatim(self):
        rc, out = self.run_sync()
        self.assertEqual(rc, 0, out)
        pos = self.home / ".agents" / "skills" / "demo"
        self.assertEqual(stat.S_IMODE((pos / "SKILL.md").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((pos / "scripts" / "run.py").stat().st_mode), 0o755)

    def test_sync_is_idempotent(self):
        self.run_sync()
        after_first = snapshot(self.home)
        rc, out = self.run_sync()
        self.assertEqual(rc, 0, out)
        self.assertEqual(snapshot(self.home), after_first, "重复同步应当不改动任何字节")

    def test_dry_run_writes_nothing(self):
        before = snapshot(self.home)
        rc, out = self.run_sync(dry_run=True)
        self.assertEqual(rc, 0, out)
        self.assertIn("dry-run", out)
        self.assertEqual(snapshot(self.home), before)

    # ---- G4 摘要口径 ----

    def test_check_accepts_a_synced_position(self):
        self.run_sync()
        rc, out = self.run_check()
        self.assertEqual(rc, 0, out)
        self.assertIn("files=2", out)

    def test_check_names_each_failure_mode(self):
        self.run_sync()
        pos = self.home / ".agents" / "skills" / "demo"
        cases = {
            "载荷文件缺失": lambda: (pos / "scripts" / "run.py").unlink(),
            "漂移": lambda: (pos / "scripts" / "run.py").write_text("tampered\n", encoding="utf-8"),
            "权限不一致": lambda: (pos / "scripts" / "run.py").chmod(0o644),
        }
        for token, mutate in cases.items():
            shutil.rmtree(self.home)
            (self.home / ".agents" / "skills").mkdir(parents=True)
            self.run_sync()
            mutate()
            rc, out = self.run_check()
            self.assertEqual(rc, 1, f"{token}：校验必须失败\n{out}")
            self.assertIn(token, out, f"{token}：必须逐项报告是哪一类差异")

    def test_unregistered_extra_is_drift_not_ignored(self):
        self.run_sync()
        extra = self.home / ".agents" / "skills" / "demo" / "scripts" / "someone_edit.py"
        extra.write_text("installed by hand\n", encoding="utf-8")
        rc, out = self.run_check()
        self.assertEqual(rc, 1, out)
        self.assertIn("未登记文件", out)

    def test_byte_equal_but_perm_changed_fails_the_perm_digest(self):
        """G4：字节摘要相同、权限被改，也必须被这一路抓出来（两份摘要分开算）。"""
        self.run_sync()
        target = self.home / ".agents" / "skills" / "demo" / "SKILL.md"
        target.chmod(0o644)
        plan = skillctl.build_plan(self.root, "demo")
        expect = skillctl.position_expectation(plan)
        pos = skillctl.position_files(target.parent)
        _bytes, count = skillctl.files_digest(target.parent, plan["rels"])
        self.assertEqual(count, expect["files"])
        perms, _ = skillctl.perms_digest({r: m for r, (_s, m) in pos.items()}, plan["rels"])
        self.assertNotEqual(perms, expect["perms"])
        rc, out = self.run_check()
        self.assertEqual(rc, 1, out)
        self.assertIn("权限不一致", out)

    def test_unregistered_symlink_dir_is_drift(self):
        """G4：未登记的链接目录必须进反向扫描，不能连同目标内容整体逃检。"""
        rc, out = self.run_sync()
        self.assertEqual(rc, 0, out)
        pos = self.home / ".agents" / "skills" / "demo"
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "run.py").write_text("linked target\n", encoding="utf-8")
        (pos / "linked_extra").symlink_to(outside, target_is_directory=True)
        rc, out = self.run_check()
        self.assertEqual(rc, 1, out)
        self.assertIn("未登记文件", out)
        self.assertIn("linked_extra", out)

    def test_registered_personal_symlink_dir_is_not_drift(self):
        """已登记 personal 的链接目录（如 web-committee/chrome_profile）不算漂移。"""
        self.write_registry("truth demo system/skills/demo\n"
                            "truth orphan system/skills/orphan\n"
                            "personal demo chrome_profile\n")
        rc, out = self.run_sync()
        self.assertEqual(rc, 0, out)
        pos = self.home / ".agents" / "skills" / "demo"
        target = self.base / "chrome-profile"
        target.mkdir()
        (pos / "chrome_profile").symlink_to(target, target_is_directory=True)
        rc, out = self.run_check()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("未登记", out)

    def test_symlink_on_payload_path_fails(self):
        """载荷路径上的链接仍须失败：链接目录不展开，载荷件判定缺失。"""
        rc, out = self.run_sync()
        self.assertEqual(rc, 0, out)
        pos = self.home / ".agents" / "skills" / "demo"
        moved = self.base / "moved-scripts"
        (pos / "scripts").rename(moved)
        (pos / "scripts").symlink_to(moved, target_is_directory=True)
        rc, out = self.run_check()
        self.assertEqual(rc, 1, out)
        self.assertIn("载荷文件缺失", out)
        self.assertIn("scripts/run.py", out)

    # ---- G5 truth 门 ----

    def test_missing_truth_row_is_refused_and_touches_nothing(self):
        self.write_registry("personal demo scripts/keepme.conf\n")   # 没有 truth 行
        before = snapshot(self.home)
        rc, out = self.run_sync()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("没有 truth 行", out)
        self.assertIn("未触碰任何安装位", out)
        self.assertEqual(snapshot(self.home), before, "拒绝路径动了安装位")

    def test_truth_row_pointing_elsewhere_is_refused(self):
        self.write_registry("truth demo elsewhere/demo\n")
        rc, out = self.run_sync()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("与仓库真源 system/skills/demo 不一致", out)

    def test_conflicting_truth_rows_are_refused(self):
        self.write_registry("truth demo system/skills/demo\ntruth demo elsewhere/demo\n")
        rc, out = self.run_sync()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("两条不一致的 truth 行", out)

    def test_unregistered_package_is_refused(self):
        rc, out = self.run_sync("orphan")
        self.assertNotEqual(rc, 0, out)
        self.assertIn("distribution=none", out)

    def test_repository_without_markers_is_refused(self):
        (self.root / "AGENTS.md").unlink()
        with self.assertRaises(skillctl.DistributionError):
            skillctl.build_plan(self.root, "demo")

    # ---- G6 保留件与清旧件范围 ----

    def test_stale_prune_clears_old_files_but_keeps_registered_ones(self):
        pos = self.home / ".agents" / "skills" / "demo"
        (pos / "scripts").mkdir(parents=True)
        (pos / "scripts" / "old_extra.py").write_text("stale\n", encoding="utf-8")
        (pos / "scripts" / "keepme.conf").write_text("PERSONAL\n", encoding="utf-8")
        (self.home / ".agents" / "skills" / "unrelated").mkdir()
        rc, out = self.run_sync()
        self.assertEqual(rc, 0, out)
        self.assertFalse((pos / "scripts" / "old_extra.py").exists(), "同目录的旧件应被清掉")
        self.assertEqual((pos / "scripts" / "keepme.conf").read_text(encoding="utf-8"), "PERSONAL\n",
                         "登记保留件不得被清掉")
        self.assertTrue((self.home / ".agents" / "skills" / "unrelated").is_dir(),
                        "只写声明的落点，不碰别的技能")

    def test_runtime_and_personal_rows_from_registry_are_retained(self):
        self.write_registry("truth demo system/skills/demo\n"
                            "personal demo scripts/machine.conf\n"
                            "runtime demo runs\n")
        pos = self.home / ".agents" / "skills" / "demo"
        (pos / "scripts").mkdir(parents=True)
        (pos / "scripts" / "machine.conf").write_text("local\n", encoding="utf-8")
        (pos / "runs" / "job1").mkdir(parents=True)
        (pos / "runs" / "job1" / "out.txt").write_text("runtime\n", encoding="utf-8")
        rc, out = self.run_sync()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.run_check()[0], 0, "个人配置与运行产物不得算成漂移")
        self.assertEqual((pos / "scripts" / "machine.conf").read_text(encoding="utf-8"), "local\n")
        self.assertTrue((pos / "runs" / "job1" / "out.txt").is_file())

    def test_absent_skip_landing_is_not_created(self):
        rc, out = self.run_sync()
        self.assertEqual(rc, 0, out)
        self.assertIn(f"skip (absent) → {self.home / RACCOON_REL}", out)
        self.assertFalse((self.home / "Library").exists(), "落点根不存在时不得替应用新建内部目录")

    def test_declared_landing_id_selects_one_position(self):
        rc, out = self.run_sync(landing_ids=["raccoon"])
        self.assertEqual(rc, 0, out)
        self.assertFalse((self.home / ".agents" / "skills" / "demo").exists())

    def test_unknown_landing_id_is_refused(self):
        rc, out = self.run_sync(landing_ids=["nope"])
        self.assertNotEqual(rc, 0, out)
        self.assertIn("未声明落点", out)

    def test_symlink_on_payload_path_is_refused_before_write(self):
        pos = self.home / ".agents" / "skills" / "demo"
        pos.mkdir(parents=True)
        (self.base / "elsewhere").mkdir()
        os.symlink(self.base / "elsewhere", pos / "scripts")
        before = snapshot(self.home)
        rc, out = self.run_sync()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("软链", out)
        self.assertIn("未触碰任何安装位", out)
        self.assertEqual(snapshot(self.home), before)

    def test_source_without_frontmatter_is_refused(self):
        (self.root / "system" / "skills" / "demo" / "SKILL.md").write_text("no frontmatter\n", encoding="utf-8")
        before = snapshot(self.home)
        rc, out = self.run_sync()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("FAIL 真源缺 frontmatter", out)
        self.assertEqual(snapshot(self.home), before)

    def test_missing_payload_item_is_refused(self):
        shutil.rmtree(self.root / "system" / "skills" / "demo" / "scripts")
        before = snapshot(self.home)
        rc, out = self.run_sync()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("PAYLOAD 项在真源不存在 → scripts", out)
        self.assertIn("未触碰任何安装位", out)
        self.assertEqual(snapshot(self.home), before)

    def test_perm_table_must_match_the_payload(self):
        spec = json.loads((self.root / "system" / "distribution" / "packages.json").read_text(encoding="utf-8"))
        spec["packages"]["demo"]["perm"]["modes"].pop("SKILL.md")
        self.write_spec(spec["packages"])
        rc, out = self.run_sync()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("缺权限登记", out)
        self.assertIn("未触碰任何安装位", out)

    def test_keep_entry_that_is_also_payload_is_refused(self):
        spec = json.loads((self.root / "system" / "distribution" / "packages.json").read_text(encoding="utf-8"))
        spec["packages"]["demo"]["keep"] = ["scripts/run.py"]
        self.write_spec(spec["packages"])
        before = snapshot(self.home)
        rc, out = self.run_sync()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("keep 与载荷文件重叠", out)
        self.assertIn("未触碰任何安装位", out)
        self.assertEqual(snapshot(self.home), before)

    def test_prune_items_must_be_payload_tops(self):
        spec = json.loads((self.root / "system" / "distribution" / "packages.json").read_text(encoding="utf-8"))
        spec["packages"]["demo"]["prune"] = {"mode": "items", "items": ["nope"]}
        self.write_spec(spec["packages"])
        rc, out = self.run_sync()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("不在 PAYLOAD 里", out)

    def test_check_reports_absent_positions_as_failure(self):
        rc, out = self.run_check()
        self.assertEqual(rc, 1, out)
        self.assertIn("安装位不存在", out)


REAL_ROOT = SCRIPT.parents[2]


class RealSpineKeepDeclarationTests(unittest.TestCase):
    """真实声明：spine 的 legacy/ 两份是逐文件 keep，不是载荷，干净安装不得下发。"""

    def setUp(self):
        self.repo = REAL_ROOT
        if not (self.repo / "system" / "distribution" / "packages.json").is_file():
            self.skipTest("不在仓库源码树内（安装位副本），跳过真实声明断言")
        self.entry = skillctl.package_spec.load(self.repo)["novel-spine-architect"]
        self.skill_dir = self.repo / "system" / "skills" / "novel-spine-architect"

    def test_legacy_entries_are_exact_keep_not_payload(self):
        keep = set(self.entry["keep"])
        self.assertEqual(keep, {
            "legacy/card-v2-history-20261118.md",
            "legacy/test_card-20261109.py",
        }, "必须逐文件登记；整目录 legacy/ 被登记就算违规")
        rels = skillctl.package_spec.resolve_payload(self.entry, self.skill_dir)
        self.assertFalse(set(rels) & keep, "keep 件不得进入 PAYLOAD")
        self.assertNotIn("legacy", {p.split("/")[0] for p in rels if "/" in p})

    def test_clean_copy_install_does_not_deliver_keep_files(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "installed"
            rc = skillctl.install(self.repo, target, ["novel-spine-architect"],
                                  "copy", False, False)
            self.assertEqual(rc, 0)
            deployed = target / "novel-spine-architect"
            self.assertFalse((deployed / "legacy" / "card-v2-history-20261118.md").exists())
            self.assertFalse((deployed / "legacy" / "test_card-20261109.py").exists())
            self.assertEqual(skillctl.verify(self.repo, target, ["novel-spine-architect"]), 0)


if __name__ == "__main__":
    unittest.main()
