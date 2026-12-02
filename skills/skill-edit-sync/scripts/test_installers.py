#!/usr/bin/env python3
"""技能安装器的隔离测试：dev-collab、chatgpt-github-connect、chatgpt-web-composer-inject、skill-edit-sync，
以及 2026-11-29 从安装位收进仓库的四个在用技能（web-committee、web-llm-probe、coder、opencode-worker）。

LEAD 2026-11-28 审 PR #65 的裁定（#51 评论 7225618937）：
- 三个协作技能必须有正式安装器，目标只限 .agents 与 .qoder，不新增 Local Agent 运行时位；
- dev-collab 安装位里的个人配置 scripts/scheduler/com.jack.nue-wake-watchdog.plist 必须保留，
  安装器清旧件时不得删除；
- skill-edit-sync 的安装器加 Local Agent 运行时位：运行时根存在则同步并逐文件核验，不存在则跳过、不新建。

每个安装器都验四条：成功路径（载荷逐字节一致、旧件清掉）、拒绝路径（零副作用）、
只写声明的目标、拷贝悄悄漏件必须被安装器自己的比对抓到。

隔离：假 HOME + 真实 install.sh，不碰真实安装位。
"""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent.parent  # <repo>/skills
AGENTS = ".agents/skills"
QODER = ".qoder/skills"
RACCOON = "Library/Application Support/office-raccoon/agent/skills"
PERSONAL = "scripts/scheduler/com.jack.nue-wake-watchdog.plist"
# LEAD 2026-11-28 运行时终验（#51 评论 7226130289）：安装器／校验器的测试件依赖仓库布局，不是运行时功能——
# 仓库与 CI 保留，不下发。逐个写明，不按 test_*.py 一刀切。
LEAD_NAMED_NOT_INSTALLED = {
    "skill-edit-sync": ["scripts/test_check_skill_copies.py", "scripts/test_installers.py"],
}


def declared_excludes(skill_dir):
    """安装器声明的「不下发」清单：技能根下 install.exclude，每行一个相对路径。"""
    f = skill_dir / "install.exclude"
    if not f.exists():
        return []
    return [ln.strip() for ln in f.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("#")]


def declared_modes(skill_dir):
    """安装器里登记的权限表 MODES（四位八进制:相对路径）→ {相对路径: mode 整数}。
    git 只保存可执行位，不保存 0600 与 0644 的区别；干净 checkout 后靠这张表还原（LEAD 审 PR #75）。"""
    line = next(ln for ln in (skill_dir / "install.sh").read_text(encoding="utf-8").splitlines() if ln.startswith("MODES=("))
    body = line[len("MODES=("):].split(")")[0].split()
    return {entry.split(":", 1)[1]: int(entry.split(":", 1)[0], 8) for entry in body}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def is_cache(rel):
    return "__pycache__" in rel or ".pytest_cache" in rel or rel.endswith(".pyc") or rel.endswith(".DS_Store")


