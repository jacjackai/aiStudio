#!/usr/bin/env python3
"""技能安装器的隔离测试（#85 阶段 3b-2 之后：被测对象＝薄壳 ＋ 统一引擎）。

薄壳化以后这份测试换了两个坐标，都写在下面，别把它当成「原来的测试变松了」：

1. **期望集合的来源**：3b-1 从 `install.sh` 的 `PAYLOAD=`／`MODES=(`／`install.exclude` 里
   读出安装器自己的说法，再拿它当对照——那是在给四套语义各出一张卷子。现在载荷集合、权限、
   清旧件范围、保留件、落点只有 `system/distribution/packages.json` 一处，
   期望集合按规格算（`fake_repo.payload_of`／`modes_of`／`landing_paths`）。
2. **故障注入的手段**：3b-1 的安装器会 exec `cp`／`chmod`／`rm`，所以能在 PATH 上放假命令注入。
   薄壳不再外调任何工具，`shutil.copy2`／`os.chmod` 都发生在 skillctl 进程内，PATH 造假够不着；
   本文件改在同一个进程里拦同一批调用点（`fake_repo.engine_patch`），注入的故障与原来等价：
   漏件／字节被改坏／权限设成了别的值。

被验的仍是那四条判据（LEAD 2026-11-28 审 PR #65 裁定，#51 评论 7225618937）：
成功路径逐件一致、拒绝路径零副作用、只写声明的目标、拷贝悄悄出事必须被自己的复验抓到。
外加 3b-2 新带来的三条：G5 无 truth 行即拒绝、G4 摘要按实际载荷、G6 保留件不判漂移。

隔离：假 HOME ＋ 假仓库副本（`fake_repo.build`），不碰真实安装位，也不改仓库真源。
覆盖：18 份薄壳逐包跑同一套通用用例，漏包由 `SpecCoversEveryInstallerTests` 拦住。
薄壳「一件安装语义都不带」由 `system/distribution/installer_registry.py` 的违例闸负责，本文件不重复。
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parents[1]                     # <repo>/system/skills
REPO = SKILLS.parents[1]
sys.path.insert(0, str(REPO / "system" / "distribution"))
import fake_repo as kit                       # noqa: E402
import package_spec                           # noqa: E402

AGENTS = ".agents/skills"
QODER = ".qoder/skills"
RACCOON = "Library/Application Support/office-raccoon/agent/skills"
# LEAD 2026-11-28 运行时终验（#51 评论 7226130289）：安装器／校验器的测试件依赖仓库布局，
# 不是运行时功能——仓库与 CI 保留，不下发。逐个写明，不按 test_*.py 一刀切。
# 3b-2 起这份名单住在规格里（deny），本文件只核对它没有漂移。
LEAD_NAMED_NOT_INSTALLED = {
    "skill-edit-sync": ["scripts/test_check_skill_copies.py", "scripts/test_installers.py"],
    "novel-chapter-collab": [],
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_cache(rel: str) -> bool:
    return ("__pycache__" in rel or ".pytest_cache" in rel
            or rel.endswith((".pyc", ".pyo", ".DS_Store")))


class InstallerTestsBase:
    """每个被测包跑同一套用例；期望值全部来自该包在 packages.json 里的那份登记。"""
    SKILL = None
    MISSING_ITEM = None          # 覆盖「删哪一项」的用例；None＝自动取第一个非 SKILL.md 的载荷项

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix=f"inst-{self.SKILL}-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = kit.build(self.tmp / "repo", self.SKILL)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.src = self.repo / "system" / "skills" / self.SKILL
        self.entry = kit.entry_of(self.repo, self.SKILL)
        self.rels = kit.payload_of(self.repo, self.SKILL)
        self.modes = kit.modes_of(self.repo, self.SKILL)
        self.landings = kit.landing_paths(self.repo, self.SKILL)
        rows = kit.registry_rows(self.repo, self.SKILL)
        self.personal = list(rows["personal"])
        self.runtime_dirs = list(rows["runtime"])
        self._mut = 0
        # 落点全是 skip 的包（gpt-web-handoff 三处都是 skip，3b-1 现状）在假 HOME 里一个根都没有，
        # 「同步并逐件核验」这一半就无从落地。按席上的现实预建第一处根——skip 的语义是
        # 「根不在就别替应用造」，根在的时候它和 create 走的是同一条写入路径，正是要测的那一段。
        self.prebuilt = []
        if not self._declared_create_roots:
            self.prebuilt = self._declared_skip_roots[:1]
        self.plant_roots(self.home)

    def plant_roots(self, home: Path) -> Path:
        """按本轮口径把该预建的落点根摆好（假 HOME 新建或清空后都要重走这一步）。"""
        home.mkdir(parents=True, exist_ok=True)
        for rel in self.prebuilt:
            (home / rel).mkdir(parents=True, exist_ok=True)
        return home

    # ---- 规格算出来的读数 ----

    @property
    def _declared_create_roots(self):
        return [p for _id, p, absent in self.landings if absent == "create"]

    @property
    def _declared_skip_roots(self):
        return [p for _id, p, absent in self.landings if absent == "skip"]

    @property
    def sync_roots(self):
        """本轮必然写入的落点：create 的根 ＋ 预建好根的 skip 落点。"""
        return self._declared_create_roots + self.prebuilt

    @property
    def skip_roots(self):
        """假 HOME 里根仍不存在的 skip 落点：本轮必须跳过，且不得被造出来。"""
        return [p for p in self._declared_skip_roots if p not in self.prebuilt]

    @property
    def seats(self):
        return [self.home / p / self.SKILL for p in self.sync_roots]

    def top_dirs(self):
        return sorted({PurePosixPath(r).parts[0] for r in self.rels if "/" in r})

    def clearable_tops(self):
        """本轮清旧件真能带走的顶层目录——三种 prune 口径各自范围不同。

        陈旧件只能种在这些目录里：种在清旧件范围之外，sync 报「安装位多出未登记文件」
        正是 G4 要的行为（test_13 专门测它），不该算清旧件用例的失败。
        """
        mode = self.entry["prune"]["mode"]
        if mode == "stale":
            tops = self.top_dirs()
        elif mode == "items":
            tops = package_spec.prune_targets(self.entry, self.rels)
        else:
            tops = []
        return sorted(t for t in tops if (self.src / t).is_dir())

    def is_retained(self, rel: str) -> bool:
        if rel in set(self.entry["keep"]) or rel in set(self.personal):
            return True
        return any(rel == d or rel.startswith(d + "/") for d in self.runtime_dirs)

    # ---- 动作 ----

    def stale_positions(self, roots=None, extra=None):
        """预置陈旧安装位：旧 SKILL.md ＋ 每个可清旧的顶层目录里一个不该留的旧件。"""
        tops = self.clearable_tops()
        planted = {f"{top}/stale_extra.txt": b"stale\n" for top in tops}
        if "scripts" in tops:
            planted["scripts/stale_extra.sh"] = b"echo stale\n"
        planted.setdefault("SKILL.md", b"STALE\n")
        planted.update(extra or {})
        for root in (roots if roots is not None else self.sync_roots):
            d = self.home / root / self.SKILL
            for rel, data in planted.items():
                f = d / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return planted

    def run_installer(self, repo=None, extra=None, env_extra=None):
        root = repo or self.repo
        return kit.run_shell(kit.install_script(root, self.SKILL), self.home,
                             extra=extra, env_extra=env_extra)

    def run_skillctl(self, command, repo=None, extra=None):
        """跑引擎的只读孪生（check）——同一套语义，不引入第二条判定路径。"""
        root = repo or self.repo
        proc = subprocess.run(
            [sys.executable, "-B", str(root / "system" / "distribution" / "skillctl.py"),
             command, "--skill", self.SKILL, "--home", str(self.home), *(extra or [])],
            capture_output=True, text=True, timeout=300)
        return proc.returncode, proc.stdout + proc.stderr

    def mutate(self, mutate_spec=None, mutate_files=None) -> Path:
        """造一份改过的仓库副本（规格或真源被动过手脚）；仓库真源本身不受影响。"""
        self._mut += 1
        repo = kit.build(self.tmp / f"mut-{self._mut}", self.SKILL)
        if mutate_spec:
            entry = kit.spec_entry(repo, self.SKILL)
            mutate_spec(entry)
            kit.write_spec(repo, self.SKILL, entry)
        if mutate_files:
            mutate_files(repo / "system" / "skills" / self.SKILL)
        return repo

    # ---- 断言 ----

    def assert_seat_matches_spec(self, seat):
        """安装位＝声明的载荷集合逐字节一致；保留件之外不多一件。"""
        self.assertTrue(seat.is_dir(), f"安装位没建出来 → {seat}")
        got = {k: v for k, v in kit.manifest(seat).items() if not is_cache(k) and not self.is_retained(k)}
        want = {rel: sha((self.src / rel).read_bytes()) for rel in self.rels}
        self.assertEqual(got, want, f"{seat}: 安装位与声明的载荷集合不一致")

    def assert_mode(self, seat, rel, mode):
        got = stat.S_IMODE(os.stat(seat / rel).st_mode)
        self.assertEqual(got, mode, f"{seat}/{rel}: 权限应为 {mode:04o}，实得 {got:04o}")

    def assert_not_reported_synced(self, out, seat=None):
        """一轮里有失败项就不算成功：整体必须报 ERROR，被点名的那个落点不得出现 ok synced。"""
        self.assertIn("同步未通过", out)
        if seat is not None:
            self.assertNotIn(f"ok  synced → {seat}", out, f"{seat}: 有问题的落点报了成功")

    # ================= 通用用例 =================

    def test_1_syncs_declared_positions_and_clears_stale_files(self):
        self.stale_positions()
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.count("ok  synced →"), len(self.sync_roots), out)
        for seat in self.seats:
            self.assert_seat_matches_spec(seat)
            self.assertNotEqual((seat / "SKILL.md").read_bytes(), b"STALE\n", f"{seat}: 旧 SKILL.md 没被换掉")
            for top in self.clearable_tops():
                self.assertFalse((seat / f"{top}/stale_extra.txt").exists(),
                                 f"{seat}: {top}/ 里的旧件未被清掉")

    def test_2_second_run_is_idempotent(self):
        """同一份真源连装两次，安装位不该有一个字节的变化——席上可重复执行是前提。"""
        self.stale_positions()
        self.assertEqual(self.run_installer()[0], 0)
        after_first = {str(s): kit.manifest(s) for s in self.seats}
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        self.assertEqual({str(s): kit.manifest(s) for s in self.seats}, after_first,
                         "第二次同步改变了安装位——清旧件或写入不是幂等的")
        rc, out = self.run_skillctl("check")
        self.assertEqual(rc, 0, out)

    def test_3_refusal_leaves_every_position_untouched(self):
        """真源缺 frontmatter：必须拒绝，且拒绝路径零副作用（坏真源在 HOME 之外）。"""
        self.stale_positions()
        before = kit.manifest(self.home)
        repo = self.mutate(mutate_files=lambda d: (d / "SKILL.md").write_text("no frontmatter here\n"))
        rc, out = self.run_installer(repo)
        self.assertNotEqual(rc, 0, out)
        self.assertIn("FAIL 真源缺 frontmatter", out)
        self.assertIn("未触碰任何安装位", out)
        self.assertNotIn("ok  synced →", out)
        self.assertEqual(kit.manifest(self.home), before, "拒绝路径动了安装位")

    def test_4_writes_only_declared_targets(self):
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        found = sorted(p.relative_to(self.home).as_posix()
                       for p in self.home.rglob(self.SKILL) if p.is_dir())
        self.assertEqual(found, sorted(f"{p}/{self.SKILL}" for p in self.sync_roots),
                         "写到了规格没声明的落点")

    def test_5_skip_landing_is_skipped_not_created(self):
        """on_absent=skip 且根不存在：跳过并说明，绝不替应用新建内部目录（G3 现状口径）。"""
        if not self.skip_roots:
            self.skipTest("该包本轮没有「根不存在」的 skip 落点可对照")
        self.stale_positions()
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for rel in self.skip_roots:
            self.assertIn(f"skip (absent) → {self.home / rel}", out)
            self.assertFalse((self.home / rel).exists(), f"{rel}: 落点根不存在时不得被造出来")
        self.assertEqual(out.count("ok  synced →"), len(self.sync_roots), out)

    def test_6_dry_run_writes_nothing(self):
        before = kit.manifest(self.home)
        rc, out = self.run_installer(extra=["--dry-run"])
        self.assertEqual(rc, 0, out)
        self.assertIn("dry-run", out)
        self.assertIn(f"plan {self.SKILL}: truth=system/skills/{self.SKILL}", out)
        self.assertEqual(kit.manifest(self.home), before, "--dry-run 写了文件")

    def test_7_single_landing_filter_touches_only_that_seat(self):
        """--landing 只同步声明过的那个落点；没选中的落点一个字节都不动。"""
        if len(self.landings) < 2:
            self.skipTest("该包只声明了一个落点，本用例无从对照")
        self.stale_positions()
        chosen = next(l for l in self.landings if l[1] in self.sync_roots)
        rc, out = self.run_installer(extra=["--landing", chosen[0]])
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.count("ok  synced →"), 1, out)
        self.assertTrue((self.home / chosen[1] / self.SKILL / "SKILL.md").is_file())
        for _id, rel, _absent in self.landings:
            if _id == chosen[0]:
                continue
            seat = self.home / rel / self.SKILL
            if seat.exists():
                self.assertEqual((seat / "SKILL.md").read_bytes(), b"STALE\n",
                                 f"{rel}: 未选中的落点被写了")

    def test_8_missing_payload_item_is_refused_before_any_position_is_touched(self):
        """PAYLOAD 声明的项在真源不存在：在动任何安装位之前拒绝，提示指名那一项。"""
        item = self.MISSING_ITEM or next((p for p in self.entry["payload"] if p != "SKILL.md"), "SKILL.md")
        msg = "真源缺 SKILL.md" if item == "SKILL.md" else f"PAYLOAD 项在真源不存在 → {item}"
        self.stale_positions()
        before = kit.manifest(self.home)

        def drop(d):
            p = d / item
            shutil.rmtree(p) if p.is_dir() else p.unlink()

        rc, out = self.run_installer(self.mutate(mutate_files=drop))
        self.assertNotEqual(rc, 0, out)
        self.assertIn(msg, out)
        self.assertIn("未触碰任何安装位", out)
        self.assertNotIn("unbound variable", out)
        self.assertEqual(kit.manifest(self.home), before, "拒绝路径动了安装位")

    def test_9_silent_copy_loss_is_detected_by_post_write_verify(self):
        """写入调用退 0、载荷项却不在位：复验必须逐件点出「载荷文件缺失」，不得报成功。

        注入与 3b-1 的假 `cp` 同义（命令成功、文件没到），所以走的是 G4 的缺失那一支而不是
        文件系统异常——引擎真崩在异常上时也不会报 ok，但那样就测不到「逐项报告缺失」。
        """
        victim = next((r for r in self.rels if r != "SKILL.md"), self.rels[0])
        rc, out = self.run_installer(env_extra=kit.engine_patch(self.repo, "drop_copy", victim))
        self.assertNotEqual(rc, 0, out)
        self.assertIn(f"SYNC_FAIL 载荷文件缺失 → {self.seats[0] / victim}", out)
        for seat in self.seats:
            self.assert_not_reported_synced(out, seat)

    def test_10_corrupted_copy_is_detected_by_post_write_verify(self):
        """复制回来的内容被改坏：写完的复验必须逐件点出那个路径。"""
        victim = next((r for r in self.rels if r != "SKILL.md"), self.rels[0])
        rc, out = self.run_installer(env_extra=kit.engine_patch(self.repo, "corrupt_copy", victim))
        self.assertNotEqual(rc, 0, out)
        self.assertIn("SYNC_FAIL 字节漂移 → ", out)
        self.assertIn(str(self.seats[0] / victim), out)
        self.assert_not_reported_synced(out, self.seats[0])

    def test_11_chmod_that_did_not_set_the_declared_mode_is_detected(self):
        """权限没设成规格里的值：权限是独立一路摘要，必须点名为「权限不一致」并带上应有值。"""
        victim = next((r for r in self.rels if self.modes[r] != 0o600), None)
        if victim is None:
            self.skipTest("该包载荷权限全是 0600，注入不了一个「不同的」权限")
        rc, out = self.run_installer(env_extra=kit.engine_patch(self.repo, "wrong_chmod", victim))
        self.assertNotEqual(rc, 0, out)
        self.assertIn("SYNC_FAIL 权限不一致 → ", out)
        self.assertIn(f"（实际 {stat.S_IMODE(os.stat(self.seats[0] / victim).st_mode):04o}，"
                      f"应为 {self.modes[victim]:04o}）", out)
        self.assert_not_reported_synced(out, self.seats[0])

    def test_12_readonly_check_catches_every_kind_of_seat_deviation(self):
        """G4 的四类偏差都能在只读校验里被抓到，且校验本身不落一个字节的修复。"""
        target = next((r for r in self.rels if r != "SKILL.md"), None)
        if target is None:
            self.skipTest("该包载荷只有 SKILL.md，构造不出「另一个文件」")
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        seat = self.seats[0]

        def tamper_bytes():
            (seat / target).write_text("TAMPERED\n", encoding="utf-8")

        def remove_file():
            (seat / target).unlink()

        def plant_extra():
            (seat / "stray").mkdir(parents=True, exist_ok=True)
            (seat / "stray" / "extra.py").write_text("x\n", encoding="utf-8")

        cases = {"载荷文件缺失": remove_file,
                 "安装位多出未登记文件": plant_extra,
                 "字节漂移": tamper_bytes}
        if self.modes[target] != 0o644:
            cases["权限不一致"] = lambda: os.chmod(seat / target, 0o644)
        for label, tamper in cases.items():
            with self.subTest(label):
                shutil.rmtree(self.home, ignore_errors=True)
                self.plant_roots(self.home)
                self.assertEqual(self.run_installer()[0], 0)
                tamper()
                tampered = kit.manifest(self.home)
                rc, out = self.run_skillctl("check")
                self.assertNotEqual(rc, 0, out)
                self.assertIn(f"CHECK_FAIL {label} → ", out)
                self.assertNotIn("ok  checked", out)
                self.assertEqual(kit.manifest(self.home), tampered, "check 是只读的：不该顺手修复安装位")

    def test_13_unregistered_extra_file_never_reports_success(self):
        """落点上多出未登记的件：sync 的复验必须失败（旧「删后确认」现在由这一条承担）。

        空目录里没有文件，按 G4 的口径不构成载荷偏差——所以「目录」这一态要带一件文件，
        否则测的是目录本身而不是目录里的多余件。
        """
        self.stale_positions()
        seat = self.seats[0]
        (seat / "stray").mkdir(parents=True, exist_ok=True)
        variants = {
            "普通文件": lambda f: f.write_text("STALE COPY\n"),
            "目录（内含文件）": lambda f: ((f / "inner.py").parent.mkdir(), (f / "inner.py").write_text("x\n")),
            "悬空软链": lambda f: os.symlink("nowhere", f),
        }
        for label, plant in variants.items():
            with self.subTest(label):
                target = seat / "stray" / "leftover"
                if target.is_symlink() or target.exists():   # 上一轮种的东西还占着这个路径
                    shutil.rmtree(target) if target.is_dir() else target.unlink()
                plant(target)
                rc, out = self.run_installer()
                self.assertNotEqual(rc, 0, out)
                self.assertIn("安装位多出未登记文件 → ", out)
                self.assert_not_reported_synced(out, seat)

    def test_14_symlinked_seat_stays_a_symlink_and_is_aligned(self):
        """席位上这份条目是指向另一处的软链（真实 ~/.qoder/skills 就是这样）：只换载荷，不动软链。"""
        twin = self.sync_roots[1] if len(self.sync_roots) > 1 else None
        if twin is None:
            self.skipTest("该包本轮只有一个可写落点，没有可做成软链的第二处")
        real = self.home / self.sync_roots[0] / self.SKILL
        real.mkdir(parents=True)                    # 软链要指向可用的目录，否则引擎在预检就拒绝
        link = self.home / twin / self.SKILL
        link.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(os.path.relpath(real, link.parent), link)
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        self.assertTrue(link.is_symlink(), "软链被替换成了实体目录")
        self.assert_seat_matches_spec(real)
        self.assert_seat_matches_spec(link)         # 透过软链写入的那一份同样与规格一致

    def test_15_payload_path_occupied_by_symlink_is_refused(self):
        """安装位在载荷路径上放软链：写进去会落到安装位之外，必须在写盘之前拒绝。"""
        tops = self.top_dirs()
        if not tops:
            self.skipTest("该包载荷全在技能根，没有可放软链的子路径")
        self.assertEqual(self.run_installer()[0], 0)
        seat = self.seats[0]
        node = seat / tops[0]
        shutil.rmtree(node)
        node.symlink_to(self.tmp / "somewhere-else", target_is_directory=True)
        rc, out = self.run_installer()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("安装位在载荷路径上放了软链", out)
        self.assert_not_reported_synced(out, seat)
        self.assertFalse((self.tmp / "somewhere-else").exists(), "越界写入真的发生了")

    def test_16_source_symlink_inside_payload_is_refused(self):
        """真源载荷目录里有软链：递归展开按 G1 是拒绝项，不能悄悄跟进去拷。

        只有 PAYLOAD 里以「目录」形式声明的项才会被展开——逐项声明的文件（如 spine 的
        history/decision-index）其同级目录不在展开范围内，种进去等于测不到，故按此筛选。
        """
        dirs = [i for i in self.entry["payload"] if (self.src / i).is_dir()]
        if not dirs:
            self.skipTest("该包 PAYLOAD 全是逐件声明的文件，没有会被递归展开的目录")
        os.symlink(self.tmp / "outside-target", self.src / dirs[0] / "planted_link.py")
        rc, out = self.run_installer()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("载荷目录内有软链，拒绝", out)
        self.assertIn("未触碰任何安装位", out)
        self.assertEqual(kit.manifest(self.home), {}, "拒绝路径写了安装位")

    def test_17_deny_gap_is_exact_and_same_name_files_elsewhere_still_ship(self):
        """deny 的语义＝正向载荷集合里的差额：原件留仓库、安装位没有；同名别处那份照常下发、照常比对。"""
        declared = self.entry["deny"]
        if not declared:
            self.skipTest("该包没有 deny 差额")
        for rel in declared:
            self.assertTrue((self.src / rel).is_file(), f"仓库原件不见了：{rel}")
            self.assertNotIn(rel, self.rels, f"{rel} 被 deny 了却还在载荷里")
        nested = f"{PurePosixPath(declared[0]).parts[0]}/sub/{Path(declared[0]).name}"

        def plant(d):
            (d / nested).parent.mkdir(parents=True, exist_ok=True)
            (d / nested).write_text("nested\n", encoding="utf-8")

        repo = self.mutate(mutate_files=plant)
        home2 = self.plant_roots(self.tmp / "home2")
        rc, out = kit.run_shell(kit.install_script(repo, self.SKILL), home2)
        self.assertEqual(rc, 0, out)
        seat = home2 / self.sync_roots[0] / self.SKILL
        self.assertEqual((seat / nested).read_text(encoding="utf-8"), "nested\n",
                         "deny 只豁免它写明的那个路径，别处的同名件必须照常下发")
        for rel in declared:
            self.assertFalse((seat / rel).exists(), f"{seat}: {rel} 被下发到了安装位")
        # 嵌套那份被改坏时，点名的必须是它而不是被 deny 的那份
        home3 = self.plant_roots(self.tmp / "home3")
        rc, out = kit.run_shell(kit.install_script(repo, self.SKILL), home3,
                                env_extra=kit.engine_patch(repo, "corrupt_copy", f"sub/{Path(declared[0]).name}"))
        self.assertNotEqual(rc, 0, out)
        self.assertIn(f"SYNC_FAIL 字节漂移 → {home3 / self.sync_roots[0] / self.SKILL / nested}", out)

    def test_18_stale_deny_copy_at_the_seat_is_cleared(self):
        """安装位上留着的「已装过的 deny 件」：清旧件要把它带走，且不因此判成未登记漂移。"""
        declared = self.entry["deny"]
        if not declared:
            self.skipTest("该包没有 deny 差额")
        rel = declared[0]
        if PurePosixPath(rel).parts[0] not in self.clearable_tops():
            self.skipTest(f"{rel} 不在本轮清旧件范围内（G6 保留规则不改，本轮不动它）")
        self.stale_positions()
        for seat in self.seats:
            f = seat / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("STALE COPY\n", encoding="utf-8")
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for seat in self.seats:
            self.assertFalse((seat / rel).exists(), f"{seat}: 声明不下发的旧件仍留在安装位")
            self.assert_seat_matches_spec(seat)

    def test_19_kept_personal_and_runtime_entries_survive_and_do_not_drift(self):
        """G6 保留规则：keep／personal 逐件、runtime 整目录——不删、不判漂移；同目录旧件照常清。"""
        if not (self.entry["keep"] or self.personal or self.runtime_dirs):
            self.skipTest("该包没声明保留件")
        extra = {k: "SENTINEL\n" for k in self.entry["keep"] + self.personal}
        extra.update({f"{d}/product.json": "RUNTIME-SENTINEL\n" for d in self.runtime_dirs})
        self.stale_positions(extra=extra)
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for seat in self.seats:
            for rel in self.entry["keep"] + self.personal:
                self.assertEqual((seat / rel).read_text(encoding="utf-8"), "SENTINEL\n",
                                 f"{seat}: 保留件 {rel} 被动了")
                self.assertNotIn(f"清旧件 → {rel}", out)
            for d in self.runtime_dirs:
                self.assertEqual((seat / f"{d}/product.json").read_text(encoding="utf-8"),
                                 "RUNTIME-SENTINEL\n", f"{seat}: {d}/ 运行产物被动了")
            self.assert_seat_matches_spec(seat)
        rc, out = self.run_skillctl("check")
        self.assertEqual(rc, 0, f"保留件被当成了漂移：\n{out}")

    def test_20_retained_entry_that_is_also_payload_is_refused(self):
        """同一件既是载荷又是保留件＝谁赢看执行顺序：规格的 keep 与登记表的 personal 都得拒绝。"""
        rel = next((r for r in self.rels if r != "SKILL.md"), None)
        if rel is None:
            self.skipTest("该包只有一份载荷，构造不出重叠")
        cases = {
            "规格 keep": (lambda e, rel=rel: e.update(
                {"keep": sorted(set(e.get("keep", [])) | {rel})}), None, "keep 与载荷文件重叠"),
            "登记表 personal": (None, lambda repo, rel=rel: kit.write_registry(
                repo, self.SKILL, personal=[rel]), "保留件同时出现在载荷集合里"),
        }
        for label, (mutate_spec, mutate_registry, expected) in cases.items():
            with self.subTest(label):
                repo = self.mutate(mutate_spec=mutate_spec)
                if mutate_registry:
                    mutate_registry(repo)
                rc, out = self.run_installer(repo)
                self.assertNotEqual(rc, 0, out)
                self.assertIn(expected, out)
                self.assertIn("未触碰任何安装位", out)
                self.assertEqual(kit.manifest(self.home), {}, "拒绝路径写了安装位")

    def test_21_prune_may_not_swallow_a_retained_file(self):
        """prune.items 整棵删掉的目录里不能有登记保留件——两条规则打架时规格必须拒绝。"""
        if self.entry["prune"]["mode"] != "items":
            self.skipTest("该包不按 items 清旧件")
        # items 写成 ["*"] 时按规格展开成真实顶层项，且要挑目录——保留件得能落在它下面
        item = next((t for t in package_spec.prune_targets(self.entry, self.rels)
                     if (self.src / t).is_dir()), None)
        if item is None:
            self.skipTest("该包的 prune.items 里没有目录项，构造不出「整棵删掉的保留件」")
        rc, out = self.run_installer(self.mutate(
            mutate_spec=lambda e, item=item: e.update(
                {"keep": sorted(set(e.get("keep", [])) | {f"{item}/mine.bak"})})))
        self.assertNotEqual(rc, 0, out)
        self.assertIn("prune.items 会整棵删掉登记保留件", out)
        self.assertEqual(kit.manifest(self.home), {}, "拒绝路径写了安装位")

    def test_22_seat_modes_equal_the_declared_reading(self):
        """安装位上每一份载荷的权限＝规格算出来的那一份（表／glob／真源三种口径都走这里）。"""
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for seat in self.seats:
            for rel, mode in self.modes.items():
                self.assert_mode(seat, rel, mode)

    def test_23_all_create_landings_are_identical(self):
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        self.assertTrue(self.seats, "该包本轮没有任何可写落点")
        shots = [kit.manifest(s) for s in self.seats]
        for other in shots[1:]:
            self.assertEqual(shots[0], other, "两个落点内容不一致")

    def test_24_permission_table_survives_a_clean_checkout(self):
        """git 只保存可执行位：把真源摊平成 0644 后安装，表里非 0644 的那几份必须按表还原。

        只有 policy=modes 的包有这张表——exec／source 的期望权限本来就随真源变，摊平后
        「还原」无从谈起。2026-11-29 收进仓库的四个技能（web-committee、web-llm-probe、
        coder、opencode-worker）各有一份 0600 的 SKILL.md，靠的就是这一条。
        """
        if self.entry["perm"]["policy"] != "modes":
            self.skipTest("该包不按权限表下发（policy≠modes），没有可还原的表")
        strict = {r: m for r, m in self.modes.items() if m != 0o644}
        if not strict:
            self.skipTest("该包权限表与 0644 无差异，摊平后测不出还原动作")

        def flatten(d):
            for f in d.rglob("*"):
                if f.is_file() and f.name != "install.sh":
                    f.chmod(0o644)

        repo = self.mutate(mutate_files=flatten)
        src = repo / "system" / "skills" / self.SKILL
        self.assertEqual(stat.S_IMODE(os.stat(src / "SKILL.md").st_mode), 0o644, "夹具失效：真源没被摊平")
        rc, out = self.run_installer(repo)
        self.assertEqual(rc, 0, out)
        for seat in self.seats:
            for rel, mode in strict.items():
                self.assert_mode(seat, rel, mode)

    def test_25_permission_table_must_match_the_payload_exactly(self):
        """权限表少一个文件、多一个条目、格式不对：都在动任何安装位之前拒绝。"""
        if self.entry["perm"]["policy"] != "modes":
            self.skipTest("该包不按权限表下发（policy≠modes），表错位无从发生")
        table = dict(self.entry["perm"]["modes"])
        ordered = sorted(table)
        cases = {
            "少一个文件": ({k: v for k, v in table.items() if k != ordered[0]}, "缺权限登记"),
            "多一个条目": ({**table, "nowhere.md": "0644"}, "权限表多出"),
            "条目格式坏": ({**table, ordered[0]: "644"}, "权限必须是四位八进制字符串"),
        }
        self.stale_positions()
        before = kit.manifest(self.home)
        for label, (bad, expected) in cases.items():
            with self.subTest(label):
                repo = self.mutate(mutate_spec=lambda e, bad=bad: e["perm"].update({"modes": bad}))
                rc, out = self.run_installer(repo)
                self.assertNotEqual(rc, 0, out)
                self.assertIn(expected, out)
                self.assertIn("未触碰任何安装位", out)
                self.assertNotIn("ok  synced →", out)
                self.assertEqual(kit.manifest(self.home), before, "拒绝路径动了安装位")

    def test_26_bad_keep_path_is_refused(self):
        """保留件写错路径（越界／绝对／非规范）＝豁免清单读歪，等于把别人的文件判成多余件。"""
        for bad in ("../escape.bak", "/abs/path.bak", "a/../../b.bak", "scripts/./x.bak", "scripts//x.bak"):
            with self.subTest(entry=bad):
                self.stale_positions()
                before = kit.manifest(self.home)
                repo = self.mutate(mutate_spec=lambda e, bad=bad: e.update(
                    {"keep": sorted(set(e.get("keep", [])) | {bad})}))
                rc, out = self.run_installer(repo)
                self.assertNotEqual(rc, 0, out)
                self.assertIn("未触碰任何安装位", out)
                self.assertNotIn("ok  synced →", out)
                self.assertEqual(kit.manifest(self.home), before, "拒绝路径动了安装位")

    def test_27_exec_policy_sets_only_the_declared_executables(self):
        """policy=exec 的包：只有 exec_globs 命中的载荷文件拿到 0755，其余按真源权限。"""
        perm = self.entry["perm"]
        if perm["policy"] != "exec":
            self.skipTest("该包不按 exec_globs 定权限")
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        self.assertTrue(perm["exec_globs"], "该包声明 exec 却没给 glob，规格层就该拦住")
        for rel in self.rels:
            want = 0o755 if any(fnmatch.fnmatch(rel, g) for g in perm["exec_globs"]) \
                else stat.S_IMODE(os.stat(self.src / rel).st_mode)
            for seat in self.seats:
                self.assert_mode(seat, rel, want)


class SkillEditSyncInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "skill-edit-sync"

    def test_deny_list_is_exactly_what_lead_named(self):
        self.assertEqual(self.entry["deny"], LEAD_NAMED_NOT_INSTALLED[self.SKILL],
                         "deny 必须恰好是 LEAD 点名的那几份，不多不少")
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for seat in self.seats:
            self.assertTrue((seat / "scripts/check_skill_copies.sh").is_file(),
                            f"{seat}: 运行时载荷照常下发")
            self.assertFalse((seat / "scripts/test_installers.py").exists(),
                             f"{seat}: 仓库自测件被下发了")

    def test_prune_scripts_items_replaces_the_whole_directory(self):
        """它的 prune=items：scripts 整棵重来——安装位上多出来的旧脚本必须不见。"""
        self.assertEqual(self.entry["prune"], {"mode": "items", "items": ["scripts"]})
        self.stale_positions(extra={"scripts/retired_tool.py": "OLD\n"})
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for seat in self.seats:
            self.assertFalse((seat / "scripts/retired_tool.py").exists(),
                             f"{seat}: prune=items 没把整棵 scripts 换掉")


class ThinShellTests(unittest.TestCase):
    """薄壳自己那三条留它在 shell 里的判断：定位引擎、引擎缺失即停、包名与目录一致。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="shell-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = kit.build(self.tmp / "repo", "skill-edit-sync")
        self.home = self.tmp / "home"
        self.home.mkdir()

    def test_missing_engine_stops_before_touching_any_position(self):
        (self.repo / "system" / "distribution" / "skillctl.py").unlink()
        rc, out = kit.run_shell(kit.install_script(self.repo, "skill-edit-sync"), self.home)
        self.assertNotEqual(rc, 0, out)
        self.assertIn("FAIL 统一安装引擎不可用", out)
        self.assertIn("未触碰任何安装位", out)
        self.assertEqual(list(self.home.iterdir()), [], "拒绝路径还是写了 HOME")

    def test_shell_refuses_to_run_from_a_renamed_directory(self):
        moved = self.repo / "system" / "skills" / "renamed-package"
        (self.repo / "system" / "skills" / "skill-edit-sync").rename(moved)
        rc, out = kit.run_shell(moved / "install.sh", self.home)
        self.assertNotEqual(rc, 0, out)
        self.assertIn("薄壳所在目录名与包名不一致", out)
        self.assertEqual(list(self.home.iterdir()), [], "拒绝路径还是写了 HOME")


