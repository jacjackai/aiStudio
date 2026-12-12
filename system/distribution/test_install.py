#!/usr/bin/env python3
"""novel-chapter-collab 薄壳在**真规格**下的席位测试（#85 阶段 3b-2）。

3b-1 这份文件从 `install.sh` 里读 `PAYLOAD=`、从 `install.exclude` 读差额，再拿它当对照。
薄壳化以后这两样都不存在了——期望集合只有一个出处：`system/distribution/packages.json`
（由 `package_spec.py` 解析、`skillctl.py` 执行）。本文件照此改写，不引入第二套读数。

与通用套的分工（通用套＝`system/skills/skill-edit-sync/scripts/test_installers.py`，27 条 × 18 包）：

- 通用套跑在**夹具仓库**里，测「每个包都该有的行为」，包括拒绝路径与故障注入；
- 本文件跑在**真仓库、真登记**上，只钉这个包特有的四件事：
  ① 三处落点的拓扑（LEAD 2026-11-28 裁定把运行时目录列为明确安装目标，G3 本轮不改）；
  ② 运行时位上 selfloop 下游要用的两个脚本确实在位、且拿到可执行权限；
  ③ LEAD 点名的那份仓库自测件是唯一差额；
  ④ `prune=items` 的整棵替换语义（scripts/、templates/ 是换掉不是叠加）。

隔离：假 HOME ＋ 真仓库只读；不改真实安装位，也不写仓库。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SKILL = REPO / "system" / "skills" / "novel-chapter-collab"
NAME = SKILL.name
sys.path.insert(0, str(REPO / "system" / "distribution"))
import package_spec                       # noqa: E402

AGENTS = ".agents/skills"
QODER = ".qoder/skills"
RACCOON = "Library/Application Support/office-raccoon/agent/skills"
# LEAD 2026-11-28 运行时终验（#51 评论 7226130289）：安装器测试依赖仓库布局，不是运行时功能
# ——仓库与 CI 保留，不下发。3b-2 起这份名单住在规格里（deny），本文件核对它没有漂移。
LEAD_NAMED_DENY = []
SELFLOOP_SCRIPTS = ("scripts/nudge.sh", "scripts/wait_reply.sh")


def is_cache(rel: str) -> bool:
    return ("__pycache__" in rel or ".pytest_cache" in rel
            or rel.endswith((".pyc", ".pyo", ".DS_Store")))


def manifest(root: Path) -> dict[str, str]:
    """目录下全部载荷文件的 相对路径 → SHA-256（零副作用与逐件一致都按它比）。"""
    out = {}
    for f in sorted(root.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(root).as_posix()
        if not is_cache(rel):
            out[rel] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


class ChapterCollabSeatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entry = package_spec.spec_for(REPO, NAME)
        cls.src = REPO / "system" / "skills" / NAME
        cls.rels = package_spec.resolve_payload(cls.entry, cls.src)

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="cc-seat-")).resolve()
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)

    # ---- 动作与断言 ----

    def run_installer(self):
        proc = subprocess.run(["bash", str(SKILL / "install.sh")],
                              env=dict(os.environ, HOME=str(self.home)),
                              capture_output=True, text=True, errors="replace", timeout=300)
        out = proc.stdout + proc.stderr
        for bad in ("\ufffd", "unbound variable", "command not found"):
            if bad in out:
                self.fail(f"薄壳输出含 shell 级报错或乱码（{bad}）：\n{out}")
        return proc.returncode, out

    def seat(self, root: str) -> Path:
        return self.home / root / NAME

    def assert_seat_matches_spec(self, root: str):
        got = manifest(self.seat(root))
        want = {rel: hashlib.sha256((self.src / rel).read_bytes()).hexdigest()
                for rel in self.rels}
        self.assertEqual(got, want, f"{root}: 安装位与规格声明的载荷集合不一致")

    def plant_stale_seat(self, root: str):
        """陈旧安装位：旧 SKILL.md ＋ prune 范围内的旧件 ＋ 一份「已装过的仓库自测件」。"""
        d = self.seat(root)
        stale = {"SKILL.md": "STALE\n", "scripts/old_extra.sh": "STALE\n",
                 "templates/old.md": "STALE\n"}
        for rel, text in stale.items():
            f = d / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
        return d

    # ---- ① 落点拓扑（G3 现状口径，本轮照旧声明、不改） ----

    def test_1_landing_topology_is_exactly_the_ruling(self):
        self.assertEqual(
            [(l["id"], l["path"], l["on_absent"]) for l in self.entry["landings"]],
            [("agents-standard", AGENTS, "create"),
             ("qoder-legacy", QODER, "create"),
             ("raccoon-runtime", RACCOON, "skip")],
            "落点拓扑变了：运行时目录是 LEAD 明确纳入的安装目标，.qoder 落点本轮维持")
        self.assertEqual(self.entry["payload"],
                         ["SKILL.md", "dependencies.json", "scripts", "templates"])
        self.assertEqual(self.entry["prune"], {"mode": "items", "items": ["scripts", "templates"]})

    # ---- ② 成功路径 ----

    def test_2_fresh_home_creates_the_two_roots_and_leaves_the_runtime_root_alone(self):
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.count("ok  synced →"), 2, out)
        self.assertIn(f"skip (absent) → {self.home / RACCOON}", out)
        self.assertFalse((self.home / "Library").exists(),
                         "运行时根不存在时不得替应用新建内部目录")
        for root in (AGENTS, QODER):
            self.assert_seat_matches_spec(root)

    def test_3_existing_runtime_root_gets_the_selfloop_scripts_executable(self):
        """下游 selfloop 消费者在运行时位上调这两个脚本——根在位就必须同步过去，且可执行。"""
        (self.home / RACCOON).mkdir(parents=True)
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.count("ok  synced →"), 3, out)
        for rel in SELFLOOP_SCRIPTS:
            self.assertIn(rel, self.rels, f"{rel} 已不在载荷里，本用例与规格要一起改")
            self.assertTrue((self.seat(RACCOON) / rel).is_file(), f"运行时位缺 {rel}")
            self.assertEqual(stat.S_IMODE(os.stat(self.seat(RACCOON) / rel).st_mode), 0o755,
                             f"运行时位的 {rel} 没有可执行位（perm policy=exec）")
        shots = [manifest(self.seat(r)) for r in (AGENTS, QODER, RACCOON)]
        self.assertEqual(shots[0], shots[1], "两处约定安装位内容不一致")
        self.assertEqual(shots[0], shots[2], "运行时位与约定安装位内容不一致")

    def test_4_second_run_is_byte_identical(self):
        self.plant_stale_seat(AGENTS)
        self.assertEqual(self.run_installer()[0], 0)
        after = {r: manifest(self.seat(r)) for r in (AGENTS, QODER)}
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        self.assertEqual({r: manifest(self.seat(r)) for r in (AGENTS, QODER)}, after,
                         "重复执行改变了安装位——席上可重复执行是前提")

    # ---- ③ 差额 ----

    def test_5_deny_is_empty_after_test_file_relocation(self):
        self.assertEqual(self.entry["deny"], [],
                         "test_install.py 已迁出技能载荷，deny 差额表应为空")
        self.assertFalse((self.src / "scripts" / "test_install.py").exists(),
                         "仓库里 scripts/test_install.py 应已迁往 system/distribution/")

    def test_6_stale_seat_files_inside_prune_items_are_replaced_not_merged(self):
        d = self.plant_stale_seat(AGENTS)
        self.assertEqual((d / "SKILL.md").read_text(encoding="utf-8"), "STALE\n")
        rc, out = self.run_installer()
        self.assertEqual(rc, 0, out)
        for root in (AGENTS, QODER):
            seat = self.seat(root)
            self.assertFalse((seat / "scripts/old_extra.sh").exists(), f"{root}: 旧脚本没被整棵换掉")
            self.assertFalse((seat / "templates/old.md").exists(), f"{root}: 旧模板没被整棵换掉")
            self.assertFalse((seat / "scripts" / "test_install.py").exists(), f"{root}: 已装过的差额件仍留在安装位")
            self.assertNotEqual((seat / "SKILL.md").read_text(encoding="utf-8"), "STALE\n",
                                f"{root}: 旧 SKILL.md 没被换掉")
            self.assert_seat_matches_spec(root)
        self.assertIn("清旧件 → scripts", out)
        self.assertIn("清旧件 → templates", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
