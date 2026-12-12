#!/usr/bin/env python3
"""check_skill_copies：真源判定与漂移分级的契约测试。

覆盖 LEAD 2026-11-28 终验判词（#51 评论 7224944905）要求的校验器改动，以及 #85 阶段 3b-2
判词（评论 7372357527）的 G1／G4／G5 改动：

- G5 truth 行是真源的唯一出处：表里没有这个技能 → rc=2 拒绝判定，不再回退「install.sh 自述真源
  且与自身路径自洽」或「全场唯一物理副本」这类推定；行格式不合法／两行冲突／同值重复 → 同样 rc=2；
  表指定的目录不存在 → rc=2，且不许改判另一份自洽自述；
- G1 载荷集合只由统一引擎按 system/distribution/packages.json 读出：引擎不在、包未登记、
  truth 行与规格不一致 → rc=2 fail closed；真源根下那份 install.exclude 已退役，夹具里不再出现它；
- 漂移分级按载荷集合判（G4）：内容不同、安装位独有件、载荷件缺失、安装位留有不下发件＝硬漂移；
  真源独有但规格声明不下发的开发件、登记过的 personal 逐件、登记过的 runtime 整目录＝不判定；
- 安装位照常判定：.agents / .qoder / Local Agent（office-raccoon）运行时位，任一处不同都是漂移；
- 历史备份区 ~/myProject/_skill-backups/ 剪枝：不判定，目录与文件原样保留，提示行里的路径必须正确；
- runtime 行（2026-11-29）：登记过的运行产物目录保留、不判定；目录同时在真源里 → 校验器 rc=2，
  行的写法不合法 → 统一引擎 rc=2（同一张表只由引擎解析一遍，脚本不另写一套行校验）；
  没登记的照旧是硬漂移，登记也只对登记的那个技能生效。

隔离：每个用例在临时目录里搭一个假 HOME，SKILL_TRUTH_REPO_ROOT 指向假仓库，
只运行真实的 check_skill_copies.sh，不碰真实安装位。假仓库要带齐统一引擎与其规格
（夹具仓库从 system/distribution/fake_repo.py 取同款文件清单），否则每例都停在 fail closed 上；
登记表也复制进假仓库并让 SKILL_TRUTH_SOURCES_CONF 指向它——shell 与引擎必须读同一张表。
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "check_skill_copies.sh"
REPO = HERE.parents[3]  # system/skills/<技能>/scripts → gpt-novel 仓库根
REGISTRY_REL = "system/skills/skill-edit-sync/scripts/truth_sources.conf"
# 校验器现在要调统一引擎读载荷集合，夹具仓库得能跑得动它（清单与 fake_repo.ENGINE_FILES 同源）
ENGINE_DIR = "system/distribution"
ENGINE_FILES = ("skillctl.py", "package_spec.py", "dep_closure.py", "clients.json")
SPEC_REL = "system/distribution/packages.json"

TRUTH = "myProject/gpt-novel/system/skills/{n}"
OLD_CLAIM = "myProject/collab/{n}"
AGENTS = ".agents/skills/{n}"
QODER = ".qoder/skills/{n}"
RACCOON = "Library/Application Support/office-raccoon/agent/skills/{n}"
BACKUP = "myProject/_skill-backups/backup-A-20261119/{n}"

DESIG = "dev-collab"      # truth_sources.conf 里登记的技能
FREE = "duo-skill"        # 表里没有的技能（G5 下必须被拒绝判定）
# 仓库根的项目标记（#85 阶段 3a 裁定 8 + 3b-2 的规格门）——与 check_skill_copies.sh 的 REPO_MARKERS 同一组
MARKERS = ("AGENTS.md", "system/distribution/clients.json", "system/distribution/packages.json")
# 真源里有、但按规格不下发的那些写法各异的仓库件——夹具的载荷集合按同一条口径剔掉它们
NEVER_PAYLOAD_NAMES = ("SKILL.md", "install.sh", "install.exclude", "source-inventory.md", "archive")


def plant_markers(root):
    """给假仓库补上项目标记：缺了它，校验器应当拒绝认这个根。"""
    for rel in MARKERS:
        f = Path(root) / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        if not f.exists():
            f.write_text("# fixture repo marker\n" if f.suffix == ".md"
                         else ('{"schema_version": 1, "packages": {}}\n'
                               if f.name == "packages.json"
                               else '{"schema_version": 1, "clients": {}}\n'), encoding="utf-8")


def spec_entry_for(root, name, deny=(), keep=()):
    """按假仓库里真源目录的实际内容拼一条 packages.json 条目（正向白名单，逐个顶层项声明）。

    夹具不另编一份载荷名单：目录里有什么就声明什么，`deny` 把测试要点名的开发件剔下去——
    与仓库真规格用的机制（payload + deny）是同一条，判定口径仍只有 package_spec 那一份。
    真源目录可以不存在（test_4 的前提就是「表指向的目录没有」）：那时脚本在读载荷之前就停了，
    规格里写什么无所谓，照样得给它一条合法条目，免得夹具自己先报错。
    """
    truth = Path(root) / "system" / "skills" / name
    payload = ["SKILL.md"]
    if truth.is_dir():
        payload += sorted(p.name for p in truth.iterdir()
                          if p.name not in NEVER_PAYLOAD_NAMES and not p.name.startswith("."))
    return {"payload": payload, "deny": list(deny), "keep": list(keep),
            "perm": {"policy": "source"}, "prune": {"mode": "none"},
            "landings": [{"id": "agents-standard", "path": ".agents/skills", "on_absent": "create"}]}


class FakeHome:
    """临时假 HOME：副本只摆在这里。macOS 的 /var 是软链，先解析成真实路径再交给脚本。"""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="skill-copies-")).resolve()
        self.repo = self.root / "myProject/gpt-novel"
        # 约定位置那份假仓库默认带标记——逐个用例要它「没标记」时自己摘掉
        plant_markers(self.repo)
        # 登记表按仓库根下那份真表复制：shell 与引擎读同一张表（引擎只认 root 下的规范路径）
        self.default_conf = (REPO / REGISTRY_REL).read_text(encoding="utf-8")
        self.write_conf(self.default_conf)

    def dispose(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write_conf(self, text, root=None):
        """把真源登记表写进这座假仓库的规范路径。"""
        f = Path(root or self.repo) / REGISTRY_REL
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
        return f

    def plant_engine(self, root, name, deny=(), keep=()):
        """把统一引擎与本包规格搬进 root：校验器按 packages.json 读载荷集合，缺一样就停在 fail closed。

        只搬引擎与规格，不碰项目标记、也不碰登记表——那两个是逐个用例要拿来做反例的对象。
        """
        for rel in ENGINE_FILES:
            dst = Path(root) / ENGINE_DIR / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / ENGINE_DIR / rel, dst)
        spec_path = Path(root) / SPEC_REL
        doc = json.loads(spec_path.read_text(encoding="utf-8")) if spec_path.is_file() else \
            {"schema_version": 1, "packages": {}}
        doc["packages"][name] = spec_entry_for(root, name, deny, keep)
        spec_path.parent.mkdir(parents=True, exist_ok=True)
        spec_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return spec_path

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

    def run(self, name, conf=None, repo_root="default", script=SCRIPT, deny=(), keep=(), engine=True):
        """repo_root="default" → 指向假仓库；repo_root=None → 不设覆盖变量（走脚本自己的仓库定位）。

        `conf` 给 Path 就复制那份文件的内容、给字符串就当表内容用——两种写法都落到仓库根下那份
        规范路径，shell 与引擎才不会各读一张表。`engine=False` 用在「根标记本身是反例」的用例上：
        搬引擎会顺手把 clients.json／packages.json 造回来，那个拒绝理由就测不到了。
        """
        target = self.repo if repo_root == "default" else (None if repo_root is None else Path(repo_root))
        root = self.repo if target is None else target
        if engine:
            self.plant_engine(root, name, deny, keep)
        if not (Path(root) / REGISTRY_REL).is_file():
            self.write_conf(self.default_conf, root)
        if conf is not None:
            text = Path(conf).read_text(encoding="utf-8") if isinstance(conf, Path) else conf
            for each in {str(self.repo), str(root)}:
                self.write_conf(text, Path(each))
        env = {k: v for k, v in os.environ.items() if not k.startswith("SKILL_TRUTH_")}
        env["HOME"] = str(self.root)
        env["SKILL_TRUTH_SOURCES_CONF"] = str(Path(root) / REGISTRY_REL)
        if repo_root == "default":
            env["SKILL_TRUTH_REPO_ROOT"] = str(self.repo)
        elif repo_root is not None:
            env["SKILL_TRUTH_REPO_ROOT"] = str(repo_root)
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

    def test_2_without_table_truth_self_consistent_claims_are_refused(self):
        """G5 改判：两处副本各自自述真源且与自身路径自洽——旧逻辑会在这里报 AMBIGUOUS 交人裁定，
        现在表里没有这个技能的 truth 行，就是拒绝判定（rc=2），既不猜也不降级。"""
        self.home.skill(TRUTH, FREE, body="v2", claim=f"~/{TRUTH.format(n=FREE)}")
        self.home.skill(OLD_CLAIM, FREE, body="v1", claim=f"~/{OLD_CLAIM.format(n=FREE)}")
        rc, out = self.home.run(FREE)
        self.assertEqual(rc, 2, out)
        self.assertIn("UNREGISTERED", out)
        self.assertIn("拒绝判定（G5，issue #85 评论 7372357527）", out)
        self.assertNotIn("SOURCE =", out)
        self.assertNotIn("AMBIGUOUS", out)          # 推定分支已删，不再出现旧结论
        self.assertNotIn("RESULT:", out)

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
        self.assertNotIn("RESULT:", out)
        # 拒绝发生在选真源这一步，还没走到读载荷——顺序错了会把「根的规格问题」报成「真源不存在」
        self.assertNotIn("读取声明载荷失败", out)

    def test_5_table_truth_outside_scan_roots_is_picked_up(self):
        """真源不在已扫的集合里（例如仓库在别处）：按表并入，不因「没扫到」改判。"""
        self.home.skill(AGENTS, DESIG, body="v2")
        self.home.skill(QODER, DESIG, body="v2")
        elsewhere = self.home.root / "elsewhere/repo"
        (elsewhere / "system" / "skills" / DESIG).mkdir(parents=True)
        (elsewhere / "system" / "skills" / DESIG / "SKILL.md").write_text(
            f"---\nname: {DESIG}\n---\n\nv2\n", encoding="utf-8")
        plant_markers(elsewhere)
        # 校验器现在要调统一引擎读载荷集合：仓库根换到别处，引擎与那一包的规格就得跟着在位，
        # 否则这一步测到的是「引擎不可用」而不是「按表并入真源」。
        self.home.plant_engine(elsewhere, DESIG)
        # 引擎按仓库根下的规范路径读登记表，所以这张表也得跟着搬到新根上（脚本自己那份从 $SCRIPT_DIR 读）
        self.home.write_conf(self.home.default_conf, elsewhere)
        env_home = self.home.root
        env = {k: v for k, v in os.environ.items() if not k.startswith("SKILL_TRUTH_")}
        env.update(HOME=str(env_home), SKILL_TRUTH_REPO_ROOT=str(elsewhere))
        p = subprocess.run(["bash", str(SCRIPT), DESIG], env=env,
                           capture_output=True, text=True, timeout=120)
        out = p.stdout + p.stderr
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("已并入", out)
        self.assertIn("SOURCE = ", out)

    def test_5a_explicit_root_without_markers_is_refused_and_not_falled_back(self):
        """反例（与 test_5 同一夹具，只差项目标记）：显式 SKILL_TRUTH_REPO_ROOT 指向的不是
        gpt-novel 仓库根时，必须指名拒绝，并且**不许**回退去用约定位置那份合格仓库——
        回退等于把「设错了」当成「没设过」，判定会静默换仓库。"""
        self.migrated_family()                     # 约定位置 ~/myProject/gpt-novel 带标记，是可用的备选根
        stray = self.home.root / "elsewhere/repo"
        (stray / "system" / "skills" / DESIG).mkdir(parents=True)
        (stray / "system" / "skills" / DESIG / "SKILL.md").write_text(f"---\nname: {DESIG}\n---\n\nv2\n", encoding="utf-8")
        rc, out = self.home.run(DESIG, repo_root=stray, engine=False)
        self.assertEqual(rc, 2, out)
        gate = [l for l in out.splitlines() if "[根校验]" in l and "缺项目标记" in l]
        self.assertEqual(len(gate), 1, out)         # 拒绝只发生在这一行，别处再出现就算口径不一
        for m in MARKERS:
            self.assertIn(m, gate[0])               # 缺哪个点名哪个，不笼统说「不是仓库根」
        self.assertIn(str(stray), out)              # 打印被拒的那个值，便于核对来源
        self.assertNotIn("SOURCE =", out)
        self.assertNotIn(f"SOURCE = ~/{TRUTH.format(n=DESIG)}", out)   # 没偷偷改用约定位置
        self.assertIn("fail closed", out)

    def test_5b_markerless_root_is_accepted_once_markers_are_planted(self):
        """自证上一条的拒绝不是空转：同一份 stray 目录补上标记后立刻被认作仓库根（rc=0、真源指它）。"""
        self.migrated_family()
        stray = self.home.root / "elsewhere/repo"
        (stray / "system" / "skills" / DESIG).mkdir(parents=True)
        (stray / "system" / "skills" / DESIG / "SKILL.md").write_text(f"---\nname: {DESIG}\n---\n\nv2\n", encoding="utf-8")
        plant_markers(stray)
        rc, out = self.home.run(DESIG, repo_root=stray)
        self.assertEqual(rc, 0, out)
        self.assertIn("SOURCE = ~/elsewhere/repo/system/skills/dev-collab", out)
        self.assertNotIn("[根校验]", out)          # 合格时不刷日志

    def test_5c_single_missing_marker_is_named_alone(self):
        """标记要成对：只缺 clients.json 时，报错里点名它而不点名 AGENTS.md。"""
        self.migrated_family()
        stray = self.home.root / "elsewhere/repo"
        (stray / "system" / "skills" / DESIG).mkdir(parents=True)
        (stray / "system" / "skills" / DESIG / "SKILL.md").write_text(f"---\nname: {DESIG}\n---\n\nv2\n", encoding="utf-8")
        plant_markers(stray)
        (stray / "system/distribution/clients.json").unlink()
        # engine=False：搬引擎会把刚删掉的那个标记连同规格一起造回来，反例就不存在了
        rc, out = self.home.run(DESIG, repo_root=stray, engine=False)
        self.assertEqual(rc, 2, out)
        gate = [l for l in out.splitlines() if "[根校验]" in l and "缺项目标记" in l]
        self.assertEqual(len(gate), 1, out)
        self.assertIn("system/distribution/clients.json", gate[0])
        self.assertNotIn("AGENTS.md", gate[0])      # 只点名缺的那一个，不把在场的标记一起报上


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


    def test_13a_auto_discovered_root_also_needs_markers(self):
        """自动发现那条路同样要过标记校验：安装位那份副本的上三级既是 git 仓库又带 install.sh，
        旧逻辑只看结构就认它作根，SOURCE 会指到安装位（真源判定换错了仓库）。"""
        self.migrated_family()
        seat = self.home.root / ".agents/skills/skill-edit-sync"
        (seat / "scripts").mkdir(parents=True)
        for f in HERE.iterdir():
            if f.is_file():
                shutil.copy2(f, seat / "scripts" / f.name)
        (seat / "SKILL.md").write_text("---\nname: skill-edit-sync\n---\n", encoding="utf-8")
        (seat / "install.sh").write_text("#!/usr/bin/env bash\n# 安装位副本\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(self.home.root / ".agents")], check=True)
        rc, out = self.home.run(DESIG, repo_root=None, script=seat / "scripts" / "check_skill_copies.sh")
        self.assertEqual(rc, 0, out)
        self.assertIn(f"SOURCE = ~/{TRUTH.format(n=DESIG)}", out)
        self.assertNotIn("SOURCE = ~/.agents/skills/dev-collab", out)

    def test_13b_convention_fallback_without_markers_fails_closed(self):
        """安装位副本 + 约定位置的仓库没了标记：两条候选路都不合格，必须 rc=2 说清「无法机器判定」，
        不能退回按 install.sh 自述猜一个真源（猜出来的真源会把历史副本当母本往下同步）。"""
        self.migrated_family()
        seat = self.home.root / ".agents/skills/skill-edit-sync"
        (seat / "scripts").mkdir(parents=True)
        for f in HERE.iterdir():
            if f.is_file():
                shutil.copy2(f, seat / "scripts" / f.name)
        (seat / "install.sh").write_text("#!/usr/bin/env bash\n# 安装位副本\n", encoding="utf-8")
        repo = self.home.root / "myProject/gpt-novel"
        for rel in MARKERS:
            (repo / rel).unlink()
        subprocess.run(["git", "init", "-q", str(self.home.root / ".agents")], check=True)
        rc, out = self.home.run(DESIG, repo_root=None, script=seat / "scripts" / "check_skill_copies.sh")
        self.assertEqual(rc, 2, out)
        self.assertIn("仓库根校验失败", out)
        self.assertNotIn("SOURCE =", out)
        self.assertIn("[根校验] 仓库约定位置", out)

    def test_14_run_inside_repo_needs_no_override(self):
        """仓库内的那份脚本不设任何覆盖变量也应认得自己的仓库：真源＝本仓库的 system/skills/dev-collab。"""
        pos = self.home.root / AGENTS.format(n=DESIG)
        shutil.copytree(REPO / "system" / "skills" / DESIG, pos, ignore=shutil.ignore_patterns("__pycache__"))
        rc, out = self.home.run(DESIG, repo_root=None)
        self.assertEqual(rc, 0, out)
        self.assertIn(f"SOURCE = {REPO / 'system' / 'skills' / DESIG}", out)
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


    def dev_file_family(self):
        """真源比安装位多一个 scripts/dev_only.py；它算「声明不下发的开发件」还是「载荷件缺失」，
        只由 packages.json 的 payload/deny 决定（install.exclude 已随 3b-2 退役，夹具里不再出现）。"""
        files = {"scripts/real.sh": "echo real\n", "scripts/dev_only.py": "x = 1\n"}
        self.home.skill(TRUTH, FREE, body="v2", claim=f"~/{TRUTH.format(n=FREE)}", files=files)
        self.home.skill(AGENTS, FREE, body="v2", files={"scripts/real.sh": "echo real\n"})
        return f"truth {FREE} system/skills/{FREE}\n"

    def test_15_spec_declared_dev_files_are_not_drift(self):
        """deny 掉的开发件：真源与 CI 保留、安装位不放——不算漂移，摘要里如实点名。"""
        conf = self.dev_file_family()
        rc, out = self.home.run(FREE, conf=conf, deny=("scripts/dev_only.py",))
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
        conf = self.dev_file_family()
        (self.home.root / TRUTH.format(n=FREE) / "install.exclude").write_text(
            "scripts/dev_only.py\n", encoding="utf-8")     # 退役文件若还留在真源，属不判定件，不得影响判定
        pos = self.home.skill(AGENTS, FREE, body="v2", files={"scripts/real.sh": "echo real\n"})
        (pos / "scripts" / "dev_only.py").write_text("x = 1\n", encoding="utf-8")
        rc, out = self.home.run(FREE, conf=conf, deny=("scripts/dev_only.py",))
        self.assertEqual(rc, 1, out)
        self.assertIn(f"DIFF ~/{AGENTS.format(n=FREE)}", out)
        self.assertIn("安装位留有安装器声明不下发的开发件", out)
        self.assertIn("scripts/dev_only.py", out)
        self.assertNotIn("逐字节对齐", out)
        self.assertNotIn("ok   ", out)

    def test_16_undeclared_truth_only_file_is_a_missing_payload(self):
        """没被 deny 掉的开发件就是载荷件：安装位没有它＝载荷件缺失，硬漂移——
        正向白名单不允许「真源里有、安装位没有、 yet 谁都不报」这一格。"""
        conf = self.dev_file_family()
        rc, out = self.home.run(FREE, conf=conf)
        self.assertEqual(rc, 1, out)
        self.assertIn("载荷件缺失 1 项", out)
        self.assertIn("scripts/dev_only.py", out)
        self.assertIn(f"DIFF ~/{AGENTS.format(n=FREE)}", out)
        self.assertNotIn("[安装器声明不下发", out)
        self.assertIn("硬漂移", out)

    def test_16a_missing_payload_directory_expands_to_files(self):
        """整个载荷目录在安装位缺席时，缺失按 packages.json 展开成逐件点名，而不是只报一个目录名。"""
        conf = self.dev_file_family()
        shutil.rmtree(self.home.root / AGENTS.format(n=FREE) / "scripts")
        rc, out = self.home.run(FREE, conf=conf, deny=("scripts/dev_only.py",))
        self.assertEqual(rc, 1, out)
        self.assertIn("载荷件缺失 1 项", out)        # 只剩 real.sh 是缺失件，dev_only 已声明不下发
        self.assertIn("scripts/real.sh", out)
        self.assertNotIn("      scripts/dev_only.py\n", out)
        self.assertIn("硬漂移", out)

    def test_18_personal_config_and_dev_files_together_are_both_named(self):
        """同时差着个人配置与开发件：摘要要把两者都列出来，且不说逐字节对齐。"""
        self.home.skill(TRUTH, DESIG, body="v2", files={
            "scripts/real.py": "y = 2\n", "scripts/dev_only.py": "x = 1\n",
            "scripts/scheduler/install_wake_scheduler.sh": "echo install\n"})
        self.home.skill(OLD_CLAIM, DESIG, body="v1", claim=f"~/{OLD_CLAIM.format(n=DESIG)}")
        common = {"scripts/real.py": "y = 2\n", "scripts/scheduler/install_wake_scheduler.sh": "echo install\n"}
        self.home.skill(AGENTS, DESIG, body="v2", files={**common, self.PERSONAL: "<plist/>\n"})
        self.home.skill(QODER, DESIG, body="v2", files=common)
        rc, out = self.home.run(DESIG, deny=("scripts/dev_only.py",))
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

    def test_17_real_repo_declares_the_lead_named_dev_files_as_deny(self):
        """真仓库规格：install.exclude 已删净，反向差额只活在 packages.json 的 deny 里；
        collab 的 test_install.py 迁出载荷后 deny 清空，skill-edit-sync 仍点名两份自检件。"""
        want = {
            "skill-edit-sync": ["scripts/test_check_skill_copies.py", "scripts/test_installers.py"],
        }
        spec = json.loads((REPO / "system/distribution/packages.json").read_text(encoding="utf-8"))
        client = [n for n, e in spec["packages"].items() if e.get("distribution", "client") == "client"]
        self.assertEqual(len(client), 18, f"客户端包应为 18 个，实际 {client}")
        for n in client:
            self.assertIn("SKILL.md", spec["packages"][n]["payload"], f"{n}: 正向白名单必须显式含 SKILL.md")
        for skill, files in want.items():
            d = REPO / "system" / "skills" / skill
            self.assertFalse((d / "install.exclude").exists(), f"{skill}: install.exclude 必须已退役")
            self.assertEqual(spec["packages"][skill]["deny"], files, skill)
            for rel in files:
                self.assertTrue((d / rel).is_file(), f"{skill}: {rel}")
            self.assertFalse((d / "scripts" / "test_dispatch_checks.py").exists() and skill == "skill-edit-sync")
        self.assertFalse((REPO / "system" / "skills" / "novel-chapter-collab" / "scripts" / "test_dispatch_checks.py").exists())
        self.assertTrue((REPO / "system" / "review" / "tests" / "test_dispatch_checks.py").is_file())
        self.assertNotIn("test_dispatch_checks",
                         json.dumps(spec["packages"]["novel-chapter-collab"], ensure_ascii=False),
                         "其余自检工具不得被顺带排除")


class SourceResolutionGateTests(Base):
    """真源与载荷集合的准入闸（G1/G5）：不合格一律 rc=2 拒判，不进漂移分级。"""

    def test_10_single_copy_still_needs_a_truth_row(self):
        """全场只有一份物理副本也不能推定它是真源——G5 把「单一物理副本」这条路删了。"""
        self.home.skill(TRUTH, FREE, body="only")
        rc, out = self.home.run(FREE)
        self.assertEqual(rc, 2, out)
        self.assertIn("UNREGISTERED", out)
        self.assertIn("也不从「全场只剩一份物理副本」推断", out)
        self.assertNotIn("单一物理副本", out)
        self.assertNotIn("SOURCE =", out)

    def test_11_two_copies_without_declaration_are_refused_not_guessed(self):
        """两处副本都没有 install.sh 自述：旧逻辑报 UNRESOLVED 交人裁定，现在直接按缺 truth 行拒绝。"""
        self.home.skill(TRUTH, FREE, body="v2")
        self.home.skill(AGENTS, FREE, body="v2")
        rc, out = self.home.run(FREE)
        self.assertEqual(rc, 2, out)
        self.assertIn("UNREGISTERED", out)
        self.assertNotIn("UNRESOLVED", out)
        self.assertNotIn("RESULT:", out)

    def test_21_truth_row_shape_counterexamples(self):
        """truth 行的四种坏写法都得拒绝判定：字段数不对、绝对路径、两行指向不同目录、同值重复登记。
        格式口径与统一引擎读同一张表（package_spec.registry_rows），这里要的是「校验器自己也停」。"""
        self.home.skill(TRUTH, FREE, body="v2", files={"scripts/real.sh": "echo real\n"})
        self.home.skill(AGENTS, FREE, body="v2", files={"scripts/real.sh": "echo real\n"})
        bad = {
            "只有技能名没有路径": f"truth {FREE}",
            "绝对路径": f"truth {FREE} /tmp/{FREE}",
            "带 .. 段": f"truth {FREE} ../{FREE}",
            "四字段（路径后还有内容）": f"truth {FREE} system/skills/{FREE} 备注",
            "两行指向不同目录": f"truth {FREE} system/skills/{FREE}\ntruth {FREE} system/skills/other",
            "同一真源重复登记": f"truth {FREE} system/skills/{FREE}\ntruth {FREE} system/skills/{FREE}",
        }
        for label, body in bad.items():
            with self.subTest(case=label):
                rc, out = self.home.run(FREE, conf=body)
                self.assertEqual(rc, 2, out)
                self.assertIn("truth 行不合法", out)
                self.assertIn("fail closed", out)
                self.assertNotIn("SOURCE =", out)
                self.assertNotIn("RESULT:", out)

    def test_22_engine_missing_is_fail_closed_not_directory_inference(self):
        """仓库根里没有统一引擎：载荷集合读不出来就不判定——不许退回「真源目录里有什么就下发什么」。"""
        self.home.skill(TRUTH, DESIG, body="v2")
        self.home.skill(AGENTS, DESIG, body="v2")
        rc, out = self.home.run(DESIG, engine=False)
        self.assertEqual(rc, 2, out)
        self.assertIn("统一安装引擎不可用", out)
        self.assertIn("fail closed", out)
        self.assertNotIn("RESULT:", out)

    def test_23_package_not_in_spec_is_fail_closed(self):
        """技能有 truth 行、目录也在，却没进 packages.json（G1 要求 18 包逐包声明）：拒绝判定。"""
        self.home.skill(TRUTH, FREE, body="v2")
        self.home.skill(AGENTS, FREE, body="v2")
        self.home.write_conf(f"truth {FREE} system/skills/{FREE}\n")
        # 只搬引擎、不写这一包的规格条目（plant_engine 会顺手写规格，所以这里手动搬）
        for rel in ENGINE_FILES:
            dst = self.home.repo / ENGINE_DIR / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / ENGINE_DIR / rel, dst)
        rc, out = self.home.run(FREE, conf=f"truth {FREE} system/skills/{FREE}\n", engine=False)
        self.assertEqual(rc, 2, out)
        self.assertIn("读取声明载荷失败", out)
        self.assertIn("未在 system/distribution/packages.json 登记", out)
        self.assertNotIn("RESULT:", out)

    def test_24_truth_row_and_spec_disagreement_is_fail_closed(self):
        """登记表指向 system/skills/<name>，规格里这个包却标 distribution=none（未获分发资格）：同样拒绝，
        校验器不能替规格放行——两边的口径差须由 LEAD 裁定补齐。"""
        self.home.skill(TRUTH, FREE, body="v2")
        self.home.skill(AGENTS, FREE, body="v2")
        self.home.plant_engine(self.home.repo, FREE)
        spec_path = self.home.repo / SPEC_REL
        doc = json.loads(spec_path.read_text(encoding="utf-8"))
        # 未获分发资格的包按规格必须连载荷与落点都不声明（validate_entry 会把「标了 none 还带 payload」先拒掉），
        # 所以这里造的是合规的 none 条目——要测的是校验器不能替它放行，而不是规格自身的写法检查。
        doc["packages"][FREE] = {"distribution": "none"}
        spec_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        rc, out = self.home.run(FREE, conf=f"truth {FREE} system/skills/{FREE}\n", engine=False)
        self.assertEqual(rc, 2, out)
        self.assertIn("未获客户端分发资格", out)
        self.assertNotIn("RESULT:", out)

    def test_12_planner_installer_declares_its_truth(self):
        """真仓库的 novel-chapter-planner/install.sh 必须带可解析的真源声明，否则校验器对它永远 UNRESOLVED。"""
        src = REPO / "system" / "skills" / "novel-chapter-planner"
        for rel in ("SKILL.md", "install.sh"):
            dst = self.home.root / TRUTH.format(n="novel-chapter-planner") / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes((src / rel).read_bytes())
        pos = self.home.root / AGENTS.format(n="novel-chapter-planner")
        for rel in ("SKILL.md",):
            f = pos / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes((src / rel).read_bytes())
        rc, out = self.home.run("novel-chapter-planner")
        self.assertEqual(rc, 0, out)
        self.assertIn("SOURCE = ~/myProject/gpt-novel/system/skills/novel-chapter-planner", out)


class RuntimeDirTests(Base):
    """runtime 行（2026-11-29，随四个在用技能入库）：技能运行时写进安装位的产物目录——保留、不判定、不清理。
    目录同时在真源里、或行格式不合法 → rc=2；没登记的运行产物目录照旧是硬漂移（豁免只给登记过的那个目录、那个技能）。"""

    SK = "runner-skill"          # 真仓库登记表里没有的技能名，专为 runtime 行搭夹具
    COMMON = {"scripts/real.py": "y = 2\n"}
    RUNS = {"runs/web_seeds/a.json": "{}\n", "runs/ledger.jsonl": "{}\n"}

    def conf(self, *lines):
        f = self.home.root / "truth_sources.conf"
        f.write_text(f"truth {self.SK} system/skills/{self.SK}\n" + "".join(x + "\n" if x else "\n" for x in lines),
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

    def test_r4_malformed_runtime_lines_are_refused_by_the_engine(self):
        """runtime 行的写法不在脚本里另判一套：统一引擎读同一张表，读不出来就 rc=2 fail closed，
        既不带着说不清的豁免往下判，也不静默把该行当成「没登记」。"""
        self.family()
        for entry in ["/abs/runs", "runs/", "../x", "a/../b", "./runs", "a/./b", "a//b", "a b", ""]:
            with self.subTest(entry=entry):
                rc, out = self.home.run(self.SK, conf=self.conf(f"runtime {self.SK} {entry}".rstrip()))
                self.assertEqual(rc, 2, out)
                self.assertIn("读取声明载荷失败", out)
                self.assertIn("fail closed", out)
                self.assertTrue("runtime 行" in out or "truth_sources.conf.runtime" in out, out)
                self.assertNotIn("RESULT:", out)
                self.assertNotIn("ok   ", out)
                if entry:
                    self.assertIn(entry, out)             # 把出问题的那一行原样报出来，便于核对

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
        conf.write_text(f"truth {other} system/skills/{other}\nruntime {self.SK} runs\n", encoding="utf-8")
        rc, out = self.home.run(other, conf=conf)
        self.assertEqual(rc, 1, out)
        self.assertIn("安装位独有件", out)
        self.assertNotIn("运行产物目录（已登记）", out)

    def test_r6_real_registry_entries_are_well_formed_and_consistent_with_truth(self):
        """真仓库登记表：runtime 与 personal 条目格式规范；运行产物目录与登记的符号链接都不在真源里；
        2026-11-29 入库的四个技能都指定了真源，且真源目录带 SKILL.md 与仓库同款安装器。"""
        lines = [ln.split() for ln in (REPO / "system/skills/skill-edit-sync/scripts/truth_sources.conf")
                 .read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
        self.assertEqual([l for l in lines if l[0] == "runtime"], [["runtime", "web-committee", "runs"]])
        for _, skill, d in (l for l in lines if l[0] == "runtime"):
            self.assertFalse(d.startswith("/") or d.endswith("/") or "//" in d)
            self.assertNotIn("..", d.split("/"))
            self.assertNotIn(".", d.split("/"))
            self.assertFalse((REPO / "system" / "skills" / skill / d).exists(), f"真源里不能有运行产物目录 {skill}/{d}")
        self.assertIn(["personal", "web-committee", "chrome_profile"], lines)
        self.assertFalse(os.path.lexists(REPO / "system/skills/web-committee/chrome_profile"), "指向本机配置的符号链接不得入库")
        for skill in ("web-committee", "web-llm-probe", "coder", "opencode-worker"):
            self.assertIn(["truth", skill, f"system/skills/{skill}"], lines)
            self.assertTrue((REPO / "system" / "skills" / skill / "SKILL.md").is_file(), skill)
            self.assertTrue((REPO / "system" / "skills" / skill / "install.sh").is_file(), skill)
        # 真仓库里没有 web-recruit：它有别的 git 真源，不入库（迁移记录里写了原因）
        self.assertNotIn("web-recruit", [l[1] for l in lines if l[0] == "truth"])
        self.assertFalse((REPO / "system/skills/web-recruit").exists())


class KeepExemptionTests(Base):
    """keep 行（packages.json）：允许只存在于安装位的保留件——须从「安装位独有件」分类里豁免。

    LEAD #87 阶段 4 复审判词 R2：真源已无、安装位仍保留的 keep 文件应被接受（与
    skillctl.is_retained 同一口径：精确路径）；同目录的未登记文件仍必须报硬漂移。
    """

    SK = "keep-skill"            # 真仓库登记表里没有的技能名，专为 keep 行搭夹具
    COMMON = {"scripts/real.py": "y = 2\n"}
    KEEP_REL = "legacy/card-history.md"

    def conf(self):
        f = self.home.root / "truth_sources.conf"
        f.write_text(f"truth {self.SK} system/skills/{self.SK}\n", encoding="utf-8")
        return f

    def family(self, install_extra=None):
        """真源与 .agents 安装位对齐；安装位另有 keep 文件（真源已无）。"""
        self.home.skill(TRUTH, self.SK, body="v2", files=self.COMMON)
        files = {**self.COMMON, self.KEEP_REL: "v1\n", **(install_extra or {})}
        self.home.skill(AGENTS, self.SK, body="v2", files=files)

    def test_k1_keep_only_in_install_position_is_not_drift(self):
        """真源缺失、安装位保留：登记过的 keep 路径按引擎口径豁免，不算安装位独有件。"""
        self.family()
        rc, out = self.home.run(self.SK, conf=self.conf(), keep=[self.KEEP_REL])
        self.assertEqual(rc, 0, out)
        self.assertIn(f"ok   ~/{AGENTS.format(n=self.SK)}", out)
        self.assertIn("[安装位保留件（packages.json keep 已登记）", out)
        self.assertIn(self.KEEP_REL, out)
        self.assertNotIn("安装位独有件", out)
        self.assertIn("已登记的保留件（keep）不判定", out)
        self.assertNotIn("逐字节对齐", out)      # 差着保留件，就不是逐字节对齐

    def test_k2_unregistered_file_beside_keep_is_still_hard_drift(self):
        """豁免只给精确登记的 keep 路径：同目录未登记文件照旧报硬漂移。"""
        self.family(install_extra={"scripts/patched_by_hand.py": "x = 1\n"})
        rc, out = self.home.run(self.SK, conf=self.conf(), keep=[self.KEEP_REL])
        self.assertEqual(rc, 1, out)
        self.assertIn("安装位独有件", out)
        self.assertIn("scripts/patched_by_hand.py", out)
        rest_part = out.split("[安装位独有件")[1].split("\n    [")[0]
        self.assertNotIn(self.KEEP_REL, rest_part)
        self.assertIn("硬漂移", out)

    def test_k3_same_file_without_registration_is_hard_drift(self):
        """没在 packages.json 登记 keep 时，同一个文件就是硬漂移——豁免按登记生效，不按路径猜测。"""
        self.family()
        rc, out = self.home.run(self.SK, conf=self.conf())
        self.assertEqual(rc, 1, out)
        self.assertIn("安装位独有件", out)
        self.assertIn(self.KEEP_REL, out)
        self.assertIn("硬漂移", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