def payload(skill_dir):
    """安装器应下发的载荷：技能目录下除 install.sh 与运行期缓存外的全部文件 → 内容。"""
    out = {}
    for f in sorted(skill_dir.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(skill_dir).as_posix()
        if rel not in ("install.sh", "install.exclude") and not is_cache(rel):
            out[rel] = f.read_bytes()
    return out


def manifest(root):
    """目录下全部文件的 相对路径 → SHA-256（拒绝路径用它证明「一个字节都没动」）。"""
    return {f.relative_to(root).as_posix(): sha(f.read_bytes())
            for f in sorted(root.rglob("*")) if f.is_file()}


class InstallerTestsBase:
    """通用用例；混入具体安装器的测试类（自身不是 TestCase，不被单独收集）。"""
    SKILL = None            # 技能目录名
    RUNTIME_TARGET = False  # 安装器是否声明 Local Agent 运行时位

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix=f"inst-{self.SKILL}-")).resolve()
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        self.src = SKILLS / self.SKILL
        self.install = self.src / "install.sh"

    @property
    def roots(self):
        return (AGENTS, QODER, RACCOON) if self.RUNTIME_TARGET else (AGENTS, QODER)

    def stale_positions(self, roots, extra=None):
        """预置陈旧安装位：旧 SKILL.md、各载荷目录里各一个不该留的旧件；extra＝额外预置的文件。"""
        top_dirs = sorted({k.split("/")[0] for k in payload(self.src) if "/" in k})
        for r in roots:
            d = self.home / r / self.SKILL
            files = {"SKILL.md": b"STALE\n", "scripts/stale_extra.sh": b"echo stale\n"}
            for t in top_dirs:
                files[f"{t}/stale_extra.txt"] = b"stale\n"
            for rel, text in {**files, **(extra or {})}.items():
                f = d / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)

    def run_installer(self, install_sh=None, fake_bin=None, drop=None, env_extra=None):
        env = dict(os.environ, HOME=str(self.home))
        if fake_bin is not None:
            env["PATH"] = f"{fake_bin}{os.pathsep}{env.get('PATH', '')}"
            if drop is not None:
                env["FAKE_CP_DROP"] = drop
        env.update(env_extra or {})
        p = subprocess.run(["bash", str(install_sh or self.install)], env=env,
                           capture_output=True, text=True, errors="replace", timeout=180)
        out = p.stdout + p.stderr
        if "\ufffd" in out or "unbound variable" in out or "command not found" in out:
            raise AssertionError("安装器输出含 shell 级报错或乱码：\n" + out)
        if "command not found" in out:
            raise AssertionError("安装器输出含 shell 级报错：\n" + out)
        return p.returncode, out

    def assert_position_has_payload(self, root):
        d = self.home / root / self.SKILL
        kept = set(getattr(self, "KEPT", ()))
        not_installed = set(declared_excludes(self.src))
        got = {k: v for k, v in manifest(d).items() if not is_cache(k) and k not in kept}
        want = {k: sha(v) for k, v in payload(self.src).items() if k not in kept and k not in not_installed}
        self.assertEqual(got, want, f"{root}: 安装位载荷与真源不一致")

    def test_1_syncs_declared_positions_and_clears_stale_files(self):
        self.stale_positions(self.roots)
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.count("ok  synced →"), len(self.roots), out)
        for r in self.roots:
            self.assert_position_has_payload(r)
            self.assertFalse((self.home / r / self.SKILL / "scripts/stale_extra.sh").exists(), f"{r}: 旧件未被清掉")

    def test_2_refusal_leaves_every_position_untouched(self):
        """真源缺 frontmatter：必须拒绝，且拒绝路径零副作用（坏真源放在 HOME 之外）。"""
        self.stale_positions(self.roots)
        before = manifest(self.home)
        bad_root = Path(tempfile.mkdtemp(prefix="inst-bad-")).resolve()
        self.addCleanup(shutil.rmtree, bad_root, ignore_errors=True)
        bad = bad_root / self.SKILL
        shutil.copytree(self.src, bad, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        (bad / "SKILL.md").write_text("no frontmatter here\n", encoding="utf-8")
        rc, out = self.run_installer(bad / "install.sh")
        self.assertNotEqual(rc, 0, out)
        self.assertIn("FAIL 真源缺 frontmatter", out)
        self.assertIn("未触碰任何安装位", out)
        self.assertNotIn("ok  synced →", out)
        self.assertEqual(manifest(self.home), before, "拒绝路径动了安装位")

    def test_3_writes_only_declared_targets(self):
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        found = sorted(p.relative_to(self.home).as_posix()
                       for p in self.home.rglob(self.SKILL) if p.is_dir())
        self.assertEqual(found, sorted(f"{r}/{self.SKILL}" for r in (AGENTS, QODER)))
        self.assertEqual(sorted(p.name for p in self.home.iterdir() if p.is_dir()), [".agents", ".qoder"])

    def test_4_post_copy_drift_is_detected(self):
        """拷贝悄悄漏件（假 cp 删掉复制结果里的一个载荷文件）：安装器自己的比对必须抓到并失败，不得报 ok。"""
        victim = next(k for k in payload(self.src) if k.startswith("scripts/"))
        fake_bin = self.home / "fake-bin"
        fake_bin.mkdir()
        (fake_bin / "cp").write_text(
            "#!/bin/bash\n"
            '/bin/cp "$@"\n'
            'last="${@: -1}"\n'
            'find "$last" -type f -name "$FAKE_CP_DROP" -delete 2>/dev/null\n'
            "exit 0\n", encoding="utf-8")
        (fake_bin / "cp").chmod(0o755)
        rc, out = self.run_installer(fake_bin=fake_bin, drop=Path(victim).name)
        self.assertNotEqual(rc, 0, out)
        self.assertIn("FAIL 漂移 →", out)
        self.assertNotIn("ok  synced →", out)


    def source_copy(self, mutate=None):
        """把真源整份拷到 HOME 之外（可改），用于各种「坏真源」场景；返回副本目录。"""
        root = Path(tempfile.mkdtemp(prefix=f"src-{self.SKILL}-")).resolve()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / "skills").mkdir()
        d = root / "skills" / self.SKILL     # 多一层：让 ../../ 这类越界条目落在 root 之内，可以放哨兵文件
        shutil.copytree(self.src, d, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        if mutate:
            mutate(d)
        return d

    MISSING_ITEM = None        # 删掉后应被预检拒绝的载荷目录
    MISSING_MSG = None         # 对应的拒绝提示

    def test_5_missing_payload_item_is_refused_before_any_position_is_touched(self):
        """真源缺一个载荷目录：在动任何安装位之前拒绝，并给出人能读的提示（不是 shell 报错）。"""
        self.stale_positions(self.roots)
        before = manifest(self.home)
        src = self.source_copy(lambda d: shutil.rmtree(d / self.MISSING_ITEM))
        rc, out = self.run_installer(src / "install.sh")
        self.assertNotEqual(rc, 0, out)
        self.assertIn(self.MISSING_MSG, out)
        self.assertIn("未触碰任何安装位", out)
        self.assertNotIn("unbound variable", out)
        self.assertEqual(manifest(self.home), before)


class RuntimeTargetTests:
    """声明了 Local Agent 运行时位的安装器：根不存在就跳过、不新建。"""

    def test_r1_absent_runtime_root_is_skipped_not_created(self):
        self.stale_positions((AGENTS, QODER))
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        self.assertIn(f"skip (absent) → {self.home / RACCOON}", out)
        self.assertFalse((self.home / "Library").exists(), "运行时根不存在时不得替应用新建内部目录")
        self.assertEqual(out.count("ok  synced →"), 2, out)
        for r in (AGENTS, QODER):
            self.assert_position_has_payload(r)


class KeepFileTests:
    """安装器登记了必须保留的安装位个人配置。"""

    KEPT = (PERSONAL,)

    def test_k1_registered_personal_file_survives_cleanup(self):
        self.stale_positions(self.roots, extra={PERSONAL: "PERSONAL-SENTINEL\n",
                                                "scripts/scheduler/stale_extra.sh": "echo stale\n"})
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for r in self.roots:
            d = self.home / r / self.SKILL
            self.assertEqual((d / PERSONAL).read_text(encoding="utf-8"), "PERSONAL-SENTINEL\n", f"{r}: 个人配置被动了")
            self.assertFalse((d / "scripts/scheduler/stale_extra.sh").exists(), f"{r}: 同目录的旧件应照常清掉")
            self.assert_position_has_payload(r)
        self.assertNotIn(f"清旧件 → {PERSONAL}", out)


class NotInstalledTests:
    """安装器用 install.exclude 逐个声明不下发的开发件。"""

    def test_n1_declared_dev_files_stay_in_repo_and_leave_the_install_positions(self):
        expected = LEAD_NAMED_NOT_INSTALLED[self.SKILL]
        declared = declared_excludes(self.src)
        self.assertEqual(declared, expected, "install.exclude 必须恰好是 LEAD 点名的那几份，不多不少")
        for rel in declared:
            self.assertTrue((self.src / rel).is_file(), f"仓库原件不见了：{rel}")
        self.stale_positions(self.roots)
        for root in self.roots:                     # 预置「已装过的测试件」
            for rel in declared:
                f = self.home / root / self.SKILL / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("STALE COPY\n", encoding="utf-8")
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for root in self.roots:
            for rel in declared:
                self.assertFalse((self.home / root / self.SKILL / rel).exists(), f"{root}: {rel} 被下发到了安装位")
            self.assertTrue((self.home / root / self.SKILL / "scripts/check_skill_copies.sh").is_file(),
                            f"{root}: 运行时载荷照常下发")
        for rel in declared:
            self.assertTrue((self.src / rel).is_file(), "安装器不得动仓库原件")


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

    def test_n2_exclusion_matches_the_full_path_not_the_file_name(self):
        """清单只豁免它写明的那个路径：别处的同名文件照常比对——被拷坏就报漂移（LEAD 审 PR #66 的最小复现）。"""
        nested = "scripts/sub/test_installers.py"
        self.stale_positions(self.roots)
        src = self.source_copy(lambda d: (d / nested).parent.mkdir(parents=True) or (d / nested).write_text("nested\n"))
        rc, out = self.run_installer(src / "install.sh")
        self.assertEqual(rc, 0, out)
        pos = self.home / AGENTS / self.SKILL
        self.assertEqual((pos / nested).read_text(), "nested\n")
        for rel in declared_excludes(self.src):
            self.assertFalse((pos / rel).exists())
        shutil.rmtree(self.home)
        self.home.mkdir()
        self.stale_positions(self.roots)
        rc, out = self.run_installer(src / "install.sh",
                                     fake_bin=self.corrupting_cp("*/sub/test_installers.py"),
                                     env_extra={"FAKE_CP_CORRUPT": "*/sub/test_installers.py"})
        self.assertNotEqual(rc, 0, out)
        self.assertIn(f"FAIL 漂移 → {self.home / AGENTS / self.SKILL / nested}", out)
        self.assertNotIn("ok  synced →", out)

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

    def test_n4_leftover_declared_file_is_never_reported_as_synced(self):
        """删了不等于删掉了：声明不下发的文件因故仍留在安装位时，安装器必须在「删后确认」这一步明确失败，不得报 ok synced。"""
        rel = declared_excludes(self.src)[0]
        variants = {
            "普通文件": lambda f: f.write_text("STALE COPY\n"),
            "目录": lambda f: f.mkdir(),
            "悬空软链": lambda f: os.symlink("nowhere", f),
        }
        for label, plant in variants.items():
            with self.subTest(label):
                shutil.rmtree(self.home, ignore_errors=True)
                self.home.mkdir()
                self.stale_positions(self.roots)
                target = self.home / AGENTS / self.SKILL / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                plant(target)
                stash = self.home / "stash"
                rc, out = self.run_installer(fake_bin=self.undeletable_rm(Path(rel).name),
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

    def test_n3_bad_exclude_entries_are_refused_before_any_position_is_touched(self):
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
            ("scripts/link.py", "不是普通文件", lambda d: os.symlink("truth_sources.conf", d / "scripts/link.py")),
            ("scripts/nope.py", "文件不存在", None),
            ("   ", "空路径", None),
            ("SKILL-extra.md", "不在载荷目录内", add_file("SKILL-extra.md")),
            ("scripts/./truth_sources.conf", "非规范路径", None),   # 文件存在、是普通文件，但写法不规范
            ("scripts//truth_sources.conf", "非规范路径", None),
            ("scripts/linkdir/victim.py", "路径经过软链目录", parent_symlink),
        ]
        legit = LEAD_NAMED_NOT_INSTALLED[self.SKILL]
        for entry, why, mutate in cases:
            with self.subTest(entry=entry):
                shutil.rmtree(self.home, ignore_errors=True)
                self.home.mkdir()
                self.stale_positions(self.roots)
                before = manifest(self.home)

                def both(d, mutate=mutate, entry=entry):
                    if mutate:
                        mutate(d)
                    (d / "install.exclude").write_text("# 注释\n" + "".join(x + "\n" for x in legit) + entry + "\n",
                                                       encoding="utf-8")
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


class SymlinkEntryTests:
    """本机 ~/.qoder/skills/skill-edit-sync 是指向 .agents 那份的软链：安装器只能换载荷，不能动软链。"""

    def test_s1_symlinked_entry_stays_a_symlink_and_is_aligned(self):
        (self.home / AGENTS / self.SKILL).mkdir(parents=True)
        (self.home / QODER).mkdir(parents=True)
        link = self.home / QODER / self.SKILL
        os.symlink(f"../../{AGENTS}/{self.SKILL}", link)
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        self.assertTrue(link.is_symlink(), "软链被替换成了实体目录")
        self.assertEqual(os.readlink(link), f"../../{AGENTS}/{self.SKILL}")
        self.assert_position_has_payload(AGENTS)


class DevCollabInstallerTests(KeepFileTests, InstallerTestsBase, unittest.TestCase):
    SKILL = "dev-collab"
    MISSING_ITEM = "references"
    MISSING_MSG = "FAIL 真源缺 references"


class GithubConnectInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "chatgpt-github-connect"
    MISSING_ITEM = "scripts"
    MISSING_MSG = "FAIL 真源缺 scripts"


class ComposerInjectInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "chatgpt-web-composer-inject"
    MISSING_ITEM = "scripts"
    MISSING_MSG = "FAIL 真源缺 scripts"


class SkillEditSyncInstallerTests(NotInstalledTests, SymlinkEntryTests, RuntimeTargetTests, InstallerTestsBase, unittest.TestCase):
    SKILL = "skill-edit-sync"
    RUNTIME_TARGET = True
    MISSING_ITEM = "scripts"
    MISSING_MSG = "FAIL 真源缺校验器或登记表"     # 它的预检先查校验器与登记表，提示语与通用项不同


# ---- 2026-11-29 从安装位收进仓库的四个在用技能 ----
# 作者裁定「只要仓库有用就都进来」，LEAD 预审 #51 评论 7242316413。安装器与上面三个同款，两点不同：
# cp -p 保留可执行位（不给别的文件加 x）、保留项按整相对路径逐文件 cmp。入库内容＝安装位现状逐字节，
# 所以部署前后安装位不该有任何变化；技能根下不在 PAYLOAD 里的条目（运行产物目录、符号链接）安装器不碰。
class BroughtInInstallerTests(InstallerTestsBase):
    """四个收进仓库的技能共用的用例。"""

    def stale_positions(self, roots, extra=None):
        """预置陈旧安装位：旧 SKILL.md、各载荷顶层目录里各一个不该留的旧件（没有 scripts 目录的技能不预置 scripts/）。"""
        top_dirs = sorted({k.split("/")[0] for k in payload(self.src) if "/" in k})
        for r in roots:
            d = self.home / r / self.SKILL
            files = {"SKILL.md": b"STALE\n"}
            for t in top_dirs:
                files[f"{t}/stale_extra.txt"] = b"stale\n"
                if t == "scripts":
                    files["scripts/stale_extra.sh"] = b"echo stale\n"
            for rel, text in {**files, **(extra or {})}.items():
                f = d / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)

    def test_4_post_copy_drift_is_detected(self):
        """拷贝悄悄漏件：安装器自己的比对必须抓到并失败，不得报 ok。没有 scripts/ 目录的技能拿第一份载荷文件当受害者。"""
        keys = sorted(payload(self.src))
        victim = next((k for k in keys if k.startswith("scripts/")), keys[0])
        fake_bin = self.home / "fake-bin"
        fake_bin.mkdir()
        (fake_bin / "cp").write_text(
            "#!/bin/bash\n"
            '/bin/cp "$@"\n'
            'last="${@: -1}"\n'
            'find "$last" -type f -name "$FAKE_CP_DROP" -delete 2>/dev/null\n'
            "exit 0\n", encoding="utf-8")
        (fake_bin / "cp").chmod(0o755)
        rc, out = self.run_installer(fake_bin=fake_bin, drop=Path(victim).name)
        self.assertNotEqual(rc, 0, out)
        self.assertIn("FAIL", out)
        self.assertNotIn("ok  synced →", out)
        # 漏掉的文件在复制后第一步（设置权限）就抓到；万一走到了比对，也由逐文件 cmp 抓到。两种都算，但必须点名那个文件
        self.assertRegex(out, r"FAIL (设置权限失败|漂移) →")
        self.assertIn(str(self.home / AGENTS / self.SKILL / victim), out)

    def test_5_missing_payload_item_is_refused_before_any_position_is_touched(self):
        """真源缺一个载荷条目（目录或文件）：在动任何安装位之前拒绝，并给出人能读的提示（不是 shell 报错）。"""
        self.stale_positions(self.roots)
        before = manifest(self.home)
        def drop(d):
            p = d / self.MISSING_ITEM
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        src = self.source_copy(drop)
        rc, out = self.run_installer(src / "install.sh")
        self.assertNotEqual(rc, 0, out)
        self.assertIn(self.MISSING_MSG, out)
        self.assertIn("未触碰任何安装位", out)
        self.assertNotIn("unbound variable", out)
        self.assertEqual(manifest(self.home), before)

    def test_b1_permission_bits_match_the_declared_table_at_both_positions(self):
        """安装位上每个载荷文件的完整权限（不只可执行位）＝安装器里登记的 MODES；表恰好覆盖全部载荷文件。"""
        want = declared_modes(self.src)
        self.assertEqual(sorted(want), sorted(payload(self.src)), "权限表必须恰好覆盖全部载荷文件")
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for r in self.roots:
            for rel, mode in want.items():
                got = stat.S_IMODE(os.stat(self.home / r / self.SKILL / rel).st_mode)
                self.assertEqual(got, mode, f"{r}: {rel} 的权限应为 {mode:04o}，实得 {got:04o}")

    def test_b6_modes_survive_a_clean_checkout(self):
        """git 只保存可执行位：模拟干净 checkout（非可执行文件一律 0644）后安装，0600 也必须按表还原。
        用 source_copy 当真源，所以真源在仓库工作区里的权限无关紧要。"""
        want = declared_modes(self.src)
        def flatten(d):
            for f in d.rglob("*"):
                if f.is_file() and f.name != "install.sh":
                    f.chmod(0o644)
        src = self.source_copy(flatten)
        self.assertEqual(stat.S_IMODE(os.stat(src / "SKILL.md").st_mode), 0o644, "夹具失效：真源没被摊平成 0644")
        rc, out = self.run_installer(src / "install.sh")
        self.assertEqual(rc, 0, out)
        for r in self.roots:
            for rel, mode in want.items():
                got = stat.S_IMODE(os.stat(self.home / r / self.SKILL / rel).st_mode)
                self.assertEqual(got, mode, f"{r}: {rel} 的权限应为 {mode:04o}，实得 {got:04o}")

    def test_b7_declared_mode_not_restored_is_detected(self):
        """chmod 没把权限设成表里的值（假 chmod 对某个文件设成了别的权限）：安装器必须报 FAIL，不得报 ok。"""
        want = declared_modes(self.src)
        rel = next(iter(sorted(want)))
        wrong = "0644" if want[rel] != 0o644 else "0600"      # 一个与表不一致、又不牵涉可执行位的权限
        fake_bin = self.home / "fake-bin"
        fake_bin.mkdir()
        (fake_bin / "chmod").write_text(
            "#!/bin/bash\n"
            # case 模式里的通配符不能加引号（加了就按字面量匹配）：路径模式写成 */<文件名>
            'for a in "$@"; do case "$a" in */' + rel + '|' + rel + ') /bin/chmod ' + wrong + ' "$a"; exit 0 ;; esac; done\n'
            '/bin/chmod "$@"\n', encoding="utf-8")
        (fake_bin / "chmod").chmod(0o755)
        def flatten(d):
            for f in d.rglob("*"):
                if f.is_file() and f.name != "install.sh":
                    f.chmod(0o644)
        src = self.source_copy(flatten)
        rc, out = self.run_installer(src / "install.sh", fake_bin=fake_bin)
        self.assertNotEqual(rc, 0, out)
        self.assertIn("FAIL 权限不一致 →", out)
        self.assertIn(f"/{rel}（应为 {want[rel]:04o}）", out)
        self.assertNotIn("ok  synced →", out)

    def test_b8_mode_table_must_match_the_payload_exactly(self):
        """权限表少一个文件、多一个条目、条目格式坏：都在动任何安装位之前拒绝。"""
        def rewrite(d, table):
            f = d / "install.sh"
            lines = f.read_text(encoding="utf-8").split("\n")
            hit = [i for i, ln in enumerate(lines) if ln.startswith("MODES=(")]
            assert len(hit) == 1
            lines[hit[0]] = "MODES=(" + table + ")   # 改坏的权限表"
            f.write_text("\n".join(lines), encoding="utf-8")
        want = declared_modes(self.src)
        full = " ".join(f"{m:04o}:{p}" for p, m in sorted(want.items()))
        dropped = " ".join(f"{m:04o}:{p}" for p, m in sorted(want.items())[1:])
        extra = full + " 0644:nowhere.md"
        self.stale_positions(self.roots)
        before = manifest(self.home)
        for label, table in (("少一个文件", dropped), ("多一个条目", extra), ("条目格式坏", "644:SKILL.md")):
            with self.subTest(label):
                src = self.source_copy(lambda d, table=table: rewrite(d, table))
                rc, out = self.run_installer(src / "install.sh")
                self.assertNotEqual(rc, 0, out)
                self.assertIn("未触碰任何安装位", out)
                self.assertNotIn("ok  synced →", out)
                self.assertEqual(manifest(self.home), before, "拒绝路径动了安装位")
                if label == "条目格式坏":
                    self.assertIn("FAIL 权限表条目不合法 → 644:SKILL.md", out)
                else:
                    self.assertIn("FAIL 权限表（MODES）与载荷文件不对应", out)

    def test_b2_both_positions_are_identical(self):
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        def strip(root):
            return {k: v for k, v in manifest(root).items() if not is_cache(k)}
        self.assertEqual(strip(self.home / AGENTS / self.SKILL), strip(self.home / QODER / self.SKILL))

    def test_b3_extra_executable_bit_is_detected(self):
        """拷贝后多出可执行位（假 cp 给复制结果加 x、假 chmod 不改回）：安装器必须报 FAIL，不得报 ok。"""
        fake_bin = self.home / "fake-bin"
        fake_bin.mkdir()
        (fake_bin / "cp").write_text(
            "#!/bin/bash\n"
            '/bin/cp "$@"\n'
            'last="${@: -1}"\n'
            'if [ -f "$last" ]; then /bin/chmod +x "$last" 2>/dev/null; fi\n'   # 用真 chmod：PATH 上那个是被换成空操作的假 chmod
            "exit 0\n", encoding="utf-8")
        (fake_bin / "cp").chmod(0o755)
        (fake_bin / "chmod").write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
        (fake_bin / "chmod").chmod(0o755)
        rc, out = self.run_installer(fake_bin=fake_bin)
        self.assertNotEqual(rc, 0, out)
        self.assertIn("FAIL 权限不一致 →", out)
        self.assertNotIn("ok  synced →", out)

    def rewrite_keep(self, d, entry):
        f = d / "install.sh"
        lines = f.read_text(encoding="utf-8").split("\n")
        hit = [i for i, ln in enumerate(lines) if ln.startswith("KEEP=(")]
        assert len(hit) == 1, hit
        lines[hit[0]] = f"KEEP=({entry})   # 改坏的保留项"
        f.write_text("\n".join(lines), encoding="utf-8")

    def test_b5_keep_entry_with_bad_path_is_refused_before_any_position_is_touched(self):
        """保留项写成了越界路径：在动任何安装位之前拒绝（保留项只用来「不删」，但坏条目不能被默默接受）。"""
        self.stale_positions(self.roots)
        before = manifest(self.home)
        for bad in ("../escape.bak", "/abs/path.bak", "a/../../b.bak"):
            with self.subTest(entry=bad):
                src = self.source_copy(lambda d, bad=bad: self.rewrite_keep(d, bad))
                rc, out = self.run_installer(src / "install.sh")
                self.assertNotEqual(rc, 0, out)
                self.assertIn(f"FAIL KEEP 条目不合法 → {bad}", out)
                self.assertIn("未触碰任何安装位", out)
                self.assertNotIn("ok  synced →", out)
                self.assertEqual(manifest(self.home), before, "拒绝路径动了安装位")


