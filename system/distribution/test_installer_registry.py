#!/usr/bin/env python3
"""安装语义对账表的测试：表必须说真话，违例必须被咬住。

三层（#89 陷阱 6「先证检测器够得着」）：
  1. 现状快照——真实仓库里 18 份薄壳与规格/truth 登记的关键计数被钉住，改了不重登记就红；
  2. 检测器自证——造一份把全部第二套安装语义用上的假薄壳，逐项断言都被点名；
     四件契约逐件缺、truth 行三种坏法、install.exclude 残留、注释里「提到」不算违例；
  3. 闸门咬合——改规格/安装器不重生成登记表时 --check rc=1；
     **重生成也洗不掉违例**（表 9 非空即 rc=1，这是「登记一下就放行」的反例）。

依据＝issue #85 评论 7372357527 的 G1（正向 PAYLOAD 唯一载荷）／G4（摘要按载荷算）／
G5（无 truth 行即拒绝），以及裁定 A「仓库中只能有一套安装语义」。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
REGISTRY = REPO / "system" / "development" / "distribution" / "INSTALLER_REGISTRY.md"
sys.path.insert(0, str(HERE))

import installer_registry as ir  # noqa: E402
import package_spec  # noqa: E402

# 真仓库那份薄壳逐字取自 system/skills/teammate/install.sh（只把包名换成占位符）——
# 夹具因此同时证明「发出去的模板本身过闸」，不必另写一份「想象中的薄壳」。
THIN_SHELL = (REPO / "system" / "skills" / "teammate" / "install.sh").read_text(encoding="utf-8").replace(
    "teammate", "@NAME@")


def thin(name: str) -> str:
    return THIN_SHELL.replace("@NAME@", name)

# 把 12 类第二套语义各用上一处的假安装器（3b-2 之前的常见写法浓缩成一份）。
FAT_SHELL = '''#!/usr/bin/env bash
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="fat"
for DST_ROOT in "$HOME/.agents/skills"; do
  DST="$DST_ROOT/$NAME"; mkdir -p "$DST"
  rm -rf "$DST/scripts"
  ln -s "$SRC/SKILL.md" "$DST/LINK.md"
  cp "$SRC/SKILL.md" "$DST/SKILL.md"
  cp -R "$SRC/scripts" "$DST/scripts"
  chmod +x "$DST/scripts/run.sh"
  [ -f "$SRC/install.exclude" ] && EXCLUDE=$(cat "$SRC/install.exclude")
  PAYLOAD="SKILL.md scripts"
  KEEP=(scripts/local.plist)
  MODES=(0600:SKILL.md)
  truth="$(grep '^truth fat ' "$SRC/../skill-edit-sync/scripts/truth_sources.conf')"
  python3 "$SRC/scripts/check_dependencies.py" --repo-root "$SRC/../.."
  cmp -s "$SRC/SKILL.md" "$DST/SKILL.md" || exit 1
  diff -r "$SRC/scripts" "$DST/scripts" || exit 1
done
'''


def run_main(argv: list[str]) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, "-B", str(HERE / "installer_registry.py"), *argv],
                          capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


class RealRepoSnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = ir.collect(REPO)
        cls.by_name = {e["name"]: e for e in cls.entries}

    def test_1_all_installers_are_registered(self):
        on_disk = sorted(p.parent.name for p in REPO.glob("system/skills/*/install.sh"))
        self.assertEqual([e["name"] for e in self.entries], on_disk,
                         "有安装器没进登记表——新增技能时必须同时登记")
        self.assertEqual(len(self.entries), 18)

    def test_2_every_entry_has_every_dimension(self):
        keys = ("name", "lines", "shell_hash", "shell_gaps", "forbidden", "exclude_residue",
                "spec_error", "distribution", "payload", "deny", "keep", "files", "perm",
                "prune", "landings", "truth", "personal", "runtime")
        for e in self.entries:
            for key in keys:
                self.assertIn(key, e, f"{e.get('name')}: 缺维度 {key}")
            self.assertEqual(e["distribution"], "client", f"{e['name']}: 有安装器的包必须登记为 client")
            self.assertTrue(e["payload"], f"{e['name']}: 正向 PAYLOAD 为空")
            self.assertTrue(e["files"], f"{e['name']}: 载荷展开为空")

    def test_3_shells_carry_no_install_semantics(self):
        """表 1 的三列必须是「齐／无／无」——这正是裁定 A 的机器形态。"""
        self.assertEqual([e["name"] for e in self.entries if e["forbidden"]], [])
        self.assertEqual([e["name"] for e in self.entries if e["shell_gaps"]], [])
        self.assertEqual([e["name"] for e in self.entries if e["exclude_residue"]], [])
        self.assertEqual(len({e["shell_hash"] for e in self.entries}), 1,
                         "18 份薄壳去名后必须逐字同构——有人往里加逻辑就是第二套语义回来了")

    def test_4_spec_counts_are_pinned(self):
        """这些数字就是登记表正文与送审材料的论据；变了必须同时改正文，否则快照先红。"""
        self.assertEqual(sum(1 for e in self.entries
                             if any(l["id"] == "qoder-legacy" for l in e["landings"])), 16)
        self.assertEqual(sum(1 for e in self.entries
                             if any(l["id"] == "raccoon-runtime" for l in e["landings"])), 10)
        self.assertEqual(sum(1 for e in self.entries
                             if any(l["on_absent"] == "skip" for l in e["landings"])), 10)
        policies = {"exec": 7, "modes": 5, "source": 6}
        for policy, count in policies.items():
            self.assertEqual(sum(1 for e in self.entries if e["perm"]["policy"] == policy), count,
                             f"perm.policy={policy} 的包数变了（G2 未裁，改动须先报 LEAD）")
        self.assertEqual(sum(len(e["perm"]["modes"]) for e in self.entries), 15)
        self.assertEqual({e["name"]: len(e["deny"]) for e in self.entries if e["deny"]},
                         {"skill-edit-sync": 2},
                         "deny 只能是被删掉的 install.exclude 的反向差额")
        self.assertEqual(sum(1 for e in self.entries if e["dep_preflight"]["enabled"]), 4)
        self.assertEqual(sum(1 for e in self.entries if e["external_closure"] == "preflight-only"), 4)

    def test_5_every_installer_package_has_a_matching_truth_row(self):
        bad = [e["name"] for e in self.entries if e["truth"] != f"system/skills/{e['name']}"]
        self.assertEqual(bad, [], f"G5：这些包没有指向 system/skills/<name> 的 truth 行 → {bad}")

    def test_6_no_violations_on_the_repository(self):
        self.assertEqual(ir.violations(self.entries), [])

    def test_7_installer_less_packages_are_declared_not_silently_missing(self):
        self.assertEqual(ir.packages_without_installer(REPO), ["person-calibrate"])
        self.assertEqual(ir.raw_distributions(REPO)["person-calibrate"], "none",
                         "person-calibrate 不得借补齐 18 行顺带纳入分发（G1 判词）")

    def test_8_committed_doc_contains_the_facts(self):
        text = REGISTRY.read_text(encoding="utf-8")
        block = ir.read_registry(REGISTRY)
        for name in (e["name"] for e in self.entries):
            self.assertIn(f"| {name} |", block, f"{name} 在生成段里没有行")
        for probe in ("表 1 · 薄壳对账", "表 2 · 载荷集合", "表 7 · 真源登记对账",
                      "表 8 · 带 SKILL.md 但没有安装器的包", "表 9 · 违例清单"):
            self.assertIn(probe, text)
        self.assertIn("**.qoder/skills 未登记**", block,
                      "legacy 落点在 clients.json 里没人登记这件事必须继续可见")
        self.assertIn("| person-calibrate | none |", block)
        self.assertIn("| 违例 |", block)
        self.assertNotIn("| cp 复制 |", block, "真实仓库的违例列里不该出现任何语义名")


class FixtureMixin:
    MARKERS = ("AGENTS.md", "system/distribution/clients.json")

    def make_root(self, tmp: Path) -> Path:
        root = tmp / "repo"
        for rel in self.MARKERS:
            f = root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text('{"schema_version":1,"clients":{"agents-standard":{"kind":"directory","path":"~/.agents/skills"}}}\n'
                         if rel.endswith(".json") else "# marker\n", encoding="utf-8")
        (root / "system" / "skills").mkdir(parents=True, exist_ok=True)
        return root

    def package(self, root: Path, name: str, *, body: str | None = None, files: dict | None = None,
                spec: dict | None = None, truth: str | None = "auto") -> Path:
        d = root / "system" / "skills" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text("---\nname: x\n---\n", encoding="utf-8")
        (d / "install.sh").write_text(thin(name) if body is None else body, encoding="utf-8")
        for rel, content in (files or {}).items():
            f = d / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content, encoding="utf-8")
        pkgs = json.loads(self.spec_path(root).read_text(encoding="utf-8"))["packages"] if self.spec_path(root).exists() else {}
        pkgs[name] = spec if spec is not None else {
            "distribution": "client",
            "payload": ["SKILL.md"] + sorted({k.split("/")[0] for k in (files or {})} - {"SKILL.md"}),
            "landings": [{"id": "agents-standard", "path": ".agents/skills", "on_absent": "create"}],
        }
        self.write_spec(root, pkgs)
        conf = root / package_spec.TRUTH_REL.as_posix()
        conf.parent.mkdir(parents=True, exist_ok=True)
        rows = conf.read_text(encoding="utf-8").splitlines() if conf.exists() else []
        if truth == "auto":
            rows.append(f"truth {name} system/skills/{name}")
        elif truth:
            rows.append(truth)
        conf.write_text("\n".join(rows) + "\n", encoding="utf-8")
        return d

    def spec_path(self, root: Path) -> Path:
        return root / package_spec.SPEC_REL.as_posix()

    def write_spec(self, root: Path, packages: dict) -> None:
        path = self.spec_path(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"schema_version": 1, "packages": packages},
                                   ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


class DetectorSelfProofTests(FixtureMixin, unittest.TestCase):
    """检测器必须先证明它够得着每一项，表里的「无」才读作「真的没有」。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="reg-selfproof-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.make_root(self.tmp)
        self.package(self.root, "fat", body=FAT_SHELL)

    def entry(self, name: str) -> dict:
        return next(e for e in ir.collect(self.root) if e["name"] == name)

    def test_1_every_forbidden_construct_is_named(self):
        missing = sorted(set(ir.FORBIDDEN_SEMANTICS) - set(self.entry("fat")["forbidden"]))
        self.assertEqual(missing, [], f"假薄壳里有、登记表认不出的第二套语义: {missing}")

    def test_2_violations_name_the_fat_shell(self):
        bad = [v for v in ir.violations(ir.collect(self.root)) if v.startswith("fat:")]
        self.assertTrue(any("残留第二套安装语义" in v for v in bad), bad)

    def test_3_clean_thin_shell_is_not_a_violation(self):
        self.package(self.root, "thin", files={"scripts/run.sh": "echo hi\n"})
        e = self.entry("thin")
        self.assertEqual((e["forbidden"], e["shell_gaps"], e["exclude_residue"], e["spec_error"]),
                         ([], [], False, None))
        self.assertEqual(e["files"], ["SKILL.md", "scripts/run.sh"])
        self.assertEqual([v for v in ir.violations(ir.collect(self.root)) if v.startswith("thin:")], [])

    def test_4_mention_in_comments_is_not_a_violation(self):
        """注释里写 cp / chmod / MODES=( / install.exclude 都不算违例——否则「提到过」会被读成「做到了」。"""
        self.package(self.root, "talk", body=thin("talk") +
                     "# 以前这里有 cp、chmod、mkdir、MODES=(0600:SKILL.md)、install.exclude、cmp -s\n")
        e = self.entry("talk")
        self.assertEqual(e["forbidden"], [], "\n".join(f"{k}" for k in ir.FORBIDDEN_SEMANTICS))

    def test_5_each_missing_contract_item_is_named(self):
        lines = thin("gap").splitlines()
        victims = {
            "定位引擎路径": 'CTL="$REPO_ROOT/system/distribution/skillctl.py"',
            "引擎缺失即停": '[ -f "$CTL" ] || {',
            "包名与目录一致": '[ "$(basename "$SRC")" = "$NAME" ] || {',
            "exec 到 sync": 'exec python3.13 "$CTL" sync --skill "$NAME" "$@"',
        }
        for label, needle in victims.items():
            with self.subTest(label):
                name = f"gap-{label}"
                body = "\n".join(ln for ln in lines if ln != needle)
                self.package(self.root, name, body=body)
                self.assertIn(label, self.entry(name)["shell_gaps"])
                self.assertTrue(any(name in v and "不是合格薄壳" in v
                                    for v in ir.violations(ir.collect(self.root))))

    def test_6_name_not_matching_the_directory_is_named(self):
        self.package(self.root, "wrongname",
                     body=thin("other-package"))
        gaps = self.entry("wrongname")["shell_gaps"]
        self.assertTrue(any(g.startswith("NAME 与目录名不符") for g in gaps), gaps)

    def test_7_missing_truth_row_is_a_violation(self):
        self.package(self.root, "notruth", truth=None)
        bad = [v for v in ir.violations(ir.collect(self.root)) if v.startswith("notruth:")]
        self.assertTrue(any("truth 行未登记" in v for v in bad), bad)

    def test_8_truth_row_pointing_elsewhere_is_a_violation(self):
        self.package(self.root, "wrongtruth", truth="truth wrongtruth system/skills/elsewhere")
        bad = [v for v in ir.violations(ir.collect(self.root)) if v.startswith("wrongtruth:")]
        self.assertTrue(any("truth 行指向 system/skills/elsewhere" in v for v in bad), bad)

    def test_9_unregistered_package_is_a_violation(self):
        d = self.package(self.root, "offspec")
        pkgs = json.loads(self.spec_path(self.root).read_text(encoding="utf-8"))["packages"]
        pkgs.pop("offspec")
        self.write_spec(self.root, pkgs)
        bad = [v for v in ir.violations(ir.collect(self.root)) if v.startswith("offspec:")]
        self.assertTrue(any("规格不合格" in v for v in bad), bad)

    def test_10_broken_payload_delta_is_a_violation(self):
        """deny 指向已不在载荷里的文件＝迁移后的差额过期，必须点名而不是静默放过。"""
        self.package(self.root, "stale", files={"scripts/keep.py": "x\n"}, spec={
            "distribution": "client", "payload": ["SKILL.md", "scripts"],
            "deny": ["scripts/gone.py"],
            "landings": [{"id": "agents-standard", "path": ".agents/skills", "on_absent": "create"}]})
        bad = [v for v in ir.violations(ir.collect(self.root)) if v.startswith("stale:")]
        self.assertTrue(any("deny 指向不在载荷内" in v for v in bad), bad)

    def test_11_exclude_residue_is_a_violation(self):
        d = self.package(self.root, "residue", files={"scripts/a.py": "x\n"})
        (d / "install.exclude").write_text("scripts/a.py\n", encoding="utf-8")
        e = self.entry("residue")
        self.assertTrue(e["exclude_residue"])
        self.assertTrue(any("install.exclude" in v for v in ir.violations(ir.collect(self.root))
                            if v.startswith("residue:")))

    def test_12_client_without_installer_is_listed_not_dropped(self):
        (self.root / "system" / "skills" / "noinstaller").mkdir()
        (self.root / "system" / "skills" / "noinstaller" / "SKILL.md").write_text("---\nn: 1\n---\n", encoding="utf-8")
        self.assertEqual(ir.packages_without_installer(self.root), ["noinstaller"])