class TruthGateTests(unittest.TestCase):
    """G5 的拒绝面：没登记、distribution=none、没有 truth 行、truth 指向别处——一律不装。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="truth-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = kit.build(self.tmp / "repo", "skill-edit-sync")
        self.home = self.tmp / "home"
        self.home.mkdir()
        self._mut = 0

    def run_shell(self, repo=None):
        return kit.run_shell(kit.install_script(repo or self.repo, "skill-edit-sync"), self.home)

    def mutate(self, mutate_spec=None) -> Path:
        """改过的仓库副本（规格动过手脚）；真源与 self.repo 都不受影响。"""
        self._mut += 1
        repo = kit.build(self.tmp / f"mut-{self._mut}", "skill-edit-sync")
        if mutate_spec:
            entry = kit.spec_entry(repo, "skill-edit-sync")
            mutate_spec(entry)
            kit.write_spec(repo, "skill-edit-sync", entry)
        return repo

    def test_package_absent_from_the_spec_is_refused(self):
        repo = self.tmp / "no-spec"
        kit.build(repo, "skill-edit-sync")
        (repo / package_spec.SPEC_REL.as_posix()).write_text(
            json.dumps({"schema_version": 1, "packages": {}}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        rc, out = self.run_shell(repo)
        self.assertNotEqual(rc, 0, out)
        self.assertIn("未在 system/distribution/packages.json 登记", out)
        self.assertIn("未触碰任何安装位", out)

    def test_missing_truth_row_is_refused(self):
        """G5 收紧后的核心断言：不再回退 install.sh 自述或路径自洽推定。"""
        kit.write_registry(self.repo, "skill-edit-sync", truth=None)
        rc, out = self.run_shell()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("没有 truth 行", out)
        self.assertIn("未触碰任何安装位", out)
        self.assertEqual(kit.manifest(self.home), {}, "拒绝路径写了安装位")

    def test_truth_row_pointing_elsewhere_is_refused(self):
        kit.write_registry(self.repo, "skill-edit-sync", truth="system/skills/skill-edit-sync-old")
        rc, out = self.run_shell()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("与仓库真源 system/skills/skill-edit-sync 不一致", out)
        self.assertIn("未触碰任何安装位", out)

    def test_two_truth_rows_are_refused_whether_they_agree_or_not(self):
        """同一个包两行 truth：内容不同→先撞「唯一真源」；内容相同→仍是重复登记，一律不猜。"""
        cases = {"两行不一致": ("truth skill-edit-sync elsewhere/dir", "有两条不一致的 truth 行"),
                 "两行重复": ("truth skill-edit-sync system/skills/skill-edit-sync", "登记了多行 truth")}
        for label, (extra_line, expected) in cases.items():
            with self.subTest(label):
                repo = self.mutate()
                path = kit.write_registry(repo, "skill-edit-sync")
                path.write_text(path.read_text(encoding="utf-8") + extra_line + "\n", encoding="utf-8")
                rc, out = self.run_shell(repo)
                self.assertNotEqual(rc, 0, out)
                self.assertIn(expected, out)
                self.assertEqual(kit.manifest(self.home), {}, "拒绝路径写了安装位")

    def test_distribution_none_package_is_refused(self):
        """distribution=none：要么根本没登记过载荷（须 LEAD 单列入册），要么登记了一半（自相矛盾）。"""
        cases = {
            "只翻资格、载荷没摘": lambda e: e.update({"distribution": "none"}),
            "资格与载荷一起摘掉": lambda e: e.update({"distribution": "none", "payload": [], "landings": []}),
        }
        expected = {"只翻资格、载荷没摘": "distribution=none 的包不得声明 payload 或 landings",
                    "资格与载荷一起摘掉": "未获客户端分发资格"}
        for label, mutate_spec in cases.items():
            with self.subTest(label):
                repo = self.mutate(mutate_spec=mutate_spec)
                rc, out = self.run_shell(repo)
                self.assertNotEqual(rc, 0, out)
                self.assertIn(expected[label], out)
                self.assertIn("未触碰任何安装位", out)
                self.assertEqual(kit.manifest(self.home), {}, "拒绝路径写了安装位")

    def test_person_calibrate_stays_outside_distribution(self):
        """person-calibrate 的资格须 LEAD 单独裁定：规格里是 none，仓库里也没有薄壳可绕。"""
        spec = json.loads((REPO / package_spec.SPEC_REL.as_posix()).read_text(encoding="utf-8"))["packages"]
        self.assertEqual(spec["person-calibrate"]["distribution"], "none")
        self.assertFalse((REPO / "system" / "skills" / "person-calibrate" / "install.sh").exists())


class DevCollabInstallerTests(InstallerTestsBase, unittest.TestCase):
    """dev-collab：安装位上那份 launchd 个人配置走登记表 personal，见 #19。"""
    SKILL = "dev-collab"


class GithubConnectInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "chatgpt-github-connect"


class ComposerInjectInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "chatgpt-web-composer-inject"


class WebCommitteeInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "web-committee"

    def test_x1_personal_symlink_and_runtime_dir_are_untouched(self):
        """chrome_profile（personal 软链）与 runs/（runtime 目录）都不是载荷：不删、不判、原样还在。"""
        self.assertIn("chrome_profile", self.personal, "真源登记表里 chrome_profile 应是 personal")
        self.assertIn("runs", self.runtime_dirs, "runs/ 应登记为 runtime 产物目录")
        self.stale_positions()
        for seat in self.seats:
            os.symlink("/Users/jack/.chrome-profiles/web-committee", seat / "chrome_profile")
            (seat / "runs" / "web_seeds").mkdir(parents=True, exist_ok=True)
            (seat / "runs" / "web_seeds" / "keep.json").write_text("RUNTIME-SENTINEL\n", encoding="utf-8")
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for seat in self.seats:
            self.assertTrue((seat / "chrome_profile").is_symlink(), "个人配置软链被替换或删除")
            self.assertEqual(os.readlink(seat / "chrome_profile"), "/Users/jack/.chrome-profiles/web-committee")
            self.assertEqual((seat / "runs" / "web_seeds" / "keep.json").read_text(encoding="utf-8"),
                             "RUNTIME-SENTINEL\n", "runs/ 运行产物被动了")
            self.assert_seat_matches_spec(seat)
        self.assertNotIn("清旧件 → runs", out)
        self.assertNotIn("清旧件 → chrome_profile", out)


class WebLlmProbeInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "web-llm-probe"


class CoderInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "coder"


class OpencodeWorkerInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "opencode-worker"


class TeammateInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "teammate"


class EvidenceAcceptanceInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "evidence-acceptance"


class GeneralAcceptanceInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "general-acceptance-ten-questions"


class GptWebHandoffInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "gpt-web-handoff"


class NovelChapterCollabInstallerTests(InstallerTestsBase, unittest.TestCase):
    """这个包另有一份自带用例（scripts/test_install.py）；本类只跑通用套，两边期望都出自同一份规格。"""
    SKILL = "novel-chapter-collab"

    def test_x1_runtime_landing_gets_the_pipeline_scripts(self):
        """运行时位（raccoon）在根存在时照常同步——下游 selfloop 消费者靠这两个脚本。"""
        raccoon = next((p for _id, p, a in self.landings if a == "skip"), None)
        self.assertIsNotNone(raccoon, "该包不再声明运行时落点，通用用例与本用例都要改")
        (self.home / raccoon).mkdir(parents=True)
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        seat = self.home / raccoon / self.SKILL
        self.assert_seat_matches_spec(seat)
        for script in ("scripts/nudge.sh", "scripts/wait_reply.sh"):
            self.assertTrue((seat / script).is_file(), f"{seat}: 缺 {script}")
            self.assert_mode(seat, script, self.modes[script])


class NovelChapterPlannerInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "novel-chapter-planner"


class NovelChapterReviewInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "novel-chapter-review"


class NovelChapterWriterInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "novel-chapter-writer"


class NovelDialogueInstallerTests(InstallerTestsBase, unittest.TestCase):
    SKILL = "novel-dialogue"


class NovelSpineArchitectInstallerTests(InstallerTestsBase, unittest.TestCase):
    """它的 PAYLOAD 逐件点名：history/ 里被点名的那份要下发，legacy/ 整目录不许自动下发（G1）。"""
    SKILL = "novel-spine-architect"

    def test_x1_named_history_file_ships_and_legacy_does_not(self):
        payload = set(self.entry["payload"])
        self.assertIn("history/decision-index-2026-11-18.md", payload,
                      "G1 点名要把这份历史索引纳入 PAYLOAD")
        self.assertEqual([p for p in payload if p.startswith("legacy/")], [],
                         "legacy/ 不得整目录自动下发")
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for seat in self.seats:
            self.assertTrue((seat / "history/decision-index-2026-11-18.md").is_file(),
                            f"{seat}: 点名的历史索引没下发")
            self.assertFalse((seat / "legacy").exists(), f"{seat}: legacy/ 被下发到了安装位")


class SpecCoversEveryInstallerTests(unittest.TestCase):
    """仓库层总账：18 份薄壳对应的包都在规格里、都在本文件跑通用套，deny／落点两张表和 LEAD 判词一致。"""

    @classmethod
    def setUpClass(cls):
        cls.entries = json.loads((REPO / package_spec.SPEC_REL.as_posix()).read_text(encoding="utf-8"))["packages"]
        cls.on_disk = sorted(p.parent.name for p in (REPO / "system" / "skills").glob("*/install.sh"))

    def test_every_installer_package_is_declared_client(self):
        self.assertEqual(len(self.on_disk), 18, "有安装器的包数量变了，登记表与本文件的名单都要跟着改")
        self.assertEqual(sorted(n for n, e in self.entries.items() if e.get("distribution", "client") == "client"),
                         self.on_disk, "有安装器的包与规格里的客户端包不是同一批")

    def test_every_installer_package_runs_the_generic_suite(self):
        """通用套必须逐包跑：漏一个包＝那一包的安装位没人验（#89 陷阱：名单外的静默通过）。"""
        tested = sorted(c.SKILL for c in InstallerTestsBase.__subclasses__() if c.SKILL)
        self.assertEqual(tested, self.on_disk, "这些包有薄壳却没进本文件的通用用例")

    def test_person_calibrate_is_listed_as_not_distributed(self):
        self.assertEqual(self.entries["person-calibrate"]["distribution"], "none")
        self.assertFalse((REPO / "system" / "skills" / "person-calibrate" / "install.sh").exists(),
                         "person-calibrate 一旦有了安装器，就得先由 LEAD 裁定再进规格")

    def test_deny_lists_are_exactly_the_lead_named_dev_files(self):
        got = {n: e["deny"] for n, e in self.entries.items() if e.get("deny")}
        expected_nonempty = {k: v for k, v in LEAD_NAMED_NOT_INSTALLED.items() if v}
        self.assertEqual(got, expected_nonempty,
                         "不下发清单只在规格里有一份，改动必须同时有 LEAD 判词")

    def test_landing_ids_are_the_three_known_roots(self):
        ids = {l["id"] for e in self.entries.values() for l in e.get("landings", [])}
        self.assertEqual(ids, {"agents-standard", "qoder-legacy", "raccoon-runtime"})
        paths = {l["id"]: l["path"] for e in self.entries.values() for l in e.get("landings", [])}
        self.assertEqual(paths, {"agents-standard": AGENTS, "qoder-legacy": QODER,
                                 "raccoon-runtime": RACCOON})

    def test_qoder_landing_absence_is_the_known_pair_only(self):
        """G3 悬而未决：`.qoder/skills` 在册但客户端是否真从这里发现技能未证伪——本轮照旧声明，不改。"""
        no_qoder = sorted(n for n, e in self.entries.items()
                          if e.get("distribution", "client") == "client"
                          and not any(l["id"] == "qoder-legacy" for l in e.get("landings", [])))
        self.assertEqual(no_qoder, ["novel-chapter-planner", "novel-spine-architect"],
                         "落点集合变了就得同步改这里与 INSTALLER_REGISTRY.md 表 3")


