"""Dependency-closure regression for the distribution engine (issue #59).

Positive + negative fixtures, all fail-closed with distinct error codes:
  1. complete dependency set        -> closure resolves, export carries it
  2. missing required dependency     -> DEP_MISSING, zero side effects
  3. circular required dependencies  -> DEP_CYCLE
  4. path escaping the whitelist     -> DEP_OUT_OF_BOUNDS
  5. same file required twice        -> DEP_DUPLICATE
Plus the ZIP <-> directory byte-equivalence contract: one staging layout,
identical file sets, identical per-file sha256, identical manifest bytes.

And one real-repo gate: the five pipeline skills' manifests must resolve
against the repository they ship in.
"""
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("dep_closure", HERE / "dep_closure.py")
dep_closure = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dep_closure)
spec2 = importlib.util.spec_from_file_location("skillctl", HERE / "skillctl.py")
skillctl = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(skillctl)


def make_repo(tmp: Path) -> Path:
    root = tmp / "repo"
    (root / "skills" / "alpha").mkdir(parents=True)
    (root / "skills" / "alpha" / "SKILL.md").write_text("---\nname: alpha\n---\n", encoding="utf-8")
    (root / "system").mkdir()
    (root / "system" / "protocol.md").write_text("protocol", encoding="utf-8")
    (root / "system" / "distribution").mkdir()
    (root / "system" / "distribution" / "clients.json").write_text(json.dumps(
        {"schema_version": 1, "clients": {
            "zip-client": {"kind": "bundle-export", "export_format": "zip"},
            "dir-client": {"kind": "directory", "export_format": "directory"}}}),
        encoding="utf-8")

    def manifest(name: str, deps: list[dict]) -> None:
        doc = {"name": name, "contract_version": 1, "dependencies": deps}
        (root / "skills" / name / "dependencies.json").write_text(
            json.dumps(doc, indent=2), encoding="utf-8")

    manifest("alpha", [
        {"id": "protocol", "path": "system/protocol.md", "owner": "system",
         "purpose": "shared semantic source", "kind": "required"}])
    return root


def skill_dir(root: Path, name: str) -> Path:
    return root / "skills" / name


def expect_error(testcase, root: Path, name: str, code: str):
    """Assert resolve_closure fails closed with the given code; return the error."""
    import contextlib
    import io
    buf = io.StringIO()
    with testcase.assertRaisesRegex(dep_closure.DependencyError, "^" + code) as ctx:
        with contextlib.redirect_stdout(buf):
            dep_closure.resolve_closure(root, root / "skills" / name)
    testcase.assertEqual(ctx.exception.code, code)
    return ctx


class FixtureBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = make_repo(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def export_both(self, out_zip: Path, out_dir: Path):
        self.assertEqual(skillctl.export_packages(self.root, out_zip, None, "zip", False, False), 0)
        self.assertEqual(skillctl.export_packages(self.root, out_dir, None, "directory", False, False), 0)


class TestPositiveClosure(FixtureBase):
    def test_complete_closure_resolves_and_export_carries_it(self):
        res = dep_closure.resolve_closure(self.root, skill_dir(self.root, "alpha"))
        key = "external/system/protocol.md"
        self.assertIn(key, res["resources"])
        entry = res["resources"][key]
        self.assertEqual(entry["source"], "alpha")
        self.assertEqual(entry["owner"], "system")
        self.assertEqual(entry["source_path"], "system/protocol.md")
        self.assertEqual(entry["sha256"], hashlib.sha256(b"protocol").hexdigest())
        out_zip = Path(self.tmp.name) / "zips"
        out_dir = Path(self.tmp.name) / "dirs"
        self.export_both(out_zip, out_dir)
        # Directory form: external closure under external/, manifest at root of the package.
        self.assertTrue((out_dir / "alpha" / "external" / "system" / "protocol.md").is_file())
        self.assertTrue((out_dir / "alpha" / ".gpt-novel-deps.json").is_file())
        with zipfile.ZipFile(out_zip / "alpha.zip") as zf:
            self.assertIn("alpha/external/system/protocol.md", zf.namelist())
            self.assertIn("alpha/.gpt-novel-deps.json", zf.namelist())


class TestMissingDependency(FixtureBase):
    def test_required_missing_is_DEP_MISSING_and_fail_closed(self):
        manifest = json.loads((self.root / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "ghost", "path": "system/ghost.md", "owner": "system",
             "purpose": "does not exist", "kind": "required"})
        (self.root / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_MISSING")
        self.assertEqual(ctx.exception.code, "DEP_MISSING")

    def test_missing_dependency_export_writes_nothing(self):
        manifest = json.loads((self.root / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "ghost", "path": "system/ghost.md", "owner": "system",
             "purpose": "does not exist", "kind": "required"})
        (self.root / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        out_zip = Path(self.tmp.name) / "zips"
        with self.assertRaises(skillctl.DistributionError):
            skillctl.export_packages(self.root, out_zip, None, "zip", False, False)
        # Zero side effects: no output tree, no leftover staging directory.
        self.assertFalse(out_zip.exists())
        leftovers = [p.name for p in out_zip.parent.iterdir()
                     if p.name.startswith(".gpt-novel-export-") or p.name.startswith(".gpt-novel-zip-")]
        self.assertEqual(leftovers, [])


class TestCycleDependency(FixtureBase):
    def test_required_cycle_is_DEP_CYCLE(self):
        for name in ("beta", "gamma"):
            (self.root / "skills" / name).mkdir()
            (self.root / "skills" / name / "SKILL.md").write_text("---\n", encoding="utf-8")
        (self.root / "skills" / "beta" / "anchor.md").write_text("beta anchor", encoding="utf-8")
        (self.root / "skills" / "gamma" / "anchor.md").write_text("gamma anchor", encoding="utf-8")

        def manifest(name, dep_name):
            doc = {"name": name, "contract_version": 1, "dependencies": [
                {"id": dep_name + ".anchor", "path": f"skills/{dep_name}/anchor.md",
                 "owner": dep_name, "purpose": "peer anchor", "kind": "required"}]}
            (self.root / "skills" / name / "dependencies.json").write_text(
                json.dumps(doc), encoding="utf-8")

        manifest("beta", "gamma")
        manifest("gamma", "beta")
        ctx = expect_error(self, self.root, "beta", "DEP_CYCLE")
        self.assertIn("beta -> gamma -> beta", ctx.exception.detail)


class TestOutOfBounds(FixtureBase):
    def test_existing_outside_whitelist_is_DEP_OUT_OF_BOUNDS(self):
        # A real file under projects/ (runtime data) — must never be carried,
        # even when declared.
        (self.root / "projects" / "001_x").mkdir(parents=True)
        (self.root / "projects" / "001_x" / "note.md").write_text("runtime data", encoding="utf-8")
        manifest = json.loads((self.root / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "runtime", "path": "projects/001_x/note.md", "owner": "projects",
             "purpose": "runtime data", "kind": "required"})
        (self.root / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")

    def test_optional_outside_whitelist_absent_is_not_a_blocker(self):
        # Lexically inside skills/ but the file is absent: legal "not
        # installed in this checkout" — recorded, not a blocker.
        manifest = json.loads((self.root / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "external-skill", "path": "skills/not-instelled/SKILL.md", "owner": "not-instelled",
             "purpose": "client-preinstalled", "kind": "optional"})
        (self.root / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        res = dep_closure.resolve_closure(self.root, skill_dir(self.root, "alpha"))
        self.assertIn("external/system/protocol.md", res["resources"])
        self.assertEqual(res["optional_unresolved"], [
            {"path": "skills/not-instelled/SKILL.md", "source": "alpha", "owner": "not-instelled"}])

    def test_optional_outside_whitelist_existing_is_DEP_OUT_OF_BOUNDS(self):
        # An optional entry may relax "file absent" but NEVER the boundary:
        # an existing file under projects/ must fail closed even as optional.
        (self.root / "projects" / "001_x").mkdir(parents=True)
        (self.root / "projects" / "001_x" / "note.md").write_text("runtime data", encoding="utf-8")
        manifest = json.loads((self.root / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "runtime-opt", "path": "projects/001_x/note.md", "owner": "projects",
             "purpose": "runtime data", "kind": "optional"})
        (self.root / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")

    def test_optional_outside_whitelist_absent_is_DEP_OUT_OF_BOUNDS(self):
        # Absence does not excuse an out-of-whitelist path: boundary check
        # runs before the existence check, for every kind.
        manifest = json.loads((self.root / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "runtime-ghost", "path": "projects/001_x/ghost.md", "owner": "projects",
             "purpose": "runtime data", "kind": "optional"})
        (self.root / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")

    def test_absolute_path_is_DEP_OUT_OF_BOUNDS(self):
        # Absolute paths must be rejected, never rewritten into a
        # plausible repository-relative path (no lstrip disguise).
        manifest = json.loads((self.root / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "abs", "path": "/etc/hostname", "owner": "system",
             "purpose": "absolute path", "kind": "required"})
        (self.root / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")

    def test_dotdot_path_is_DEP_OUT_OF_BOUNDS(self):
        manifest = json.loads((self.root / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "trav", "path": "skills/alpha/../../projects/001_x/note.md",
             "owner": "projects", "purpose": "component traversal", "kind": "required"})
        (self.root / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")

    def test_symlink_pointing_outside_whitelist_is_DEP_OUT_OF_BOUNDS(self):
        (self.root / "projects" / "001_x").mkdir(parents=True)
        (self.root / "projects" / "001_x" / "note.md").write_text("runtime data", encoding="utf-8")
        link = self.root / "skills" / "alpha" / "note.md"
        link.symlink_to(self.root / "projects" / "001_x" / "note.md")
        manifest = json.loads((self.root / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "evil-link", "path": "skills/alpha/note.md", "owner": "alpha",
             "purpose": "symlink escape", "kind": "required"})
        (self.root / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")

    def test_dangling_symlink_outside_whitelist_optional_is_DEP_OUT_OF_BOUNDS(self):
        # A DANGLING symlink (lexically inside skills/, target absent,
        # resolving outside the whitelist) must not be absorbed as an
        # "optional missing" pass: the boundary is where the path RESOLVES
        # to, not merely where its text points.
        (self.root / "projects" / "001_x").mkdir(parents=True)
        link = self.root / "skills" / "alpha" / "dangling.md"
        link.symlink_to(self.root / "projects" / "001_x" / "never-created.md")
        self.assertTrue(link.is_symlink() and not link.is_file())
        manifest = json.loads((self.root / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "dangling-opt", "path": "skills/alpha/dangling.md", "owner": "alpha",
             "purpose": "dangling symlink escape", "kind": "optional"})
        (self.root / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")


class TestOwnerRecursionGuard(FixtureBase):
    """Owner-driven recursion must stay inside skills/: a declared owner can
    never pull a manifest from projects/ or any other tree (LEAD #59 P1)."""

    def _owner_manifest(self, owner_value: str):
        (self.root / "system" / "owner-note.md").write_text("owned", encoding="utf-8")
        manifest = json.loads((self.root / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "owner-note", "path": "system/owner-note.md", "owner": owner_value,
             "purpose": "owner guard", "kind": "required"})
        (self.root / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")

    def test_owner_path_segment_is_DEP_OUT_OF_BOUNDS_before_reading(self):
        # Sentinel manifest under projects/: a slash-bearing owner must be
        # rejected BEFORE the sentinel is ever read.
        sentinel = "SENTINEL-OWNER-MANIFEST"
        (self.root / "projects" / "001_x").mkdir(parents=True)
        (self.root / "projects" / "001_x" / "dependencies.json").write_text(
            json.dumps({"name": "sentinel", "contract_version": 1,
                        "dependencies": []}), encoding="utf-8")
        self._owner_manifest("projects/001_x")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")
        self.assertNotIn(sentinel, ctx.exception.detail)

    def test_owner_dotdot_escape_is_DEP_OUT_OF_BOUNDS(self):
        self._owner_manifest("../../projects/001_x")
        expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")

    def test_owner_absolute_is_DEP_OUT_OF_BOUNDS(self):
        self._owner_manifest("/usr/local/share")
        expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")

    def test_owner_single_level_id_still_follows(self):
        # The legitimate shape still works: owner is a plain skill id.
        for name in ("beta",):
            (self.root / "skills" / name).mkdir()
            (self.root / "skills" / name / "SKILL.md").write_text("---\n", encoding="utf-8")
            (self.root / "skills" / name / "dependencies.json").write_text(json.dumps(
                {"name": name, "contract_version": 1, "dependencies": [
                    {"id": "owner-note", "path": "system/owner-note.md", "owner": "beta",
                     "purpose": "beta owns this", "kind": "required"}]}), encoding="utf-8")
        self._owner_manifest("beta")
        res = dep_closure.resolve_closure(self.root, skill_dir(self.root, "alpha"))
        self.assertIn("external/system/owner-note.md", res["resources"])


class TestDuplicateResource(FixtureBase):
    def test_same_file_required_by_two_manifests_is_DEP_DUPLICATE(self):
        for name in ("beta", "gamma"):
            (self.root / "skills" / name).mkdir()
            (self.root / "skills" / name / "SKILL.md").write_text("---\n", encoding="utf-8")
        # alpha claims the system file under owner "gamma"; resolving that
        # claim pulls gamma's manifest into the closure, and gamma's own
        # entry claims the same file under owner "system". Two required
        # claims, two different owners => the package cannot say whose copy
        # ships.
        (self.root / "skills" / "alpha" / "dependencies.json").write_text(json.dumps(
            {"name": "alpha", "contract_version": 1, "dependencies": [
                {"id": "protocol", "path": "system/protocol.md", "owner": "gamma",
                 "purpose": "shared", "kind": "required"}]}), encoding="utf-8")
        for name in ("beta", "gamma"):
            owner = "system"
            (self.root / "skills" / name / "dependencies.json").write_text(json.dumps(
                {"name": name, "contract_version": 1, "dependencies": [
                    {"id": "protocol", "path": "system/protocol.md", "owner": owner,
                     "purpose": "shared", "kind": "required"}]}), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_DUPLICATE")
        self.assertIn("gamma", ctx.exception.detail)
        self.assertIn("system", ctx.exception.detail)

    def test_shared_required_file_with_one_owner_is_NOT_a_duplicate(self):
        # The real-repo shape: several pipeline skills all require the same
        # system/ truth source under one shared owner. That is a shared
        # source, not ambiguous ownership.
        for name in ("beta", "gamma"):
            (self.root / "skills" / name).mkdir()
            (self.root / "skills" / name / "SKILL.md").write_text("---\n", encoding="utf-8")
        for name in ("alpha", "beta", "gamma"):
            (self.root / "skills" / name / "dependencies.json").write_text(json.dumps(
                {"name": name, "contract_version": 1, "dependencies": [
                    {"id": "protocol", "path": "system/protocol.md", "owner": "system",
                     "purpose": "shared", "kind": "required"}]}), encoding="utf-8")
        for name in ("alpha", "beta", "gamma"):
            res = dep_closure.resolve_closure(self.root, skill_dir(self.root, name))
            self.assertIn("external/system/protocol.md", res["resources"])


class TestZipDirectoryEquivalence(FixtureBase):
    def test_zip_and_directory_forms_are_byte_equivalent(self):
        out_zip = Path(self.tmp.name) / "zips"
        out_dir = Path(self.tmp.name) / "dirs"
        self.export_both(out_zip, out_dir)
        skill = "alpha"
        # 1) Same file set: ZIP namelist == directory walk (this skill's prefix).
        dir_files = sorted(p.relative_to(out_dir).as_posix()
                           for p in out_dir.rglob("*")
                           if p.is_file() and p.relative_to(out_dir).parts[0] == skill)
        with zipfile.ZipFile(out_zip / f"{skill}.zip") as zf:
            zip_files = sorted(n for n in zf.namelist() if not n.endswith("/"))
            self.assertEqual(zip_files, dir_files,
                             "ZIP and directory forms must carry the identical file set")
            # 2) Per-file content identity.
            for name in zip_files:
                self.assertEqual(zf.read(name), (out_dir / name).read_bytes(), name)
            # 3) Manifest bytes identical in both forms.
            zip_manifest = zf.read(f"{skill}/.gpt-novel-deps.json")
            dir_manifest = (out_dir / skill / ".gpt-novel-deps.json").read_bytes()
            self.assertEqual(zip_manifest, dir_manifest)
            doc = json.loads(zip_manifest)
            # 4) Manifest self-audit: every listed external file's sha256 matches.
            #    Resource paths are package-relative (external/<repo-relative>).
            for entry in doc["resources"]:
                blob = (out_dir / skill / entry["path"]).read_bytes()
                self.assertEqual(hashlib.sha256(blob).hexdigest(), entry["sha256"],
                                  entry["path"])


class TestRealRepoManifests(unittest.TestCase):
    """The five pipeline skills' manifests must resolve against this repository.

    This is the anti-drift gate: a manifest pointing at a path that no longer
    exists on main fails closed here, not inside a client's import UI.
    """

    FIVE = ("novel-spine-architect", "novel-chapter-collab", "novel-chapter-planner",
            "novel-chapter-writer", "novel-chapter-review")

    @classmethod
    def setUpClass(cls):
        here = Path(__file__).resolve()
        for parent in [here.parent, *here.parents]:
            if (parent / "skills").is_dir() and (parent / "system").is_dir():
                cls.root = parent
                break
        else:
            cls.root = None

    def test_all_five_manifests_resolve(self):
        if self.root is None:
            self.skipTest("not running inside a gpt-novel checkout")
        for name in self.FIVE:
            with self.subTest(skill=name):
                skill = self.root / "skills" / name
                self.assertTrue((skill / "dependencies.json").is_file(),
                                f"{name} has no standardized manifest")
                res = dep_closure.resolve_closure(self.root, skill)
                self.assertTrue(all(r["sha256"] for r in res["resources"].values()),
                                f"{name}: every resource must be hash-audited")

    def test_required_closure_files_exist_in_repo(self):
        if self.root is None:
            self.skipTest("not running inside a gpt-novel checkout")
        for name in self.FIVE:
            res = dep_closure.resolve_closure(self.root, self.root / "skills" / name)
            for entry in res["resources"].values():
                rel = entry["source_path"]
                with self.subTest(skill=name, resource=rel):
                    self.assertTrue((self.root / rel).is_file(),
                                    f"{name} requires {rel} but it is absent on main")


if __name__ == "__main__":
    unittest.main()
