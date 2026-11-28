#!/usr/bin/env python3
"""差分审计：用 bash 自己的解析器当独立裁判，核对 check_bash_var_boundary 对真实脚本的逐行判断。

check_bash_var_boundary 是手写的 shell 解析器，价值全在「判得准」：该报的必报、不该报的不报。
单测只能钉住想到过的写法；这里换一个办法——对仓库里每个已入库的 .sh，在每一行之前各插入一条探针行，
让 bash 自己说这一行落在什么结构里，再和闸门的判断逐行比对。

## 裁判怎么做（与闸门实现无关，只看 `bash -n` 的报错，不执行脚本）

把「前 idx 行 + 不含引号的探针行 `echo PROBE $pp：x` + 哨兵行 `}`」交给 bash -n：

  - 报「syntax error near unexpected token `}'」：哨兵被当成代码，探针也在代码里。
  - 报「looking for matching `'」：在单引号串里。
  - 报「looking for matching `"`」：在双引号串里。
  - 其余（静默接受、在等 `)` 反引号、unexpected end of file……）：探针可能落在 here-document 正文里
    （哨兵被当正文吞掉）。于是从文件开头往下数 here-document：操作符行用同样的办法验证——紧跟其后放哨兵，
    bash 必须把它吞掉；正文到 idx 还没结束的，就是探针所在的那一段。定界符加没加引号，只看操作符行上
    那几个字符。不在正文里：按代码处理（含 `$( … )` 里面、没闭合的 if/for……）。

于是每个插入位置归为五类之一：代码、双引号串里、单引号串里、定界符没加引号的 here-document 正文、
定界符加了引号的 here-document 正文。

## 七枚探针

每枚探针都含 `$pp：x`（全角冒号紧跟变量名，闸门见到就该报，行号＝插入行），外面分别包上不同的东西。
每类位置上，这枚探针里的 `$pp` 会不会展开，由 bash 的规则决定：

| 探针 | 代码 | 双引号串里 | 正文（定界符没加引号） | 正文（定界符加了引号） |
|---|---|---|---|---|
| 裸写 `$pp：x` | 报 | 报 | 报 | 不报 |
| 单引号包着 `'$pp：x'` | 不报 | 报 | 报 | 不报 |
| 双引号包着 `"$pp：x"` | 报 | 报 | 报 | 不报 |
| 命令替换里的单引号 `$(echo '$pp：x')` | 不报 | 不报 | 不报 | 不报 |
| 命令替换里的双引号 `$(echo "$pp：x")` | 报 | 报 | 报 | 不报 |
| 反引号里的单引号 `` `echo '$pp：x'` `` | 不报 | 不报 | 不报 | 不报 |
| 花括号默认值里的单引号 `${u:-'$pp：x'}` | 不报 | 报 | 报 | 不报 |

单引号串里的位置不比：探针自带的引号会改变原脚本的结构。上表在真实 bash 3.2 上逐格实测过
（test_check_bash_var_boundary.py 的真实 bash 用例按同一张表跑）。

「命令替换里的单引号」「反引号里的单引号」「花括号默认值里的单引号」这三枚专门盯引号边界：
here-document 正文是按物理行读的，正文一行之内出现的 `$( … )`、反引号，里面按代码解析；
花括号 `${…}` 里的引号在双引号串和正文里不管用、在代码里管用。

任何不一致都逐条列出，rc=1。

## 用法

    python3 scripts/audit_bash_var_boundary_diff.py                # 审计全仓库
    python3 scripts/audit_bash_var_boundary_diff.py --root <目录>
    python3 scripts/audit_bash_var_boundary_diff.py --selfcheck    # 22 种已知写法：裁判归对了类，闸门在七枚探针上也判对了

## 裁判的已知盲区

都会表现为「不一致」而不会静默放过：反引号里的多行单引号串；跨多行的 `${…}` 里的字面量。
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_bash_var_boundary as cb  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BASH = os.environ.get("BASH", "/bin/bash")
GATE_PROBE = "echo PROBE $pp：x"
SENTINEL = "}"
OP_RE = re.compile(r"(?<!<)<<(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
QUOTE_MSGS = ("matching `''", 'matching `"', "matching ``'")

# 插入位置的类别。here-document 正文用 ("heredoc", 定界符加引号了吗)。
CODE, DQ, SQ = ("code",), ("dq",), ("sq",)
H_PLAIN, H_QUOTED = ("heredoc", False), ("heredoc", True)
NAMES = {"code": "代码（含 $( … ) 里面）", "dq": "双引号串里", "sq": "单引号串里"}

# (名称, 探针行, {类别: 闸门该不该报})。没写的类别上不比。
PROBES = [
    ("裸写", "echo PROBE $pp：x",
     {CODE: True, DQ: True, H_PLAIN: True, H_QUOTED: False, SQ: False}),
    ("单引号包着", "echo PROBE '$pp：x'",
     {CODE: False, DQ: True, H_PLAIN: True, H_QUOTED: False}),
    ("双引号包着", 'echo PROBE "$pp：x"',
     {CODE: True, DQ: True, H_PLAIN: True, H_QUOTED: False}),
    ("命令替换里的单引号", "echo PROBE $(echo '$pp：x')",
     {CODE: False, DQ: False, H_PLAIN: False, H_QUOTED: False}),
    ("命令替换里的双引号", 'echo PROBE $(echo "$pp：x")',
     {CODE: True, DQ: True, H_PLAIN: True, H_QUOTED: False}),
    ("反引号里的单引号", "echo PROBE `echo '$pp：x'`",
     {CODE: False, DQ: False, H_PLAIN: False, H_QUOTED: False}),
    ("花括号默认值里的单引号", "echo PROBE ${u:-'$pp：x'}",
     {CODE: False, DQ: True, H_PLAIN: True, H_QUOTED: False}),
]

_tmp = Path(tempfile.mkdtemp(prefix="boundary-audit-")) / "v.sh"


def bash_n(lines):
    """返回 (rc, 首条报错)。"""
    _tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    r = subprocess.run([BASH, "-n", str(_tmp)], capture_output=True, text=True, errors="replace")
    return r.returncode, (r.stderr.strip().split("\n") or [""])[0]


def sentinel_is_code(err):
    """bash 是否把哨兵行 `}` 当成代码报了错（外面套着多少没闭合的块，这个错都先报）。"""
    return "near unexpected token `}'" in err


def ops_on(line):
    """这一行上看起来像 here-document 操作符的地方：[(是否 <<-, 定界符, 加引号了吗)]。"""
    return [(m.group(1) == "-", m.group(3), bool(m.group(2))) for m in OP_RE.finditer(line)]


def heredoc_at(lines, idx, cache):
    """从文件开头往下数 here-document：探针插在第 idx 行（0 基）之前时，落在哪一段正文里。
    返回 (定界符加引号了吗) 或 None。"""
    k = 0
    while k < idx:
        ops = ops_on(lines[k])
        if not ops or not _is_operator_line(lines, k, cache):
            k += 1                       # 不像操作符，或者只是正文／引号串里的普通文字：跳过这一行
            continue
        p = k + 1                        # 这一行上排队的 here-document 按顺序开始正文
        for dash, delim, quoted in ops:
            end = None
            for t in range(p, len(lines)):
                physical = lines[t].lstrip("\t") if dash else lines[t]
                if physical == delim:
                    end = t
                    break
            if end is None or end >= idx:
                return quoted            # 轮到它、而且正文到 idx 还没结束
            p = end + 1
        k = p                            # 这一行上的 here-document 都已结束，继续往下
    return None


def _is_operator_line(lines, j, cache):
    """第 j 行（0 基）是不是真的 here-document 操作符行：紧跟其后放哨兵，bash 必须把它吞掉而不报错。"""
    if j not in cache:
        rc, err = bash_n(lines[:j + 1] + [SENTINEL])
        cache[j] = not sentinel_is_code(err) and not any(q in err for q in QUOTE_MSGS)
    return cache[j]


def oracle(lines, idx):
    """探针插在第 idx 行之前时的类别：CODE／DQ／SQ／("heredoc", 定界符加引号了吗)。"""
    rc, err = bash_n(lines[:idx] + [GATE_PROBE, SENTINEL])
    if not sentinel_is_code(err) and not any(q in err for q in QUOTE_MSGS):
        quoted = heredoc_at(lines, idx, {})
        if quoted is not None:
            return ("heredoc", quoted)
    if "looking for matching `''" in err:
        return SQ
    if 'looking for matching `"' in err:
        return DQ
    return CODE


def describe(cls):
    if cls[0] == "heredoc":
        return "here-document 正文（定界符%s引号）" % ("加了" if cls[1] else "没加")
    return NAMES[cls[0]]


def gate_reports(probe, lines, idx):
    """闸门对「原脚本在第 idx 行之前插入这枚探针」的判断：True＝恰好报在插入行。"""
    text = "\n".join(lines[:idx] + [probe] + lines[idx:]) + "\n"
    return [f for f in cb.find_violations(text) if f[1] == "pp"] == [(idx + 1, "pp", "：")]


def audit(path):
    """对一份脚本逐行、逐探针比对。返回 {n, agree, classes, probes, diff}。"""
    lines = path.read_text(encoding="utf-8").rstrip("\n").split("\n")
    res = {"n": len(lines), "agree": 0, "classes": {}, "probes": {name: [0, 0] for name, _, _ in PROBES}, "diff": []}
    for idx in range(len(lines)):
        cls = oracle(lines, idx)
        key = describe(cls)
        res["classes"][key] = res["classes"].get(key, 0) + 1
        for name, probe, table in PROBES:
            want = table.get(cls)
            if want is None:
                continue                 # 这一类位置上，这枚探针会改动原脚本的结构：不比
            got = gate_reports(probe, lines, idx)
            res["probes"][name][1] += 1
            if got == want:
                res["probes"][name][0] += 1
                res["agree"] += 1
            else:
                text = "\n".join(lines[:idx] + [probe] + lines[idx:]) + "\n"
                unc = [f for f in cb.find_violations(text) if f[2] == cb.UNSUPPORTED]
                res["diff"].append((idx + 1, name, key, want, got, unc, lines[idx][:70] if idx < len(lines) else ""))
    return res


def selfcheck():
    """22 种已知写法：裁判归对了类，闸门在适用的探针上也判对了。返回 (对了几项, 共几项)。"""
    q = "'"
    cases = [  # (名称, 行, 插在第几行之前（0 基）, 预期类别)
        ("代码行", ["echo a", "echo b"], 1, CODE),
        ("双引号串里", ['x="a', "b", 'c"'], 1, DQ),
        ("单引号串里", ["x='a", "b", "c'"], 1, SQ),
        ("未加引号 heredoc 正文", ["cat <<EOF", "body", "EOF"], 1, H_PLAIN),
        ("加引号 heredoc 正文", ["cat <<" + q + "EOF" + q, "body", "EOF"], 1, H_QUOTED),
        ("双引号里 $(…) 套加引号 heredoc 正文", ['x="$(cat <<' + q + "PY" + q, "body", "PY", ')"'], 1, H_QUOTED),
        ("双引号里 $(…) 套未加引号 heredoc 正文", ['x="$(cat <<EOF', "body", "EOF", ')"'], 1, H_PLAIN),
        ("$(…) 里的代码行", ['x="$(cat file', 'echo "$y：z"', ')"', "echo d"], 1, CODE),
        ("$(…) 里的单引号串", ['x="$(cat file', "'a", "b')\"", "echo d"], 2, SQ),
        ("$(…) 里单引号串开引号之前（仍是代码）", ['x="$(cat file', "'a", "b')\"", "echo d"], 1, CODE),
        ("两个 heredoc 排队：第一个正文", ["cat <<" + q + "A" + q + " <<B", "a", "A", "b", "B"], 1, H_QUOTED),
        ("两个 heredoc 排队：第二个正文", ["cat <<" + q + "A" + q + " <<B", "a", "A", "b", "B"], 3, H_PLAIN),
        ("<<- 正文", ["cat <<-EOF", "\tbody", "\tEOF"], 1, H_PLAIN),
        ("正文里的 << 不是操作符", ["cat <<" + q + "PY" + q, "x = 1 << 2", "PY"], 1, H_QUOTED),
        ("heredoc 正文里的 << 之后", ["cat <<" + q + "PY" + q, "x = 1 << 2", "PY", "echo d"], 3, CODE),
        ("算术左移所在行之后", ["n=$(( 1 << 2 ))", "echo z"], 1, CODE),
        ("注释行之前", ["echo a", "# comment", "echo b"], 1, CODE),
        ("函数体里", ["f() {", "echo a", "}"], 1, CODE),
        ("数组赋值里", ["a=(", "1 2", ")"], 1, CODE),
        ("case 分支里", ["case $x in", "a) echo hit ;;", "esac"], 1, CODE),
        ("python -c '…' 多行单引号", ["python3 -c 'import sys", "print(1)'"], 1, SQ),
        ("操作符所在行之前", ["cat <<EOF", "body", "EOF"], 0, CODE),
    ]
    ok, total, bad, cls_ok = 0, 0, [], 0
    for name, lines, idx, want in cases:
        got = oracle(lines, idx)
        total += 1
        if got == want:
            ok += 1
            cls_ok += 1
        else:
            bad.append("  BAD %-34s 裁判=%s（预期 %s）" % (name, describe(got), describe(want)))
        for pname, probe, table in PROBES:
            exp = table.get(want)
            if exp is None:
                continue
            total += 1
            rep = gate_reports(probe, lines, idx)
            if rep == exp:
                ok += 1
            else:
                bad.append("  BAD %-34s 探针「%s」闸门%s（预期 %s）" % (
                    name, pname, "报了" if rep else "没报", "报" if exp else "不报"))
    for line in bad:
        print(line)
    print("裁判归类 %d/%d；裁判＋闸门逐探针 %d/%d" % (cls_ok, len(cases), ok, total))
    return ok, total


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=str(ROOT), help="要审计的仓库根目录（默认：本仓库）")
    ap.add_argument("--selfcheck", action="store_true", help="只跑裁判与闸门的自检")
    args = ap.parse_args()
    if args.selfcheck:
        ok, n = selfcheck()
        print("自检：%d/%d 正确" % (ok, n))
        return 0 if ok == n else 1

    root = Path(args.root).resolve()
    files = cb.list_shell_files(root)
    skipped, tot = [], {"n": 0, "agree": 0, "classes": {}, "probes": {name: [0, 0] for name, _, _ in PROBES}, "diff": []}
    for p in files:
        if not p.exists():
            continue
        if bash_n(p.read_text(encoding="utf-8").rstrip("\n").split("\n"))[0] != 0:
            skipped.append(str(p.relative_to(root)))
            continue
        res = audit(p)
        for k in ("n", "agree"):
            tot[k] += res[k]
        for k, v in res["classes"].items():
            tot["classes"][k] = tot["classes"].get(k, 0) + v
        for k, v in res["probes"].items():
            tot["probes"][k] = [a + b for a, b in zip(tot["probes"][k], v)]
        for d in res["diff"]:
            tot["diff"].append((str(p.relative_to(root)),) + d)
        if res["diff"]:
            print("%s：%d 个注入点，不一致 %d 处" % (p.relative_to(root), res["n"], len(res["diff"])), flush=True)
    checks = sum(v[1] for v in tot["probes"].values())
    print("文件数 %d；原脚本 bash -n 不过、跳过 %d 个：%s" % (len(files), len(skipped), skipped))
    print("注入点 %d 个，逐探针比对 %d 项：一致 %d 项" % (tot["n"], checks, tot["agree"]))
    for k, v in sorted(tot["classes"].items(), key=lambda kv: -kv[1]):
        print("    裁判分类 %-36s %6d" % (k, v))
    for name, _, _ in PROBES:
        a, t = tot["probes"][name]
        print("    探针「%s」 一致 %d / %d" % (name, a, t))
    for f, ln, name, key, want, got, unc, ctx in tot["diff"][:120]:
        print("    不一致 %s:%d  探针「%s」 裁判=%s 闸门%s%s ｜ 该行: %s" % (
            f, ln, name, key, "没报" if want else "报了", ("｜闸门报无法识别:" + str(unc)) if unc else "", ctx))
    print("RESULT: %s（不一致 %d 处）" % ("PASS" if not tot["diff"] else "FAIL", len(tot["diff"])))
    return 0 if not tot["diff"] else 1


if __name__ == "__main__":
    sys.exit(main())
