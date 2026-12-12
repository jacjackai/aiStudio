#!/usr/bin/env python3
"""外部模型机制判词回核体检 · 负测试与只读零副作用验收。

验证：
  ① 五类畸变（A 配置／B 清单／C 契约／D 派工链／E 冻结）都能被报出，
     且**默认 rc=0、non_blocking=True**（票 #108：严禁变成阻断闸）；
  ② --strict 人工开关与默认模式可分离（有 finding 时 rc=1，默认 0）；
  ③ 假阳性回归：文档里只「讨论」--strict 不算派工链接入；
  ④ 只读零副作用：运行前后所有输入文件 SHA-256 不变；
  ⑤ 参数/文件缺失 rc=3；报告含 verdict／SHA／non_blocking 字段；
  ⑥ 对仓库真实 rules/config/probe 实跑 PASS。
"""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[6]
MECH = REPO / "system/development/engineering/evidence/2026-12-08_three-chapter-loop/mechanism"
TOOL = MECH / "check_mechanism_verdict.py"

GOOD_CONFIG = {
    "chapter_files": ["c1.md", "c2.md"],
    "banned_compounds": ["词甲", "词乙"],
    "root_tokens": ["甲", "乙"],
    "root_exclude_words": ["甲心", "乙待"],
}

GOOD_RULES = """# 纪律
## 1 锚点闸
回原文核真实实现；判词描述与实现不符时不整包采纳。
## 2 误报
显式给定词根集合。
## 3 已知不覆盖清单
身体状态连续性 道具归属与数量 死亡与在场 地理与位移
绝对时间推进 专名与称谓漂移 非引语的事实回顾 隐式时间跳
书信 显式事件锚点 叙事诡计
当前不覆盖的范围 暂不补探针的理由 重新评估的触发条件
## 4 越界防线
字段级物理隔离 熔断机制 匹配规则对写手黑箱 交付物冻结 修改权归编辑
不新增写手交付物 修改权归编辑
"""