class WebCommitteeInstallerTests(BroughtInInstallerTests, unittest.TestCase):
    SKILL = "web-committee"
    MISSING_ITEM = "scripts"
    MISSING_MSG = "FAIL 真源缺 scripts"
    # 安装位上留着的编辑备份：不是载荷、不入库，但清旧件时不得删（truth_sources.conf 与迁移记录里有同样的清单）
    KEPT = ("scripts/cdp_compat.py.bak_pre_sync", "scripts/web_committee.py.bak_prose_20261001",
            "scripts/web_committee.py.bak-grokpaywall-20260912-071230")

    def test_b4_kept_files_runtime_dir_and_symlink_are_untouched(self):
        """安装位上的 .bak 备份、runs/ 运行产物、chrome_profile 符号链接都不是载荷：清旧件时不删、比对时不计、安装后原样还在。"""
        extra = {k: "KEEP-SENTINEL\n" for k in self.KEPT}
        extra["runs/web_seeds/keep.json"] = "RUNTIME-SENTINEL\n"
        self.stale_positions(self.roots, extra=extra)
        for r in self.roots:
            os.symlink("/Users/jack/.chrome-profiles/web-committee", self.home / r / self.SKILL / "chrome_profile")
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for r in self.roots:
            d = self.home / r / self.SKILL
            for k in self.KEPT:
                self.assertEqual((d / k).read_text(encoding="utf-8"), "KEEP-SENTINEL\n", f"{r}: {k} 被动了")
            self.assertEqual((d / "runs/web_seeds/keep.json").read_text(encoding="utf-8"), "RUNTIME-SENTINEL\n", f"{r}: runs/ 被动了")
            self.assertTrue((d / "chrome_profile").is_symlink(), f"{r}: 符号链接被替换或删除")
            self.assertEqual(os.readlink(d / "chrome_profile"), "/Users/jack/.chrome-profiles/web-committee")
            self.assertFalse((d / "scripts/stale_extra.sh").exists(), f"{r}: 同目录的旧件应照常清掉")
        self.assertNotIn("清旧件 → runs", out)
        self.assertNotIn("清旧件 → chrome_profile", out)
        for k in self.KEPT:
            self.assertNotIn(f"清旧件 → {k}", out)


