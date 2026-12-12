"""Dependency-closure regression for the distribution engine (issue #59).

Positive + negative fixtures, all fail-closed with distinct error codes:
  1. complete dependency set        -> closure resolves, export carries it
  2. missing required dependency     -> DEP_MISSING, zero side effects
  3. circular required dependencies  -> DEP_CYCLE
  4. path escaping the whitelist     -> DEP_OUT_OF_BOUNDS
  5. same file required twice        -> DEP_DUPLICATE
Plus the ZIP <-> directory byte-equivalence contract: one staging layout,
identical file sets, identical per-file sha256, identical manifest bytes.

And the `dest` mapping contract (#85 stage 3a): a declared landing wins over
the default `external/<rel>`, and every way a landing could break the
one-source rule is rejected before the output tree exists — absolute /
parent-traversal / non-canonical / off-whitelist dest, a dest that collides
with the skill's own file, two resources on one dest, conflicting dests for
one source file, and writing through a package symlink.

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
    (root / "system" / "skills" / "alpha").mkdir(parents=True)
    (root / "system" / "skills" / "alpha" / "SKILL.md").write_text("---\nname: alpha\n---\n", encoding="utf-8")
    (root / "system").mkdir(exist_ok=True)
    (root / "system" / "protocol.md").write_text("protocol", encoding="utf-8")
    (root / "system" / "distribution").mkdir()
    (root / "system" / "distribution" / "clients.json").write_text(json.dumps(
        {"schema_version": 1, "clients": {
            "zip-client": {"kind": "bundle-export", "export_format": "zip"},
            "dir-client": {"kind": "directory", "export_format": "directory"}}}),
        encoding="utf-8")

    def manifest(name: str, deps: list[dict]) -> None:
        doc = {"name": name, "contract_version": 1, "dependencies": deps}
        (root / "system" / "skills" / name / "dependencies.json").write_text(
            json.dumps(doc, indent=2), encoding="utf-8")

    manifest("alpha", [
        {"id": "protocol", "path": "system/protocol.md", "owner": "system",
         "purpose": "shared semantic source", "kind": "required"}])
    # 仓库身份、载荷规格、真源登记是引擎的准入层（#85 阶段 3b）：夹具缺一样，
    # export 会停在规格校验上，测不到闭包与导出本身。
    (root / "AGENTS.md").write_text("# fixture repo\n", encoding="utf-8")
    (root / "system" / "distribution" / "packages.json").write_text(json.dumps({
        "schema_version": 1,
        "packages": {"alpha": {
            "distribution": "client",
            "payload": ["SKILL.md", "dependencies.json"],
            "perm": {"policy": "source"},
            "prune": {"mode": "none"},
            "landings": [{"id": "agents", "path": ".agents/skills", "on_absent": "create"}]}}}),
        encoding="utf-8")
    truth = root / "system" / "skills" / "skill-edit-sync" / "scripts" / "truth_sources.conf"
    truth.parent.mkdir(parents=True)
    truth.write_text("truth alpha system/skills/alpha\n", encoding="utf-8")
    return root


def skill_dir(root: Path, name: str) -> Path:
    return root / "system" / "skills" / name


def expect_error(testcase, root: Path, name: str, code: str):
    """Assert resolve_closure fails closed with the given code; return the error."""
    import contextlib
    import io
    buf = io.StringIO()
    with testcase.assertRaisesRegex(dep_closure.DependencyError, "^" + code) as ctx:
        with contextlib.redirect_stdout(buf):
            dep_closure.resolve_closure(root, root / "system" / "skills" / name)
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
        manifest = json.loads((self.root / "system" / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "ghost", "path": "system/ghost.md", "owner": "system",
             "purpose": "does not exist", "kind": "required"})
        (self.root / "system" / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_MISSING")
        self.assertEqual(ctx.exception.code, "DEP_MISSING")

    def test_missing_dependency_export_writes_nothing(self):
        manifest = json.loads((self.root / "system" / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "ghost", "path": "system/ghost.md", "owner": "system",
             "purpose": "does not exist", "kind": "required"})
        (self.root / "system" / "skills" / "alpha" / "dependencies.json").write_text(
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
            (self.root / "system" / "skills" / name).mkdir()
            (self.root / "system" / "skills" / name / "SKILL.md").write_text("---\n", encoding="utf-8")
        (self.root / "system" / "skills" / "beta" / "anchor.md").write_text("beta anchor", encoding="utf-8")
        (self.root / "system" / "skills" / "gamma" / "anchor.md").write_text("gamma anchor", encoding="utf-8")

        def manifest(name, dep_name):
            doc = {"name": name, "contract_version": 1, "dependencies": [
                {"id": dep_name + ".anchor", "path": f"system/skills/{dep_name}/anchor.md",
                 "owner": dep_name, "purpose": "peer anchor", "kind": "required"}]}
            (self.root / "system" / "skills" / name / "dependencies.json").write_text(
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
        manifest = json.loads((self.root / "system" / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "runtime", "path": "projects/001_x/note.md", "owner": "projects",
             "purpose": "runtime data", "kind": "required"})
        (self.root / "system" / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")

    def test_optional_outside_whitelist_absent_is_not_a_blocker(self):
        # Lexically inside system/skills/ but the file is absent: legal "not
        # installed in this checkout" — recorded, not a blocker.
        manifest = json.loads((self.root / "system" / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "external-skill", "path": "system/skills/not-instelled/SKILL.md", "owner": "not-instelled",
             "purpose": "client-preinstalled", "kind": "optional"})
        (self.root / "system" / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        res = dep_closure.resolve_closure(self.root, skill_dir(self.root, "alpha"))
        self.assertIn("external/system/protocol.md", res["resources"])
        self.assertEqual(res["optional_unresolved"], [
            {"path": "system/skills/not-instelled/SKILL.md", "source": "alpha", "owner": "not-instelled"}])

    def test_optional_outside_whitelist_existing_is_DEP_OUT_OF_BOUNDS(self):
        # An optional entry may relax "file absent" but NEVER the boundary:
        # an existing file under projects/ must fail closed even as optional.
        (self.root / "projects" / "001_x").mkdir(parents=True)
        (self.root / "projects" / "001_x" / "note.md").write_text("runtime data", encoding="utf-8")
        manifest = json.loads((self.root / "system" / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "runtime-opt", "path": "projects/001_x/note.md", "owner": "projects",
             "purpose": "runtime data", "kind": "optional"})
        (self.root / "system" / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")

    def test_optional_outside_whitelist_absent_is_DEP_OUT_OF_BOUNDS(self):
        # Absence does not excuse an out-of-whitelist path: boundary check
        # runs before the existence check, for every kind.
        manifest = json.loads((self.root / "system" / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "runtime-ghost", "path": "projects/001_x/ghost.md", "owner": "projects",
             "purpose": "runtime data", "kind": "optional"})
        (self.root / "system" / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")

    def test_absolute_path_is_DEP_OUT_OF_BOUNDS(self):
        # Absolute paths must be rejected, never rewritten into a
        # plausible repository-relative path (no lstrip disguise).
        manifest = json.loads((self.root / "system" / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "abs", "path": "/etc/hostname", "owner": "system",
             "purpose": "absolute path", "kind": "required"})
        (self.root / "system" / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")

    def test_dotdot_path_is_DEP_OUT_OF_BOUNDS(self):
        manifest = json.loads((self.root / "system" / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "trav", "path": "system/skills/alpha/../../projects/001_x/note.md",
             "owner": "projects", "purpose": "component traversal", "kind": "required"})
        (self.root / "system" / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")

    def test_symlink_pointing_outside_whitelist_is_DEP_OUT_OF_BOUNDS(self):
        (self.root / "projects" / "001_x").mkdir(parents=True)
        (self.root / "projects" / "001_x" / "note.md").write_text("runtime data", encoding="utf-8")
        link = self.root / "system" / "skills" / "alpha" / "note.md"
        link.symlink_to(self.root / "projects" / "001_x" / "note.md")
        manifest = json.loads((self.root / "system" / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "evil-link", "path": "system/skills/alpha/note.md", "owner": "alpha",
             "purpose": "symlink escape", "kind": "required"})
        (self.root / "system" / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")

    def test_dangling_symlink_outside_whitelist_optional_is_DEP_OUT_OF_BOUNDS(self):
        # A DANGLING symlink (lexically inside system/skills/, target absent,
        # resolving outside the whitelist) must not be absorbed as an
        # "optional missing" pass: the boundary is where the path RESOLVES
        # to, not merely where its text points.
        (self.root / "projects" / "001_x").mkdir(parents=True)
        link = self.root / "system" / "skills" / "alpha" / "dangling.md"
        link.symlink_to(self.root / "projects" / "001_x" / "never-created.md")
        self.assertTrue(link.is_symlink() and not link.is_file())
        manifest = json.loads((self.root / "system" / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "dangling-opt", "path": "system/skills/alpha/dangling.md", "owner": "alpha",
             "purpose": "dangling symlink escape", "kind": "optional"})
        (self.root / "system" / "skills" / "alpha" / "dependencies.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        ctx = expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")
        self.assertEqual(ctx.exception.code, "DEP_OUT_OF_BOUNDS")


class TestOwnerRecursionGuard(FixtureBase):
    """Owner-driven recursion must stay inside system/skills/: a declared owner can
    never pull a manifest from projects/ or any other tree (LEAD #59 P1)."""

    def _owner_manifest(self, owner_value: str):
        (self.root / "system" / "owner-note.md").write_text("owned", encoding="utf-8")
        manifest = json.loads((self.root / "system" / "skills" / "alpha" / "dependencies.json").read_text())
        manifest["dependencies"].append(
            {"id": "owner-note", "path": "system/owner-note.md", "owner": owner_value,
             "purpose": "owner guard", "kind": "required"})
        (self.root / "system" / "skills" / "alpha" / "dependencies.json").write_text(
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
            (self.root / "system" / "skills" / name).mkdir()
            (self.root / "system" / "skills" / name / "SKILL.md").write_text("---\n", encoding="utf-8")
            (self.root / "system" / "skills" / name / "dependencies.json").write_text(json.dumps(
                {"name": name, "contract_version": 1, "dependencies": [
                    {"id": "owner-note", "path": "system/owner-note.md", "owner": "beta",
                     "purpose": "beta owns this", "kind": "required"}]}), encoding="utf-8")
        self._owner_manifest("beta")
        res = dep_closure.resolve_closure(self.root, skill_dir(self.root, "alpha"))
        self.assertIn("external/system/owner-note.md", res["resources"])


class TestDuplicateResource(FixtureBase):
    def test_same_file_required_by_two_manifests_is_DEP_DUPLICATE(self):
        for name in ("beta", "gamma"):
            (self.root / "system" / "skills" / name).mkdir()
            (self.root / "system" / "skills" / name / "SKILL.md").write_text("---\n", encoding="utf-8")
        # alpha claims the system file under owner "gamma"; resolving that
        # claim pulls gamma's manifest into the closure, and gamma's own
        # entry claims the same file under owner "system". Two required
        # claims, two different owners => the package cannot say whose copy
        # ships.
        (self.root / "system" / "skills" / "alpha" / "dependencies.json").write_text(json.dumps(
            {"name": "alpha", "contract_version": 1, "dependencies": [
                {"id": "protocol", "path": "system/protocol.md", "owner": "gamma",
                 "purpose": "shared", "kind": "required"}]}), encoding="utf-8")
        for name in ("beta", "gamma"):
            owner = "system"
            (self.root / "system" / "skills" / name / "dependencies.json").write_text(json.dumps(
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
            (self.root / "system" / "skills" / name).mkdir()
            (self.root / "system" / "skills" / name / "SKILL.md").write_text("---\n", encoding="utf-8")
        for name in ("alpha", "beta", "gamma"):
            (self.root / "system" / "skills" / name / "dependencies.json").write_text(json.dumps(
                {"name": name, "contract_version": 1, "dependencies": [
                    {"id": "protocol", "path": "system/protocol.md", "owner": "system",
                     "purpose": "shared", "kind": "required"}]}), encoding="utf-8")
        for name in ("alpha", "beta", "gamma"):
            res = dep_closure.resolve_closure(self.root, skill_dir(self.root, name))
            self.assertIn("external/system/protocol.md", res["resources"])


class TestDestMapping(FixtureBase):
    """`dest`（包内落点）机制与边界反例——#85 阶段 3a。

    正向：声明 dest 后资源落在载荷目录里，包内不再留 external/ 副本；
    不声明 dest 时落点与今天逐字节一致（缺省零回归）。
    反向：绝对路径／``..``／空段／白名单外 → DEP_OUT_OF_BOUNDS；顶掉技能
    自有件 → DEP_COLLIDE；两件同落点、同一源件两个落点 → DEP_DUPLICATE；
    落点穿过包内已有软链 → DEP_OUT_OF_BOUNDS。
    每条反例都要求"导出失败且输出树未被创建、无暂存件残留"（零副作用）。
    """

    def _declare(self, name: str, deps: list[dict]) -> None:
        d = skill_dir(self.root, name)
        (d / "SKILL.md").write_text(f"---\nname: {name}\n---\n", encoding="utf-8")
        (d / "dependencies.json").write_text(
            json.dumps({"name": name, "contract_version": 1, "dependencies": deps}, indent=2),
            encoding="utf-8")

    def _dep(self, did: str, path: str, **kw) -> dict:
        d = {"id": did, "path": path, "owner": "system",
             "purpose": "dest probe", "kind": "required"}
        d.update(kw)
        return d

    def _export_rejected(self, code: str) -> None:
        """反例必须走到"写盘之前"就停手：输出树不存在，也不留暂存件。"""
        expect_error(self, self.root, "alpha", code)
        out = Path(self.tmp.name) / "must-not-exist"
        # export_packages 把闭包失败包成 DistributionError（同一个错误码在文案里），
        # 这里是"经由导出这条路也拦得住"的证据，不是另一种语义。
        with self.assertRaisesRegex(skillctl.DistributionError, code):
            skillctl.export_packages(self.root, out, None, "directory", False, False)
        self.assertFalse(out.exists(), f"反例（{code}）不得创建输出树")
        self.assertEqual(list(Path(self.tmp.name).glob(".gpt-novel-*")), [],
                         f"反例（{code}）失败后不得留下暂存件")

    def test_zero_side_effect_detector_is_not_vacuous(self):
        """#89 陷阱 6 的自证：`assertFalse(out.exists())` 报"零"之前，先证明同一
        条路在合法声明下**会**创建这个目录——否则"没创建"永远为真，反例等于没测。
        """
        self._declare("alpha", [self._dep("p", "system/protocol.md", dest="scripts/protocol.md")])
        out = Path(self.tmp.name) / "must-not-exist"
        self.assertEqual(
            skillctl.export_packages(self.root, out, None, "directory", False, False), 0)
        self.assertTrue((out / "alpha" / "scripts" / "protocol.md").is_file(),
                        "正例没落盘，反例的「零副作用」断言就是空转")

    def test_dest_lands_in_payload_dir_both_formats(self):
        self._declare("alpha", [self._dep("p", "system/protocol.md", dest="scripts/protocol.md")])
        res = dep_closure.resolve_closure(self.root, skill_dir(self.root, "alpha"))
        self.assertEqual(res["resources"]["external/system/protocol.md"]["dest"],
                         "scripts/protocol.md")
        out_zip = Path(self.tmp.name) / "zips"
        out_dir = Path(self.tmp.name) / "dirs"
        self.export_both(out_zip, out_dir)
        self.assertTrue((out_dir / "alpha" / "scripts" / "protocol.md").is_file())
        self.assertFalse((out_dir / "alpha" / "external").exists(),
                         "声明了 dest 就不该再留一份 external/ 副本（静默双源）")
        with zipfile.ZipFile(out_zip / "alpha.zip") as zf:
            names = zf.namelist()
            self.assertIn("alpha/scripts/protocol.md", names)
            self.assertNotIn("alpha/external/system/protocol.md", names)
            zip_blob = zf.read("alpha/scripts/protocol.md")
            man = json.loads(zf.read("alpha/.gpt-novel-deps.json"))
        self.assertEqual(man["resources"][0]["dest"], "scripts/protocol.md")
        self.assertEqual(man["resources"][0]["path"], "external/system/protocol.md")
        # 落点上的字节就是真源的字节（验收矩阵第 4 项：逐文件哈希 == 源哈希），
        # 且两种形态一致。
        landed = (out_dir / "alpha" / "scripts" / "protocol.md").read_bytes()
        self.assertEqual(hashlib.sha256(landed).hexdigest(),
                         man["resources"][0]["sha256"])
        self.assertEqual(landed, (self.root / "system" / "protocol.md").read_bytes())
        self.assertEqual(zip_blob, landed)

    def test_absent_dest_keeps_today_landing(self):
        """不传 dest 时，落点就是原来的 external/<rel>——现有声明零改动。"""
        res = dep_closure.resolve_closure(self.root, skill_dir(self.root, "alpha"))
        self.assertEqual(res["resources"]["external/system/protocol.md"]["dest"],
                         "external/system/protocol.md")
        out_dir = Path(self.tmp.name) / "dirs"
        self.assertEqual(
            skillctl.export_packages(self.root, out_dir, None, "directory", False, False), 0)
        self.assertTrue((out_dir / "alpha" / "external" / "system" / "protocol.md").is_file())

    def test_absolute_dest_is_DEP_OUT_OF_BOUNDS(self):
        self._declare("alpha", [self._dep("p", "system/protocol.md", dest="/tmp/escape.md")])
        self._export_rejected("DEP_OUT_OF_BOUNDS")

    def test_parent_traversal_dest_is_DEP_OUT_OF_BOUNDS(self):
        self._declare("alpha", [self._dep("p", "system/protocol.md", dest="scripts/../escape.md")])
        self._export_rejected("DEP_OUT_OF_BOUNDS")

    def test_non_canonical_dest_segments_are_DEP_OUT_OF_BOUNDS(self):
        for bad in ("scripts//protocol.md", "scripts/./protocol.md", "scripts/sub//x.md"):
            with self.subTest(dest=bad):
                self._declare("alpha", [self._dep("p", "system/protocol.md", dest=bad)])
                self._export_rejected("DEP_OUT_OF_BOUNDS")

    def test_dest_outside_payload_whitelist_is_DEP_OUT_OF_BOUNDS(self):
        # 首段只能是载荷目录（scripts/、templates/）：落到 system/、external/、
        # 包根裸文件上，都会让"一份真源"在包里再长出第二个位置。
        for bad in ("system/protocol.md", "external/protocol.md", "protocol.md",
                    "scripts2/protocol.md"):
            with self.subTest(dest=bad):
                self._declare("alpha", [self._dep("p", "system/protocol.md", dest=bad)])
                self._export_rejected("DEP_OUT_OF_BOUNDS")

    def test_dest_over_own_skill_file_is_DEP_COLLIDE(self):
        (skill_dir(self.root, "alpha") / "scripts").mkdir(parents=True)
        (skill_dir(self.root, "alpha") / "scripts" / "own.py").write_text("own", encoding="utf-8")
        self._declare("alpha", [self._dep("p", "system/protocol.md", dest="scripts/own.py")])
        self._export_rejected("DEP_COLLIDE")

    def test_two_resources_same_dest_is_DEP_DUPLICATE(self):
        (self.root / "system" / "other.md").write_text("other", encoding="utf-8")
        self._declare("alpha", [
            self._dep("p", "system/protocol.md", dest="scripts/x.md"),
            self._dep("o", "system/other.md", dest="scripts/x.md")])
        self._export_rejected("DEP_DUPLICATE")

    def test_same_file_with_conflicting_dests_is_DEP_DUPLICATE(self):
        # 同一个源文件经 owner 递归被两条声明带上、却要求落在不同位置：
        # 包里只能落一次，挑哪一份都是猜 → 按歧义拒绝，不静默保留第一个。
        (skill_dir(self.root, "beta")).mkdir(parents=True, exist_ok=True)
        self._declare("beta", [self._dep("p", "system/protocol.md", owner="system",
                                        dest="scripts/b.md")])
        self._declare("alpha", [self._dep("p", "system/protocol.md", owner="beta",
                                         dest="scripts/a.md")])
        self._export_rejected("DEP_DUPLICATE")

    def test_dest_through_package_symlink_is_DEP_OUT_OF_BOUNDS(self):
        # 包内已有软链时，写下去就不是包里的文件了——这条是"穿过软链逃逸"。
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (skill_dir(self.root, "alpha") / "scripts").symlink_to(outside, target_is_directory=True)
        self._declare("alpha", [self._dep("p", "system/protocol.md", dest="scripts/protocol.md")])
        expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")

    def test_dest_through_in_package_symlink_is_DEP_OUT_OF_BOUNDS(self):
        # 软链指向包内（scripts -> templates）时，resolve 兜底看不出问题（落点仍在
        # 包根里），只有"逐段查软链"这道拦得住。写测试的判据就是这个：去掉软链前缀
        # 检查，本条必须变红（否则等于没测那道检查）。
        root_dir = skill_dir(self.root, "alpha")
        (root_dir / "templates").mkdir(parents=True, exist_ok=True)
        (root_dir / "scripts").symlink_to("templates", target_is_directory=True)
        self._declare("alpha", [self._dep("p", "system/protocol.md", dest="scripts/protocol.md")])
        expect_error(self, self.root, "alpha", "DEP_OUT_OF_BOUNDS")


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
            # 4) Manifest self-audit: every listed resource's sha256 matches the
            #    bytes actually shipped at its landing. `dest` is the effective
            #    in-package path (equals `path` when nothing was declared), so
            #    the audit must follow it — auditing `path` alone would pass on
            #    a package whose resource was rewritten to a declared dest.
            for entry in doc["resources"]:
                blob = (out_dir / skill / entry.get("dest", entry["path"])).read_bytes()
                self.assertEqual(hashlib.sha256(blob).hexdigest(), entry["sha256"],
                                  entry.get("dest", entry["path"]))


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
                skill = self.root / "system" / "skills" / name
                self.assertTrue((skill / "dependencies.json").is_file(),
                                f"{name} has no standardized manifest")
                res = dep_closure.resolve_closure(self.root, skill)
                self.assertTrue(all(r["sha256"] for r in res["resources"].values()),
                                f"{name}: every resource must be hash-audited")

    def test_required_closure_files_exist_in_repo(self):
        if self.root is None:
            self.skipTest("not running inside a gpt-novel checkout")
        for name in self.FIVE:
            res = dep_closure.resolve_closure(self.root, self.root / "system" / "skills" / name)
            for entry in res["resources"].values():
                rel = entry["source_path"]
                with self.subTest(skill=name, resource=rel):
                    self.assertTrue((self.root / rel).is_file(),
                                    f"{name} requires {rel} but it is absent on main")


if __name__ == "__main__":
    unittest.main()
