#!/usr/bin/env python3
"""安装语义对账表（#85 阶段 3b-2 之后：安装语义住 packages.json，install.sh 是薄壳）。

「仓库中只能有一套安装语义」是薄壳化裁定 A 的硬要求，G1／G4／G5 又把它拆成三条：
载荷集合只由正向 PAYLOAD 定义、verify 摘要按实际载荷算、真源只认 truth 行。
3b-1 之前这张表登记的是 18 份手写 install.sh **各自做了什么**（用来判定哪些行为要
吸收进 skillctl、哪些属于该删的第二套逻辑）；3b-2 之后那些行为全部来自
`system/distribution/packages.json`，由 `skillctl.py` 执行，安装器只剩
`exec python3 …/skillctl.py sync --skill …` 一行。于是这张表改成两道闸门：

- **薄壳对账**：install.sh 里再出现复制／递归删除／chmod／建根／载荷声明／排除表／
  真源推断的构造，就是第二套安装语义 —— 见 `FORBIDDEN_SEMANTICS`，出现即 rc=1；
- **规格对账**：每个安装器必须在规格里有条目、在 truth_sources.conf 里有指向
  `system/skills/<name>` 的 truth 行，deny / keep / 权限表 / prune 与展开后的载荷互相对应
  （由 `package_spec` 在解析时 fail-closed，这里只把结论摊成表）。

判定与差额分析写在 INSTALLER_REGISTRY.md 正文里，不由本脚本生成。

用法：
  python3 system/distribution/installer_registry.py --markdown   # 只打印生成段
  python3 system/distribution/installer_registry.py --json        # 结构化事实
  python3 system/distribution/installer_registry.py --write       # 把生成段写进登记表
  python3 system/distribution/installer_registry.py --check       # 生成段过期 或 有违例 → rc=1
  python3 system/distribution/installer_registry.py --root DIR    # 指向别的仓库（测试用）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import package_spec

BEGIN = "<!-- BEGIN GENERATED: installer_registry -->"
END = "<!-- END GENERATED: installer_registry -->"

# 第二套安装语义的指纹。键＝违例名，值＝在 install.sh 代码（剔整行注释）里认它的正则。
FORBIDDEN_SEMANTICS: dict[str, re.Pattern] = {
    "cp 复制": re.compile(r"(?<![A-Za-z0-9_./-])cp\b"),
    "递归删除": re.compile(r"\brm\s+-[a-zA-Z]*[rf]"),
    "权限修复": re.compile(r"\bchmod\b"),
    "建根": re.compile(r"\bmkdir\b"),
    "软链落点": re.compile(r"\bln\s+-s\b"),
    "PAYLOAD 声明": re.compile(r"^\s*PAYLOAD=", re.M),
    "KEEP 表": re.compile(r"^\s*KEEP=\(", re.M),
    "MODES 表": re.compile(r"^\s*MODES=\(", re.M),
    "install.exclude 引用": re.compile(r"install\.exclude"),
    "truth 自述推断": re.compile(r"truth_sources|grep.*\btruth\b"),
    "自行比对": re.compile(r"\bcmp\s+-s\b|\bdiff\s+-[qr]"),
    "依赖闭包自行解析": re.compile(r"dep_closure\.py|check_dependencies\.py"),
}

# 薄壳必须做到的三件事（缺一样就不是薄壳，而是装了个来路不明的脚本）。
SHELL_CONTRACT: dict[str, re.Pattern] = {
    "定位引擎路径": re.compile(r'^\s*CTL="[^"]*system/distribution/skillctl\.py"', re.M),
    "引擎缺失即停": re.compile(r'\[\s*-\s*f\s+"\$CTL"\s*\]'),
    "包名与目录一致": re.compile(r'^\s*\[\s*"\$\(basename "\$SRC"\)"\s*=\s*"\$NAME"\s*\]', re.M),
    "exec 到 sync": re.compile(r'^\s*exec\s+python3(?:\.13)?\s+"\$CTL"\s+sync\s+--skill\s+"\$NAME"(?:\s+"\$@"\s*)?$', re.M),
}
NAME_ASSIGN = re.compile(r'^\s*NAME="([^"]+)"', re.M)

EXCLUDE_RESIDUE = "install.exclude"


def strip_comments(text: str) -> str:
    """去掉整行注释——注释里写到的构造不能算这份薄壳真的在做这件事。"""
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def canonical_shell(text: str, name: str) -> str:
    """薄壳去掉包名后的归一形态：同构的 18 份算一份。"""
    return text.replace(name, "@NAME@")


def spec_facts(root: Path, name: str) -> dict:
    """规格事实；解析失败不抛——登记表要把「哪一格不合格」摊开给人看。"""
    try:
        entry = package_spec.spec_for(root, name)
    except (package_spec.SpecError, OSError, json.JSONDecodeError) as exc:
        return {"spec_error": str(exc), "entry": None, "files": [], "files_error": None}
    try:
        files = package_spec.resolve_payload(entry, root / "system" / "skills" / name)
        files_error = None
    except package_spec.SpecError as exc:
        files, files_error = [], str(exc)
    return {"spec_error": None, "entry": entry, "files": files, "files_error": files_error}


def collect_entry(root: Path, name: str) -> dict:
    install = root / "system" / "skills" / name / "install.sh"
    text = install.read_text(encoding="utf-8")
    code = strip_comments(text)
    gaps = sorted(k for k, pat in SHELL_CONTRACT.items() if not pat.search(code))
    declared_name = NAME_ASSIGN.search(code)
    if declared_name and declared_name.group(1) != name:
        gaps.append(f"NAME 与目录名不符（NAME={declared_name.group(1)}）")
    facts = spec_facts(root, name)
    entry = facts["entry"] or {}
    rows = {}
    if facts["spec_error"] is None:
        try:
            rows = package_spec.registry_rows(root, name)
        except package_spec.SpecError as exc:
            rows = {"truth": None, "personal": [], "runtime": [], "rows_error": str(exc)}
    return {
        "name": name,
        "lines": len(text.splitlines()),
        "shell_hash": hashlib.sha256(canonical_shell(text, name).encode("utf-8")).hexdigest()[:12],
        "shell_gaps": gaps,
        "forbidden": sorted(k for k, pat in FORBIDDEN_SEMANTICS.items() if pat.search(code)),
        "exclude_residue": (root / "system" / "skills" / name / EXCLUDE_RESIDUE).exists(),
        "spec_error": facts["spec_error"],
        "files_error": facts["files_error"],
        "distribution": entry.get("distribution", "未登记"),
        "payload": entry.get("payload", []),
        "deny": entry.get("deny", []),
        "keep": entry.get("keep", []),
        "files": facts["files"],
        "perm": entry.get("perm", {"policy": "—", "modes": {}, "exec_globs": []}),
        "prune": entry.get("prune", {"mode": "—", "items": []}),
        "dep_preflight": entry.get("dep_preflight", {"enabled": False, "script": None, "args": []}),
        "external_closure": entry.get("external_closure", "—"),
        "landings": entry.get("landings", []),
        "truth": rows.get("truth"),
        "personal": rows.get("personal", []),
        "runtime": rows.get("runtime", []),
        "rows_error": rows.get("rows_error"),
    }


def collect(root: Path) -> list[dict]:
    return [collect_entry(root, d.name) for d in sorted((root / "system" / "skills").iterdir())
            if d.is_dir() and (d / "install.sh").exists()]


def packages_without_installer(root: Path) -> list[str]:
    return [d.name for d in sorted((root / "system" / "skills").iterdir())
            if d.is_dir() and (d / "SKILL.md").exists() and not (d / "install.sh").exists()]


def declared_client_paths(root: Path) -> dict[str, list[str]]:
    """clients.json 登记的「客户端根 → 客户端名」；同一个根可能挂着多个客户端名。"""
    path = root / "system" / "distribution" / "clients.json"
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, list[str]] = {}
    for client, cfg in data.get("clients", {}).items():
        raw = str(cfg.get("path") or "")
        if raw:
            # clients.json 用 ~ 写法，规格用 HOME 相对写法——归一到同一口径才能对账。
            out.setdefault(raw.replace("~/", "", 1).rstrip("/"), []).append(client)
    return out


def dependency_facts(root: Path) -> dict[str, dict]:
    """每包的 dependencies.json：required/optional 件数、引用到的其它技能包。"""
    out = {}
    for manifest in sorted((root / "system" / "skills").glob("*/dependencies.json")):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        deps = data.get("dependencies", [])
        others = sorted({m.group(1) for d in deps
                         for m in [re.match(r"system/skills/([^/]+)/", str(d.get("path", "")))] if m})
        out[manifest.parent.name] = {
            "required": sum(1 for d in deps if d.get("kind") == "required" or d.get("required")),
            "optional": sum(1 for d in deps if d.get("kind") == "optional"),
            "total": len(deps),
            "other_packages": others,
            "with_dest": sum(1 for d in deps if d.get("dest")),
        }
    return out


def raw_distributions(root: Path) -> dict[str, str]:
    """规格里每个包声称的 distribution（原样读，不做校验）——表 8 要区分「登记为 none」与「压根没登记」。"""
    path = root / "system" / "distribution" / "packages.json"
    if not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return {name: (entry or {}).get("distribution", "**条目不是对象**")
            for name, entry in (doc.get("packages") or {}).items()}


def violations(entries: list[dict]) -> list[str]:
    """不靠生成段是否过期也要咬得住的硬违例——薄壳里残留语义、规格缺失、truth 行不合格。"""
    out = []
    for e in entries:
        if e["forbidden"]:
            out.append(f"{e['name']}: install.sh 里残留第二套安装语义 → {'、'.join(e['forbidden'])}")
        if e["shell_gaps"]:
            out.append(f"{e['name']}: install.sh 不是合格薄壳，缺 {'、'.join(e['shell_gaps'])}")
        if e["exclude_residue"]:
            out.append(f"{e['name']}: 包目录里还有 {EXCLUDE_RESIDUE}——排除已迁到 packages.json 的 deny")
        if e["spec_error"]:
            out.append(f"{e['name']}: 规格不合格 → {e['spec_error']}")
        elif e["distribution"] == "client":
            if e["files_error"]:
                out.append(f"{e['name']}: 载荷展开不合格 → {e['files_error']}")
            if e["rows_error"]:
                out.append(f"{e['name']}: truth 登记表不合格 → {e['rows_error']}")
            elif e["truth"] is None:
                out.append(f"{e['name']}: truth 行未登记，应为 system/skills/{e['name']}（G5）")
            elif e["truth"] != f"system/skills/{e['name']}":
                out.append(f"{e['name']}: truth 行指向 {e['truth']}，应为 system/skills/{e['name']}（G5）")
    return out


def md_table(headers: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    out += ["| " + " | ".join(c.replace("|", "\\|") for c in r) + " |" for r in rows]
    return "\n".join(out)


def render_markdown(entries: list[dict], root: Path) -> str:
    clients = declared_client_paths(root)
    orphan = packages_without_installer(root)
    deps = dependency_facts(root)
    shapes: dict[str, int] = {}
    for e in entries:
        shapes[e["shell_hash"]] = shapes.get(e["shell_hash"], 0) + 1

    def mark(ok: bool, yes="一致", no="**违例**") -> str:
        return yes if ok else no

    rows1 = [[e["name"], str(e["lines"]),
              "同构" if shapes[e["shell_hash"]] == len(entries) else f"**独立写法（{shapes[e['shell_hash']]} 份）**",
              mark(not e["shell_gaps"], "齐", "缺 " + "、".join(e["shell_gaps"])),
              "无" if not e["forbidden"] else "**" + "、".join(e["forbidden"]) + "**",
              "无" if not e["exclude_residue"] else "**有残留**"] for e in entries]

    rows3 = [[e["name"],
              " + ".join(l["id"] for l in e["landings"]) or "—",
              " + ".join("create" if l["on_absent"] == "create" else "skip" for l in e["landings"]) or "—",
              "、".join("、".join(clients.get(l["path"]) or [f"**{l['path']} 未登记**"])
                        for l in e["landings"]) or "—"] for e in entries]

    rows5 = [[e["name"], "、".join(e["keep"]) or "—",
              "、".join(f"**{p} 同时在载荷里**" for p in e["keep"] if p in e["files"]) or "无",
              "、".join(e["personal"]) or "—", "、".join(e["runtime"]) or "—"] for e in entries]

    def truth_cell(e: dict) -> str:
        if e["rows_error"]:
            return f"**登记表不合格：{e['rows_error']}**"
        if e["truth"] is None:
            return "**未登记**"
        return e["truth"] if e["truth"] == f"system/skills/{e['name']}" else f"**{e['truth']}（应为 system/skills/{e['name']}）**"

    declared = raw_distributions(root)
    by_name = {e["name"]: e for e in entries}

    blocks = [
        "### 表 1 · 薄壳对账（安装语义只能有一套）",
        md_table(["包", "行", "与其余薄壳", "契约四件", "残留的第二套语义", "install.exclude 文件"], rows1),
        "### 表 2 · 载荷集合（正向 PAYLOAD ＋ deny 差额，G1）",
        md_table(["包", "分发", "PAYLOAD 顶层项", "展开件数", "deny 差额"],
                 [[e["name"], e["distribution"], " ".join(e["payload"]) or "—",
                   str(len(e["files"])), "、".join(e["deny"]) or "—"] for e in entries]),
        "### 表 3 · 落点与建根策略（G3 现状，不改行为）",
        md_table(["包", "落点 id", "缺根时", "对应 clients.json 客户端"], rows3),
        "### 表 4 · 权限与清旧件（G2 现状，只登记不改值）",
        md_table(["包", "perm.policy", "modes 条数", "exec_globs", "prune", "依赖预检", "外部闭包"],
                 [[e["name"], e["perm"]["policy"], str(len(e["perm"]["modes"])),
                   "、".join(e["perm"]["exec_globs"]) or "—",
                   e["prune"]["mode"] + (f"({','.join(e['prune']['items'])})" if e["prune"]["items"] else ""),
                   "有" if e["dep_preflight"]["enabled"] else "—",
                   e["external_closure"]] for e in entries]),
        "### 表 5 · 保留件三来源（spec keep / personal / runtime，G6）",
        md_table(["包", "spec keep", "keep 与载荷重叠", "personal 登记", "runtime 登记"], rows5),
        "### 表 6 · 依赖声明与载荷（dependencies.json 谁下发）",
        md_table(["包", "dependencies.json 在 PAYLOAD", "声明依赖", "required", "optional", "已声明 dest", "引用其它包"],
                 [[name,
                   ("是" if name in by_name and "dependencies.json" in by_name[name]["payload"] else "**否**"),
                   str(f["total"]), str(f["required"]), str(f["optional"]), str(f["with_dest"]),
                   "、".join(f["other_packages"]) or "—"] for name, f in deps.items()]),
        "### 表 7 · 真源登记对账（G5：无 truth 行即拒绝）",
        md_table(["包", "truth 行", "truth 与包名一致"],
                 [[e["name"], truth_cell(e), mark(e["truth"] == f"system/skills/{e['name']}")] for e in entries]),
        "### 表 8 · 带 SKILL.md 但没有安装器的包",
        md_table(["包", "规格里怎么标", "后果"],
                 [[n, declared.get(n, "**未登记**"),
                   "skillctl 可打包，但 install.sh 路线永远装不到它"] for n in orphan] or [["—", "—", "无"]]),
        "### 表 9 · 违例清单（非空即 --check 失败）",
        md_table(["违例"], [[v] for v in violations(entries)] or [["无"]]),
    ]
    return "\n\n".join(blocks)


def generated_block(root: Path) -> str:
    return render_markdown(collect(root), root)


def read_registry(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if BEGIN not in text or END not in text:
        raise SystemExit(f"FAIL: {path} 缺生成段标记 {BEGIN}")
    return text[text.index(BEGIN) + len(BEGIN):text.index(END)].strip("\n")


def write_registry(path: Path, root: Path) -> None:
    text = path.read_text(encoding="utf-8")
    head = text[:text.index(BEGIN) + len(BEGIN)]
    tail = text[text.index(END):]
    path.write_text(head + "\n\n" + generated_block(root) + "\n\n" + tail, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("--registry", default=str(Path(__file__).resolve().parents[2]
                                              / "system/development/distribution/INSTALLER_REGISTRY.md"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    root, registry = Path(args.root), Path(args.registry)
    entries = collect(root)

    if args.json:
        print(json.dumps({"installers": entries, "without_installer": packages_without_installer(root),
                          "violations": violations(entries)}, ensure_ascii=False, indent=2))
        return 0
    if args.markdown:
        print(generated_block(root))
        return 0
    if args.write:
        write_registry(registry, root)
        print(f"ok 生成段已写入 {registry}")
        return 0
    if args.check:
        bad = violations(entries)
        for line in bad:
            print(f"FAIL 安装语义违例：{line}", file=sys.stderr)
        current = read_registry(registry)
        want = generated_block(root)
        if current != want:
            print(f"FAIL 登记表生成段与现状不一致：{registry}\n"
                  f"     重跑 python3 system/distribution/installer_registry.py --write", file=sys.stderr)
            return 1
        if bad:
            return 1
        print(f"ok {len(entries)} 份薄壳语义为零、规格与 truth 登记齐全，登记表生成段与现状一致")
        return 0
    ap.print_help()
    return 64


if __name__ == "__main__":
    raise SystemExit(main())
