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

# 仓库根取闸门自己的判定结果（git toplevel ＋ 标记断言），不再按目录深度反推：
# 本件 2026-12-03 随闸门迁入 system/scripts/，`parent.parent` 会指到 system/。
REPO = cb.ROOT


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
        # 词中间的 # 不是注释
        self.assertEqual(lines("echo a#b $x：c\n"), [(1, "x", "：")])
        self.assertEqual(lines("echo \"a\"#b $x：c\n"), [(1, "x", "：")])
        # 操作符 ; & | ( ) 之后紧跟的 # 是注释（bash 实测）；} 之后的不算
        self.assertEqual(lines("(echo a)#b $x：c\n"), [])
        self.assertEqual(lines("echo a |#b $x：c\n"), [])
        self.assertEqual(lines("f() { echo a; }#b $x：c\n"), [(1, "x", "：")])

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


    def test_25_quoted_delimiter_backslash_newline_is_not_a_continuation(self):
        # 定界符加了引号：正文里的反斜杠换行是字面量，下一行就是结束符；后面的代码照常检查
        text = "after=V; cat <<'EOF'" + "\n" + "literal\\" + "\n" + "EOF" + "\n" + 'echo "after=$after：x"' + "\n"
        self.assertEqual(lines(text), [(4, "after", "：")])

    def test_25b_quoted_delimiter_body_is_never_reported_even_with_dangerous_text(self):
        text = "cat <<'EOF'" + "\n" + "a\\" + "\n" + "b $q： $r\\" + "\n" + "EOF" + "\n" + 'echo "$y：z"' + "\n"
        self.assertEqual(lines(text), [(5, "y", "：")])

    def test_26_numeric_delimiter_body_is_expanded(self):
        self.assertEqual(lines("x=V; cat <<1" + "\n" + "'$x：'" + "\n" + "1" + "\n"), [(2, "x", "：")])

    def test_27_other_legal_delimiters(self):
        # 带连字符的定界符：未加引号，正文展开
        self.assertEqual(lines("x=V; cat <<EOF-1" + "\n" + "'$x：'" + "\n" + "EOF-1" + "\n"), [(2, "x", "：")])
        # 一部分加引号：正文不展开；正文结束后恢复代码检查
        self.assertEqual(lines('x=V; cat <<E"O"F' + "\n" + "'$x：'" + "\n" + "EOF" + "\n" + 'echo "$y：z"' + "\n"),
                         [(4, "y", "：")])
        # 加引号的定界符里可以有空格
        self.assertEqual(lines("cat <<'a b'" + "\n" + "'$x：'" + "\n" + "a b" + "\n" + 'echo "$y：z"' + "\n"),
                         [(4, "y", "：")])
        # 定界符后面还可以跟别的参数：cat <<A /dev/null —— 定界符是 A，正文照样展开
        self.assertEqual(lines("x=V; cat <<A /dev/null" + "\n" + "'$x：'" + "\n" + "A" + "\n"), [(2, "x", "：")])

    def test_28_unquoted_delimiter_continuation_swallows_the_delimiter_line(self):
        # 未加引号：正文行尾的反斜杠把下一行拼进来，那一行就不再是结束符（与 bash 实测一致）
        text = "cat <<EOF" + "\n" + "literal\\" + "\n" + "EOF" + "\n" + "'$q：'" + "\n"
        self.assertEqual(lines(text), [(4, "q", "：")])

    def test_29_unrecognisable_heredoc_delimiters_are_reported_not_skipped(self):
        for text, snip in [("cat <<$D" + "\n" + "'$x：'" + "\n" + "ZZ" + "\n", "<<$D"),
                           ("cat <<EOF$X" + "\n" + "'$x：'" + "\n", "<<EOF$X"),
                           ("cat <<\\" + "\n" + "'$x：'" + "\n", "<<\\"),
                           ("cat <<`echo A`" + "\n" + "'$x：'" + "\n", "<<`echo"),
                           ("cat <<A~B" + "\n" + "'$x：'" + "\n", "<<A~B"),
                           ("cat <<" + "\n" + "'$x：'" + "\n", "<<"),
                           ('cat <<E"$X"F' + "\n" + "'$x：'" + "\n", '<<E"$X"F')]:
            with self.subTest(snippet=snip):
                self.assertEqual(lines(text), [(1, snip, cb.UNSUPPORTED)])
        # 定界符里的引号没闭合：既报定界符无法识别，也报引号没闭合
        for text, snip, quote in [("cat <<'EOF" + "\n" + "body" + "\n", "<<'EOF", "单引号没有闭合"),
                                  ('cat <<"EOF' + "\n" + "body" + "\n", '<<"EOF', "双引号没有闭合")]:
            with self.subTest(snippet=snip):
                self.assertEqual(lines(text), [(1, snip, cb.UNSUPPORTED), (1, quote, cb.UNSUPPORTED)])

    def test_29b_line_numbers_survive_a_delimiter_word_that_spans_lines(self):
        # 引号串里有换行：定界符 word 跨行。认不出时照常报错，报错记在 `<<` 所在行，之后的行号不乱
        text = "cat <<'E" + "\n" + "O'~" + "\n" + 'echo "$x：y"' + "\n"
        self.assertEqual(lines(text), [(1, "<<'E⏎O'~", cb.UNSUPPORTED), (3, "x", "：")])

    def test_50_backslash_newline_inside_a_double_quoted_delimiter_is_removed(self):
        # LEAD 第三轮阻塞：cat <<"EO⏎F" 的定界符是 EOF（双引号里的反斜杠换行被去掉）。正文在 EOF 行结束，后面的代码照常检查
        text = ('after=V; cat <<"EO\\' + "\n" + 'F"' + "\n" + "'$x：1'" + "\n" + "EOF" + "\n"
                + 'echo "after=$after：x"' + "\n")
        self.assertEqual(lines(text), [(5, "after", "：")])
        # 双引号里反斜杠只在 " \ $ ` 之前是转义；别的字符前原样保留
        text = ("cat <<\"EO\\QF\"" + "\n" + "'$x：1'" + "\n" + "EO\\QF" + "\n" + 'echo "$y：z"' + "\n")
        self.assertEqual(lines(text), [(4, "y", "：")])
        text = ("cat <<\"E\\\"OF\"" + "\n" + "'$x：1'" + "\n" + "E\"OF" + "\n" + 'echo "$y：z"' + "\n")
        self.assertEqual(lines(text), [(4, "y", "：")])
        # 单引号里反斜杠是字面量：定界符里带着反斜杠和换行，永远等不到，正文一直到文件末尾（与 bash 一致）
        text = ("cat <<'EO\\" + "\n" + "F'" + "\n" + "'$x：1'" + "\n" + "EOF" + "\n" + 'echo "$y：z"' + "\n")
        self.assertEqual(lines(text), [])
        # 不加引号的定界符里出现反斜杠：认不出就报错
        self.assertEqual(lines("cat <<EO\\\nF\n"), [(1, "<<EO\\", cb.UNSUPPORTED)])
        self.assertEqual(lines("cat <<EO\\F\n"), [(1, "<<EO\\F", cb.UNSUPPORTED)])

    def test_23_escaped_dollar_inside_unquoted_heredoc_is_not_an_expansion(self):
        text = "cat <<EOF" + "\n" + 'a\\$x：b' + "\n" + "EOF" + "\n"
        self.assertEqual(lines(text), [])

    def test_24_here_string_at_start_of_line_and_mid_line_are_both_not_heredocs(self):
        self.assertEqual(lines("<<< 'EOF'\necho \"$y：\"\n"), [(2, "y", "：")])
        self.assertEqual(lines("true; cat <<< 'EOF'\necho \"$y：\"\n"), [(2, "y", "：")])


