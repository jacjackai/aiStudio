#!/usr/bin/env python3
"""check_bash_var_boundary 的契约测试。

这份检查守的是一个只在本机（bash 3.2 + UTF-8 locale）出现、在 CI（Linux 新版 bash）上不会显现的缺陷，
所以它的价值全在「判得准」：该报的必报、不该报的不报。这里用夹具逐条钉住，并对真实仓库做一次全量扫描。

夹具覆盖的 bash 行为，每一种都先在本机 bash 3.2 上实测过再写成断言：
普通代码里的引号与注释、反斜杠续行、转义的反斜杠、here-document 正文（引号与 # 都是字面量、续行照样拼接）、
定界符加引号的 here-document（不展开）、两个 here-document 排队、here-string。

另外用本机 /bin/bash 实跑坏写法与修法，直接展示缺陷（机器不是 bash 3.2 时该用例自动跳过，不影响其余用例）。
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

    def test_7c_escaped_dollar_is_not_an_expansion(self):
        # shell 文本：echo "a\$x：b" —— \$ 是字面量美元符
        self.assertEqual(lines('echo "a\\$x：b"\n'), [])


class ContinuationTests(unittest.TestCase):
    def test_12_continuation_inside_double_quotes_is_reported_on_the_first_line(self):
        # shell 文本（两物理行）：echo "状态 rc=$rc\   ⏎   ：完成"     bash 先把 \＋换行去掉
        self.assertEqual(lines('echo "状态 rc=$rc\\\n：完成"\n'), [(1, "rc", "：")])

    def test_13_bare_continuation_is_reported(self):
        self.assertEqual(lines("echo 状态=$x\\\n（完成）\n"), [(1, "x", "（")])

    def test_14_two_trailing_backslashes_are_an_escaped_backslash_not_a_continuation(self):
        # 行尾两个反斜杠：第一个转义第二个，换行是真实的换行，$x 后面是字面量反斜杠——没有缺陷
        self.assertEqual(lines('x=V; echo "a$x\\\\\n：b"\n'), [])

    def test_15_backslash_newline_inside_single_quotes_is_literal(self):
        self.assertEqual(lines("awk 'BEGIN{print \"$x\\\n：\"}'\n"), [])

    def test_15b_backslash_newline_inside_single_quotes_still_counts_as_a_line(self):
        # 单引号里的反斜杠是字面量：那个换行是真实的换行，后面的违规应报在第 5 行
        text = "awk '" + "\n" + '{ print "a\\\nb" }' + "\n" + "' file" + "\n" + '"$x："' + "\n"
        self.assertEqual(len(text.split("\n")), 6)
        self.assertEqual(lines(text), [(5, "x", "：")])

    def test_15c_backslash_before_closing_single_quote_is_literal(self):
        # 单引号里的反斜杠不转义后面的单引号：awk 'a\' 之后的单引号照常闭合，下一行仍按代码检查
        self.assertEqual(lines("awk 'a\\'" + "\n" + '"$x：b"' + "\n"), [(2, "x", "：")])

    def test_16_line_number_is_the_physical_line_of_the_variable(self):
        self.assertEqual(lines('echo \\\n  "状态 $x：ok"\n'), [(2, "x", "：")])


class HeredocTests(unittest.TestCase):
    def test_17_unquoted_heredoc_body_quotes_and_hash_are_literal_and_continuations_join(self):
        text = (
            "cat <<EOF\n"
            "旧 '$x：'\n"
            "# 注 $y：行\n"
            "续 $z\\\n"
            "（完成）\n"
            "EOF\n"
            "echo \"$w：after\"\n"
        )
        self.assertEqual(lines(text), [(2, "x", "："), (3, "y", "："), (4, "z", "（"), (7, "w", "：")])

    def test_18_quoted_delimiter_heredoc_is_not_expanded(self):
        text = "cat <<'EOF'\n$x：\nEOF\necho \"$y：b\"\n"
        self.assertEqual(lines(text), [(4, "y", "：")])

    def test_19_dash_delimiter_strips_leading_tabs_and_code_after_body_is_scanned(self):
        text = "cat <<-EOF\n\t$x：a\n\tEOF\necho \"$y：b\"\necho '$z：c'\n"
        self.assertEqual(lines(text), [(2, "x", "："), (4, "y", "：")])

    def test_20_two_heredocs_queued_on_one_line(self):
        text = "cat <<A <<B\n$a：1\nA\n$b：2\nB\n"
        self.assertEqual(lines(text), [(2, "a", "："), (4, "b", "：")])

    def test_20b_second_queued_heredoc_is_scanned_as_a_body(self):
        text = "cat <<'A' <<B\n'$a：1'\nA\n'$b：2'\nB\n"
        self.assertEqual(lines(text), [(4, "b", "：")])

    def test_21_here_string_is_not_a_heredoc(self):
        self.assertEqual(lines('cat <<< "a$x：b"\n'), [(1, "x", "：")])
        self.assertEqual(lines("cat <<< 'a$x：b'\n"), [])
        self.assertEqual(lines("cat <<< 'EOF'\necho \"$y：\"\n"), [(2, "y", "：")])


    def test_23_escaped_dollar_inside_unquoted_heredoc_is_not_an_expansion(self):
        text = "cat <<EOF" + "\n" + 'a\\$x：b' + "\n" + "EOF" + "\n"
        self.assertEqual(lines(text), [])

    def test_24_here_string_at_start_of_line_and_mid_line_are_both_not_heredocs(self):
        self.assertEqual(lines("<<< 'EOF'\necho \"$y：\"\n"), [(2, "y", "：")])
        self.assertEqual(lines("true; cat <<< 'EOF'\necho \"$y：\"\n"), [(2, "y", "：")])


class RealBashTests(unittest.TestCase):
    def _bash32(self):
        bash = "/bin/bash"
        if not os.path.exists(bash):
            return None
        ver = subprocess.run([bash, "--version"], capture_output=True, text=True).stdout
        return bash if ver.startswith("GNU bash, version 3.2") else None

    def _run(self, bash, script):
        env = {**os.environ, "LC_ALL": "en_US.UTF-8", "LANG": "en_US.UTF-8"}
        r = subprocess.run([bash, "-c", script], capture_output=True, text=True, errors="replace", env=env)
        return r.returncode, r.stdout + r.stderr

    def test_8_real_bash_shows_the_defect_and_the_fix(self):
        bash = self._bash32()
        if not bash:
            self.skipTest("不是 bash 3.2，缺陷不显现")
        rc_bad, out_bad = self._run(bash, 'rc=V; echo "状态 rc=$rc：完成"')
        rc_good, out_good = self._run(bash, 'rc=V; echo "状态 rc=${rc}：完成"')
        self.assertEqual((rc_good, out_good.strip()), (0, "状态 rc=V：完成"))
        self.assertNotIn("rc=V", out_bad)          # 坏写法：值丢了
        self.assertNotIn("：", out_bad)            # 连后面的标点也丢了
        # set -u 下：坏写法崩、好写法正常退出
        rc_u_bad, out_u_bad = self._run(bash, 'set -u; rc=V; echo "状态 rc=$rc：完成"')
        rc_u_good, out_u_good = self._run(bash, 'set -u; rc=V; echo "状态 rc=${rc}：完成"')
        self.assertNotEqual(rc_u_bad, 0)
        self.assertIn("unbound variable", out_u_bad)
        self.assertEqual((rc_u_good, out_u_good.strip()), (0, "状态 rc=V：完成"))

    def test_22_real_bash_continuation_has_the_same_defect(self):
        bash = self._bash32()
        if not bash:
            self.skipTest("不是 bash 3.2，缺陷不显现")
        rc_bad, out_bad = self._run(bash, 'rc=V; echo "状态 rc=$rc\\\n：完成"')
        rc_good, out_good = self._run(bash, 'rc=V; echo "状态 rc=${rc}\\\n：完成"')
        self.assertEqual((rc_good, out_good.strip()), (0, "状态 rc=V：完成"))
        self.assertNotIn("rc=V", out_bad)
        # 行尾两个反斜杠不是续行：没有缺陷
        rc_two, out_two = self._run(bash, 'x=V; echo "a$x\\\\\n：b"')
        self.assertEqual(rc_two, 0)
        self.assertIn("aV", out_two)
        # 未加引号的 here-document 正文：单引号是字面量，照样丢值
        rc_hd, out_hd = self._run(bash, "x=V; cat <<EOF\n'$x：'\nEOF\n")
        self.assertEqual(rc_hd, 0)
        self.assertNotIn("V", out_hd)


class RepoAndCliTests(unittest.TestCase):
    def _tmp(self):
        tmp = Path(tempfile.mkdtemp(prefix="bash-boundary-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        return tmp

    def _cli(self, root):
        return subprocess.run([sys.executable, str(REPO / "scripts" / "check_bash_var_boundary.py"), "--root", str(root)],
                             capture_output=True, text=True)

    def test_9_repository_is_clean(self):
        self.assertEqual(cb.scan_tree(REPO), [])

    def test_10_cli_exit_codes(self):
        tmp = self._tmp()
        bad = tmp / "a.sh"
        bad.write_text('echo "状态 rc=$rc：完成"\n', encoding="utf-8")
        r = self._cli(tmp)
        self.assertEqual(r.returncode, 1)
        self.assertIn("a.sh:1  $rc：", r.stdout)
        bad.write_text('echo "状态 rc=${rc}：完成"\n', encoding="utf-8")
        r = self._cli(tmp)
        self.assertEqual(r.returncode, 0)
        self.assertIn("[PASS]", r.stdout)

    def test_11_scans_install_sh_too(self):
        tmp = self._tmp()
        (tmp / "sk" / "install.sh").parent.mkdir()
        (tmp / "sk" / "install.sh").write_text('echo "ok  synced → $DST（备注）"\n', encoding="utf-8")
        self.assertEqual([f[:2] for f in cb.scan_tree(tmp)], [("sk/install.sh", 1)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
