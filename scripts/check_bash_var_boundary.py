#!/usr/bin/env python3
"""CI 闸门：shell 脚本里 `$变量名` 后面不得直接跟非 ASCII 字符。

## 为什么需要这个检查

macOS 自带的是 bash 3.2。在 UTF-8 locale 下（本机默认 en_US.UTF-8），它会把紧跟在
`$name` 后面的多字节字符并进变量名：

    rc=V; echo "状态 rc=$rc：完成"        # 打出「状态 rc=完成」——值和后面的文字一起没了
    rc=V; set -u; echo "rc=$rc：完成"    # 直接崩：rc<ef>: unbound variable

2026-11-28 实测，仓库里 20 处中招，其中包括小说生产流水线的提示行：
`[COMMITTED] 章 N ↔ 真实 commit <哈希>` 的哈希、监听脚本告警里的 issue 编号与返回码都会丢。
CI 跑在 Linux 的新版 bash 上，这个缺陷不会显现——所以只能靠静态检查拦。

## 判定规则

- 范围：仓库内已入库的全部 `*.sh`（含各技能的 `install.sh`）；本机未入库的临时文件不算。
- 只看命名变量 `$name`；`$1`、`$?`、`$@` 这类特殊参数不受影响，不报。
- `${name}` 不报；整行注释、行尾注释、单引号内（awk 程序等字面量）不报。
- 其余位置（双引号内或裸露）只要 `$name` 的下一个字符不是 ASCII，一律报。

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
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
EXTS = (".sh",)


def _strip_comment(line: str, in_single: bool, in_double: bool) -> str:
    """去掉行尾注释：引号外、前面是空白的 #。整行注释由调用方先判。"""
    s, d = in_single, in_double
    i = 0
    while i < len(line):
        c = line[i]
        if c == "\\" and not s:
            i += 2
            continue
        if c == "'" and not d:
            s = not s
        elif c == '"' and not s:
            d = not d
        elif c == "#" and not s and not d and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
        i += 1
    return line


def find_violations(text: str, rel: str = "<text>"):
    """返回 [(行号, 变量名, 紧跟的字符)]。引号状态跨行累计（awk 程序常写成多行单引号）。"""
    out = []
    in_single = in_double = False
    for no, raw in enumerate(text.split("\n"), 1):
        line = _strip_comment(raw, in_single, in_double)
        s, d = in_single, in_double
        i = 0
        while i < len(line):
            c = line[i]
            if c == "\\" and not s:
                i += 2
                continue
            if c == "'" and not d:
                s = not s
            elif c == '"' and not s:
                d = not d
            elif c == "$" and not s:
                m = NAME.match(line, i)
                if m:
                    end = m.end()
                    if end < len(line) and ord(line[end]) > 127:
                        out.append((no, m.group(1), line[end]))
                    i = end
                    continue
            i += 1
        in_single, in_double = s, d
    return [(no, name, ch) for no, name, ch in out]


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
        hits = find_violations(p.read_text(encoding="utf-8", errors="replace"), str(p))
        for no, name, ch in hits:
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