class ContextTests(unittest.TestCase):
    def test_32_body_starts_after_the_newline_that_ends_the_command_not_inside_a_multiline_single_quoted_word(self):
        # 命令里的单引号串跨行：引号里的 $x 是字面量；正文从这一行结束之后才开始
        text = "cat <<EOF 'a" + "\n" + "$x：b'" + "\n" + "EOF" + "\n" + 'echo "$y：z"' + "\n"
        self.assertEqual(lines(text), [(4, "y", "：")])

    def test_33_body_starts_after_the_newline_that_ends_the_command_not_inside_a_multiline_double_quoted_word(self):
        # 双引号串同理：bash 把 "a⏎b" 当成一个跨行的词，第 2 行还是命令的一部分（单引号里的 $x 不展开）
        text = "cat <<EOF \"a" + "\n" + "b\" '$x：c'" + "\n" + "EOF" + "\n" + 'echo "$y：z"' + "\n"
        self.assertEqual(lines(text), [(4, "y", "：")])

    def test_34_arithmetic_context_is_not_a_heredoc(self):
        # $(( … << … )) 里的 << 是左移：后面的代码照常检查（单引号里的 $q 是字面量，不报）
        self.assertEqual(lines("n=$(( 1 << 2 ))" + "\n" + "echo '$q：literal'" + "\n"), [])
        self.assertEqual(lines("n=$(( 1 << 2 ))" + "\n" + 'echo "n=$n：ok"' + "\n"), [(2, "n", "：")])
        # 内层括号配平：内层的 ) 不结束算术上下文
        self.assertEqual(lines("n=$(( f(1) + 2 << 3 ))" + "\n" + "echo '$q：literal'" + "\n"), [])
        self.assertEqual(lines("n=$(( f((1)) + (2 << 3) ))" + "\n" + "echo '$q：literal'" + "\n"), [])
        # 参数展开的默认值里带一个落单的 )：不结束算术上下文
        self.assertEqual(lines("n=$(( ${x:-')'} + 1 << 2 ))" + "\n" + "echo '$q：literal'" + "\n"), [])
        # 算术命令，跟在 if / while 后面
        text = ("if (( n << 1 )); then" + "\n" + "  echo '$q：literal'" + "\n" + "fi" + "\n"
                + "while (( n >> 1 )); do echo '$r：lit'; done" + "\n" + 'echo "$y：z"' + "\n")
        self.assertEqual(lines(text), [(5, "y", "：")])
        # 算术表达式里的 $name 不按本规则检查
        self.assertEqual(lines("n=$(( $x：1 ))" + "\n"), [])
        # 算术上下文里的换行不开始 here-document 正文；上下文结束后 here-document 照常识别
        text = ("n=$(( 1 +" + "\n" + "2 << 3 ))" + "\n" + "cat <<'EOF'" + "\n" + "'$q：1'" + "\n" + "EOF" + "\n"
                + 'echo "$y：z"' + "\n")
        self.assertEqual(lines(text), [(6, "y", "：")])
        # 算术上下文里的反斜杠续行照常计行号
        self.assertEqual(lines("n=$(( 1 + \\\n 2 << 3 ))" + "\n" + 'echo "$y：z"' + "\n"), [(3, "y", "：")])

    def test_37_unclosed_quote_or_arithmetic_context_is_reported(self):
        # 认不出就报错：到文件末尾引号或 (( 还没闭合，后面的内容闸门没法可靠解析
        self.assertEqual(lines("echo 'abc" + "\n" + 'echo "$x：b"' + "\n"), [(1, "单引号没有闭合", cb.UNSUPPORTED)])
        self.assertEqual(lines('echo "abc' + "\n" + "echo ok" + "\n"), [(1, "双引号没有闭合", cb.UNSUPPORTED)])
        self.assertEqual(lines("n=$(( 1 +" + "\n" + 'echo "$x：b"' + "\n"), [(1, "(( 没有闭合", cb.UNSUPPORTED)])
        # 行号记在开引号所在的行；闭合了就不报
        self.assertEqual(lines("echo ok" + "\n" + "echo 'abc" + "\n"), [(2, "单引号没有闭合", cb.UNSUPPORTED)])
        self.assertEqual(lines("echo 'a'b\"c\"" + "\n" + "n=$(( 1 + 2 ))" + "\n"), [])
        # 引号里的 (( 不是算术上下文
        self.assertEqual(lines('echo "(( 1" $q：x' + "\n"), [(1, "q", "：")])

    def test_38_command_substitution_is_its_own_context(self):
        # 双引号里的 $( … )：里面是一层新的上下文——引号各自配对，here-document 照常识别
        # （nudge.sh 的 paste_js="$(python3 - "$msg" <<'PY' … )" 就是这个形状：正文里的引号和 (( 都不算代码）
        text = ('x=V; body="$(cat <<\'PY\'' + "\n"
                + 'print("(() => { const e = x.closest(\'form\') })()")  # 正文里的 $q：x 不展开' + "\n"
                + "PY" + "\n" + ')"' + "\n" + 'echo "bad=$body：ok"' + "\n")
        self.assertEqual(lines(text), [(5, "body", "：")])
        # 未加引号的定界符：正文照样展开
        text = ('n=$( (cat <<EOF' + "\n" + "'$x：1'" + "\n" + "EOF" + "\n" + ") )" + "\n"
                + 'echo "$y：z"' + "\n")
        self.assertEqual(lines(text), [(2, "x", "："), (5, "y", "：")])
        # 命令替换里的引号与外层无关；括号配平之后才回到外层
        self.assertEqual(lines('p="$(ref \'button "思考"$\')"' + "\n" + 'echo "$y：z"' + "\n"), [(2, "y", "：")])
        self.assertEqual(lines('ROOT="${X:-$(cd "$(dirname "$0")" && pwd)}"' + "\n" + 'echo "$y：z"' + "\n"),
                         [(2, "y", "：")])
        self.assertEqual(lines("echo \"$(echo \"$x：a\")\"" + "\n" + 'echo "$y：z"' + "\n"), [(1, "x", "："), (2, "y", "：")])
        self.assertEqual(lines('x="$( f(1); cat <<\'PY\'' + "\n" + "'$y：1'" + "\n" + "PY" + "\n" + ')"' + "\n"), [])
        # 上下文里的引号之内出现的 ) 不算闭合：闭合之后才回到外层
        self.assertEqual(lines("x=\"$(echo \"a)b\")\" '$q：lit'" + "\n"), [])
        self.assertEqual(lines("x=$(echo 'a)b') \"$q：lit\"" + "\n"), [(1, "q", "：")])
        self.assertEqual(lines('x="$(echo "a)b")"' + "\n" + 'echo "$y：z"' + "\n"), [(2, "y", "：")])

    def test_39_double_paren_is_arithmetic_only_at_command_position(self):
        self.assertEqual(lines("x=1; (( x << 1 )); echo \"$y：z\"\n"), [(1, "y", "：")])
        self.assertEqual(lines("f() (( 1 )); echo '$q：lit'; echo \"$y：z\"\n"), [(1, "y", "：")])
        text = ("! (( 0 )) && echo '$q：lit'" + "\n" + "for (( i=0; i<3; i++ )); do echo '$r：lit'; done" + "\n"
                + 'echo "$y：z"' + "\n")
        self.assertEqual(lines(text), [(3, "y", "：")])
        # 不在命令位置的 (( 不是算术命令（如 [[ ]] 里的通配模式）：里面的内容照常检查
        self.assertEqual(lines("[[ $x == @((a)|b) ]]" + "\n" + 'echo "$y：z"' + "\n"), [(2, "y", "：")])

    def test_40_unclosed_command_substitution_is_reported(self):
        # 外层的双引号和里面的 $( 都没闭合：两处都报
        self.assertEqual(lines('echo "$(cat file' + "\n" + 'echo "$y：z"' + "\n"),
                         [(2, "y", "："), (1, "双引号没有闭合", cb.UNSUPPORTED), (1, "$( 没有闭合", cb.UNSUPPORTED)])
        self.assertEqual(lines("echo \"$(cat <<'PY'" + "\n" + "body" + "\n"),
                         [(1, "双引号没有闭合", cb.UNSUPPORTED), (1, "$( 没有闭合", cb.UNSUPPORTED)])

    def test_44_expanding_body_honours_command_substitution_and_backticks_on_the_same_line(self):
        # 会展开的正文里，$( … ) 与反引号之内按代码解析：单引号是字面量，双引号照常展开
        text = ("x=V" + "\n" + "cat <<EOF" + "\n" + "a $(echo '$x：y') b" + "\n" + 'c $(echo "$x：z") d' + "\n"
                + "EOF" + "\n")
        self.assertEqual(lines(text), [(4, "x", "：")])
        text = "cat <<EOF" + "\n" + "a `echo '$x：y'` b" + "\n" + "c `echo $x：z` d" + "\n" + "EOF" + "\n"
        self.assertEqual(lines(text), [(3, "x", "：")])
        # 正文里 ${…} 之内的引号不保护，$'…' 也不是 ANSI-C 引号：都照样展开
        self.assertEqual(lines("cat <<EOF" + "\n" + "${u:-'$x：y'} $'$x：z'" + "\n" + "EOF" + "\n"),
                         [(2, "x", "："), (2, "x", "：")])

    def test_45_in_body_a_command_substitution_cannot_span_lines(self):
        # bash 一个物理行一个物理行地读正文：一行之内开的 $( … )／反引号跨行就是错的；中间那行照样可以是定界符
        mark = "$( … ) 或反引号开在 here-document 的一行之内、却跨到了行外"
        for mid in ["a $(echo hi", "a `echo hi"]:
            text = "cat <<EOF" + "\n" + mid + "\n" + "EOF" + "\n" + 'echo "$y：z"' + "\n"
            self.assertEqual(lines(text), [(2, mark, cb.UNSUPPORTED), (4, "y", "：")])
        # 正文一行之内、命令替换里的 here-document：bash 里它的正文是空的，不当成待开始的正文
        # （外层正文结束之后是普通代码：单引号里的 $q： 是字面量。若误把它当成另一段正文，这里就会报）
        self.assertEqual(lines("cat <<EOF" + "\n" + "a $(cat <<PY) b" + "\n" + "EOF" + "\n" + 'echo "$y：z"' + "\n"),
                         [(4, "y", "：")])
        self.assertEqual(lines("cat <<EOF" + "\n" + "a $(cat <<PY) b" + "\n" + "EOF" + "\n" + "echo '$q：lit'" + "\n"), [])
        # 它跨到行外（bash 其实支持）或带引号正文里的同一行：前者本检查不解析、照实报错；后者是字面量
        text = "cat <<EOF" + "\n" + "a $(cat <<PY" + "\n" + "inner" + "\n" + "PY" + "\n" + ") b" + "\n" + "EOF" + "\n"
        self.assertEqual(lines(text), [(2, mark, cb.UNSUPPORTED)])
        self.assertEqual(lines("cat <<'EOF'" + "\n" + "a $(cat <<PY) b" + "\n" + "EOF" + "\n"), [])

    def test_46_ansi_c_quoting_is_one_literal_word(self):
        # 代码里的 $'…'：整体是字面量，里面的反斜杠转义下一个字符；双引号里的 $' 不是 ANSI-C 引号
        self.assertEqual(lines("echo $'a\\'b' \"$y：z\"" + "\n"), [(1, "y", "：")])
        self.assertEqual(lines("echo $'a\\'b $x：y'" + "\n"), [])
        self.assertEqual(lines("echo $'a\nb' \"$y：z\"\n"), [(2, "y", "：")])
        self.assertEqual(lines("echo \"$'a\\'b'\" $y：z" + "\n"), [(1, "y", "：")])
        self.assertEqual(lines("echo $'abc" + "\n"), [(1, "单引号没有闭合", cb.UNSUPPORTED)])

    def test_47_backticks_are_a_context_of_their_own(self):
        self.assertEqual(lines("echo `echo '$x：y'` \"$y：z\"" + "\n"), [(1, "y", "：")])
        self.assertEqual(lines("echo \"a`echo $x：y`b\"" + "\n"), [(1, "x", "：")])
        self.assertEqual(lines("echo `echo \"a\"` '$x：y'" + "\n"), [])
        self.assertEqual(lines("echo `echo hi" + "\n"), [(1, "反引号没有闭合", cb.UNSUPPORTED)])
        # 到文件末尾每一层没闭合的都报（外层和里层的双引号各一个，没回到最外层的 $( 各一个）
        self.assertEqual(lines("echo \"$(echo \"$(a)" + "\n"),
                         [(1, "双引号没有闭合", cb.UNSUPPORTED), (1, "双引号没有闭合", cb.UNSUPPORTED), (1, "$( 没有闭合", cb.UNSUPPORTED)])
        # 正文没等到定界符不算错；包着它的 $( 和双引号照样各报一个
        self.assertEqual(lines("echo \"$(cat <<'PY'" + "\n" + "body" + "\n" + "echo \"$y：z\"" + "\n"),
                         [(1, "双引号没有闭合", cb.UNSUPPORTED), (1, "$( 没有闭合", cb.UNSUPPORTED)])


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


    def test_30_real_bash_quoted_delimiter_ends_at_the_next_line_and_the_code_after_loses_the_value(self):
        bash = self._bash32()
        if not bash:
            self.skipTest("不是 bash 3.2，缺陷不显现")
        rc, out = self._run(bash, "after=V; cat <<'EOF'" + "\n" + "literal\\" + "\n" + "EOF" + "\n" + 'echo "after=$after：x"' + "\n")
        self.assertEqual(rc, 0)
        self.assertIn("literal\\", out)       # 反斜杠是字面量，heredoc 在下一行结束
        self.assertNotIn("after=V", out)      # 之后的 echo 照常执行，值丢了

    def test_35_real_bash_arithmetic_shift_is_not_a_heredoc(self):
        bash = self._bash32()
        if not bash:
            self.skipTest("不是 bash 3.2，缺陷不显现")
        # 上一行的 $(( 1 << 2 )) 不是 here-document：否则这一行 echo 会被吞进正文
        rc_good, out_good = self._run(bash, 'x=V; n=$(( 1 << 2 )); echo "n=${n}：ok"')
        rc_bad, out_bad = self._run(bash, 'x=V; n=$(( 1 << 2 )); echo "n=$n：ok"')
        self.assertEqual((rc_good, out_good.strip()), (0, "n=4：ok"))
        self.assertNotIn("4：ok", out_bad)
        rc, out = self._run(bash, "x=V" + "\n" + "n=$(( 1 << 2 ))" + "\n" + "echo '$q：literal'" + "\n")
        self.assertEqual((rc, out.strip()), (0, "$q：literal"))      # 单引号原样输出，说明这行是普通代码
        # 算术命令同理
        rc, out = self._run(bash, "n=3" + "\n" + "if (( n << 1 )); then echo '$q：literal'; fi" + "\n")
        self.assertEqual((rc, out.strip()), (0, "$q：literal"))

    def test_36_real_bash_multiline_double_quoted_word_does_not_end_the_command(self):
        bash = self._bash32()
        if not bash:
            self.skipTest("不是 bash 3.2，缺陷不显现")
        # "a⏎b" 是一个跨行的词：第 2 行仍是命令的一部分，单引号里的 $x 不展开；正文从第 3 行起
        text = ("x=V; printf '[%s]\\n' <<EOF \"a" + "\n" + "b\" '$x：c'" + "\n" + "EOF" + "\n")
        rc, out = self._run(bash, text)
        self.assertEqual((rc, out.split()), (0, ["[a", "b]", "[$x：c]"]))

    def test_41_real_bash_heredoc_inside_command_substitution_inside_double_quotes(self):
        bash = self._bash32()
        if not bash:
            self.skipTest("不是 bash 3.2，缺陷不显现")
        # body="$(cat <<'PY' … PY)"：定界符加了引号，正文原样；下一行的 $body： 才是丢值的地方
        text = ("x=V" + "\n" + 'body="$(cat <<\'PY\'' + "\n" + "'$x：1'" + "\n" + "PY" + "\n" + ')"' + "\n"
                + 'echo "good=${body}：ok"' + "\n" + 'echo "bad=$body：ok"' + "\n")
        rc, out = self._run(bash, text)
        self.assertEqual(rc, 0)
        self.assertEqual(out.split("\n")[0], "good='$x：1'：ok")
        self.assertNotIn("bad='$x：1'", out.split("\n")[1])
        # 未加引号的定界符：正文照样展开
        text = ("x=V" + "\n" + 'n=$( (cat <<EOF' + "\n" + "'$x：1'" + "\n" + "EOF" + "\n" + ") )" + "\n"
                + 'echo "n=${n}：ok"' + "\n")
        rc, out = self._run(bash, text)
        self.assertEqual(rc, 0)
        self.assertIn("：ok", out)
        self.assertNotIn("V", out)

    def test_48_real_bash_expanding_body_honours_quotes_inside_command_substitution(self):
        bash = self._bash32()
        if not bash:
            self.skipTest("不是 bash 3.2，缺陷不显现")
        text = ("x=V" + "\n" + "cat <<EOF" + "\n" + "a $(echo '$x：y') b" + "\n" + 'c $(echo "$x：z") d' + "\n"
                + "e ${u:-'$x：w'} $'$x：v'" + "\n" + "EOF" + "\n")
        rc, out = self._run(bash, text)
        self.assertEqual(rc, 0)
        got = out.split("\n")
        self.assertEqual(got[0], "a $x：y b")     # $( … ) 里的单引号：字面量
        self.assertNotIn("V", got[1])              # 双引号：丢值
        self.assertNotIn("V", got[2])              # ${…} 里的单引号不保护、$'…' 不是 ANSI-C 引号：丢值

    def test_49_real_bash_ansi_c_quoting_backticks_and_braces_in_code(self):
        bash = self._bash32()
        if not bash:
            self.skipTest("不是 bash 3.2，缺陷不显现")
        rc, out = self._run(bash, "x=V" + "\n" + "echo $'a\\'b' '$x：y'" + "\n" + 'echo `echo "$x：z"`' + "\n")
        self.assertEqual(rc, 0)
        got = out.split("\n")
        self.assertEqual(got[0], "a'b $x：y")      # $'…\'…' 是一个词；单引号里不展开
        self.assertNotIn("V", got[1])              # 反引号里的双引号：照常展开，丢值
        # ${…} 里带引号的默认值：没加引号时单引号管用；在双引号里就不管用了
        rc, out = self._run(bash, "y=V" + "\n" + "echo ${x:-'$y：a'}" + "\n" + 'echo "${x:-\'$y：b\'}"' + "\n")
        self.assertEqual(rc, 0)
        got = out.split("\n")
        self.assertEqual(got[0], "$y：a")
        self.assertNotIn("V", got[1])

    def test_51_real_bash_backslash_newline_inside_a_double_quoted_delimiter_is_removed(self):
        bash = self._bash32()
        if not bash:
            self.skipTest("不是 bash 3.2，缺陷不显现")
        text = ("after=V; cat <<\"EO\\" + "\n" + "F\"" + "\n" + "'$x：1'" + "\n" + "EOF" + "\n"
                + 'echo "good=${after}：x"' + "\n" + 'echo "bad=$after：x"' + "\n")
        rc, out = self._run(bash, text)
        self.assertEqual(rc, 0)
        got = out.split("\n")
        self.assertEqual(got[0], "'$x：1'")          # 定界符加了引号：正文原样
        self.assertEqual(got[1], "good=V：x")        # 正文在 EOF 行结束，下一行是普通代码
        self.assertNotIn("bad=V：x", got[2])         # $after： 丢值

    def test_52_real_bash_a_command_substitution_cannot_span_lines_inside_a_body_line(self):
        bash = self._bash32()
        if not bash:
            self.skipTest("不是 bash 3.2，缺陷不显现")
        # bash 一个物理行一个物理行地读 here-document 正文：正文一行之内开的 $( … )／反引号跨行即出错
        # 普通的 $( … )／反引号跨行：bash 报 bad substitution，正文照常在 EOF 行结束（之后的命令退出码是 0）
        rc, out = self._run(bash, "cat <<EOF" + "\n" + "a $(echo hi" + "\n" + "EOF" + "\n" + "echo after" + "\n")
        self.assertIn("bad substitution", out)
        self.assertIn("after", out)
        rc, out = self._run(bash, "cat <<EOF" + "\n" + "a `echo hi" + "\n" + "EOF" + "\n" + "echo after" + "\n")
        self.assertIn("bad substitution", out)
        # 正文一行之内、命令替换里的 here-document：同一行闭合时正文是空的
        rc, out = self._run(bash, "cat <<EOF" + "\n" + "a $(cat <<PY) b" + "\n" + "EOF" + "\n" + "echo after" + "\n")
        self.assertEqual((rc, out.split("\n")[:2]), (0, ["a  b", "after"]))

    def test_53_real_bash_the_probe_table_of_the_audit(self):
        # 差分审计那张「七枚探针 × 各类位置」的表，在真实 bash 3.2 上逐格实测：
        # 展开了就丢值——输出里既没有 VVV（值），也没有 $pp（字面量）
        bash = self._bash32()
        if not bash:
            self.skipTest("不是 bash 3.2，缺陷不显现")
        sys.path.insert(0, str(REPO / "system" / "scripts"))
        import audit_bash_var_boundary_diff as audit
        constructs = {   # 类别 → (前缀行, 探针插在第几行之前, 后缀行)
            audit.CODE: (["true"], 1, []),
            audit.DQ: (['echo "a'], 1, ['b"']),
            audit.H_PLAIN: (["cat <<EOF"], 1, ["EOF"]),
            audit.H_QUOTED: (["cat <<'EOF'"], 1, ["EOF"]),
        }
        for cls, (pre, at, post) in constructs.items():
            for name, probe, table in audit.PROBES:
                want = table.get(cls)
                if want is None:
                    continue
                with self.subTest(pos=audit.describe(cls), probe=name):
                    text = "\n".join(["pp=VVV"] + pre[:at] + [probe] + pre[at:] + post) + "\n"
                    rc, out = self._run(bash, text)
                    self.assertEqual(rc, 0)
                    literal = "$pp" in out
                    lost = "VVV" not in out and not literal
                    self.assertEqual(lost, want)

    def test_31_real_bash_numeric_delimiter_body_is_expanded(self):
        bash = self._bash32()
        if not bash:
            self.skipTest("不是 bash 3.2，缺陷不显现")
        rc, out = self._run(bash, "x=V; cat <<1" + "\n" + "'$x：'" + "\n" + "1" + "\n")
        self.assertEqual(rc, 0)
        self.assertNotIn("V", out)
        # 定界符后面还可以跟别的参数：cat <<A /dev/null —— 正文照样展开
        rc, out = self._run(bash, "x=V; cat <<A /dev/null" + "\n" + "'$x：'" + "\n" + "A" + "\n")
        self.assertEqual((rc, out.count("V")), (0, 0))


