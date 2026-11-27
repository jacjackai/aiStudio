#!/usr/bin/env python3
"""novel-chapter-collab/install.sh 的安装器测试。

LEAD 2026-11-28 裁定（#51 评论 7224944905 三·2）：把 Local Agent 运行时目录作为明确安装目标纳入安装器，
并补安装器测试。四条判据：

- 成功路径：三处声明目标逐件与真源一致；安装位里陈旧的 scripts/、templates/ 被整体替换，不是叠加；
- 运行时根不存在：跳过、不新建（不替应用造内部目录）；.agents / .qoder 根不存在则照旧新建；
- 拒绝路径：真源不合格 → 非零退出，且假 HOME 里任何文件一个字节都不动（零副作用）；
- 范围：只写声明的目标，不在 HOME 里生出别的技能目录。

隔离：假 HOME + 真实 install.sh，不碰真实安装位。
"""
import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent                      # 真源目录（含 install.sh）
INSTALL = SKILL / "install.sh"
NAME = SKILL.name
AGENTS = ".agents/skills"
QODER = ".qoder/skills"
RACCOON = "Library/Application Support/office-raccoon/agent/skills"
ROOTS = (AGENTS, QODER, RACCOON)
# LEAD 2026-11-28 运行时终验（#51 评论 7226130289）：安装器测试依赖仓库布局，不是运行时功能——仓库与 CI 保留，不下发。
# 只排除逐个写明的文件，不按 test_*.py 一刀切。
NOT_INSTALLED = ["scripts/test_install.py"]


def declared_excludes(skill_dir):
    """安装器声明的「不下发」清单：技能根下 install.exclude，每行一个相对路径。"""
    f = skill_dir / "install.exclude"
    if not f.exists():
        return []
    return [ln.strip() for ln in f.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("#")]