class ModeTableProvenanceTests(unittest.TestCase):
    """权限表的出处对账：迁移清单记的是安装位原有权限，规格里的 modes 表必须与它逐字相同。

    表里写错一个值，上面那些按表核对的用例是看不出来的——它只会照着错的表核对。
    """

    MANIFEST = REPO / "system/development/distribution/skill-migrations/used-skills-2026-11-29.manifest.json"
    SKILLS_4 = ("web-committee", "web-llm-probe", "coder", "opencode-worker")

    def test_mode_tables_equal_the_modes_recorded_at_migration_time(self):
        doc = json.loads(self.MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(sorted(doc["skills"]), sorted(self.SKILLS_4))
        spec = json.loads((REPO / package_spec.SPEC_REL.as_posix()).read_text(encoding="utf-8"))["packages"]
        for skill in self.SKILLS_4:
            with self.subTest(skill=skill):
                recorded = {f["path"]: f["mode"] for f in doc["skills"][skill]["files"]}
                self.assertEqual(spec[skill]["perm"]["modes"], recorded,
                                 "权限表与迁移清单不一致：谁改了没同步")
        restrictive = {(s, f["path"]) for s, fs in doc["skills"].items() for f in fs["files"] if f["mode"] == "0600"}
        self.assertEqual(restrictive, {("web-llm-probe", "SKILL.md"), ("opencode-worker", "SKILL.md")})
        self.assertFalse([f for fs in doc["skills"].values() for f in fs["files"] if int(f["mode"], 8) & 0o111])

    def test_every_modes_policy_package_is_one_of_these_five(self):
        """policy=modes 的包恰好是判词点名的 5 个（表 4）——多一个就得多一道出处核对。"""
        spec = json.loads((REPO / package_spec.SPEC_REL.as_posix()).read_text(encoding="utf-8"))["packages"]
        got = sorted(n for n, e in spec.items() if e.get("perm", {}).get("policy") == "modes")
        self.assertEqual(got, sorted(self.SKILLS_4 + ("teammate",)),
                         "modes 表名单变了：新增的那包要补出处，本闸才覆盖得到")


class RepoRootMarkerGateTests(unittest.TestCase):
    """仓库根定位必须校验项目标记——防再发的机器闸（#85 阶段 3a 裁定 8，LEAD 2026-12-03）。

    口径：任何 .sh 里出现「解析仓库根」的写法（GPT_NOVEL_ROOT / SKILL_TRUTH_REPO_ROOT /
    `git rev-parse --show-toplevel` / REPO_ROOT=），同一文件必须出现规范标记
    `system/distribution/clients.json`。只提 AGENTS.md 不合格——LEAD 点名「不能只看 AGENTS.md」，
    而这一对标记在安装位（~/.agents）下实测不存在，才能把「仓库」和「安装位」分开。

    #87 阶段 4 把真源迁到 `system/skills/<name>/`，薄壳的上两级仍是仓库根；按 LEAD 要求，
    18 份薄壳现在显式解析 REPO_ROOT 并在调用引擎前校验三件项目标记（任一缺失即拒绝、未触碰安装位）。
    本闸因此既扫其余 shell 件，也钉住薄壳「解析根必须校验标记」这一条。

    取证包按字节钉死、不回改，扫描域排除并在这里写明；新增根定位点若落进排除区，本闸不报，
    所以排除区只准放历史证据，不准放现行脚本。
    """

    SCAN_ROOTS = ("system",)
    SKIP_PREFIXES = ("system/development/engineering/evidence/",)   # 历史取证包：按字节钉住，只读
    CANONICAL_MARKER = "system/distribution/clients.json"
    ROOT_SIGNALS = ("GPT_NOVEL_ROOT", "SKILL_TRUTH_REPO_ROOT", "rev-parse --show-toplevel", "REPO_ROOT=")

    @classmethod
    def shell_sites(cls, root=None):
        """返回 [(相对路径, 是否带规范标记)]——只看代码行，注释里提一句不算在做根定位。"""
        base = Path(root) if root else REPO
        out = []
        for sub in cls.SCAN_ROOTS:
            for f in sorted((base / sub).rglob("*.sh")):
                rel = f.relative_to(base).as_posix()
                if any(rel.startswith(p) for p in cls.SKIP_PREFIXES):
                    continue
                code = "\n".join(ln for ln in f.read_text(encoding="utf-8", errors="replace").splitlines()
                                 if not ln.lstrip().startswith("#"))
                if any(s in code for s in cls.ROOT_SIGNALS):
                    out.append((rel, cls.CANONICAL_MARKER in code))
        return out

    def test_every_root_resolving_shell_validates_the_project_markers(self):
        bad = sorted(rel for rel, ok in self.shell_sites() if not ok)
        self.assertEqual(bad, [],
                         f"这些 shell 件在解析仓库根却没校验项目标记 {self.CANONICAL_MARKER}："
                         f"{bad}（git 根／环境变量都不等于仓库身份）")

    def test_scanned_inventory_actually_reaches_the_known_sites(self):
        """#89 陷阱 6 的自证：上一条报「零」之前，先证明扫描确实覆盖每个已改造的根定位点。"""
        rels = {rel for rel, _ in self.shell_sites()}
        for known in (
            "system/review/chapter_pipeline.sh",
            "system/skills/skill-edit-sync/scripts/check_skill_copies.sh",
            "system/scripts/gpt_bus.sh",
            "system/scripts/check_retired_paths.sh",
        ):
            self.assertIn(known, rels, f"扫描没覆盖 {known}——判定集合是空的，上一条断言在空转")
        self.assertTrue(all(ok for _, ok in self.shell_sites()), "命中集合里有未校验标记的件")

    def test_thin_shells_resolve_and_assert_the_repo_root(self):
        """薄壳必须显式解析仓库根、校验三件项目标记，再按根定位统一引擎（#87 阶段 4）。"""
        shells = sorted(p.relative_to(REPO).as_posix() for p in (REPO / "system" / "skills").glob("*/install.sh"))
        self.assertEqual(len(shells), 18)
        for rel in shells:
            code = "\n".join(ln for ln in (REPO / rel).read_text(encoding="utf-8").splitlines()
                             if not ln.lstrip().startswith("#"))
            self.assertIn("REPO_ROOT=", code, f"{rel}: 薄壳没有显式解析仓库根")
            self.assertIn(self.CANONICAL_MARKER, code, f"{rel}: 解析仓库根却没有校验项目标记")
            self.assertIn('$REPO_ROOT/system/distribution/skillctl.py', code,
                          f"{rel}: 薄壳没按校验过的根指向统一引擎")

    def test_engine_validates_all_three_repo_markers(self):
        """仓库身份只剩这一道门，就得验三件标记——少一件等于把安装位当成仓库。"""
        import skillctl
        self.assertEqual(sorted(skillctl.REPO_MARKERS),
                         sorted(("AGENTS.md", package_spec.SPEC_REL.as_posix(),
                                 self.CANONICAL_MARKER)))

    def test_detector_reports_a_planted_site_that_lacks_markers(self):
        """反证探测器不是恒真：临时目录里放一个「只 git 定位、不校验标记」的 shell，必须被列出来。"""
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "system" / "skills" / "planted").mkdir(parents=True)
            (base / "system" / "skills" / "planted" / "install.sh").write_text(
                "#!/usr/bin/env bash\n"
                'REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"\n'
                'echo "$REPO_ROOT"\n', encoding="utf-8")
            (base / "system" / "skills" / "planted" / "ok.sh").write_text(
                "#!/usr/bin/env bash\n"
                'REPO_ROOT="$(git rev-parse --show-toplevel)"\n'
                '[ -e "$REPO_ROOT/system/distribution/clients.json" ] || exit 1\n', encoding="utf-8")
            hits = self.shell_sites(base)
            self.assertEqual([rel for rel, ok in hits if not ok], ["system/skills/planted/install.sh"])
            self.assertEqual([rel for rel, ok in hits if ok], ["system/skills/planted/ok.sh"])

    def test_comment_only_mentions_are_not_treated_as_root_resolution(self):
        """注释里提一句 GPT_NOVEL_ROOT 不构成根定位点：口径按代码行算，否则闸门会误伤说明文字。"""
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "system" / "skills" / "doconly").mkdir(parents=True)
            (base / "system" / "skills" / "doconly" / "run.sh").write_text(
                "#!/usr/bin/env bash\n"
                "# 用法：export GPT_NOVEL_ROOT=<项目根> 后运行；本脚本不解析仓库根\n"
                'echo hello\n', encoding="utf-8")
            self.assertEqual(self.shell_sites(base), [])


