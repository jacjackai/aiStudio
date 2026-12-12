#!/usr/bin/env python3
"""技能分发载荷规格（#85 阶段 3b，G1/G4/G5 裁定的落地层）。

仓库里只允许存在一套安装语义：`system/skills/<name>/install.sh` 是薄壳，载荷集合、
权限、清旧件、保留件、落点这些行为全部由 `system/distribution/packages.json`
声明，由本模块解析，由 `skillctl.py` 执行。规格之外不做任何推断——
不从 `cp` 行反推载荷，不用「整包减排除」，没有 truth 行就拒绝。
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
from pathlib import Path, PurePosixPath

SPEC_REL = PurePosixPath("system/distribution/packages.json")
TRUTH_REL = PurePosixPath("system/skills/skill-edit-sync/scripts/truth_sources.conf")

RECURSION_EXCLUDE_DIRS = ("__pycache__", ".pytest_cache")
RECURSION_EXCLUDE_FILES = (".DS_Store",)
RECURSION_EXCLUDE_SUFFIXES = (".pyc", ".pyo")
# 装机脚本与登记元数据永远不是客户端载荷；写明而不是藏在遍历分支里。
NEVER_IN_PAYLOAD = ("install.sh", "install.exclude")

PERM_POLICIES = ("modes", "exec", "source")
PRUNE_MODES = ("stale", "items", "none")
ON_ABSENT = ("create", "skip")
CLOSURE_MODES = ("none", "preflight-only", "installed")
DISTRIBUTION_MODES = ("client", "none")
OCTAL_MODE = re.compile(r"^[0-7]{4}$")


class SpecError(RuntimeError):
    pass


def _normalized_rel(value: str, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SpecError(f"{where}: 路径必须是非空字符串")
    if value.startswith("/") or "\\" in value:
        raise SpecError(f"{where}: 不接受绝对路径或反斜杠 → {value}")
    parts = PurePosixPath(value).parts
    if not parts or any(p in ("", ".", "..") for p in parts):
        raise SpecError(f"{where}: 非规范路径段 → {value}")
    if value != PurePosixPath(*parts).as_posix():
        raise SpecError(f"{where}: 路径写法非规范（多余斜杠或空白）→ {value}")
    return value


def _check_unique(items: list[str], where: str) -> None:
    seen = set()
    for it in items:
        if it in seen:
            raise SpecError(f"{where}: 条目重复 → {it}")
        seen.add(it)


def is_excluded_by_rule(rel: str) -> bool:
    parts = PurePosixPath(rel).parts
    if any(p in RECURSION_EXCLUDE_DIRS for p in parts):
        return True
    name = parts[-1]
    return name in RECURSION_EXCLUDE_FILES or name.endswith(RECURSION_EXCLUDE_SUFFIXES)


def load_raw(root: Path) -> dict:
    path = root / Path(SPEC_REL.as_posix())
    if not path.is_file():
        raise SpecError(f"缺少分发规格文件：{path}")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SpecError(f"{path} 不是合法 JSON：{exc}") from exc
    if doc.get("schema_version") != 1 or not isinstance(doc.get("packages"), dict):
        raise SpecError(f"{path}: schema_version 必须为 1 且带 packages 映射")
    return doc


def validate_entry(name: str, entry: dict, pkg_dir: Path) -> dict:
    """规格自检 + 对真源核一遍。返回归一化后的条目，任何一条不过就抛错。"""
    where = f"packages[{name}]"
    if not isinstance(entry, dict):
        raise SpecError(f"{where}: 必须是对象")
    unknown = sorted(set(entry) - {
        "distribution", "payload", "deny", "keep", "perm", "prune",
        "dep_preflight", "external_closure", "landings", "notes"})
    if unknown:
        raise SpecError(f"{where}: 出现未定义的字段 {unknown}")

    out = dict(entry)
    out["distribution"] = out.get("distribution", "client")
    if out["distribution"] not in DISTRIBUTION_MODES:
        raise SpecError(f"{where}: distribution 必须是 {DISTRIBUTION_MODES}")

    payload = [_check_item(name, i, f"{where}.payload") for i in out.get("payload", [])]
    _check_unique(payload, f"{where}.payload")
    if out["distribution"] == "client":
        if not payload:
            raise SpecError(f"{where}: 下发给客户端的包必须有非空正向 PAYLOAD")
        if "SKILL.md" not in payload:
            raise SpecError(f"{where}: PAYLOAD 必须显式包含 SKILL.md，不得由工具默认追加")
    out["payload"] = payload

    deny = [_check_item(name, i, f"{where}.deny") for i in out.get("deny", [])]
    _check_unique(deny, f"{where}.deny")
    out["deny"] = deny
    keep = [_check_item(name, i, f"{where}.keep") for i in out.get("keep", [])]
    _check_unique(keep, f"{where}.keep")
    out["keep"] = keep

    perm = out.get("perm", {"policy": "source"})
    if not isinstance(perm, dict) or perm.get("policy") not in PERM_POLICIES:
        raise SpecError(f"{where}: perm.policy 必须是 {PERM_POLICIES}")
    modes = perm.get("modes", {})
    if not isinstance(modes, dict):
        raise SpecError(f"{where}: perm.modes 必须是 相对路径 → 四位八进制 的映射")
    for rel, mode in modes.items():
        _check_item(name, rel, f"{where}.perm.modes")
        if not isinstance(mode, str) or not OCTAL_MODE.match(mode):
            raise SpecError(f"{where}.perm.modes[{rel}]: 权限必须是四位八进制字符串，收到 {mode!r}")
    globs = perm.get("exec_globs", [])
    for g in globs:
        _check_item(name, g, f"{where}.perm.exec_globs")
    out["perm"] = {"policy": perm["policy"], "modes": dict(modes), "exec_globs": list(globs)}

    prune = out.get("prune", {"mode": "none", "items": []})
    if not isinstance(prune, dict) or prune.get("mode") not in PRUNE_MODES:
        raise SpecError(f"{where}: prune.mode 必须是 {PRUNE_MODES}")
    pitems = [_check_item(name, i, f"{where}.prune.items") for i in prune.get("items", [])]
    _check_unique(pitems, f"{where}.prune.items")
    out["prune"] = {"mode": prune["mode"], "items": pitems}

    dep = out.get("dep_preflight", {"enabled": False, "args": []})
    if not isinstance(dep, dict) or not isinstance(dep.get("enabled", False), bool):
        raise SpecError(f"{where}: dep_preflight 必须是 {{enabled, script, args}}")
    args = dep.get("args", [])
    for a in args:
        if not isinstance(a, str) or not re.fullmatch(r"--?[A-Za-z0-9_-]+", a):
            raise SpecError(f"{where}.dep_preflight.args: 只接受选项名，收到 {a!r}")
    script = dep.get("script")
    if dep["enabled"] and not isinstance(script, str):
        raise SpecError(f"{where}.dep_preflight: enabled=true 必须声明预检脚本的相对路径，"
                        f"不靠 scripts/check_dependencies.py 这个约定推断")
    if script is not None:
        script = _check_item(name, script, f"{where}.dep_preflight.script")
    out["dep_preflight"] = {"enabled": bool(dep["enabled"]), "script": script, "args": list(args)}

    out["external_closure"] = out.get("external_closure", "none")
    if out["external_closure"] not in CLOSURE_MODES:
        raise SpecError(f"{where}: external_closure 必须是 {CLOSURE_MODES}")

    landings = out.get("landings", [])
    if out["distribution"] == "client" and not landings:
        raise SpecError(f"{where}: 至少声明一个落点")
    seen_ids = set()
    norm_landings = []
    for idx, l in enumerate(landings):
        lw = f"{where}.landings[{idx}]"
        if not isinstance(l, dict):
            raise SpecError(f"{lw}: 必须是对象")
        if sorted(l) != sorted({"id", "path", "on_absent"}):
            raise SpecError(f"{lw}: 字段必须恰为 id / path / on_absent")
        if l["id"] in seen_ids:
            raise SpecError(f"{lw}: 落点 id 重复 → {l['id']}")
        seen_ids.add(l["id"])
        if l["on_absent"] not in ON_ABSENT:
            raise SpecError(f"{lw}: on_absent 必须是 {ON_ABSENT}")
        p = _rel_to_str(l["path"], f"{lw}.path")
        norm_landings.append({"id": l["id"], "path": p, "on_absent": l["on_absent"]})
    out["landings"] = norm_landings

    if out["distribution"] == "none":
        if payload or landings:
            raise SpecError(f"{where}: distribution=none 的包不得声明 payload 或 landings")
        return out

    if not pkg_dir.is_dir():
        raise SpecError(f"{where}: 真源目录不存在 → {pkg_dir}")
    if not (pkg_dir / "SKILL.md").is_file():
        raise SpecError(f"{where}: 真源缺 SKILL.md → {pkg_dir}")
    for item in payload:
        if not (pkg_dir / item).exists():
            raise SpecError(f"{where}: PAYLOAD 项在真源不存在 → {item}")
    return out


def _check_item(name: str, value, where: str) -> str:
    return _rel_to_str(value, f"{where}（包 {name}）")


def _rel_to_str(value, where: str) -> str:
    if not isinstance(value, str):
        raise SpecError(f"{where}: 必须是字符串")
    return _normalized_rel(value.strip(), where)


def load(root: Path) -> dict[str, dict]:
    """读取并校验全部条目；返回 包名 → 归一化条目。"""
    doc = load_raw(root)
    entries = {}
    for name, entry in sorted(doc["packages"].items()):
        entries[name] = validate_entry(name, entry, root / "system" / "skills" / name)
    return entries


def client_packages(root: Path) -> dict[str, dict]:
    return {n: e for n, e in load(root).items() if e["distribution"] == "client"}


def spec_for(root: Path, name: str) -> dict:
    entries = load(root)
    if name not in entries:
        raise SpecError(
            f"包 {name} 未在 {SPEC_REL.as_posix()} 登记——载荷集合必须由 LEAD 裁定后显式声明，"
            f"不从安装器或目录内容推断")
    entry = entries[name]
    if entry["distribution"] != "client":
        raise SpecError(
            f"包 {name} 的 distribution=none（未获客户端分发资格）——"
            f"须先按 LEAD 裁定单列入册，再谈安装与校验")
    return entry


def resolve_payload(entry: dict, pkg_dir: Path) -> list[str]:
    """正向 PAYLOAD → 载荷文件相对路径集合（目录按固定递归规则展开，剔除 deny）。"""
    name = pkg_dir.name
    files: list[str] = []
    for item in entry["payload"]:
        base = pkg_dir / item
        if base.is_symlink():
            raise SpecError(f"packages[{name}]: 载荷项是软链，拒绝 → {item}")
        if base.is_file():
            if item in NEVER_IN_PAYLOAD or is_excluded_by_rule(item):
                raise SpecError(f"packages[{name}]: PAYLOAD 显式列出了非载荷件 → {item}")
            files.append(item)
            continue
        if not base.is_dir():
            raise SpecError(f"packages[{name}]: 载荷项既不是文件也不是目录 → {item}")
        for current, dirs, names in os.walk(base, topdown=True, followlinks=False):
            cur = Path(current)
            dirs[:] = sorted(d for d in dirs if d not in RECURSION_EXCLUDE_DIRS
                             and not (cur / d).is_symlink())
            for fn in sorted(names):
                path = cur / fn
                rel = path.relative_to(pkg_dir).as_posix()
                if path.is_symlink():
                    raise SpecError(f"packages[{name}]: 载荷目录内有软链，拒绝 → {rel}")
                if is_excluded_by_rule(rel) or rel in NEVER_IN_PAYLOAD:
                    continue
                if not path.is_file():
                    raise SpecError(f"packages[{name}]: 载荷里有非常规文件 → {rel}")
                files.append(rel)
    files.sort()
    if len(set(files)) != len(files):
        raise SpecError(f"packages[{name}]: PAYLOAD 项之间有重叠，展开后重复")
    denied = set(entry["deny"])
    unknown = sorted(denied - set(files))
    if unknown:
        raise SpecError(
            f"packages[{name}]: deny 指向不在载荷内的文件（差额已过期）→ {unknown}")
    keep_out_of_payload = sorted(set(entry["keep"]) & set(files))
    if keep_out_of_payload:
        raise SpecError(f"packages[{name}]: keep 与载荷文件重叠 → {keep_out_of_payload}")
    result = [f for f in files if f not in denied]
    if not result:
        raise SpecError(f"packages[{name}]: 剔除 deny 后载荷为空")
    if entry["perm"]["policy"] == "modes":
        missing = sorted(set(result) - set(entry["perm"]["modes"]))
        extra = sorted(set(entry["perm"]["modes"]) - set(result))
        if missing or extra:
            raise SpecError(
                f"packages[{name}]: 权限表与载荷不对应——缺权限登记 {missing}，"
                f"权限表多出 {extra}")
    for rel in result:
        if not (pkg_dir / rel).is_file():
            raise SpecError(f"packages[{name}]: 载荷文件读不到 → {rel}")
    return result


def truth_inventory(entry: dict, pkg_dir: Path, rels: list[str]) -> dict[str, list[str]]:
    """真源目录里的件按规格口径分三堆，供校验器与安装器共用同一条边界（G1）。

    - `payload`：随包下发到客户端的件（＝ `resolve_payload` 的结果）。
    - `noise`：装机脚本与缓存杂项。两侧都不判定——它们既不下发，安装位上残留的旧件
      也不在本轮清理范围内（G6 的保留边界）。
    - `held_out`：真源里有、规格声明不下发的开发件（仓库自测脚本这类）。
      这些件留在安装位就是「不符合载荷规则」，校验器必须点名。

    分堆的判据只有这一份：校验器里再抄一遍 `__pycache__`／`.pyc` 清单，就是第二套排除语义。
    """
    name = pkg_dir.name
    inside = set(rels)
    missing = sorted(r for r in inside if not (pkg_dir / r).is_file())
    if missing:
        raise SpecError(f"packages[{name}]: 载荷件在真源里读不到 → {missing}")
    inv: dict[str, list[str]] = {"payload": sorted(inside), "held_out": [], "noise": []}
    for current, dirs, names in os.walk(pkg_dir, topdown=True, followlinks=False):
        cur = Path(current)
        dirs[:] = sorted(d for d in dirs if not (cur / d).is_symlink())
        for fn in sorted(names):
            path = cur / fn
            rel = path.relative_to(pkg_dir).as_posix()
            if rel in inside:
                continue
            if path.is_symlink():
                raise SpecError(f"packages[{name}]: 真源目录里有软链，拒绝 → {rel}")
            if not path.is_file():
                raise SpecError(f"packages[{name}]: 真源里有非常规文件 → {rel}")
            if is_excluded_by_rule(rel) or rel in NEVER_IN_PAYLOAD:
                inv["noise"].append(rel)
            else:
                inv["held_out"].append(rel)
    return inv


def mode_for(entry: dict, rel: str, pkg_dir: Path) -> int | None:
    """安装位上该文件应有的权限；None 表示「与真源一致」。"""
    perm = entry["perm"]
    if perm["policy"] == "modes":
        return int(perm["modes"][rel], 8)
    if perm["policy"] == "exec":
        if any(fnmatch.fnmatch(rel, g) for g in perm["exec_globs"]):
            return 0o755
    if pkg_dir is None:
        return None
    return (pkg_dir / rel).stat().st_mode & 0o777


def exec_globs_cover(entry: dict, files: list[str]) -> list[str]:
    """返回没有匹配到任何载荷文件的 glob（死规则要显式失败，不能悄悄留着）。"""
    dead = []
    for g in entry["perm"]["exec_globs"]:
        if not any(fnmatch.fnmatch(f, g) for f in files):
            dead.append(g)
    return dead


def prune_targets(entry: dict, files: list[str]) -> list[str]:
    """安装位上要先整体删掉再重拷的顶层项（`rm -rf` 的那几个）。"""
    if entry["prune"]["mode"] != "items":
        return []
    items = entry["prune"]["items"]
    if items == ["*"]:
        tops = {PurePosixPath(item).parts[0] for item in entry["payload"]}
        tops |= {PurePosixPath(f).parts[0] for f in files}
        return sorted(tops)
    payload_tops = {PurePosixPath(item).as_posix() for item in entry["payload"]}
    for it in items:
        if it not in payload_tops:
            raise SpecError(f"prune.items 指向不在 PAYLOAD 里的项 → {it}")
    return sorted(items)


def truth_line(root: Path, name: str) -> str | None:
    """truth_sources.conf 里该包的真源行；没有返回 None（调用方必须拒绝）。"""
    return registry_rows(root, name)["truth"]


def registry_rows(root: Path, name: str) -> dict:
    """真源登记表的三种行一起取：truth / personal / runtime（G6 的保留规则原样沿用）。

    行的写法不合规就抛错——豁免清单读错一个字段，等于把安装位上别人的文件判成多余件删掉。
    """
    path = root / Path(TRUTH_REL.as_posix())
    if not path.is_file():
        raise SpecError(f"缺少真源登记表：{path}")
    rows = {"truth": None, "personal": [], "runtime": []}
    seen = {"truth": 0, "personal": 0, "runtime": 0}
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split()
        kind = parts[0]
        if kind not in rows or len(parts[1:]) < 1 or parts[1] != name:
            continue
        if kind == "truth":
            if len(parts) != 3:
                raise SpecError(f"truth 行须为「truth <技能名> <相对仓库根目录>」→ {s}")
            seen["truth"] += 1
            if rows["truth"] is not None and rows["truth"] != parts[2]:
                raise SpecError(f"技能 {name} 有两条不一致的 truth 行，先定唯一真源")
            rows["truth"] = _check_item(name, parts[2], "truth_sources.conf.truth")
            continue
        if len(parts) < 3:
            raise SpecError(f"{kind} 行缺路径参数 → {s}")
        if len(parts) > 3 and not parts[3].startswith("#"):
            raise SpecError(f"{kind} 行路径后跟了无法解释的内容（路径含空格？）→ {s}")
        value = _check_item(name, parts[2], f"truth_sources.conf.{kind}")
        seen[kind] += 1
        if value in rows[kind]:
            raise SpecError(f"{kind} 行重复登记 → {name} {value}")
        rows[kind].append(value)
    if seen["truth"] > 1:
        raise SpecError(f"技能 {name} 登记了多行 truth，取哪一行须由 LEAD 裁定")
    return rows