def manifest(root):
    """目录下全部文件的 相对路径 → SHA-256（拒绝路径用它证明「一个字节都没动」）。"""
    out = {}
    for f in sorted(root.rglob("*")):
        if f.is_file():
            out[f.relative_to(root).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def payload(skill_dir):
    """安装器应当下发的载荷：SKILL.md + scripts/ + templates/，剔除运行期缓存。"""
    out = {"SKILL.md": (skill_dir / "SKILL.md").read_bytes()}
    for sub in ("scripts", "templates"):
        base = skill_dir / sub
        if base.is_dir():
            for f in sorted(base.rglob("*")):
                rel = f.relative_to(skill_dir).as_posix()
                if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc" and rel not in NOT_INSTALLED:
                    out[rel] = f.read_bytes()
    return out


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="cc-install-")).resolve()
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        self.ran = 0

    def stale_positions(self, roots=ROOTS):
        """预置陈旧安装位：旧 SKILL.md、旧 scripts/nudge.sh、不该留的旧件。"""
        for r in roots:
            d = self.home / r / NAME
            for rel in ("SKILL.md", "scripts/nudge.sh", "scripts/old_extra.sh", "templates/old.md"):
                f = d / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("STALE\n", encoding="utf-8")

    def run_installer(self, install_sh=INSTALL, path_prepend=None, env_extra=None):
        env = dict(os.environ, HOME=str(self.home))
        if path_prepend is not None:
            env["PATH"] = f"{path_prepend}{os.pathsep}{env.get('PATH', '')}"
        env.update(env_extra or {})
        p = subprocess.run(["bash", str(install_sh)], env=env,
                           capture_output=True, text=True, errors="replace", timeout=120)
        out = p.stdout + p.stderr
        if "\ufffd" in out or "unbound variable" in out or "command not found" in out:
            raise AssertionError("安装器输出含 shell 级报错或乱码：\n" + out)
        return p.returncode, out

    def assert_position_has_payload(self, root):
        d = self.home / root / NAME
        got = {k: v for k, v in manifest(d).items()
               if "__pycache__" not in k and not k.endswith(".pyc")}
        want = {k: hashlib.sha256(v).hexdigest() for k, v in payload(SKILL).items()}
        self.assertEqual(got, want, f"{root}: 安装位载荷与真源不一致")

    def test_1_syncs_all_declared_positions_and_replaces_stale_files(self):
        self.stale_positions()
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for root in ROOTS:
            self.assert_position_has_payload(root)
            self.assertFalse((self.home / root / NAME / "scripts/old_extra.sh").exists(),
                             f"{root}: 旧件未被清掉")
            self.assertFalse((self.home / root / NAME / "templates/old.md").exists(),
                             f"{root}: 旧模板未被清掉")
            self.assertIn(f"ok  synced → {self.home / root / NAME}", out)
        self.assertEqual(out.count("ok  synced →"), 3, out)
        self.assertTrue((self.home / RACCOON / NAME / "scripts/nudge.sh").is_file())
        self.assertTrue((self.home / RACCOON / NAME / "scripts/wait_reply.sh").is_file())

    def test_2_absent_runtime_root_is_skipped_not_created(self):
        self.stale_positions((AGENTS, QODER))
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        self.assertIn(f"skip (absent) → {self.home / RACCOON}", out)
        self.assertFalse((self.home / "Library").exists(), "运行时根不存在时不得替应用新建内部目录")
        self.assertEqual(out.count("ok  synced →"), 2, out)
        for root in (AGENTS, QODER):
            self.assert_position_has_payload(root)

    def test_3_agents_and_qoder_roots_are_created_when_absent(self):
        """全新 HOME：.agents / .qoder 照旧新建；运行时根不存在仍是跳过。"""
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for root in (AGENTS, QODER):
            self.assert_position_has_payload(root)
        self.assertIn(f"skip (absent) → {self.home / RACCOON}", out)
        self.assertFalse((self.home / "Library").exists())

    def test_4_refusal_leaves_every_position_untouched(self):
        """真源缺 frontmatter：必须拒绝，且拒绝路径零副作用（坏真源放在 HOME 之外，HOME 的快照才是干净的对照）。"""
        self.stale_positions()
        before = manifest(self.home)
        bad_root = Path(tempfile.mkdtemp(prefix="cc-bad-")).resolve()
        self.addCleanup(shutil.rmtree, bad_root, ignore_errors=True)
        bad = bad_root / NAME
        shutil.copytree(SKILL, bad, ignore=shutil.ignore_patterns("__pycache__"))
        (bad / "SKILL.md").write_text("no frontmatter here\n", encoding="utf-8")
        rc, out = self.run_installer(bad / "install.sh")
        self.assertNotEqual(rc, 0, out)
        self.assertIn("FAIL 真源缺 frontmatter", out)
        self.assertIn("未触碰任何安装位", out)
        self.assertNotIn("ok  synced →", out)
        self.assertEqual(manifest(self.home), before, "拒绝路径动了安装位")

    def test_5_writes_only_declared_targets(self):
        (self.home / RACCOON).mkdir(parents=True)
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        found = sorted(p.relative_to(self.home).as_posix()
                       for p in self.home.rglob(NAME) if p.is_dir())
        self.assertEqual(found, sorted(f"{r}/{NAME}" for r in ROOTS))
        self.assertEqual(sorted(p.name for p in self.home.iterdir() if p.is_dir()),
                         [".agents", ".qoder", "Library"])


    def run_with_leaky_cp(self, drop_pattern):
        """假 cp：照常复制，再把复制结果里匹配 drop_pattern 的文件删掉——模拟「拷贝悄悄漏件」。"""
        fake_bin = self.home / "fake-bin"
        fake_bin.mkdir()
        (fake_bin / "cp").write_text(
            "#!/bin/bash\n"
            '/bin/cp "$@"\n'
            'last="${@: -1}"\n'
            'find "$last" -type f -name "$FAKE_CP_DROP" -delete 2>/dev/null\n'
            "exit 0\n", encoding="utf-8")
        (fake_bin / "cp").chmod(0o755)
        env = dict(os.environ, HOME=str(self.home), FAKE_CP_DROP=drop_pattern)
        env["PATH"] = f"{fake_bin}{os.pathsep}{env.get('PATH', '')}"
        p = subprocess.run(["bash", str(INSTALL)], env=env,
                           capture_output=True, text=True, timeout=120)
        return p.returncode, p.stdout + p.stderr

    def test_6_post_copy_drift_is_detected(self):
        """拷贝悄悄漏件：安装器自己的逐件比对必须抓到并失败，不得报 ok。scripts/ 与 templates/ 各验一次。"""
        for drop, item in (("nudge.sh", "/scripts"), ("dispatch-sheet.md", "/templates")):
            with self.subTest(drop=drop):
                shutil.rmtree(self.home, ignore_errors=True)
                self.home.mkdir()
                self.stale_positions()
                rc, out = self.run_with_leaky_cp(drop)
                self.assertNotEqual(rc, 0, out)
                self.assertIn(f"FAIL 漂移 → {self.home / AGENTS / NAME}{item}", out)
                self.assertNotIn("ok  synced →", out)


    def test_7_declared_dev_files_stay_in_repo_and_leave_the_install_positions(self):
        """install.exclude 逐个写明的开发件：仓库原件仍在、安装位没有（已装的旧副本被安装器清掉）；同目录其他测试件照常下发。"""
        self.assertEqual(declared_excludes(SKILL), list(NOT_INSTALLED))
        for rel in NOT_INSTALLED:
            self.assertTrue((SKILL / rel).is_file(), f"仓库原件不见了：{rel}")
            self.assertTrue(rel.startswith("scripts/test_"), "这份清单只用来登记安装器测试件")
        self.stale_positions()                      # 预置的旧件里带上「已装过的测试件」
        for root in ROOTS:
            f = self.home / root / NAME / NOT_INSTALLED[0]
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("STALE COPY\n", encoding="utf-8")
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for root in ROOTS:
            d = self.home / root / NAME
            self.assertFalse((d / NOT_INSTALLED[0]).exists(), f"{root}: 测试件被下发到了安装位")
            self.assertTrue((d / "scripts/test_dispatch_checks.py").is_file(), f"{root}: 其余自检工具应照常下发")
        self.assertTrue((SKILL / NOT_INSTALLED[0]).is_file(), "安装器不得动仓库原件")


    def source_copy(self, mutate=None):
        """把真源整份拷到 HOME 之外（可改），用于各种「坏真源」场景；返回副本目录。"""
        root = Path(tempfile.mkdtemp(prefix="cc-src-")).resolve()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / "skills").mkdir()
        d = root / "skills" / NAME          # 多一层：让 ../../ 这类越界条目落在 root 之内，可以放哨兵文件
        shutil.copytree(SKILL, d, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        if mutate:
            mutate(d)
        return d

    def corrupting_cp(self, path_pattern):
        """假 cp：照常复制，然后把复制结果里匹配 path_pattern 的文件内容改坏——模拟「别处的同名文件被拷坏」。"""
        fake_bin = self.home / "fake-bin"
        fake_bin.mkdir()
        (fake_bin / "cp").write_text(
            "#!/bin/bash\n"
            '/bin/cp "$@"\n'
            'last="${@: -1}"\n'
            'if [ -d "$last" ]; then\n'
            '  find "$last" -type f -path "$FAKE_CP_CORRUPT" -exec sh -c \'printf CORRUPTED > "$1"\' _ {} \\; 2>/dev/null\n'
            "fi\n"
            "exit 0\n", encoding="utf-8")
        (fake_bin / "cp").chmod(0o755)
        return fake_bin

    def test_8_exclusion_matches_the_full_path_not_the_file_name(self):
        """清单只豁免它写明的那个路径：别处的同名文件照常比对——被拷坏就报漂移（LEAD 审 PR #66 的最小复现）。"""
        nested = "scripts/sub/test_install.py"
        self.stale_positions()
        src = self.source_copy(lambda d: (d / nested).parent.mkdir(parents=True) or (d / nested).write_text("nested\n"))
        # 正常拷贝：嵌套的同名文件被下发且逐字节一致，清单指定的那个不进安装位
        rc, out = self.run_installer(src / "install.sh")
        self.assertEqual(rc, 0, out)
        pos = self.home / AGENTS / NAME
        self.assertEqual((pos / nested).read_text(), "nested\n")
        self.assertFalse((pos / NOT_INSTALLED[0]).exists())
        # 嵌套的同名文件被拷坏：必须报漂移，且指的是那个嵌套文件
        shutil.rmtree(self.home)
        self.home.mkdir()
        self.stale_positions()
        rc, out = self.run_installer(src / "install.sh", path_prepend=self.corrupting_cp("*/sub/test_install.py"),
                                     env_extra={"FAKE_CP_CORRUPT": "*/sub/test_install.py"})
        self.assertNotEqual(rc, 0, out)
        self.assertIn(f"FAIL 漂移 → {self.home / AGENTS / NAME / nested}", out)
        self.assertNotIn("ok  synced →", out)

    def test_9_bad_exclude_entries_are_refused_before_any_position_is_touched(self):
        """install.exclude 逐项校验：越界、绝对路径、非普通文件、不存在、空白、不在载荷目录内——一律在动安装位之前拒绝。"""
        def add_file(rel, text="x\n"):
            def m(d):
                f = d / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(text)
            return m
        def outside_sentinel(d):      # ../../outside.txt 自技能目录解析＝root/outside.txt：哨兵必须放在条目真正指向的位置
            (d.parent.parent / "outside.txt").write_text("OUTSIDE-SENTINEL\n")

        def parent_symlink(d):         # scripts/linkdir 是指向技能目录之外的软链目录，里面的文件本身是普通文件
            victim = d.parent.parent / "outside_dir" / "victim.py"
            victim.parent.mkdir(parents=True)
            victim.write_text("OUTSIDE-VICTIM\n")
            os.symlink(victim.parent, d / "scripts/linkdir")

        cases = [
            ("../../outside.txt", "含 .. 路径段", outside_sentinel),
            ("/etc/hosts", "绝对路径", None),
            ("scripts", "不是普通文件", None),
            ("scripts/link.py", "不是普通文件",
             lambda d: os.symlink("nudge.sh", d / "scripts/link.py")),
            ("scripts/nope.py", "文件不存在", None),
            ("   ", "空路径", None),
            ("SKILL-extra.md", "不在载荷目录内", add_file("SKILL-extra.md")),
            ("scripts/./nudge.sh", "非规范路径", None),       # 文件存在、是普通文件，但写法不规范
            ("scripts//nudge.sh", "非规范路径", None),
            ("scripts/linkdir/victim.py", "路径经过软链目录", parent_symlink),
        ]
        for entry, why, mutate in cases:
            with self.subTest(entry=entry):
                shutil.rmtree(self.home, ignore_errors=True)
                self.home.mkdir()
                self.stale_positions()
                before = manifest(self.home)

                def both(d, mutate=mutate, entry=entry):
                    if mutate:
                        mutate(d)
                    (d / "install.exclude").write_text(
                        "# 注释\n" + NOT_INSTALLED[0] + "\n" + entry + "\n", encoding="utf-8")
                src = self.source_copy(both)
                rc, out = self.run_installer(src / "install.sh")
                self.assertNotEqual(rc, 0, out)
                self.assertIn(f"FAIL install.exclude 不合法（{why}）：{entry}", out)
                self.assertIn("未触碰任何安装位", out)
                self.assertNotIn("ok  synced →", out)
                self.assertEqual(manifest(self.home), before, f"{entry!r}: 拒绝路径动了安装位")
                if entry == "../../outside.txt":
                    self.assertEqual((src.parent.parent / "outside.txt").read_text(), "OUTSIDE-SENTINEL\n",
                                     "越界条目真正指向的哨兵文件被动了")
                if entry == "scripts/linkdir/victim.py":
                    self.assertEqual((src.parent.parent / "outside_dir" / "victim.py").read_text(), "OUTSIDE-VICTIM\n",
                                     "软链目录指向的外部文件被动了")

    def undeletable_rm(self, keep):
        """假 rm：模拟「声明不下发的那个文件删不掉」——对它的直接删除一律失败；对所在目录的递归删除照常执行，
        但删完把残留物原样放回（普通文件、目录、悬空软链都这样）。结果＝安装器每一步都顺利，唯独它留下来。"""
        fake_bin = self.home / "fake-bin"
        fake_bin.mkdir()
        (fake_bin / "rm").write_text(
            "#!/bin/bash\n"
            'KEEP="${FAKE_RM_KEEP:?}"; STASH="${FAKE_RM_STASH:?}"\n'
            'for a in "$@"; do case "$a" in *"$KEEP") echo "rm: fake EPERM: $a" >&2; exit 1 ;; esac; done\n'
            "moved=0\n"
            'for a in "$@"; do\n'
            '  case "$a" in */) a="${a%/}" ;; esac\n'
            '  [ -d "$a" ] || continue\n'
            '  found="$(find "$a" -name "$KEEP" \\( -type f -o -type d -o -type l \\) 2>/dev/null | head -1)"\n'
            '  if [ -n "$found" ]; then mkdir -p "$STASH"; mv "$found" "$STASH/keep"; parent="$found"; moved=1; fi\n'
            "done\n"
            '/bin/rm "$@"; rc=$?\n'
            'if [ $moved -eq 1 ]; then mkdir -p "$(dirname "$parent")"; mv "$STASH/keep" "$parent"; fi\n'
            "exit $rc\n", encoding="utf-8")
        (fake_bin / "rm").chmod(0o755)
        return fake_bin

    def test_11_leftover_declared_file_is_never_reported_as_synced(self):
        """删了不等于删掉了：声明不下发的文件因故仍留在安装位时，安装器必须在「删后确认」这一步明确失败，不得报 ok synced。"""
        rel = NOT_INSTALLED[0]
        variants = {
            "普通文件": lambda f: f.write_text("STALE COPY\n"),
            "目录": lambda f: f.mkdir(),
            "悬空软链": lambda f: os.symlink("nowhere", f),
        }
        for label, plant in variants.items():
            with self.subTest(label):
                shutil.rmtree(self.home, ignore_errors=True)
                self.home.mkdir()
                self.stale_positions()
                target = self.home / AGENTS / NAME / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                plant(target)
                stash = self.home / "stash"        # 放在 HOME 里：断言「ok 那一行没出现」时不受它干扰
                rc, out = self.run_installer(path_prepend=self.undeletable_rm(Path(rel).name),
                                             env_extra={"FAKE_RM_KEEP": Path(rel).name, "FAKE_RM_STASH": str(stash)})
                self.assertNotEqual(rc, 0, out)
                self.assertNotIn("ok  synced →", out, f"{label}：安装位留着声明不下发的文件却报了成功")
                if label == "普通文件":
                    # 普通文件会被随后的拷贝覆盖、再由删除那一步处理——「删后确认」正是为它设的
                    self.assertIn(f"FAIL 声明不下发的文件删不掉、仍在安装位 → {target}", out)
                    self.assertTrue(target.exists(), "夹具失效：残留文件没有留到删除那一步")
                else:
                    # 目录或悬空软链占着同一个路径时，安装器更早就失败了（拷贝那一步写不进去）——同样不会报成功
                    self.assertIn("FAIL", out)

    def test_10_missing_payload_item_is_refused_before_any_position_is_touched(self):
        self.stale_positions()
        before = manifest(self.home)
        src = self.source_copy(lambda d: shutil.rmtree(d / "templates"))
        rc, out = self.run_installer(src / "install.sh")
        self.assertNotEqual(rc, 0, out)
        self.assertIn("FAIL 真源缺 templates", out)
        self.assertIn("未触碰任何安装位", out)
        self.assertEqual(manifest(self.home), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
