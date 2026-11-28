#!/usr/bin/env python3
"""check_bash_var_boundary 的契约测试。

这份检查守的是一个只在本机（bash 3.2 + UTF-8 locale）出现、在 CI（Linux 新版 bash）上不会显现的缺陷，
所以它的价值全在「判得准」：该报的必报、不该报的不报。这里用夹具逐条钉住，并对真实仓库做一次全量扫描。

另外用本机 /bin/bash 实跑两种写法，直接展示缺陷与修法（机器不是 bash 3.2 时该用例自动跳过，不影响其余用例）。
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_bash_var_boundary as cb  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


def lines(text):
    return cb.find_violations(text)


class DetectorTests(unittest.TestCase):
    def test_1_double_quoted_variable_followed_by_fullwidth_punct_is_reported(self):
        self.assertEqual(lines('echo "状态 rc=$rc：完成"\n'), [(1, "rc", "：")])

    def test_2_bare_variable_followed_by_cjk_is_reported(self):
        self.assertEqual(lines("echo 收到$DC（旧验收失效）\n"), [(1, "DC", "（")])

    def test_3_two_on_one_line_are_both_reported(self):
        self.assertEqual(lines('echo "FAIL 远端读不到 $P @ $REF（$REPO）→ 不存在"\n'),
                         [(1, "REF", "（"), (1, "REPO", "）")])

    def test_4_braced_form_is_fine(self):
        self.assertEqual(lines('echo "状态 rc=${rc}：完成"\n'), [])
        self.assertEqual(lines('echo "[COMMITTED] commit ${HEAD}（blob 一致）。"\n'), [])

    def test_5_special_parameters_are_not_affected(self):
        self.assertEqual(lines('echo "a$1）b $?）c $@）d $#）e $$）f"\n'), [])

    def test_6_comments_are_ignored(self):
        self.assertEqual(lines('# echo "状态 rc=$rc：完成"\n'), [])
        self.assertEqual(lines('rc=V  # 说明：rc=$rc：完成\n'), [])

    def test_7_single_quoted_literals_are_ignored(self):
        self.assertEqual(lines("awk 'BEGIN{print \"$x）\"}'\n"), [])
        # 多行 awk 程序：单引号状态跨行
        self.assertEqual(lines("awk '\n  { print \"$NF）\" }\n' file\n"), [])

    def test_7b_escaped_quote_does_not_open_a_single_quoted_region(self):
        # shell 文本：echo a\'$x）b —— 反斜杠转义的单引号不开启单引号区，$x 仍是展开
        self.assertEqual(lines("echo a\\'$x）b" + "\n"), [(1, "x", "）")])

    def test_8_real_bash_shows_the_defect_and_the_fix(self):
        bash = "/bin/bash"
        if not os.path.exists(bash):
            self.skipTest("没有 /bin/bash")
        ver = subprocess.run([bash, "--version"], capture_output=True, text=True).stdout
        if not ver.startswith("GNU bash, version 3.2"):
            self.skipTest("不是 bash 3.2，缺陷不显现")
        env = {**os.environ, "LC_ALL": "en_US.UTF-8", "LANG": "en_US.UTF-8"}
        bad = subprocess.run([bash, "-c", 'rc=V; echo "状态 rc=$rc：完成"'], capture_output=True, text=True,
                            errors="replace", env=env)
        good = subprocess.run([bash, "-c", 'rc=V; echo "状态 rc=${rc}：完成"'], capture_output=True, text=True, env=env)
        self.assertEqual(good.stdout.strip(), "状态 rc=V：完成")
        self.assertNotIn("rc=V", bad.stdout)          # 坏写法：值丢了
        self.assertNotIn("：", bad.stdout)            # 连后面的标点也丢了


class RepoAndCliTests(unittest.TestCase):
    def test_9_repository_is_clean(self):
        self.assertEqual(cb.scan_tree(REPO), [])

    def test_10_cli_exit_codes(self):
        tmp = Path(tempfile.mkdtemp(prefix="bash-boundary-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        bad = tmp / "a.sh"
        bad.write_text('echo "状态 rc=$rc：完成"\n', encoding="utf-8")
        r = subprocess.run([sys.executable, str(REPO / "scripts" / "check_bash_var_boundary.py"), "--root", str(tmp)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("a.sh:1  $rc：", r.stdout)
        bad.write_text('echo "状态 rc=${rc}：完成"\n', encoding="utf-8")
        r = subprocess.run([sys.executable, str(REPO / "scripts" / "check_bash_var_boundary.py"), "--root", str(tmp)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("[PASS]", r.stdout)

    def test_11_scans_install_sh_too(self):
        tmp = Path(tempfile.mkdtemp(prefix="bash-boundary-")
                   ).resolve()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "sk" / "install.sh").parent.mkdir()
        (tmp / "sk" / "install.sh").write_text('echo "ok  synced → $DST（备注）"\n', encoding="utf-8")
        self.assertEqual([f[:2] for f in cb.scan_tree(tmp)], [("sk/install.sh", 1)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
