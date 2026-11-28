#!/usr/bin/env python3
"""check_skill_copies：真源判定与漂移分级的契约测试。

覆盖 LEAD 2026-11-28 终验判词（#51 评论 7224944905）要求的校验器改动，以及改动不得破坏的原有判定：

- 指定真源表 truth_sources.conf：多份副本的 install.sh 都「自述真源且自洽」时以表为准，
  其余降级为历史副本（列出、不判漂移）；表指定的目录不存在 → rc=2，不退回按自述判定；
- 安装位照常判定：.agents / .qoder / Local Agent（office-raccoon）运行时位，任一处不同都是漂移；
- 历史备份区 ~/myProject/_skill-backups/ 剪枝：不判定，目录与文件原样保留，提示行里的路径必须正确；
- 安装位独有的文件里，只有登记为个人配置的那一个（personal 行）不算漂移；
  未登记的 *.plist 与其他独有件照旧算硬漂移，登记也只对登记的那个技能生效；
- 表里没有的技能：两份自洽自述 → AMBIGUOUS（rc=2）、无声明 → UNRESOLVED（rc=2）、单副本 → rc=0，原判定不变。
- runtime 行（2026-11-29）：登记过的运行产物目录保留、不判定；目录同时在真源里或行格式不合法 → rc=2；
  没登记的照旧是硬漂移，登记也只对登记的那个技能生效。

隔离：每个用例在临时目录里搭一个假 HOME，SKILL_TRUTH_REPO_ROOT 指向假仓库，
只运行真实的 check_skill_copies.sh，不碰真实安装位。
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "check_skill_copies.sh"
REPO = HERE.parent.parent.parent  # gpt-novel 仓库根

TRUTH = "myProject/gpt-novel/skills/{n}"
OLD_CLAIM = "myProject/collab/{n}"
AGENTS = ".agents/skills/{n}"
QODER = ".qoder/skills/{n}"
RACCOON = "Library/Application Support/office-raccoon/agent/skills/{n}"
BACKUP = "myProject/_skill-backups/backup-A-20261119/{n}"

DESIG = "dev-collab"      # truth_sources.conf 里登记的技能
FREE = "duo-skill"        # 表里没有的技能


class FakeHome:
    """临时假 HOME：副本只摆在这里。macOS 的 /var 是软链，先解析成真实路径再交给脚本。"""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="skill-copies-")).resolve()

    def dispose(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def skill(self, pos, name, body="v2", claim=None, files=None):
        """pos＝位置模板；body＝SKILL.md 正文；claim＝install.sh 自述的真源目录；files＝附带的相对路径文件。"""
        d = self.root / pos.format(n=name)
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(f"---\nname: {name}\n---\n\n{body}\n", encoding="utf-8")
        if claim:
            (d / "install.sh").write_text(
                "#!/usr/bin/env bash\n"
                f"# {name} 技能安装：真源 {claim}/ → 安装位 ~/.agents/skills/{name}/（同步拷贝）\n"
                "set -euo pipefail\n", encoding="utf-8")
        for rel, text in (files or {}).items():
            f = d / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
        return d

    def run(self, name, conf=None, repo_root="default", script=SCRIPT):
        """repo_root="default" → 指向假仓库；repo_root=None → 不设覆盖变量（走脚本自己的仓库定位）。"""
        env = {k: v for k, v in os.environ.items() if not k.startswith("SKILL_TRUTH_")}
        env["HOME"] = str(self.root)
        if repo_root == "default":
            env["SKILL_TRUTH_REPO_ROOT"] = str(self.root / "myProject/gpt-novel")
        elif repo_root is not None:
            env["SKILL_TRUTH_REPO_ROOT"] = str(repo_root)
        if conf is not None:
            env["SKILL_TRUTH_SOURCES_CONF"] = str(conf)
        p = subprocess.run(["bash", str(script), name], env=env,
                           capture_output=True, text=True, timeout=120)
        out = p.stdout + p.stderr
        # rc 可能不变而输出已错（如 home_rel: command not found）——shell 级报错一律算失败
        if "command not found" in out:
            raise AssertionError("脚本输出含 shell 级报错：\n" + out)
        return p.returncode, out


class Base(unittest.TestCase):
    def setUp(self):
        self.home = FakeHome()
        self.addCleanup(self.home.dispose)

    def migrated_family(self):
        """三个协作技能的现状缩影：真源在 gpt-novel（无 install.sh），collab 副本自称真源但内容落后，两处安装位对齐。"""
        self.home.skill(TRUTH, DESIG, body="v2")
        self.home.skill(OLD_CLAIM, DESIG, body="v1", claim=f"~/{OLD_CLAIM.format(n=DESIG)}")
        self.home.skill(AGENTS, DESIG, body="v2")
        self.home.skill(QODER, DESIG, body="v2")


class DesignatedTruthTests(Base):
    def test_1_table_beats_second_self_consistent_claim(self):
        self.migrated_family()
        rc, out = self.home.run(DESIG)
        self.assertEqual(rc, 0, out)
        self.assertIn(f"SOURCE = ~/{TRUTH.format(n=DESIG)}", out)
        self.assertIn("指定真源", out)
        self.assertIn(f"历史副本（不判定）~/{OLD_CLAIM.format(n=DESIG)}", out)
        self.assertNotIn("AMBIGUOUS", out)
        self.assertNotIn("必须回写", out)

    def test_2_without_table_two_claims_stay_ambiguous(self):
        self.home.skill(TRUTH, FREE, body="v2", claim=f"~/{TRUTH.format(n=FREE)}")
        self.home.skill(OLD_CLAIM, FREE, body="v1", claim=f"~/{OLD_CLAIM.format(n=FREE)}")
        rc, out = self.home.run(FREE)
        self.assertEqual(rc, 2, out)
        self.assertIn("AMBIGUOUS", out)

    def test_3_install_positions_are_still_judged_against_table_truth(self):
        self.migrated_family()
        self.home.skill(AGENTS, DESIG, body="v0")
        rc, out = self.home.run(DESIG)
        self.assertEqual(rc, 1, out)
        self.assertIn(f"DIFF ~/{AGENTS.format(n=DESIG)}", out)
        self.assertIn("[内容不同 1 个文件", out)
        self.assertNotIn(f"DIFF ~/{OLD_CLAIM.format(n=DESIG)}", out)

    def test_4_missing_table_truth_fails_closed(self):
        """表指定的目录不存在：即使另有一份自洽自述，也不得改判它为真源。"""
        self.home.skill(OLD_CLAIM, DESIG, body="v1", claim=f"~/{OLD_CLAIM.format(n=DESIG)}")
        self.home.skill(AGENTS, DESIG, body="v1")
        rc, out = self.home.run(DESIG)
        self.assertEqual(rc, 2, out)
        self.assertIn("指定真源不存在", out)
        self.assertNotIn("SOURCE =", out)

    def test_5_table_truth_outside_scan_roots_is_picked_up(self):
        """真源不在已扫的集合里（例如仓库在别处）：按表并入，不因「没扫到」改判。"""
        self.home.skill(AGENTS, DESIG, body="v2")
        self.home.skill(QODER, DESIG, body="v2")
        elsewhere = self.home.root / "elsewhere/repo"
        (elsewhere / "skills" / DESIG).mkdir(parents=True)
        (elsewhere / "skills" / DESIG / "SKILL.md").write_text(
            f"---\nname: {DESIG}\n---\n\nv2\n", encoding="utf-8")
        env_home = self.home.root
        env = {k: v for k, v in os.environ.items() if not k.startswith("SKILL_TRUTH_")}
        env.update(HOME=str(env_home), SKILL_TRUTH_REPO_ROOT=str(elsewhere))
        p = subprocess.run(["bash", str(SCRIPT), DESIG], env=env,
                           capture_output=True, text=True, timeout=120)
        out = p.stdout + p.stderr
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("已并入", out)
        self.assertIn("SOURCE = ", out)


    def test_13_copy_run_from_install_position_falls_back_to_repo_location(self):
        """从安装位副本运行、且 ~/.agents 自己也是 git 仓库时：不得把安装位当成真源，应回落到仓库约定位置。"""
        self.migrated_family()
        pos_scripts = self.home.root / ".agents/skills/skill-edit-sync/scripts"
        pos_scripts.mkdir(parents=True)
        for f in HERE.iterdir():
            if f.is_file():
                shutil.copy2(f, pos_scripts / f.name)
        subprocess.run(["git", "init", "-q", str(self.home.root / ".agents")], check=True)
        rc, out = self.home.run(DESIG, repo_root=None, script=pos_scripts / "check_skill_copies.sh")
        self.assertEqual(rc, 0, out)
        self.assertIn(f"SOURCE = ~/{TRUTH.format(n=DESIG)}", out)
        self.assertIn(f"ok   ~/{AGENTS.format(n=DESIG)}", out)     # 安装位仍按安装位判定


    def test_14_run_inside_repo_needs_no_override(self):
        """仓库内的那份脚本不设任何覆盖变量也应认得自己的仓库：真源＝本仓库的 skills/dev-collab。"""
        pos = self.home.root / AGENTS.format(n=DESIG)
        shutil.copytree(REPO / "skills" / DESIG, pos, ignore=shutil.ignore_patterns("__pycache__"))
        rc, out = self.home.run(DESIG, repo_root=None)
        self.assertEqual(rc, 0, out)
        self.assertIn(f"SOURCE = {REPO / 'skills' / DESIG}", out)
        self.assertIn("指定真源", out)


class InstallPositionTests(Base):
    def test_6_local_agent_runtime_copy_is_judged(self):
        self.migrated_family()
        self.home.skill(RACCOON, DESIG, body="v0")
        rc, out = self.home.run(DESIG)
        self.assertEqual(rc, 1, out)
        self.assertIn(f"DIFF ~/{RACCOON.format(n=DESIG)}", out)

    def test_7_history_backup_area_is_pruned_and_left_untouched(self):
        self.migrated_family()
        old = self.home.skill(BACKUP, DESIG, body="old", files={"scripts/old.sh": "echo old\n"})
        before = {f: f.read_bytes() for f in old.rglob("*") if f.is_file()}
        rc, out = self.home.run(DESIG)
        self.assertEqual(rc, 0, out)
        self.assertIn("已剪枝（历史备份区，不参与判定，目录不动）: ~/myProject/_skill-backups", out)
        self.assertNotIn("backup-A-20261119/dev-collab", out.split("== 漂移 ==")[-1])
        after = {f: f.read_bytes() for f in old.rglob("*") if f.is_file()}
        self.assertEqual(after, before)

    def family_with_scripts(self, agents_extra=None):
        """按真实形态搭：真源与两处安装位都有 scripts/scheduler/；agents_extra 只加在 .agents 那一份。
        （真源若没有 scripts/，diff 报的是整个目录独有，测不到「逐文件豁免」。）"""
        common = {"scripts/real.py": "y = 2\n",
                  "scripts/scheduler/install_wake_scheduler.sh": "echo install\n"}
        self.home.skill(TRUTH, DESIG, body="v2", files=common)
        self.home.skill(OLD_CLAIM, DESIG, body="v1", claim=f"~/{OLD_CLAIM.format(n=DESIG)}")
        self.home.skill(QODER, DESIG, body="v2", files=common)
        self.home.skill(AGENTS, DESIG, body="v2", files={**common, **(agents_extra or {})})

    PERSONAL = "scripts/scheduler/com.jack.nue-wake-watchdog.plist"   # truth_sources.conf 里登记的那一个

    def test_8_registered_personal_file_is_not_drift(self):
        self.family_with_scripts({self.PERSONAL: "<plist/>\n"})
        rc, out = self.home.run(DESIG)
        self.assertEqual(rc, 0, out)
        self.assertIn("[安装位个人配置（已登记）", out)
        self.assertIn(self.PERSONAL, out)
        self.assertNotIn("安装位独有件", out)
        self.assertIn("安装位按安装器载荷规则对齐", out)
        self.assertIn("已登记的安装位个人配置未同步", out)
        self.assertNotIn("逐字节对齐", out)          # 差着个人配置，就不是逐字节对齐

    def test_9_unregistered_install_only_file_is_still_hard_drift(self):
        """登记豁免不得吞掉真正的独有件。"""
        self.family_with_scripts({self.PERSONAL: "<plist/>\n",
                                  "scripts/patched_by_hand.py": "x = 1\n"})
        rc, out = self.home.run(DESIG)
        self.assertEqual(rc, 1, out)
        self.assertIn("安装位独有件", out)
        self.assertIn("scripts/patched_by_hand.py", out)
        self.assertNotIn("      scripts/patched_by_hand.py\n", out.split("个人配置")[0])
        self.assertIn("硬漂移", out)

    def test_9a_unregistered_plist_is_still_hard_drift(self):
        """豁免按文件登记，不按 *.plist 通配：另一个没登记的 plist 必须是硬漂移。"""
        self.family_with_scripts({"scripts/scheduler/com.other.wake.plist": "<plist/>\n"})
        rc, out = self.home.run(DESIG)
        self.assertEqual(rc, 1, out)
        self.assertIn("安装位独有件", out)
        self.assertIn("scripts/scheduler/com.other.wake.plist", out)
        self.assertNotIn("个人配置（已登记）", out)

    def test_9b_registration_only_covers_the_registered_skill(self):
        """同一路径出现在另一个技能的安装位：没为它登记，就是硬漂移。"""
        other = "chatgpt-github-connect"      # truth 表里有它，personal 行没有
        common = {"scripts/scheduler/install_wake_scheduler.sh": "echo install\n"}
        self.home.skill(TRUTH, other, body="v2", files=common)   # 真源也要有 scripts/scheduler/，diff 才会报到文件一级
        self.home.skill(AGENTS, other, body="v2", files={**common, self.PERSONAL: "<plist/>\n"})
        rc, out = self.home.run(other)
        self.assertEqual(rc, 1, out)
        self.assertIn("安装位独有件", out)
        self.assertIn(self.PERSONAL, out)      # 被判成独有件的正是这个文件，不是整个目录
        self.assertNotIn("个人配置（已登记）", out)


    def dev_file_family(self, listed):
        """真源多一个开发件 scripts/dev_only.py；listed＝它是否写进了真源的 install.exclude。"""
        files = {"scripts/real.sh": "echo real\n", "scripts/dev_only.py": "x = 1\n"}
        if listed:
            files["install.exclude"] = "# 注释行不算\n\nscripts/dev_only.py\n"
        self.home.skill(TRUTH, FREE, body="v2", claim=f"~/{TRUTH.format(n=FREE)}", files=files)
        self.home.skill(AGENTS, FREE, body="v2", files={"scripts/real.sh": "echo real\n"})

    def test_15_installer_declared_dev_files_are_not_drift(self):
        self.dev_file_family(listed=True)
        rc, out = self.home.run(FREE)
        self.assertEqual(rc, 0, out)
        self.assertIn(f"ok   ~/{AGENTS.format(n=FREE)}", out)
        self.assertIn("[安装器声明不下发 1 项", out)
        self.assertIn("scripts/dev_only.py", out)
        self.assertNotIn("真源独有", out)
        self.assertNotIn("DIFF", out)
        self.assertIn("RESULT: 真源唯一、安装位按安装器载荷规则对齐", out)
        self.assertIn("安装器声明不下发的开发件未同步：scripts/dev_only.py", out)
        self.assertNotIn("逐字节对齐", out)          # 差着开发件，就不是逐字节对齐

    def test_20_declared_dev_file_left_in_the_install_position_is_a_violation(self):
        """声明不下发的文件却还留在安装位——内容与真源一模一样也不行：diff 看不出差别，校验器也必须报违规、非零退出。"""
        files = {"scripts/real.sh": "echo real\n", "scripts/dev_only.py": "x = 1\n",
                 "install.exclude": "scripts/dev_only.py\n"}
        self.home.skill(TRUTH, FREE, body="v2", claim=f"~/{TRUTH.format(n=FREE)}", files=files)
        self.home.skill(AGENTS, FREE, body="v2", files=files)     # 安装位与真源逐字节相同，包括那份不该下发的文件
        rc, out = self.home.run(FREE)
        self.assertEqual(rc, 1, out)
        self.assertIn(f"DIFF ~/{AGENTS.format(n=FREE)}", out)
        self.assertIn("安装位留有安装器声明不下发的开发件", out)
        self.assertIn("scripts/dev_only.py", out)
        self.assertNotIn("逐字节对齐", out)
        self.assertNotIn("ok   ", out)

    def test_16_undeclared_source_only_file_is_still_soft_drift(self):
        """没在 install.exclude 里写明的真源独有件，照旧是软差异——清单不能被当成万能豁免。"""
        self.dev_file_family(listed=False)
        rc, out = self.home.run(FREE)
        self.assertEqual(rc, 1, out)
        self.assertIn("真源独有 1 项", out)
        self.assertIn(f"DIFF ~/{AGENTS.format(n=FREE)}", out)

    def test_18_personal_config_and_dev_files_together_are_both_named(self):
        """同时差着个人配置与开发件：摘要要把两者都列出来，且不说逐字节对齐。"""
        self.home.skill(TRUTH, DESIG, body="v2", files={
            "scripts/real.py": "y = 2\n", "scripts/dev_only.py": "x = 1\n",
            "install.exclude": "scripts/dev_only.py\n",
            "scripts/scheduler/install_wake_scheduler.sh": "echo install\n"})
        self.home.skill(OLD_CLAIM, DESIG, body="v1", claim=f"~/{OLD_CLAIM.format(n=DESIG)}")
        common = {"scripts/real.py": "y = 2\n", "scripts/scheduler/install_wake_scheduler.sh": "echo install\n"}
        self.home.skill(AGENTS, DESIG, body="v2", files={**common, self.PERSONAL: "<plist/>\n"})
        self.home.skill(QODER, DESIG, body="v2", files=common)
        rc, out = self.home.run(DESIG)
        self.assertEqual(rc, 0, out)
        summary = [l for l in out.splitlines() if l.startswith("RESULT")][0]
        self.assertIn("按安装器载荷规则对齐", summary)
        self.assertIn("已登记的安装位个人配置未同步", summary)
        self.assertIn("安装器声明不下发的开发件未同步：scripts/dev_only.py", summary)
        self.assertNotIn("逐字节对齐", summary)

    def test_19_no_difference_at_all_is_the_only_case_called_byte_for_byte_aligned(self):
        self.home.skill(TRUTH, "chatgpt-github-connect", body="v2")
        self.home.skill(AGENTS, "chatgpt-github-connect", body="v2")
        rc, out = self.home.run("chatgpt-github-connect")
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT: 真源唯一、安装位逐字节对齐", out)

    def test_17_real_repo_exclusion_lists_are_exactly_the_lead_named_files(self):
        """仓库里两份 install.exclude 恰好是 LEAD 点名的三份测试件；清单指向的文件都存在，其余自检工具没被顺带排除。"""
        want = {
            "novel-chapter-collab": ["scripts/test_install.py"],
            "skill-edit-sync": ["scripts/test_check_skill_copies.py", "scripts/test_installers.py"],
        }
        for skill, files in want.items():
            d = REPO / "skills" / skill
            lines = [ln.strip() for ln in (d / "install.exclude").read_text(encoding="utf-8").splitlines()
                     if ln.strip() and not ln.startswith("#")]
            self.assertEqual(lines, files, skill)
            for rel in files:
                self.assertTrue((d / rel).is_file(), f"{skill}: {rel}")
            self.assertFalse((d / "scripts" / "test_dispatch_checks.py").exists() and skill == "skill-edit-sync")
        self.assertTrue((REPO / "skills" / "novel-chapter-collab" / "scripts" / "test_dispatch_checks.py").is_file())
        self.assertFalse((REPO / "skills" / "novel-chapter-collab" / "install.exclude")
                         .read_text(encoding="utf-8").count("test_dispatch_checks"), "其余自检工具不得被顺带排除")


class UnchangedVerdictsTests(Base):
    def test_10_single_copy_without_pointer_is_the_source(self):
        self.home.skill(TRUTH, FREE, body="only")
        rc, out = self.home.run(FREE)
        self.assertEqual(rc, 0, out)
        self.assertIn("单一物理副本", out)

    def test_11_two_copies_without_declaration_stay_unresolved(self):
        self.home.skill(TRUTH, FREE, body="v2", files={"install.sh": "#!/usr/bin/env bash\nset -euo pipefail\n"})
        self.home.skill(AGENTS, FREE, body="v2")
        rc, out = self.home.run(FREE)
        self.assertEqual(rc, 2, out)
        self.assertIn("UNRESOLVED", out)

    def test_12_planner_installer_declares_its_truth(self):
        """真仓库的 novel-chapter-planner/install.sh 必须带可解析的真源声明，否则校验器对它永远 UNRESOLVED。"""
        src = REPO / "skills" / "novel-chapter-planner"
        for rel in ("SKILL.md", "references/card-v2-migration.md", "install.sh"):
            dst = self.home.root / TRUTH.format(n="novel-chapter-planner") / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes((src / rel).read_bytes())
        pos = self.home.root / AGENTS.format(n="novel-chapter-planner")
        for rel in ("SKILL.md", "references/card-v2-migration.md"):
            f = pos / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes((src / rel).read_bytes())
        rc, out = self.home.run("novel-chapter-planner")
        self.assertEqual(rc, 0, out)
        self.assertIn("SOURCE = ~/myProject/gpt-novel/skills/novel-chapter-planner", out)


class RuntimeDirTests(Base):
    """runtime 行（2026-11-29，随四个在用技能入库）：技能运行时写进安装位的产物目录——保留、不判定、不清理。
    目录同时在真源里、或行格式不合法 → rc=2；没登记的运行产物目录照旧是硬漂移（豁免只给登记过的那个目录、那个技能）。"""

    SK = "runner-skill"          # 真仓库登记表里没有的技能名，专为 runtime 行搭夹具
    COMMON = {"scripts/real.py": "y = 2\n"}
    RUNS = {"runs/web_seeds/a.json": "{}\n", "runs/ledger.jsonl": "{}\n"}

    def conf(self, *lines):
        f = self.home.root / "truth_sources.conf"
        f.write_text(f"truth {self.SK} skills/{self.SK}\n" + "".join(x + "\n" if x else "\n" for x in lines),
                     encoding="utf-8")
        return f

    def family(self, truth_extra=None):
        """真源与 .agents 安装位对齐，安装位上多出 runs/ 运行产物。"""
        self.home.skill(TRUTH, self.SK, body="v2", files={**self.COMMON, **(truth_extra or {})})
        self.home.skill(AGENTS, self.SK, body="v2", files={**self.COMMON, **self.RUNS})

    def summary(self, out):
        return [l for l in out.splitlines() if l.startswith("RESULT")][0]

    def test_r1_registered_runtime_dir_is_not_drift(self):
        self.family()
        rc, out = self.home.run(self.SK, conf=self.conf(f"runtime {self.SK} runs"))
        self.assertEqual(rc, 0, out)
        self.assertIn(f"ok   ~/{AGENTS.format(n=self.SK)}", out)
        self.assertIn("[运行产物目录（已登记）", out)
        self.assertIn("runs/（2 个文件）", out)
        self.assertNotIn("安装位独有件", out)
        self.assertIn("按安装器载荷规则对齐", self.summary(out))
        self.assertIn("已登记的运行产物目录不判定", self.summary(out))
        self.assertNotIn("逐字节对齐", self.summary(out))     # 差着运行产物，就不是逐字节对齐

    def test_r2_unregistered_runtime_dir_is_still_hard_drift(self):
        """豁免不得吞掉真正的独有件：没登记 runtime 时，安装位独有的 runs/ 照旧是硬漂移。"""
        self.family()
        rc, out = self.home.run(self.SK, conf=self.conf())
        self.assertEqual(rc, 1, out)
        self.assertIn(f"DIFF ~/{AGENTS.format(n=self.SK)}", out)
        self.assertIn("安装位独有件", out)
        self.assertIn("runs", out)
        self.assertNotIn("运行产物目录（已登记）", out)
        self.assertIn("硬漂移", out)

    def test_r3_runtime_dir_in_truth_is_refused(self):
        """运行产物目录不能又是真源载荷：fail closed，rc=2，不带着说不清的豁免往下判。"""
        self.family(truth_extra={"runs/web_seeds/a.json": "{}\n"})
        rc, out = self.home.run(self.SK, conf=self.conf(f"runtime {self.SK} runs"))
        self.assertEqual(rc, 2, out)
        self.assertIn("runtime 行不合法：runs 同时出现在真源里", out)
        self.assertNotIn("RESULT:", out)

    def test_r4_malformed_runtime_lines_are_refused(self):
        self.family()
        for entry, shown in [("/abs/runs", "/abs/runs"), ("runs/", "runs/"), ("../x", "../x"), ("a/../b", "a/../b"),
                             ("./runs", "./runs"), ("a/./b", "a/./b"), ("a//b", "a//b"), ("a b", "a"), ("", "<MISSING>")]:
            with self.subTest(entry=entry):
                rc, out = self.home.run(self.SK, conf=self.conf(f"runtime {self.SK} {entry}".rstrip()))
                self.assertEqual(rc, 2, out)
                self.assertIn("runtime 行不合法（须是技能根下的规范相对目录", out)
                if entry == "a b":                  # 目录名带空格：按空白切出的前半截本身是合法目录名，不报它；报的是「后面还跟着内容」
                    self.assertIn("    <EXTRA>\n", out)
                else:
                    self.assertIn(f"    {shown}\n", out)
                self.assertNotIn("RESULT:", out)

    def test_r6_trailing_comment_on_runtime_line_is_fine(self):
        """行尾注释（以 # 开头）是允许的写法：不算多余内容。"""
        self.family()
        rc, out = self.home.run(self.SK, conf=self.conf(f"runtime {self.SK} runs   # 评审输出目录"))
        self.assertEqual(rc, 0, out)
        self.assertIn("运行产物目录（已登记）", out)

    def test_r5_registration_only_covers_the_registered_skill(self):
        """同名的运行产物目录出现在另一个技能的安装位：没为它登记，就是硬漂移。"""
        other = "other-skill"
        self.home.skill(TRUTH, other, body="v2", files=self.COMMON)
        self.home.skill(AGENTS, other, body="v2", files={**self.COMMON, "runs/x.json": "{}\n"})
        conf = self.home.root / "truth_sources.conf"
        conf.write_text(f"truth {other} skills/{other}\nruntime {self.SK} runs\n", encoding="utf-8")
        rc, out = self.home.run(other, conf=conf)
        self.assertEqual(rc, 1, out)
        self.assertIn("安装位独有件", out)
        self.assertNotIn("运行产物目录（已登记）", out)

    def test_r6_real_registry_entries_are_well_formed_and_consistent_with_truth(self):
        """真仓库登记表：runtime 与 personal 条目格式规范；运行产物目录与登记的符号链接都不在真源里；
        2026-11-29 入库的四个技能都指定了真源，且真源目录带 SKILL.md 与仓库同款安装器。"""
        lines = [ln.split() for ln in (REPO / "skills/skill-edit-sync/scripts/truth_sources.conf")
                 .read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
        self.assertEqual([l for l in lines if l[0] == "runtime"], [["runtime", "web-committee", "runs"]])
        for _, skill, d in (l for l in lines if l[0] == "runtime"):
            self.assertFalse(d.startswith("/") or d.endswith("/") or "//" in d)
            self.assertNotIn("..", d.split("/"))
            self.assertNotIn(".", d.split("/"))
            self.assertFalse((REPO / "skills" / skill / d).exists(), f"真源里不能有运行产物目录 {skill}/{d}")
        self.assertIn(["personal", "web-committee", "chrome_profile"], lines)
        self.assertFalse(os.path.lexists(REPO / "skills/web-committee/chrome_profile"), "指向本机配置的符号链接不得入库")
        for skill in ("web-committee", "web-llm-probe", "coder", "opencode-worker"):
            self.assertIn(["truth", skill, f"skills/{skill}"], lines)
            self.assertTrue((REPO / "skills" / skill / "SKILL.md").is_file(), skill)
            self.assertTrue((REPO / "skills" / skill / "install.sh").is_file(), skill)
        # 真仓库里没有 web-recruit：它有别的 git 真源，不入库（迁移记录里写了原因）
        self.assertNotIn("web-recruit", [l[1] for l in lines if l[0] == "truth"])
        self.assertFalse((REPO / "skills/web-recruit").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