class RegistryDriftGateTests(FixtureMixin, unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="reg-gate-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.make_root(self.tmp)
        self.package(self.root, "one", files={"scripts/a.py": "x\n"})
        self.doc = self.root / "REGISTRY.md"
        self.doc.write_text("# 登记表\n\n" + ir.BEGIN + "\n\n" + ir.END + "\n", encoding="utf-8")
        self.args = ["--root", str(self.root), "--registry", str(self.doc)]

    def test_1_write_then_check_is_clean(self):
        rc, out = run_main(["--write", *self.args])
        self.assertEqual(rc, 0, out)
        rc, out = run_main(["--check", *self.args])
        self.assertEqual(rc, 0, out)

    def test_2_spec_change_without_rewriting_the_doc_fails(self):
        run_main(["--write", *self.args])
        pkgs = json.loads(self.spec_path(self.root).read_text(encoding="utf-8"))["packages"]
        pkgs["one"]["payload"].append("CHANGELOG.md")
        (self.root / "system" / "skills" / "one" / "CHANGELOG.md").write_text("# log\n", encoding="utf-8")
        self.write_spec(self.root, pkgs)
        rc, out = run_main(["--check", *self.args])
        self.assertEqual(rc, 1, f"规格加了载荷项而登记表没重生成，闸门必须红：\n{out}")
        self.assertIn("--write", out)

    def test_3_new_installer_appears_after_regen(self):
        run_main(["--write", *self.args])
        self.package(self.root, "two")
        rc, out = run_main(["--check", *self.args])
        self.assertEqual(rc, 1, out)
        rc, out = run_main(["--write", *self.args])
        self.assertEqual(rc, 0, out)
        self.assertIn("| two |", self.doc.read_text(encoding="utf-8"))
        rc, out = run_main(["--check", *self.args])
        self.assertEqual(rc, 0, out)

    def test_4_regen_does_not_wash_out_a_violation(self):
        """违例独立于生成段是否新鲜：重生成把违例写进表 9，--check 仍然 rc=1。"""
        run_main(["--write", *self.args])
        (self.root / "system" / "skills" / "one" / "install.sh").write_text(
            thin("one") + 'cp "$SRC/SKILL.md" /tmp/x\n', encoding="utf-8")
        rc, out = run_main(["--check", *self.args])
        self.assertEqual(rc, 1, f"薄壳里加了 cp，--check 必须红：\n{out}")
        self.assertIn("残留第二套安装语义", out)
        rc, out = run_main(["--write", *self.args])
        self.assertEqual(rc, 0, out)
        self.assertIn("cp 复制", self.doc.read_text(encoding="utf-8"))
        rc, out = run_main(["--check", *self.args])
        self.assertEqual(rc, 1, f"重生成后仍须红（登记不等于放行）：\n{out}")

    def test_5_registry_survives_a_root_without_the_spec_file(self):
        shutil.rmtree(self.root / "system" / "distribution")
        self.make_root(self.root)
        rc, out = run_main(["--json", "--root", str(self.root)])
        self.assertEqual(rc, 0, out)
        data = json.loads(out)
        self.assertEqual([e["name"] for e in data["installers"]], ["one"])
        self.assertTrue(data["violations"], "没有规格就该报违例，不能报「无」")

    def test_6_markdown_and_json_agree_on_the_counts(self):
        rc, out = run_main(["--json", "--root", str(self.root)])
        self.assertEqual(rc, 0, out)
        entry = json.loads(out)["installers"][0]
        self.assertEqual(len(entry["files"]), 2)
        self.assertIn("| one | client | SKILL.md scripts | 2 | — |",
                      run_main(["--markdown", "--root", str(self.root)])[1])


class CommittedDocIsCurrentTests(unittest.TestCase):
    def test_check_passes_on_the_repository(self):
        rc, out = run_main(["--check"])
        self.assertEqual(rc, 0, out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
