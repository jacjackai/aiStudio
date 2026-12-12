#!/usr/bin/env python3
"""CI 闸门：shell 脚本里 `$变量名` 后面不得直接跟非 ASCII 字符。

## 为什么需要这个检查

macOS 自带的是 bash 3.2。在 UTF-8 locale 下（本机默认 en_US.UTF-8），它会把紧跟在
`$name` 后面的多字节字符并进变量名：

    rc=V; echo "状态 rc=$rc：完成"        # 打出「状态 rc=<乱码>完成」——值和后面的文字一起没了
    rc=V; set -u; echo "rc=$rc：完成"    # 直接崩：rc<ef>: unbound variable

2026-11-28 实测，仓库里 20 处中招，其中包括小说生产流水线的提示行：
`[COMMITTED] 章 N ↔ 真实 commit <哈希>` 的哈希、监听脚本告警里的 issue 编号与返回码都会丢。
CI 跑在 Linux 的新版 bash 上，这个缺陷不会显现——所以只能靠静态检查拦。

## 判定规则（按 bash 的真实行为；每条都在本机 bash 3.2 上实测过）

- 范围：仓库内已入库的全部 `*.sh`（含各技能的 `install.sh`）；本机未入库的临时文件不算。
- 只看命名变量 `$name`；`$1`、`$?`、`$@` 这类特殊参数不受影响，不报。`${name}` 不报。
- 普通代码里：注释、**单引号内**（awk 程序等字面量）不报；双引号内与裸露处要报。
  `#` 只有在词首才是注释——行首、空白，或 `;` `&` `|` `(` `)` 之后；`echo a#b $x：c` 里的 `#` 是词的一部分。
- **反斜杠续行**：`$name` 后面是 `\\`＋换行时，bash 会先把这一对去掉再展开——等价于紧跟，要报。
  单引号内的反斜杠是字面量，不算续行；行尾两个反斜杠是转义的反斜杠，也不算。
- **here-document**：
  - 定界符未加引号 → 正文会展开：单引号是字面量、`#` 开头的行不是注释、续行照样拼接，正文里的
    `$name` 一律要报。
  - 定界符任何一部分加了引号（`<<'EOF'`、`<<E"O"F`）→ 正文不展开，不报；此时正文里的反斜杠换行
    **不是**续行，下一物理行就可以是结束定界符。
  - 定界符是 bash 的 word，不要求以字母开头（`<<1`、`<<EOF-1` 都合法）。双引号里的反斜杠换行会被去掉
    （`<<"EO⏎F"` 的定界符是 `EOF`）；别处的反斜杠转义（`<<EO\\F`、不加引号的 `<<EO⏎F`）→ 报「无法识别」。
  - `<<<` 是 here-string，不是 here-document。
  - 正文从**结束这条命令的换行**之后开始；命令里跨行的引号串（单引号或双引号）中的换行不算。
  - 会展开的正文是**一个物理行一个物理行**读的。正文一行之内出现的 `$( … )` 与反引号，里面按代码解析：
    单引号包着的 `$name：` 是字面量，不报（`a $(echo '$x：y') b`）。跨到了行外 → 报「无法识别」
    （不带 here-document 的，bash 报 bad substitution；带的 bash 其实支持，本检查不解析）。同一行之内闭合的
    here-document 操作符当空正文处理，不排队（`a $(cat <<PY) b` 在 bash 里得到 `a  b`）。
    正文里的 `${…}` 之内引号不保护，`$'…'` 也不是 ANSI-C 引号——都照样展开。
- **嵌套上下文**：`$( … )`（包括写在双引号里的）内部是一层独立的代码——引号各自配对，里面的 here-document
  照常识别（如 `x="$(cat <<'PY' … PY⏎)"`，⏎ 表示换行）。反引号命令替换同理（双引号里也生效）。
- **`$'…'`**（代码里的 ANSI-C 引号）整体是一个字面量的词，里面的反斜杠转义下一个字符。
- **算术展开与算术命令**：`$(( … ))`，以及命令位置上的 `(( … ))`（行首、操作符之后，或 if/while/for 等
  关键字之后）。里面的 `<<` 是左移运算符，不是 here-document；括号配平到 `))` 为止。算术表达式里的
  `$name` 不按本规则检查（那里出现非 ASCII 字符本身就是语法错误）。别处出现的 `((` 不是算术命令。
- **认不出就报错**：here-document 的定界符里带变量、命令替换、反斜杠转义，或用了本检查不认识的字符时，
  闸门报「无法识别」并失败——宁可失败，也不悄悄退回普通代码扫描把后面的正文漏掉。
  到文件末尾还没回到最外层的引号、`$(`、`((`、反引号逐层报错（后面的内容闸门没法可靠解析）；
  没等到定界符的 here-document 正文不算错（bash 只给警告）。

## 已知边界（没纳入解析；都在真实 bash 3.2 上对照过）

- `let x<<=2` 这类裸写的位移赋值会被当成 here-document 操作符。
- 正文一行之内、命令替换里又开 here-document 并跨到行外：bash 支持，本检查报「无法识别」。
- 反引号里不转义地再套反引号：不解析。

## 用法

    python3 system/scripts/check_bash_var_boundary.py            # 扫描仓库，有问题 rc=1
    python3 system/scripts/check_bash_var_boundary.py --root <目录>

修法只有一种：写成 `${name}`。

## 这个检查自己准不准

`system/scripts/audit_bash_var_boundary_diff.py` 用 bash 自己的解析器当独立裁判，对仓库里每个 shell 脚本逐行做差分：
在每一行之前插入七枚探针（裸写的违规语句，以及分别包在单引号、双引号、命令替换、反引号、`${…}` 里的），
核对闸门该报的都报了、不该报的都没报。CI 里跟着这个检查一起跑。
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

def repo_root():
    """仓库根由 git 判定，不按脚本所在目录的深度反推。

    本件 2026-12-03 从 `scripts/` 迁进 `system/scripts/`（issue #87），深度变了 1 级：
    原先的 `Path(__file__).parent.parent` 会静默指到 `system/`，闸门改扫 `system/` 而不报错。
    解析结果还要断言根上有只有仓库根才有的标记，并把实际路径打进输出。
    """
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit("[FATAL] git rev-parse --show-toplevel 跑不了——不在 git 仓库内？请显式传 --root")
    root = Path(out.stdout.strip())
    missing = [m for m in ("AGENTS.md", ".github") if not (root / m).exists()]
    if missing:
        raise SystemExit(f"[FATAL] 解析到的仓库根 {root} 缺标记：{', '.join(missing)}")
    return root


ROOT = repo_root()
NAME = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")
# 定界符 word 里、不加引号也不会触发任何展开的字符
DELIM_PLAIN = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_%.+,:@=/-")
# 结束一个 word 的字符
WORD_END = set(" \t\n;&|<>()")
UNSUPPORTED = "UNSUPPORTED"
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
EXTS = (".sh",)
IDENT = re.compile(r"[A-Za-z_0-9]+")
# 这些词后面的 `((` 是算术命令（命令位置）；别处出现的 `((` 不算
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "for", "do", "time", "select"}
# 结束一个词、回到命令位置的字符
OPERATORS = set(";&|{}()!")


def _shell_frame(line):
    """一层 shell 代码上下文：最外层，或 `$( … )` 的内部（引号状态独立于外层）。"""
    return {"arith": False, "in_s": False, "in_d": False, "quote_line": None, "depth": 0, "word": None, "line": line}


def _tick_frame(line):
    """一层反引号命令替换的内部：按 shell 代码解析，到下一个没被转义的反引号为止。"""
    frame = _shell_frame(line)
    frame["tick"] = True
    return frame


def _arith_frame(line):
    """一层算术上下文：`$(( … ))` 或 `(( … ))` 的内部。"""
    return {"arith": True, "depth": 0, "line": line}


def _body_frame(heredoc, line):
    """一层 here-document 正文。bol 是当前物理行的起点（None 表示续行），checked 记录这一行是否已判过是不是定界符行。"""
    return {"body": heredoc, "bol": None, "checked": True, "line": line}


def _at_command(frame):
    """`((` 在命令位置上吗：前面是行首、操作符，或 if/while/for 这类关键字。"""
    return frame["word"] is None or frame["word"] in KEYWORDS


def _body_below(frames):
    """上下文栈里有没有一层是 here-document 正文。返回它的下标，没有返回 -1。"""
    return max((k for k, fr in enumerate(frames) if "body" in fr), default=-1)


def _after_pop(frames):
    """弹出一层之后：回到的若是 here-document 正文，这一行已经判过定界符；若是代码，刚结束一个词。"""
    top = frames[-1]
    if "body" not in top and not top["arith"]:
        top["word"] = ""


def _push_dollar_paren(frames, text, i, line):
    """`$(` 开一层新上下文：`$((` 是算术展开，否则是命令替换。返回消费掉的字符数。"""
    if text.startswith("((", i + 1):
        frames.append(_arith_frame(line))
        return 3
    frames.append(_shell_frame(line))
    return 2


def _next_char(text, pos):
    """自 pos 起跳过反斜杠续行后的下一个字符；到文本末尾返回 None。只在单引号外调用。"""
    n = len(text)
    while pos + 1 < n and text[pos] == "\\" and text[pos + 1] == "\n":
        pos += 2
    return text[pos] if pos < n else None


def _word_snippet(text, i, j):
    """报错用的片段：从 `<<` 起到这个 word 结束（空白或元字符），最多 24 字符；跨行的换行显示成 ⏎。"""
    k = j
    n = len(text)
    while k < n and text[k] not in WORD_END:
        k += 1
    return text[i:k].replace("\n", "⏎")[:24] + ("…" if k - i > 24 else "")


def _parse_heredoc(text, i):
    """从 `<<` 起解析 here-document 的定界符 word。

    返回 (结束位置, (定界符, 是否展开, 是否 <<-) 或 None, 报错片段)。
    None 表示这个定界符无法静态判定（带展开、转义，或含不认识的字符），调用方必须报错而不是跳过。
    """
    n = len(text)
    j = i + 2
    dash = False
    if j < n and text[j] == "-":
        dash = True
        j += 1
    while j < n and text[j] in " \t":
        j += 1
    start = j
    parts, quoted = [], False
    while j < n:
        c = text[j]
        if c in WORD_END:
            break
        if c == "'":
            k = text.find("'", j + 1)
            if k < 0:
                return j, None, _word_snippet(text, i, start)
            parts.append(text[j + 1:k])
            quoted = True
            j = k + 1
        elif c == '"':
            k, buf = j + 1, []
            while k < n and text[k] != '"':
                if text[k] == "\\":
                    nxt = text[k + 1:k + 2]
                    if nxt in ('"', "\\", "$", "`"):
                        buf.append(nxt)
                        k += 2
                        continue
                    if nxt == "\n":
                        k += 2              # 双引号里的反斜杠换行：bash 把这一对去掉，定界符里不留痕
                        continue
                    buf.append("\\")        # 双引号里反斜杠只在上面那几个字符前才是转义
                    k += 1
                    continue
                if text[k] in "$`":          # 定界符里带展开：无法静态判定
                    return j, None, _word_snippet(text, i, start)
                buf.append(text[k])
                k += 1
            if k >= n:
                return j, None, _word_snippet(text, i, start)
            parts.append("".join(buf))
            quoted = True
            j = k + 1
        elif c in DELIM_PLAIN:
            k = j
            while k < n and text[k] in DELIM_PLAIN:
                k += 1
            parts.append(text[j:k])
            j = k
        else:
            return j, None, _word_snippet(text, i, j)
    if not parts:
        return j, None, _word_snippet(text, i, start)
    return j, ("".join(parts), not quoted, dash), text[i:j]


def find_violations(text: str):
    """返回 [(行号, 变量名, 紧跟的字符)]；行号取 `$name` 所在的物理行。

    闸门无法可靠解析的地方也列在其中（第三个元素是 UNSUPPORTED）：无法识别的 here-document
    （变量名位置是 `<<片段`），以及到文件末尾还没闭合的引号、`$(`、`((`、反引号（变量名位置是说明文字）。
    """
    out = []
    n = len(text)
    i, line = 0, 1
    frames = [_shell_frame(1)]   # 上下文栈：代码、`$( … )`、算术、反引号、here-document 正文，一层套一层
    prev_ws = True               # 上一个字符是空白或行首（用于识别注释）
    pending = []                 # 同一条命令行上排队的 here-document：[(定界符, 是否展开, 是否 <<-)]

    while i < n:
        c = text[i]
        top = frames[-1]

        if "body" in top:
            # ---- here-document 正文：一个物理行一个物理行地读 ----
            delim, expand, dash = top["body"]
            if top["bol"] is not None and not top["checked"]:
                top["checked"] = True
                eol = text.find("\n", top["bol"])
                eol = n if eol < 0 else eol
                physical = text[top["bol"]:eol]
                if (physical.lstrip("\t") if dash else physical) == delim:
                    frames.pop()
                    i = eol                 # 定界符行的换行留给外层代码去处理（下一段正文从它之后开始）
                    continue
            if c == "\n":
                line += 1
                i += 1
                top["bol"], top["checked"] = i, False
                continue
            if expand:
                # 会展开的正文：反斜杠换行是续行；\$ 不是展开
                if c == "\\" and i + 1 < n:
                    if text[i + 1] == "\n":
                        line += 1
                        top["bol"] = None          # 续行：下一物理行不是行首
                    i += 2
                    continue
                if c == "$" and text.startswith("$(", i):
                    i += _push_dollar_paren(frames, text, i, line)
                    continue
                if c == "`":
                    frames.append(_tick_frame(line))
                    i += 1
                    continue
                if c == "$":
                    m = NAME.match(text, i)
                    if m:
                        nxt = _next_char(text, m.end())
                        if nxt is not None and ord(nxt) > 127:
                            out.append((line, m.group(1), nxt))
                        i = m.end()
                        continue
            # 不展开的正文：字面量，逐物理行找定界符即可
            i += 1
            continue

        if top["arith"]:
            # 算术展开／算术命令 `(( … ))`：只跟括号，不找 here-document、不查 $name
            if c == "\\" and i + 1 < n and text[i + 1] == "\n":
                line += 1
                i += 2
                continue
            if c == "$" and text.startswith("$(", i):
                i += _push_dollar_paren(frames, text, i, line)
                continue
            if c == "`":
                frames.append(_tick_frame(line))
                i += 1
                continue
            if c == "(":
                top["depth"] += 1
            elif c == ")":
                if top["depth"] > 0:
                    top["depth"] -= 1
                elif text[i + 1:i + 2] == ")":
                    frames.pop()
                    _after_pop(frames)
                    i += 2
                    prev_ws = True
                    continue
            elif c == "\n":
                line += 1
            i += 1
            continue

        # ---- shell 代码 ----
        in_s, in_d = top["in_s"], top["in_d"]
        if c == "\\" and not in_s:
            if i + 1 < n and text[i + 1] == "\n":
                line += 1               # 续行：逻辑上仍是同一行
            i += 2
            prev_ws = False
            continue
        if c == "\n":
            k = _body_below(frames)
            if k >= 0:
                # here-document 是一行一行读的：正文一行之内开的 $( … )／反引号跨到了行外，本检查不解析
                out.append((frames[k + 1]["line"], "$( … ) 或反引号开在 here-document 的一行之内、却跨到了行外", UNSUPPORTED))
                del frames[k + 1:]
                continue                # 换行交给正文那一层处理，下一行照样判定界符
            if pending and not in_s and not in_d:      # 跨行引号串里的换行不结束命令
                frame = _body_frame(pending.pop(0), line)
                i += 1
                line += 1
                frame["bol"], frame["checked"] = i, False
                frames.append(frame)   # 正文从下一行开始
                top["word"] = None
                prev_ws = True
                continue
            top["word"] = None
            line += 1
            i += 1
            prev_ws = True
            continue
        if c == "'" and not in_d:
            top["in_s"] = not in_s
            top["quote_line"] = None if in_s else line
            top["word"] = ""
        elif c == '"' and not in_s:
            top["in_d"] = not in_d
            top["quote_line"] = None if in_d else line
            top["word"] = ""
        elif c == "`" and not in_s:
            # 反引号命令替换：双引号里也生效；在反引号这一层里，没被转义的反引号就是它的结束
            if top.get("tick"):
                frames.pop()
                _after_pop(frames)
                i += 1
                prev_ws = False
                continue
            frames.append(_tick_frame(line))
            i += 1
            prev_ws = True
            continue
        elif c == "$" and not in_s and text.startswith("$(", i):
            # 命令替换／算术展开：里面是一层新的上下文，引号状态独立于外层
            i += _push_dollar_paren(frames, text, i, line)
            prev_ws = True
            continue
        elif (c == "$" and not in_s and not in_d and text.startswith("$'", i)):
            # ANSI-C 引号 $'…'：整体是字面量，里面的反斜杠转义下一个字符
            j = i + 2
            while j < n and text[j] != "'":
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                top["in_s"], top["quote_line"] = True, line      # 没闭合：按没闭合的单引号报
                i += 2
                continue
            else:
                line += text[i:j].count("\n")
                i = j + 1
                prev_ws = False
                continue
        elif c == "(" and not in_s and not in_d:
            if text.startswith("((", i) and _at_command(top):
                frames.append(_arith_frame(line))   # 命令位置的 `((`：算术命令，后面的 `<<` 是左移
                i += 2
                prev_ws = True
                continue
            top["depth"] += 1
            top["word"] = None
        elif c == ")" and not in_s and not in_d:
            if top["depth"] > 0:
                top["depth"] -= 1
                top["word"] = None
            elif len(frames) > 1:
                frames.pop()
                _after_pop(frames)
            else:
                top["word"] = None
            i += 1
            prev_ws = True      # ) 之后紧跟的 # 在 bash 里也是注释
            continue
        elif c == "#" and not in_s and not in_d and prev_ws:
            j = text.find("\n", i)
            i = n if j < 0 else j       # 注释到行尾；注释里的反斜杠不构成续行
            continue
        # `<<` 且前后都不是 `<`：`<<<` 是 here-string，从它的第二个 `<` 看也像 `<<`，要排除
        elif (c == "<" and not in_s and not in_d and text.startswith("<<", i)
              and text[i + 2:i + 3] != "<" and (i == 0 or text[i - 1] != "<")):
            start_line = line
            j, heredoc, snippet = _parse_heredoc(text, i)
            line += text[i:j].count("\n")   # 定界符 word 可能跨行（引号串里有换行）
            if heredoc is None:
                out.append((start_line, snippet, UNSUPPORTED))
            elif _body_below(frames) < 0:
                pending.append(heredoc)
            # 开在 here-document 正文一行之内（命令替换里）的 here-document 不排队：bash 里它的正文是空的——
            # 正文只能从下一行开始，而这一行不再往下延伸（实测 a $(cat <<PY) b 得到 a  b）
            i = j
            prev_ws = False
            top["word"] = ""
            continue
        elif c == "$" and not in_s:
            m = NAME.match(text, i)
            if m:
                nxt = _next_char(text, m.end())
                if nxt is not None and ord(nxt) > 127:
                    out.append((line, m.group(1), nxt))
                i = m.end()
                prev_ws = False
                top["word"] = ""
                continue
        elif c.isascii() and (c.isalnum() or c == "_") and not in_s and not in_d:
            m = IDENT.match(text, i)
            top["word"] = m.group(0)       # 记下这个词，判断后面的 `((` 是不是算术命令
            i = m.end()
            prev_ws = False
            continue
        if not in_s and not in_d:
            if c in OPERATORS:
                top["word"] = None
            elif c not in " \t" and not (c.isascii() and (c.isalnum() or c == "_")):
                top["word"] = ""     # 词里的其他字符：已经不是命令位置
        prev_ws = c in " \t();&|"     # 这些字符之后开的 # 也是注释
        i += 1

    for fr in frames:
        if "body" not in fr and not fr["arith"] and (fr["in_s"] or fr["in_d"]):
            out.append((fr["quote_line"], "单引号没有闭合" if fr["in_s"] else "双引号没有闭合", UNSUPPORTED))
    for fr in frames[1:]:
        # 到文件末尾还没回到最外层的，每一层都报（正文除外：没等到定界符时 bash 只给警告，后面本来就是正文）
        if "body" in fr:
            continue
        if fr["arith"]:
            out.append((fr["line"], "(( 没有闭合", UNSUPPORTED))
        elif fr.get("tick"):
            out.append((fr["line"], "反引号没有闭合", UNSUPPORTED))
        else:
            out.append((fr["line"], "$( 没有闭合", UNSUPPORTED))
    return out


def list_shell_files(root: Path):
    """要检查的文件：在 git 仓库里只认已入库的（本机的临时草稿不算），否则遍历目录。"""
    if (root / ".git").exists():
        r = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", "*.sh"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return [root / f for f in r.stdout.split("\0") if f]
    out = []
    for p in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.is_file() and p.suffix in EXTS:
            out.append(p)
    return out


def scan_tree(root: Path):
    found = []
    for p in list_shell_files(root):
        for no, name, ch in find_violations(p.read_text(encoding="utf-8", errors="replace")):
            found.append((str(p.relative_to(root)), no, name, ch))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT), help="要扫描的目录（默认：仓库根）")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    print(f"扫描根：{root}")
    found = scan_tree(root)
    if found:
        bad = [f for f in found if f[3] != UNSUPPORTED]
        unknown = [f for f in found if f[3] == UNSUPPORTED]
        print(f"[FAIL] {len(bad)} 处 `$变量名` 后直接跟非 ASCII 字符——bash 3.2 + UTF-8 locale 下会丢值或崩溃，改成 ${{变量名}}：")
        for rel, no, name, ch in bad:
            print(f"   {rel}:{no}  ${name}{ch}")
        if unknown:
            print(f"[FAIL] {len(unknown)} 处 shell 结构闸门无法识别——不能可靠解析，其后的内容可能漏检。")
            print("   here-document 的定界符请只用字母、数字（可加引号），不要用变量、命令替换或转义；引号与 (( 必须闭合：")
            for rel, no, name, ch in unknown:
                print(f"   {rel}:{no}  {name}")
        return 1
    print("[PASS] 没有 `$变量名` 后直接跟非 ASCII 字符的写法，也没有无法识别的 shell 结构")
    return 0


if __name__ == "__main__":
    sys.exit(main())