class WebLlmProbeInstallerTests(BroughtInInstallerTests, unittest.TestCase):
    SKILL = "web-llm-probe"
    MISSING_ITEM = "CHANGELOG.md"
    MISSING_MSG = "FAIL 真源缺 CHANGELOG.md"


class CoderInstallerTests(BroughtInInstallerTests, unittest.TestCase):
    SKILL = "coder"
    MISSING_ITEM = "agent"
    MISSING_MSG = "FAIL 真源缺 agent"


class OpencodeWorkerInstallerTests(BroughtInInstallerTests, unittest.TestCase):
    SKILL = "opencode-worker"
    MISSING_ITEM = "SKILL.md"                 # 它只有 SKILL.md 这一份载荷：删掉后先被 frontmatter 预检拦下
    MISSING_MSG = "FAIL 真源缺 frontmatter"


class BroughtInModeTableTests(unittest.TestCase):
    """权限表（install.sh 的 MODES）与迁移清单（development/distribution/skill-migrations/…manifest.json）必须一致：
    清单记的是安装位原有的权限，是权限表的出处。表里写错一个值，上面按表核对的用例是看不出来的。"""

    MANIFEST = SKILLS.parent / "development/distribution/skill-migrations/used-skills-2026-11-29.manifest.json"
    SKILLS_4 = ("web-committee", "web-llm-probe", "coder", "opencode-worker")

    def test_b9_mode_tables_equal_the_modes_recorded_in_the_migration_manifest(self):
        manifest = json.loads(self.MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(sorted(manifest["skills"]), sorted(self.SKILLS_4))
        for skill in self.SKILLS_4:
            recorded = {f["path"]: int(f["mode"], 8) for f in manifest["skills"][skill]["files"]}
            with self.subTest(skill=skill):
                self.assertEqual(declared_modes(SKILLS / skill), recorded)
        # 实测过的事实原样留着：两份 SKILL.md 在安装位上是 0600，其余都是 0644；没有任何文件带执行位
        restrictive = {(skill, f["path"]) for skill, fs in manifest["skills"].items() for f in fs["files"] if f["mode"] == "0600"}
        self.assertEqual(restrictive, {("web-llm-probe", "SKILL.md"), ("opencode-worker", "SKILL.md")})
        self.assertFalse([f for fs in manifest["skills"].values() for f in fs["files"] if int(f["mode"], 8) & 0o111])


if __name__ == "__main__":
    unittest.main(verbosity=2)