class RepoAndCliTests(unittest.TestCase):
    def _tmp(self):
        tmp = Path(tempfile.mkdtemp(prefix="bash-boundary-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        return tmp

    def _cli(self, root):
        return subprocess.run([sys.executable, str(REPO / "system" / "scripts" / "check_bash_var_boundary.py"), "--root", str(root)],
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

    def test_11b_cli_fails_on_an_unrecognisable_heredoc_with_its_own_message(self):
        tmp = self._tmp()
        (tmp / "h.sh").write_text('cat <<$D' + "\n" + "body" + "\n" + "D" + "\n", encoding="utf-8")
        r = self._cli(tmp)
        self.assertEqual(r.returncode, 1)
        self.assertIn("无法识别", r.stdout)
        self.assertIn("h.sh:1  <<$D", r.stdout)

    def test_42_audit_oracle_judges_the_known_constructs_correctly(self):
        # 差分审计（audit_bash_var_boundary_diff.py）的裁判自检：换了一台机器、换了 bash 版本，裁判也得先证明自己判得准
        r = subprocess.run([sys.executable, str(REPO / "system" / "scripts" / "audit_bash_var_boundary_diff.py"), "--selfcheck"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_43_audit_catches_a_gate_that_reports_nothing(self):
        # 差分审计要双向成立：真闸门在小样本上零不一致；换成一个什么都不报的假闸门，必须抓出来
        sys.path.insert(0, str(REPO / "system" / "scripts"))
        import audit_bash_var_boundary_diff as audit
        tmp = self._tmp()
        (tmp / "s.sh").write_text("x=V\ncat <<'PY'\n'$q：1'\nPY\necho \"a=$x：b\"\n", encoding="utf-8")
        res = audit.audit(tmp / "s.sh")
        self.assertEqual((res["n"], res["diff"]), (5, []))

        class Blind:
            UNSUPPORTED = cb.UNSUPPORTED

            @staticmethod
            def find_violations(text):
                return []

        real, audit.cb = audit.cb, Blind
        try:
            res = audit.audit(tmp / "s.sh")
        finally:
            audit.cb = real
        # 第 1、2、5 行之前是代码：该报的探针，假闸门一处都没报
        self.assertEqual(sorted(set(d[0] for d in res["diff"])), [1, 2, 5])
        # 汇总的「一致」数必须真的扣掉不一致的（LEAD #73 终审指出的计数错位）
        self.assertEqual(res["agree"], sum(total for _, total in res["probes"].values()) - len(res["diff"]))
        self.assertTrue(res["diff"] and all(d[3] is True and d[4] is False for d in res["diff"]))

        class Deaf:                      # 反过来：探针在哪一行就报在哪一行、不管该不该报的假闸门，同样要抓出来
            UNSUPPORTED = cb.UNSUPPORTED

            @staticmethod
            def find_violations(text):
                return [(text[:text.index("PROBE")].count("\n") + 1, "pp", "：")] if "PROBE" in text else []

        audit.cb = Deaf
        try:
            res = audit.audit(tmp / "s.sh")
        finally:
            audit.cb = real
        self.assertTrue(res["diff"] and all(d[3] is False and d[4] is True for d in res["diff"]))
        self.assertEqual(sorted(set(d[0] for d in res["diff"])), [1, 2, 3, 4, 5])
        self.assertEqual(res["agree"], sum(total for _, total in res["probes"].values()) - len(res["diff"]))

    def test_11_scans_install_sh_too(self):
        tmp = self._tmp()
        (tmp / "sk" / "install.sh").parent.mkdir()
        (tmp / "sk" / "install.sh").write_text('echo "ok  synced → $DST（备注）"\n', encoding="utf-8")
        self.assertEqual([f[:2] for f in cb.scan_tree(tmp)], [("sk/install.sh", 1)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