class DependencyManifestPayloadTests(unittest.TestCase):
    """dependencies.json 是载荷，不是装机脚本：现在由规格的正向 PAYLOAD 保证它在位。

    运行时的 `check_dependencies.py` 按技能根读它（读不到就 `is_file()` 静默跳过＝不检）。
    安装漏拷这一份，安装位会永远 DRIFTED，同时把依赖检查悄悄降级——实测 planner 的 install.sh
    自 #59 起就没带它，整树比对直接 FAIL（issue #85 阶段 3b 登记表的实证之一）。
    薄壳化以后「漏拷」只可能发生在规格里，所以这一闸改成核规格。"""

    @classmethod
    def packages_missing_manifest(cls, root=None):
        """返回「真源有 dependencies.json，但声明的载荷里没有它」的包名。"""
        base = Path(root) if root else REPO
        bad = []
        for manifest in sorted((base / "system" / "skills").glob("*/dependencies.json")):
            name = manifest.parent.name
            try:
                entry = package_spec.spec_for(base, name)
            except package_spec.SpecError:
                continue      # 未登记的包由 installer_registry 的违例闸点名，不在本闸范围
            if "dependencies.json" not in package_spec.resolve_payload(entry, manifest.parent):
                bad.append(name)
        return bad

    def test_every_declared_package_that_has_a_manifest_ships_it(self):
        bad = self.packages_missing_manifest()
        self.assertEqual(bad, [], f"这些包有 dependencies.json 却没把它写进 PAYLOAD：{bad}")

    def test_gate_actually_reads_the_repo_and_is_not_vacuous(self):
        """自证：判定集合确实覆盖仓库里带清单的包；现状全绿，摘掉一份就必须报出来。"""
        declared = {p.parent.name for p in (REPO / "system" / "skills").glob("*/dependencies.json")}
        self.assertTrue(declared & {"novel-chapter-planner", "novel-chapter-collab"},
                        "扫描没覆盖到已知带依赖清单的包，上一条断言在空转")
        self.assertEqual(self.packages_missing_manifest(), [], "仓库现状应当全绿")

    def test_manifest_dropped_from_the_spec_is_detected(self):
        """反证：把 planner 的 dependencies.json 从 PAYLOAD 里摘掉，本闸必须报它。"""
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            kit.build(repo, "novel-chapter-planner")
            entry = kit.spec_entry(repo, "novel-chapter-planner")
            entry["payload"] = [p for p in entry["payload"] if p != "dependencies.json"]
            kit.write_spec(repo, "novel-chapter-planner", entry)
            self.assertEqual(self.packages_missing_manifest(repo), ["novel-chapter-planner"])

    def test_planner_installer_delivers_the_manifest_to_the_seat(self):
        """真跑一遍 planner 薄壳（假 HOME、真实仓库为源）：安装位必须有 dependencies.json 且逐字节相同。"""
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            rc, out = kit.run_shell(kit.install_script(REPO, "novel-chapter-planner"), home)
            self.assertEqual(rc, 0, out)
            seat = home / AGENTS / "novel-chapter-planner" / "dependencies.json"
            self.assertTrue(seat.is_file(), f"安装位没有依赖清单：{out}")
            self.assertEqual(seat.read_bytes(),
                             (REPO / "system" / "skills" / "novel-chapter-planner" / "dependencies.json").read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
