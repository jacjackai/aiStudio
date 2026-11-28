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
- 普通代码里：整行注释、行尾注释、**单引号内**（awk 程序等字面量）不报；双引号内与裸露处要报。
- **反斜杠续行**：`$name` 后面是 `\\`＋换行时，bash 会先把这一对去掉再展开——等价于紧跟，要报。
  单引号内的反斜杠是字面量，不算续行；行尾两个反斜杠是转义的反斜杠，也不算。
- **here-document 正文**（定界符未加引号时）：单引号是字面量、`#` 开头的行不是注释、续行照样拼接，
  正文里的 `$name` 一律要报。定界符加了引号（`<<'EOF'`）时正文不展开，不报。
- `<<<` 是 here-string，不是 here-document。

## 用法

    python3 scripts/check_bash_var_boundary.py            # 扫描仓库，有问题 rc=1
    python3 scripts/check_bash_var_boundary.py --root <目录>

修法只有一种：写成 `${name}`。
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")
HEREDOC_START = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
EXTS = (".sh",)


def _next_char(text, pos):
    """自 pos 起跳过反斜杠续行后的下一个字符；到文本末尾返回 None。只在单引号外调用。"""
    n = len(text)
    while pos + 1 < n and text[pos] == "\\" and text[pos + 1] == "\n":
        pos += 2
    return text[pos] if pos < n else None


def find_violations(text: str):
    """返回 [(行号, 变量名, 紧跟的字符)]；行号取 `$name` 所在的物理行。"""
    out = []
    n = len(text)
    i, line = 0, 1
    in_s = in_d = False      # 单引号／双引号状态（只在普通代码里有意义）
    prev_ws = True           # 上一个字符是空白或行首（用于识别注释）
    pending = []             # 同一条命令行上排队的 here-document：[(定界符, 是否展开, 是否 <<-)]
    body = None              # 当前所在的 here-document：(定界符, 是否展开, 是否 <<-)
    bol = None               # 正文里当前物理行的起点；None 表示这一行是续行、不是行首

    while i < n:
        if body is not None:
            delim, expand, dash = body
            if bol is not None:
                # 行首：这一物理行是不是定界符行
                eol = text.find("\n", bol)
                eol = n if eol < 0 else eol
                physical = text[bol:eol]
                if (physical.lstrip("\t") if dash else physical) == delim:
                    body = pending.pop(0) if pending else None
                    i, bol = eol, None
                    continue
            c = text[i]
            if c == "\\" and i + 1 < n:
                if text[i + 1] == "\n":
                    line += 1
                    bol = None          # 续行：下一物理行不是行首
                i += 2
                continue
            if c == "\n":
                line += 1
                i += 1
                bol = i
                continue
            if expand and c == "$":
                m = NAME.match(text, i)
                if m:
                    nxt = _next_char(text, m.end())
                    if nxt is not None and ord(nxt) > 127:
                        out.append((line, m.group(1), nxt))
                    i = m.end()
                    continue
            i += 1
            continue

        # ---- 普通代码 ----
        c = text[i]
        if c == "\\" and not in_s:
            if i + 1 < n and text[i + 1] == "\n":
                line += 1               # 续行：逻辑上仍是同一行
            i += 2
            prev_ws = False
            continue
        if c == "\n":
            if pending and not in_s:
                body = pending.pop(0)
                bol = i + 1
            line += 1
            i += 1
            prev_ws = True
            continue
        if c == "'" and not in_d:
            in_s = not in_s
        elif c == '"' and not in_s:
            in_d = not in_d
        elif c == "#" and not in_s and not in_d and prev_ws:
            j = text.find("\n", i)
            i = n if j < 0 else j       # 注释到行尾；注释里的反斜杠不构成续行
            continue
        # `<<` 且前后都不是 `<`：`<<<` 是 here-string，从它的第二个 `<` 看也像 `<<`，要排除
        elif (c == "<" and not in_s and not in_d and text.startswith("<<", i)
              and text[i + 2:i + 3] != "<" and (i == 0 or text[i - 1] != "<")):
            m = HEREDOC_START.match(text, i)
            if m:
                pending.append((m.group(2), m.group(1) == "", "-" in m.group(0)[:3]))
                i = m.end()
                prev_ws = False
                continue
        elif c == "$" and not in_s:
            m = NAME.match(text, i)
            if m:
                nxt = _next_char(text, m.end())
                if nxt is not None and ord(nxt) > 127:
                    out.append((line, m.group(1), nxt))
                i = m.end()
                prev_ws = False
                continue
        prev_ws = c in " \t"
        i += 1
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
    found = scan_tree(Path(args.root).resolve())
    if found:
        print(f"[FAIL] {len(found)} 处 `$变量名` 后直接跟非 ASCII 字符——bash 3.2 + UTF-8 locale 下会丢值或崩溃，改成 ${{变量名}}：")
        for rel, no, name, ch in found:
            print(f"   {rel}:{no}  ${name}{ch}")
        return 1
    print("[PASS] 没有 `$变量名` 后直接跟非 ASCII 字符的写法")
    return 0


if __name__ == "__main__":
    sys.exit(main())