GOOD_PROBE = """import argparse
ap = argparse.ArgumentParser()
ap.add_argument("--strict", action="store_true")
report = {"non_blocking": True}
sys.exit(0)
"""


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class MechanismVerdictCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.rules = self.root / "rules.md"
        self.cfg = self.root / "cfg.json"
        self.probe = self.root / "probe.py"
        self.scan = self.root / "chain"
        self.scan.mkdir()
        self.out = self.root / "report.json"
        self._write_good()

    def tearDown(self):
        self.tmp.cleanup()

    def _write_good(self):
        self.rules.write_text(GOOD_RULES, encoding="utf-8")
        self.cfg.write_text(json.dumps(GOOD_CONFIG, ensure_ascii=False), encoding="utf-8")
        self.probe.write_text(GOOD_PROBE, encoding="utf-8")
        (self.scan / "dispatch.py").write_text(
            "# 正常派工脚本，不含探针调用\nprint('dispatch')\n", encoding="utf-8")

    def run_tool(self, extra=None):
        cmd = [sys.executable, str(TOOL),
               "--rules", str(self.rules), "--config", str(self.cfg),
               "--probe-script", str(self.probe), "--scan-dir", str(self.scan),
               "--out", str(self.out)]
        if extra:
            cmd += extra
        return subprocess.run(cmd, capture_output=True, text=True)

    def report(self):
        return json.loads(self.out.read_text(encoding="utf-8"))

    def codes(self):
        return {f["code"] for f in self.report()["findings"]}

    # ① 正常路径 PASS
    def test_01_clean_pass(self):
        r = self.run_tool()
        self.assertEqual(r.returncode, 0, r.stderr)
        rep = self.report()
        self.assertEqual(rep["verdict"], "PASS")
        self.assertEqual(rep["summary"]["total"], 0)
        self.assertTrue(rep["non_blocking"])
        self.assertFalse(rep["strict"])
        self.assertEqual(rep["inputs"]["files_scanned"], 1)

    # ② A 配置：词根未显式 → 报出但默认 rc=0
    def test_02_A_root_tokens_missing_non_blocking(self):
        c = dict(GOOD_CONFIG); c.pop("root_tokens")
        self.cfg.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("A_ROOT_TOKENS_NOT_EXPLICIT", self.codes())
        self.assertTrue(self.report()["non_blocking"])
        self.assertEqual(self.report()["verdict"], "WARN_NON_BLOCKING")

    # ③ A 单字词根无排除词 → 报出
    def test_03_A_single_char_no_exclude(self):
        c = dict(GOOD_CONFIG); c["root_exclude_words"] = []
        self.cfg.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("A_SINGLE_CHAR_ROOT_NO_EXCLUDE", self.codes())

    # ④ B 清单缺锚点 → 报出
    def test_04_B_blind_spot_missing(self):
        self.rules.write_text(GOOD_RULES.replace("隐式时间跳", ""), encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("B_BLIND_SPOT_MISSING", self.codes())

    # ⑤ B 防线缺锚点 → 报出
    def test_05_B_defense_missing(self):
        self.rules.write_text(GOOD_RULES.replace("熔断机制", ""), encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("B_DEFENSE_MISSING", self.codes())

    # ⑥ C 非阻断契约被破坏 → 报出
    def test_06_C_non_blocking_missing(self):
        self.probe.write_text(GOOD_PROBE.replace("non_blocking", "blocking"), encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("C_NON_BLOCKING_ANCHOR_MISSING", self.codes())

    # ⑦ D 派工链注入 → 报出
    def test_07_D_pipe_chain_injection(self):
        (self.scan / "gate.py").write_text(
            "subprocess.run(['python3','check_factual_continuity.py','--strict'])\n",
            encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("D_PIPE_CHAIN_STRICT_INJECTION", self.codes())

    # ⑧ 假阳性回归：文档式讨论不算接入（.md 不扫；.py 里只叙述也须不匹配调用模式）
    def test_08_D_false_positive_regression(self):
        (self.scan / "note.md").write_text(
            "讨论：check_factual_continuity 与 --strict 的边界，不是调用。\n", encoding="utf-8")
        (self.scan / "doc.py").write_text(
            "# NOTE: check_factual_continuity 的默认 rc=0；--strict 仅人工开关\n"
            "print('doc')\n", encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("D_PIPE_CHAIN_STRICT_INJECTION", self.codes())

    # ⑨b F 上游读取 findings 后主动拦截 → 报出（票 #109 第 3 问）
    def test_09b_F_upstream_findings_intercept(self):
        (self.scan / "gate.py").write_text(
            "rep = json.load(open('mechanism_verdict_R06_report.json'))\n"
            "if rep['findings']: sys.exit(1)  # 发现形式问题就禁派\n",
            encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("F_UPSTREAM_FINDINGS_INTERCEPT", self.codes())
        # 票 #109 独立审计发现的交付清洁缺陷回归：
        # F 类 finding 必须进入 summary.by_prefix，否则上游按 by_prefix 判读会漏掉 F。
        rep = self.report()
        self.assertIn("F", rep["summary"]["by_prefix"])
        self.assertEqual(rep["summary"]["by_prefix"]["F"], 1)

    # ⑨f by_prefix 覆盖所有 checks 声明前缀（不变量，防「新增判据忘了扩汇总」复发）
    def test_09f_by_prefix_covers_all_checks(self):
        self.run_tool()
        rep = self.report()
        declared = [c.split(" ")[0] for c in rep["checks"]]
        self.assertEqual(set(rep["summary"]["by_prefix"].keys()), set(declared))
        self.assertIn("F", declared)  # F 是票 #109 新增判据，必须声明

    # ⑨c F 假阳性回归：只读 findings 做展示、不做拦截，不算接入
    def test_09c_F_false_positive_regression(self):
        (self.scan / "dashboard.py").write_text(
            "# 审校侧工作台只展示 findings，不参与派工判定\n"
            "print(len(json.load(open('mechanism_verdict_R06_report.json'))['findings']))\n",
            encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("F_UPSTREAM_FINDINGS_INTERCEPT", self.codes())

    # ⑨d B 登记三要素缺一 → 报出（票 #109 第 2 问）
    def test_09d_B_registry_triple_missing(self):
        self.rules.write_text(GOOD_RULES.replace("重新评估的触发条件", ""), encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("B_REGISTRY_TRIPLE_MISSING", self.codes())

    # ⑨e 四态零阻断（票 #109 第 3 问；探针席回执 12 指出原三态为弱断言后校准）：
    #     明确区分「默认干净／严格干净／默认有 finding／严格有 finding」四态。
    #     原实现缺陷：循环 (None, ["--strict"], None) 两态同参、rules 全程被改坏
    #     （没有真正的干净态）、有 finding 态未验证确有 finding。现逐态独立构造。
    #     注意：真实「调用派工闸 check_dispatch.py」由探针席 R07/independent_wiring_audit.py
    #     四态实测承担（两席证据互补、不重复实现）；本测试只证体检工具自身在四态下
    #     non_blocking 契约成立、不产生 D/F 接入告警、派工链脚本逐字节零改动。
    def test_09e_four_states_no_dispatch_block(self):
        dispatch_before = sha(self.scan / "dispatch.py")
        cases = [
            ("S1 默认+干净", None, False),
            ("S2 严格+干净", ["--strict"], False),
            ("S3 默认+有 finding", None, True),
            ("S4 严格+有 finding", ["--strict"], True),
        ]
        for label, extra, broken in cases:
            with self.subTest(state=label):
                # 每态从干净样本重新构造，避免「rules 全程被改坏」的等价态
                self._write_good()
                if broken:
                    self.rules.write_text(
                        GOOD_RULES.replace("隐式时间跳", ""), encoding="utf-8")
                self.run_tool(extra)
                rep = self.report()
                # 非阻断契约在四态下恒成立（票 #109：不能只靠 rc=0 单点自证）
                self.assertTrue(rep["non_blocking"], label)
                self.assertNotIn("F_UPSTREAM_FINDINGS_INTERCEPT", self.codes(), label)
                self.assertNotIn("D_PIPE_CHAIN_STRICT_INJECTION", self.codes(), label)
                # 「有 finding」态必须真的产生 finding，不是空跑
                if broken:
                    self.assertIn("B_BLIND_SPOT_MISSING", self.codes(), label)
                    self.assertEqual(rep["verdict"], "WARN_NON_BLOCKING", label)
                else:
                    self.assertEqual(rep["summary"]["total"], 0, label)
                    self.assertEqual(rep["verdict"], "PASS", label)
                # 派工链脚本逐字节零改动（只读零副作用），每态独立核验
                self.assertEqual(sha(self.scan / "dispatch.py"), dispatch_before, label)

    # ⑨ E 交付物冻结缺锚点 → 报出
    def test_09_E_frozen_missing(self):
        self.rules.write_text(GOOD_RULES.replace("不新增写手交付物", ""), encoding="utf-8")
        r = self.run_tool()
        self.assertEqual(r.returncode, 0)
        self.assertIn("E_FROZEN_DELIVERABLE_MISSING", self.codes())

    # ⑩ --strict 可分离：默认 0，strict 1
    def test_10_strict_separable(self):
        self.rules.write_text(GOOD_RULES.replace("隐式时间跳", ""), encoding="utf-8")
        self.assertEqual(self.run_tool().returncode, 0)
        self.assertEqual(self.run_tool(["--strict"]).returncode, 1)
        self.assertTrue(self.report()["strict"])

    # ⑪ 只读零副作用
    def test_11_readonly_zero_side_effect(self):
        targets = [self.rules, self.cfg, self.probe, self.scan / "dispatch.py"]
        before = {p: sha(p) for p in targets}
        self.run_tool()
        self.run_tool(["--strict"])
        after = {p: sha(p) for p in targets}
        self.assertEqual(before, after)

    # ⑫ 参数缺失 rc=3
    def test_12_missing_file_rc3(self):
        r = subprocess.run([sys.executable, str(TOOL),
                            "--rules", str(self.root / "nope.md"),
                            "--config", str(self.cfg),
                            "--probe-script", str(self.probe)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 3)

    # ⑬ 报告字段完整
    def test_13_report_schema(self):
        self.run_tool()
        rep = self.report()
        for k in ("tool", "inputs", "checks", "findings", "summary",
                  "non_blocking", "strict", "verdict"):
            self.assertIn(k, rep)
        for k in ("rules", "config", "probe_script"):
            self.assertEqual(len(rep["inputs"][k]["sha256"]), 64)

    # ⑭ 对仓库真实文件实跑 PASS（自洽性）
    def test_14_real_repo_files_pass(self):
        real_rules = REPO / "system" / "external-model-mechanism-verdict-recheck.md"
        real_cfg = MECH / "factual_continuity_config.json"
        real_probe = REPO / "system" / "scripts" / "check_factual_continuity.py"
        real_scan = REPO / "system" / "scripts"
        if not (real_rules.is_file() and real_cfg.is_file() and real_probe.is_file()):
            self.skipTest("真实文件尚未就位")
        r = subprocess.run([sys.executable, str(TOOL),
                            "--rules", str(real_rules), "--config", str(real_cfg),
                            "--probe-script", str(real_probe),
                            "--scan-dir", str(real_scan),
                            "--out", str(self.out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        rep = self.report()
        self.assertEqual(rep["verdict"], "PASS", json.dumps(rep["findings"], ensure_ascii=False))
        self.assertTrue(rep["non_blocking"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
