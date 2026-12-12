#!/usr/bin/env python3
"""Portable installer/exporter for GPT Novel Agent Skills.

The repository's system/skills/<name>/ directories are canonical. This tool deploys
complete skill packages to local discovery directories or exports packages for
clients that require GUI import/upload.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dep_closure  # noqa: E402  (sibling module; keep stdlib-only, no packaging)
import package_spec  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_FILENAME = ".gpt-novel-deps.json"
# 仓库身份靠项目标记判定，不靠目录层级猜（#85 阶段 3a 裁定 8）；薄壳沿用同一道门。
REPO_MARKERS = ("AGENTS.md", "system/distribution/clients.json",
                "system/distribution/packages.json")
MISSING_SENTINEL = b"<missing>"


class DistributionError(RuntimeError):
    pass


def _spec_fail(exc: package_spec.SpecError) -> DistributionError:
    return DistributionError(str(exc))


def check_repo_identity(root: Path) -> None:
    for marker in REPO_MARKERS:
        if not (root / marker).exists():
            raise DistributionError(f"仓库根校验失败：{root} 缺项目标记 {marker}")


def load_clients(root: Path) -> dict:
    path = root / "system" / "distribution" / "clients.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DistributionError(f"cannot read client manifest {path}: {exc}") from exc
    if data.get("schema_version") != 1 or not isinstance(data.get("clients"), dict):
        raise DistributionError(f"unsupported client manifest: {path}")
    return data["clients"]


def client_expected_packages(root: Path, client_key: str, clients: dict) -> list[str]:
    """客户端「应有包」清单，并与 packages.json 的着陆声明双向核对。

    expected_packages 不是过滤提示，而是该客户端安装位的验收范围：凡是期望的包
    必须显式声明对应 landing；凡是声明了该 landing 的包也必须列入期望。缺一边就
    拒绝——否则「少装一个」和「少验一个」会互相掩护。
    """
    client = clients.get(client_key)
    if client is None:
        raise DistributionError(f"unknown client {client_key!r}")
    if client.get("kind") != "directory":
        raise DistributionError(f"{client_key} has no directly verifiable local directory; use export")
    landing = client.get("landing")
    expected = client.get("expected_packages")
    if not isinstance(landing, str) or not landing:
        raise DistributionError(f"client {client_key} 未声明 landing")
    if not isinstance(expected, list) or not all(isinstance(n, str) for n in expected):
        raise DistributionError(f"client {client_key} 未声明 expected_packages 清单")
    if len(set(expected)) != len(expected):
        raise DistributionError(f"client {client_key} 的 expected_packages 有重复项")
    packages = package_spec.client_packages(root)
    unknown = sorted(set(expected) - set(packages))
    if unknown:
        raise DistributionError(
            f"client {client_key} 的 expected_packages 含未登记为客户端载荷的包："
            f"{', '.join(unknown)}")
    declaring = sorted(
        name for name, entry in packages.items()
        if any(l.get("id") == landing for l in entry.get("landings", [])))
    undeclared = sorted(set(expected) - set(declaring))
    unexpected = sorted(set(declaring) - set(expected))
    if undeclared or unexpected:
        parts = []
        if undeclared:
            parts.append("期望但未声明 landing=" + landing + "：" + ", ".join(undeclared))
        if unexpected:
            parts.append("声明 landing=" + landing + " 但未列入期望：" + ", ".join(unexpected))
        raise DistributionError(
            f"client {client_key} 的 expected_packages 与 packages.json 不一致——"
            + "；".join(parts))
    return expected


def entry_for(root: Path, name: str) -> dict:
    """包的安装规格。未登记或 distribution=none 一律拒绝——载荷集合不许推断。"""
    try:
        return package_spec.spec_for(root, name)
    except package_spec.SpecError as exc:
        raise _spec_fail(exc) from exc


def position_files(base: Path) -> dict[str, tuple[str, int]]:
    """安装位现状：相对路径 → (内容 sha256, 权限位)。按同一条递归规则剔缓存。

    符号链接（文件与目录）都只记录链接本身、不跟随目标。目录链接必须出现在这里，
    否则未登记的链接目录会连同目标内容整体逃过 verify_position 的反向扫描（G4）。
    """
    out: dict[str, tuple[str, int]] = {}
    for current, dirs, names in os.walk(base, topdown=True, followlinks=False):
        cur = Path(current)
        kept: list[str] = []
        for d in dirs:
            if d in package_spec.RECURSION_EXCLUDE_DIRS:
                continue
            rel = (cur / d).relative_to(base).as_posix()
            if (cur / d).is_symlink():
                if not package_spec.is_excluded_by_rule(rel):
                    out[rel] = ("symlink", 0)
                continue
            kept.append(d)
        dirs[:] = kept
        for fn in names:
            path = cur / fn
            rel = path.relative_to(base).as_posix()
            if package_spec.is_excluded_by_rule(rel):
                continue
            if path.is_symlink():
                out[rel] = ("symlink", 0)
                continue
            if not path.is_file():
                continue
            out[rel] = (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mode & 0o777)
    return out


def files_digest(base: Path, rels: list[str]) -> tuple[str, int]:
    """载荷摘要：按同一份规范化相对路径集合计算（G4）。

    源端与目标端共用这个函数——目标端缺件时以 MISSING_SENTINEL 计入，摘要照算且
    必然与源端不等，缺失既能逐项报告，也不会因为「少一个文件」而悄悄换算法。
    """
    digest = hashlib.sha256()
    for rel in rels:
        path = base / rel
        data = path.read_bytes() if path.is_file() and not path.is_symlink() else MISSING_SENTINEL
        rel_b = rel.encode("utf-8")
        digest.update(len(rel_b).to_bytes(8, "big"))
        digest.update(rel_b)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest(), len(rels)


def perms_digest(modes: dict[str, int], rels: list[str]) -> tuple[str, int]:
    """权限摘要与字节摘要分开算：字节没变、权限被改也要能被这一路抓出来。"""
    digest = hashlib.sha256()
    for rel in rels:
        digest.update(rel.encode("utf-8"))
        digest.update(format(modes.get(rel, -1), "05o").encode("ascii"))
    return digest.hexdigest(), len(rels)


def package_digest(root: Path, name: str) -> tuple[str, int]:
    """按规格载荷集合算摘要（G4）——不再按「整包减排除」推断，未登记的包直接拒绝。"""
    plan = build_plan(root, name)
    return files_digest(plan["skill_dir"], plan["rels"])


# ---- 统一同步引擎（#85 阶段 3b-2：安装语义只此一份，薄壳不再自带第二套）----

def build_plan(root: Path, name: str) -> dict:
    """把规格解析成本轮同步/校验需要的全部事实。任何一条不过都在写盘之前抛错。"""
    check_repo_identity(root)
    entry = entry_for(root, name)
    if entry["external_closure"] == "installed":
        raise DistributionError(
            f"包 {name} 声明 external_closure=installed：外部闭包作为独立载荷件下发尚未实现，"
            f"须先由 LEAD 裁定口径，不在未实现时按「已下发」假装通过")
    try:
        rows = package_spec.registry_rows(root, name)
    except package_spec.SpecError as exc:
        raise _spec_fail(exc) from exc
    truth = rows["truth"]
    expected = f"system/skills/{name}"
    if truth is None:
        raise DistributionError(
            f"拒绝：包 {name} 在 {package_spec.TRUTH_REL.as_posix()} 没有 truth 行——"
            f"真源不从 install.sh 自述或目录位置推断（G5），先补登记再装")
    if truth != expected:
        raise DistributionError(
            f"拒绝：包 {name} 的 truth 登记指向 {truth}，与仓库真源 {expected} 不一致——"
            f"安装中止，先按 LEAD 裁定对齐登记表")
    skill_dir = root / "system" / "skills" / name
    # 先验真源再动任何安装位：真源不合格就整体拒绝，安装位保持原样（沿用各安装器原有的准入顺序）
    head = skill_dir / "SKILL.md"
    if not head.is_file() or head.read_text(
            encoding="utf-8", errors="replace").split("\n", 1)[0] != "---":
        raise DistributionError(f"真源缺 frontmatter → {head}")
    try:
        rels = package_spec.resolve_payload(entry, skill_dir)
        prune_items = package_spec.prune_targets(entry, rels)
    except package_spec.SpecError as exc:
        raise _spec_fail(exc) from exc
    modes: dict[str, int] = {}
    for rel in rels:
        mode = package_spec.mode_for(entry, rel, skill_dir)
        if mode is None:
            raise DistributionError(f"包 {name}: 载荷文件算不出应有权限 → {rel}")
        modes[rel] = mode
    warnings = []
    dead = package_spec.exec_globs_cover(entry, rels)
    if dead:
        warnings.append(f"perm.exec_globs 没有命中任何载荷文件（声明保留、当前为空规则）→ {dead}")
    dep = entry["dep_preflight"]
    if dep["enabled"]:
        script = dep.get("script")
        if not script:
            raise DistributionError(f"包 {name}: dep_preflight.enabled 但没声明 script")
        if script not in rels:
            raise DistributionError(
                f"包 {name}: dep_preflight.script 必须是随包下发的载荷件 → {script}")
    keep = set(entry["keep"])
    personal = set(rows["personal"])
    runtime = list(rows["runtime"])
    payload_tops = {PurePosixPath(item).parts[0] for item in entry["payload"]}
    # 保留件（安装器 keep ＋ 登记表 personal/runtime）与「下发前先整棵删掉」的项
    # 不能重叠，也不能同时又是载荷——否则同一文件既被豁免又被覆盖，谁赢看执行顺序。
    protected = keep | personal | set(runtime)
    clash = sorted(p for p in protected if p in set(rels))
    if clash:
        raise DistributionError(f"包 {name}: 保留件同时出现在载荷集合里 → {clash}")
    for item in prune_items:
        hit = sorted(p for p in protected if PurePosixPath(p).parts[0] == item)
        if hit:
            raise DistributionError(
                f"包 {name}: prune.items 会整棵删掉登记保留件 → {item} 覆盖 {hit}")
    return {
        "name": name, "entry": entry, "skill_dir": skill_dir, "rels": rels,
        "modes": modes, "prune_items": prune_items, "keep": keep,
        "personal": personal, "runtime": runtime,
        "payload_tops": payload_tops, "warnings": warnings, "truth": truth,
    }


def is_retained(plan: dict, rel: str) -> bool:
    """载荷之外还允许留在安装位的文件：安装器登记的 keep ＋ personal 逐件 ＋ runtime 整目录。"""
    if rel in plan["keep"] or rel in plan["personal"]:
        return True
    return any(rel == d or rel.startswith(d + "/") for d in plan["runtime"])


def unregistered_extras(plan: dict, base: Path) -> list[str]:
    """安装位上载荷之外、又不在 keep/personal/runtime 登记里的条目（G4 反向扫描）。"""
    return [rel for rel in sorted(set(position_files(base)) - set(plan["rels"]))
            if not is_retained(plan, rel)]


def run_dep_preflight(root: Path, plan: dict) -> None:
    dep = plan["entry"]["dep_preflight"]
    if not dep["enabled"]:
        return
    script = plan["skill_dir"] / dep["script"]
    cmd = [sys.executable, "-B", str(script), "--repo-root", str(root), *dep["args"]]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout).strip().splitlines()
        detail = tail[-1] if tail else "无输出"
        raise DistributionError(
            f"包 {plan['name']} 依赖闭包预检失败 rc={proc.returncode}：{detail[:300]}")


def preflight_position(plan: dict, dst: Path) -> None:
    """写盘之前把目标位置本身过一遍：路径被文件占住、载荷目录是软链，都在这里拒绝。"""
    if dst.is_symlink():
        if not dst.is_dir():
            raise DistributionError(f"安装位是指向别处的软链且目标不可用 → {dst}")
    elif dst.exists() and not dst.is_dir():
        raise DistributionError(f"安装位不是目录 → {dst}")
    for rel in plan["rels"]:
        parts = PurePosixPath(rel).parts
        for i in range(1, len(parts)):
            node = dst.joinpath(*parts[:i])
            if node.is_symlink():
                raise DistributionError(
                    f"安装位在载荷路径上放了软链，写进去会落到安装位之外 → {node}")


def _sweep_caches(dst: Path) -> None:
    for current, dirs, _names in os.walk(dst, topdown=True, followlinks=False):
        for name in [d for d in dirs if d in package_spec.RECURSION_EXCLUDE_DIRS]:
            remove_path(Path(current) / name)
            dirs.remove(name)


def write_position(plan: dict, dst: Path) -> None:
    entry = plan["entry"]
    dst.mkdir(parents=True, exist_ok=True)
    for item in plan["prune_items"]:
        if (dst / item).exists() or (dst / item).is_symlink():
            remove_path(dst / item)
            print(f"    清旧件 → {item}")
    for rel in plan["rels"]:
        source = plan["skill_dir"] / rel
        target = dst / rel
        if target.is_symlink() or (target.exists() and not target.is_file()):
            remove_path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        os.chmod(target, plan["modes"][rel])
    _sweep_caches(dst)
    if entry["prune"]["mode"] != "stale":
        return
    # stale：只清「载荷目录里、真源已经没有、且没登记保留」的旧件。
    # 载荷目录之外的安装位文件不动——删掉它们是 G6 的保留规则，本轮不改。
    for rel in sorted(position_files(dst)):
        if rel in set(plan["rels"]) or is_retained(plan, rel):
            continue
        if PurePosixPath(rel).parts[0] not in plan["payload_tops"]:
            continue
        remove_path(dst / rel)
        print(f"    清旧件 → {rel}")


def position_expectation(plan: dict) -> dict:
    """源端一次算好，逐落点复用（源端与目标端同一份 rels，G4）。"""
    digest, count = files_digest(plan["skill_dir"], plan["rels"])
    pdigest, _ = perms_digest(plan["modes"], plan["rels"])
    return {"sha256": digest, "files": count, "perms": pdigest}


def verify_position(plan: dict, dst: Path, *, action: str) -> list[str]:
    """按实际安装载荷逐项比对：缺失 / 字节 / 权限 / 未登记额外件。"""
    rels = plan["rels"]
    head = action + "_FAIL"
    problems: list[str] = []
    if not dst.is_dir() and not (dst.is_symlink() and dst.is_dir()):
        return [f"{head} 安装位不存在或不是目录 → {dst}"]
    head = dst / "SKILL.md"
    if "SKILL.md" in rels:
        if not head.is_file():
            problems.append(f"{action}_FAIL 缺 SKILL.md → {head}")
        elif head.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0] != "---":
            problems.append(f"{action}_FAIL SKILL.md 缺 frontmatter → {head}")
    pos = position_files(dst)
    actual, _ = files_digest(dst, rels)
    pm_actual, _ = perms_digest({r: m for r, (
        _sha, m) in pos.items() if r in set(rels)}, rels)
    expect = position_expectation(plan)
    for rel in rels:
        if rel not in pos:
            problems.append(f"{action}_FAIL 载荷文件缺失 → {dst}/{rel}")
            continue
        src_sha = hashlib.sha256((plan["skill_dir"] / rel).read_bytes()).hexdigest()
        if pos[rel][0] != src_sha:
            problems.append(f"{action}_FAIL 字节漂移 → {dst}/{rel}")
        if pos[rel][1] != plan["modes"][rel]:
            problems.append(
                f"{action}_FAIL 权限不一致 → {dst}/{rel}"
                f"（实际 {pos[rel][1]:04o}，应为 {plan['modes'][rel]:04o}）")
    for rel in unregistered_extras(plan, dst):
        problems.append(f"{action}_FAIL 安装位多出未登记文件 → {dst}/{rel}")
    print(f"  {action} → {dst}: files={expect['files']} sha256={expect['sha256']} "
          f"perms={expect['perms']} | 实收 sha256={actual} perms={pm_actual}")
    if not problems:
        print(f"  ok  {'synced' if action == 'SYNC' else 'aligned'} → {dst}")
    return problems


def resolve_landings(plan: dict, home: Path, landing_ids: list[str] | None) -> list[tuple[dict, Path, bool]]:
    """落点解析：返回 (landing, 目标路径, 是否本轮跳过)。

    跳过只对 `on_absent=skip` 成立——落点根目录不存在时不替应用新建内部目录；
    `on_absent=create` 的根目录照旧新建（.agents / .qoder 是仓库约定的安装位）。
    """
    entry = plan["entry"]
    wanted = landing_ids or [l["id"] for l in entry["landings"]]
    known = {l["id"]: l for l in entry["landings"]}
    unknown = sorted(set(wanted) - set(known))
    if unknown:
        raise DistributionError(
            f"包 {plan['name']} 未声明落点 {unknown}——已声明：{', '.join(sorted(known)) or '（无）'}")
    out = []
    for lid in wanted:
        landing = known[lid]
        root_dir = home / landing["path"]
        out.append((landing, root_dir / plan["name"],
                    landing["on_absent"] == "skip" and not root_dir.is_dir()))
    return out


def sync_package(root: Path, name: str, home: Path, landing_ids: list[str] | None = None,
                 dry_run: bool = False) -> int:
    """把真源按规格同步到声明落点，写完立即逐件复验；复验不过即非零退出。"""
    try:
        plan = build_plan(root, name)
        targets = resolve_landings(plan, home, landing_ids)
        expect = position_expectation(plan)
    except DistributionError as exc:
        return report_sync(name, [f"SYNC_FAIL {exc}（未触碰任何安装位）"])
    print(f"plan {name}: truth={plan['truth']} files={expect['files']} "
          f"sha256={expect['sha256']} perms={expect['perms']} "
          f"prune={plan['entry']['prune']['mode']}{plan['prune_items'] or ''} "
          f"perm={plan['entry']['perm']['policy']} "
          f"landings={[str(t) for _l, t, _s in targets if not _s] or '（本机无落点）'}")
    for warning in plan["warnings"]:
        print(f"  WARN {warning}")
    for _landing, dst, skipped in targets:
        if skipped:
            # 报的是「哪一层根目录不在」，不是包路径——沿用退役安装器的措辞，
            # 席上据此判断要不要装客户端，指到包目录反而看不出缺的是根。
            print(f"  skip (absent) → {dst.parent}")
            print("      on_absent=skip：落点根目录不存在，不替应用新建内部目录")
    if dry_run:
        print(f"  dry-run：未写入任何文件")
        return 0
    if all(s for _l, _t, s in targets):
        print(f"SKIP {name}: 声明的落点在本机都不存在（未写入任何文件）")
        return 0
    problems: list[str] = []
    try:
        run_dep_preflight(root, plan)
    except DistributionError as exc:
        return report_sync(name, [f"SYNC_FAIL {exc}（未触碰任何安装位）"])
    for _landing, dst, skipped in targets:
        if skipped:
            continue
        try:
            preflight_position(plan, dst)
        except DistributionError as exc:
            return report_sync(name, [f"SYNC_FAIL {exc}（未触碰任何安装位）"])
    for _landing, dst, skipped in targets:
        if not skipped:
            write_position(plan, dst)
    for _landing, dst, skipped in targets:
        if not skipped:
            problems += verify_position(plan, dst, action="SYNC")
    return report_sync(name, problems)


def report_sync(name: str, problems: list[str]) -> int:
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print(f"ERROR: {name} 同步未通过（{len(problems)} 项）", file=sys.stderr)
        return 1
    print(f"{name} installed（/skills reload 或重启会话后生效）")
    return 0


def check_package(root: Path, name: str, home: Path,
                  landing_ids: list[str] | None = None) -> int:
    """只读校验（G4 口径）：不动任何文件，逐落点比载荷集合与权限。"""
    try:
        plan = build_plan(root, name)
        targets = resolve_landings(plan, home, landing_ids)
        expect = position_expectation(plan)
    except DistributionError as exc:
        print(f"CHECK_FAIL {exc}", file=sys.stderr)
        return 2
    print(f"check {name}: truth={plan['truth']} files={expect['files']} "
          f"sha256={expect['sha256']} perms={expect['perms']} "
          f"landings={[str(t) for _l, t, _s in targets if not _s] or '（本机无落点）'}")
    for warning in plan["warnings"]:
        print(f"  WARN {warning}")
    problems: list[str] = []
    checked = 0
    for _landing, dst, skipped in targets:
        if skipped:
            print(f"  skip (absent) → {dst.parent}")
            continue
        checked += 1
        problems += verify_position(plan, dst, action="CHECK")
    if not checked:
        print(f"SKIP {name}: 声明的落点在本机都不存在")
        return 0
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print(f"ERROR: {name} 校验未通过（{len(problems)} 项）", file=sys.stderr)
        return 1
    print(f"  ok  checked → {name} 与真源一致（{checked} 个落点）")
    return 0


def closure_resources(root: Path, skill_dir: Path) -> tuple[dict[str, dict], list[dict]]:
    """Resolve the skill's external dependency closure (fail closed).

    Required-missing / out-of-bounds / cycle / duplicate declarations all
    surface as DistributionError before any package is written; a failure
    here guarantees zero side effects on the output tree.
    """
    try:
        closure = dep_closure.resolve_closure(root, skill_dir)
    except dep_closure.DependencyError as exc:
        raise DistributionError(f"dependency closure of {skill_dir.name} failed: {exc}") from exc
    return closure["resources"], closure["optional_unresolved"]


def commit_stamp(root: Path) -> str:
    """Repo commit the closure was resolved against (audit anchor).

    A non-git fixture tree reports ``unknown`` rather than a fabricated value.
    """
    proc = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                          capture_output=True, text=True)
    return proc.stdout.strip() if proc.returncode == 0 else "unknown"


def render_package_manifest(skill_dir: Path, resources: dict[str, dict],
                           optional_unresolved: list[dict], commit: str) -> str:
    """The auditable in-package manifest `.gpt-novel-deps.json`.

    One entry per external resource: its package-relative path, the landing it
    actually ships at (`dest`, equal to the path unless the declaration asked
    for a payload directory), the skill it was declared by (source), its owner,
    and a content sha256. Both export formats (ZIP and directory) embed the
    exact same bytes.
    """
    entries = [
        {
            "path": res["path"],
            "dest": res.get("dest", res["path"]),
            "source_path": res["source_path"],
            "source": res["source"],
            "owner": res["owner"],
            "purpose": res["purpose"],
            "kind": res["kind"],
            "sha256": res["sha256"],
        }
        for rel, res in sorted(resources.items())
    ]
    doc = {
        "schema_version": 1,
        "skill": skill_dir.name,
        "generated_from_commit": commit,
        "resources": entries,
        "optional_unresolved": [
            {"path": u["path"], "source": u["source"], "owner": u["owner"]}
            for u in sorted(optional_unresolved, key=lambda u: (u["path"], u["source"]))
        ],
    }
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def make_plan(name: str, base: Path, rels: list[str], modes: dict[str, int] | None) -> dict:
    """非仓库侧（fetch 产物）的轻计划：载荷集合与权限都取自上游记录的清单。"""
    return {"name": name, "skill_dir": base, "rels": sorted(rels), "modes": modes,
            "entry": None, "keep": set(), "personal": set(), "runtime": [],
            "payload_tops": set(), "prune_items": [], "warnings": [], "truth": None}


def repo_plans(root: Path, names: list[str] | None) -> list[dict]:
    """仓库侧计划：载荷集合只认 packages.json——未登记的包连候选都不是（G1）。"""
    clients = package_spec.client_packages(root)
    if names:
        unknown = sorted(set(names) - set(clients))
        if unknown:
            raise DistributionError(
                f"技能未在 {package_spec.SPEC_REL.as_posix()} 登记为客户端载荷：{', '.join(unknown)}")
        wanted = list(dict.fromkeys(names))
    else:
        wanted = sorted(clients)
    return [build_plan(root, name) for name in wanted]


def skills_from_fetch(source: Path, names: list[str] | None) -> tuple[list[dict], dict]:
    """Resolve skill packages produced by `fetch`, verifying its manifest.

    This is what closes the GitHub -> install -> verify loop: the packages that
    were pulled from an explicit commit are the ones deployed, and the manifest
    proves which commit they came from — including the payload set and the
    per-file modes resolved from the declared spec in that same commit.
    """
    manifest_path = source / ".fetch-manifest.json"
    if not manifest_path.is_file():
        raise DistributionError(
            f"--from requires a directory produced by `fetch` (missing {manifest_path})")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DistributionError(f"cannot read fetch manifest: {exc}") from exc

    recorded = manifest.get("skills")
    if not isinstance(recorded, dict) or not recorded:
        raise DistributionError(f"fetch manifest records no skills: {manifest_path}")

    plans = []
    for name in sorted(recorded):
        pkg = source / name
        if not (pkg / "SKILL.md").is_file():
            raise DistributionError(f"fetched package missing SKILL.md: {pkg}")
        expected = recorded[name]
        rels = expected.get("payload")
        if not isinstance(rels, list) or not rels or "SKILL.md" not in rels:
            raise DistributionError(
                f"fetched manifest carries no positive payload set for {name}——"
                f"载荷集合不许从目录内容反推")
        modes_raw = expected.get("modes")
        if not isinstance(modes_raw, dict) or sorted(modes_raw) != sorted(rels):
            raise DistributionError(f"fetched manifest modes table does not match payload: {name}")
        modes = {rel: int(mode, 8) for rel, mode in modes_raw.items()}
        plan = make_plan(name, pkg, rels, modes)
        digest, count = files_digest(pkg, plan["rels"])
        if digest != expected.get("sha256") or count != expected.get("files"):
            raise DistributionError(
                f"fetched package does not match its manifest: {name} "
                f"actual={digest}/{count} manifest={expected.get('sha256')}/{expected.get('files')}")
        plans.append(plan)
    if names:
        wanted = set(names)
        unknown = sorted(wanted - set(recorded))
        if unknown:
            raise DistributionError(f"skill(s) not present in fetched set: {', '.join(unknown)}")
        plans = [p for p in plans if p["name"] in wanted]
    return plans, manifest


def selected_plans(root: Path, names: list[str] | None,
                   source: Path | None) -> tuple[list[dict], dict | None]:
    """install/verify 的统一入口：本地走 packages.json，`--from` 走 fetch 清单。

    两条路都只认显式正向载荷集合——目录里有什么文件不构成载荷定义（G1）。
    """
    if source is not None:
        plans, manifest = skills_from_fetch(source, names)
        origin = manifest.get("source", {})
        print(f"source: fetched repo={origin.get('repo')} ref={origin.get('ref')} "
              f"commit={origin.get('resolved_commit')}")
        return plans, manifest
    return repo_plans(root, names), None


def remove_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


def backup_name(path: Path) -> Path:
    """Return a backup path OUTSIDE the skill discovery directory.

    Skill clients (Office Raccoon, Agent-Skills convention) discover every
    subdirectory containing SKILL.md — including dot-prefixed ones, verified
    empirically 2026-11-25. Keeping backups beside the live skill therefore
    surfaces a stale duplicate of the same skill name and the client may load
    the wrong copy.

    Backups go to a sibling directory next to the discovery root
    (`<skills>/../skill-backups/`), which stays on the same filesystem for an
    atomic os.replace while remaining outside the scanned tree.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return path.parent.parent / "skill-backups" / f"{path.name}.{stamp}-{uuid.uuid4().hex[:6]}"


def copy_plan(plan: dict, destination: Path) -> None:
    """按计划里的载荷相对路径复制；目的地目录新建（安装/staging 用）。"""
    destination.mkdir(parents=True, exist_ok=False)
    for rel in plan["rels"]:
        source = plan["skill_dir"] / rel
        target = destination / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        if plan["modes"]:
            os.chmod(target, plan["modes"][rel])


def stage_closure_package(root: Path, plan: dict, staging: Path,
                         commit: str) -> str:
    """Materialize the auditable package: declared payload + external
    dependency closure (default landing `external/<repo-path>`, or the declared
    `dest`) + the in-package manifest. Returns the manifest text. Raises before
    writing when the closure does not resolve (fail closed, zero side effects).
    """
    skill_dir = plan["skill_dir"]
    resources, optional = closure_resources(root, skill_dir)
    manifest_text = render_package_manifest(skill_dir, resources, optional, commit)
    destination = staging / skill_dir.name
    copy_plan(plan, destination)
    for key, res in sorted(resources.items()):
        # 落点已在 dep_closure 里定稿并全部核验过（越界、两件同落点、顶掉技能
        # 自有件、穿过软链逃逸包根）——校验发生在写盘之前，所以失败时这里一件都没写。
        target = destination / res.get("dest", key)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2((root / res["source_path"]).resolve(), target)
    (destination / MANIFEST_FILENAME).write_text(manifest_text, encoding="utf-8")
    return manifest_text


def staged_digest(staged_dir: Path) -> tuple[str, int]:
    """Digest over everything the package form carries: skill files,
    external closure files, and the manifest bytes. This is the set that
    both ZIP and directory forms must agree on (they share one staging
    layout, so this is the equivalence point)."""
    digest = hashlib.sha256()
    files = []
    for current, dirs, names in os.walk(staged_dir, topdown=True, followlinks=False):
        for name in sorted(names):
            path = Path(current) / name
            if path.is_symlink() or not path.is_file():
                raise DistributionError(f"unexpected entry in staged package: {path}")
            files.append(path)
    for path in sorted(files, key=lambda p: p.relative_to(staged_dir).as_posix()):
        rel = path.relative_to(staged_dir).as_posix().encode("utf-8")
        payload = path.read_bytes()
        digest.update(len(rel).to_bytes(8, "big"))
        digest.update(rel)
        digest.update(len(payload).to_bytes(8, "big"))
        digest.update(payload)
    return digest.hexdigest(), len(files)


def validate_target(path: Path, root: Path) -> Path:
    target = path.expanduser().resolve(strict=False)
    home = Path.home().resolve()
    repo = root.resolve()
    if target in {Path("/"), home, repo} or repo in target.parents:
        raise DistributionError(f"refusing unsafe target directory: {target}")
    return target


def install(root: Path, target_root: Path, names: list[str] | None,
            mode: str, force: bool, dry_run: bool,
            source: Path | None = None) -> int:
    target_root = validate_target(target_root, root)
    plans, _manifest = selected_plans(root, names, source)
    existing = [target_root / p["name"] for p in plans
                if (target_root / p["name"]).exists() or (target_root / p["name"]).is_symlink()]
    if existing and not force:
        raise DistributionError(
            "target(s) already exist; no files changed. Re-run with --force to back up and replace: "
            + ", ".join(str(p) for p in existing)
        )
    print(f"target: {target_root}")
    print(f"mode: {mode}; skills: {len(plans)}; dry_run: {str(dry_run).lower()}")
    expectations = {}
    for plan in plans:
        digest, count = files_digest(plan["skill_dir"], plan["rels"])
        expectations[plan["name"]] = (digest, count)
        print(f"{'would install' if dry_run else 'install'} {plan['name']}: "
              f"{count} files sha256={digest}")
    if dry_run:
        return 0

    target_root.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".gpt-novel-stage-", dir=str(target_root)))
    backups: dict[Path, Path] = {}
    installed: list[Path] = []
    try:
        for plan in plans:
            name = plan["name"]
            staged = stage / name
            if mode == "symlink":
                staged.symlink_to(plan["skill_dir"].resolve(), target_is_directory=True)
            else:
                copy_plan(plan, staged)
                if files_digest(staged, plan["rels"]) != expectations[name]:
                    raise DistributionError(f"staged package verification failed: {name}")
        for plan in plans:
            name = plan["name"]
            target = target_root / name
            if target.exists() or target.is_symlink():
                backup = backup_name(target)
                backup.parent.mkdir(parents=True, exist_ok=True)
                os.replace(target, backup)
                backups[target] = backup
            os.replace(stage / name, target)
            installed.append(target)
    except Exception:
        for target in reversed(installed):
            remove_path(target)
        for target, backup in backups.items():
            if backup.exists() or backup.is_symlink():
                os.replace(backup, target)
        raise
    finally:
        remove_path(stage)
    for target in installed:
        print(f"ok: {target}")
    for target, backup in backups.items():
        print(f"backup: {backup}")
    return 0


def verify(root: Path, target_root: Path, names: list[str] | None,
           source: Path | None = None, client_key: str | None = None) -> int:
    target_root = validate_target(target_root, root)
    if source is None and client_key is not None:
        expected = client_expected_packages(root, client_key, load_clients(root))
        if names:
            outside = sorted(set(names) - set(expected))
            if outside:
                raise DistributionError(
                    f"skill(s) not in {client_key} expected_packages: {', '.join(outside)}")
            selected = list(dict.fromkeys(names))
        else:
            selected = expected
        plans = repo_plans(root, selected)
    else:
        plans, _manifest = selected_plans(root, names, source)
    failed = False
    summary = {"current": 0, "behind": 0, "drifted": 0, "missing": 0}
    for plan in plans:
        rels = plan["rels"]
        name = plan["name"]
        target = target_root / name
        if not target.exists() and not target.is_symlink():
            print(f"MISSING: {target}")
            summary["missing"] += 1
            failed = True
            continue
        if target.is_symlink():
            try:
                resolved = target.resolve(strict=True)
            except OSError:
                print(f"BROKEN SYMLINK: {target}")
                summary["drifted"] += 1
                failed = True
                continue
            if resolved != plan["skill_dir"].resolve():
                print(f"DRIFT: {target} -> {resolved}; expected {plan['skill_dir'].resolve()}")
                summary["drifted"] += 1
                failed = True
                continue
            # 根目录是软链时，安装位条目就是真源目录的条目——同一 G4 反向扫描照跑，
            # 不能因为 resolved 对上了就整体 PASS（keep/personal/runtime 之外的照判漂移）。
            extras = unregistered_extras(plan, resolved)
            for rel in extras:
                print(f"DRIFT: {name} 安装位多出未登记文件 → {target / rel} -> {resolved / rel}")
            if extras:
                summary["drifted"] += 1
                failed = True
                continue
            print(f"CURRENT symlink: {name}")
            summary["current"] += 1
            continue
        if not target.is_dir():
            print(f"NOT A DIRECTORY: {target}")
            summary["drifted"] += 1
            failed = True
            continue
        expected, expected_count = files_digest(plan["skill_dir"], rels)
        actual, actual_count = files_digest(target, rels)
        state = None
        if expected == actual and expected_count == actual_count:
            # 字节一致还不够：权限是独立一路摘要（0600 被改成 0644 只有这里能抓）。
            bad = perm_drifts(plan, target, rels)
            if bad:
                for line in bad:
                    print(line)
                state = "drifted"
        # 载荷之外的反向扫描与 sync/check 同一口径：只有 keep/personal/runtime 登记项可豁免，
        # 其余多出的条目必须点名并计入 drifted——摘要相等不等于安装位干净。
        extras = unregistered_extras(plan, target)
        for rel in extras:
            print(f"DRIFT: {name} 安装位多出未登记文件 → {target / rel}")
        if extras:
            state = "drifted"
        if state is None:
            # Distinguish "behind" (deployed content is a strict subset of the
            # source, i.e. files were only ever removed/omitted) from general
            # "drifted" (content differs in ways a mere addition cannot explain).
            state = classify_drift(plan, target, rels)
        if state == "current":
            print(f"CURRENT copy: {name} files={actual_count} sha256={actual}")
            summary["current"] += 1
            continue
        print(f"{state.upper()}: {name} expected={expected}/{expected_count} "
              f"actual={actual}/{actual_count}")
        summary["behind" if state == "behind" else "drifted"] += 1
        failed = True
    print("SUMMARY: " + ", ".join(f"{k}={v}" for k, v in summary.items()))
    return 1 if failed else 0


def perm_drifts(plan: dict, target: Path, rels: list[str]) -> list[str]:
    """载荷文件的权限读数与规格应有值不一致 → 逐项报告（缺件由字节摘要那一路抓）。"""
    if not plan["modes"]:
        return []
    pos = position_files(target)
    out = []
    for rel in rels:
        if rel not in pos:
            continue
        mode = pos[rel][1]
        if pos[rel][0] == "symlink" or mode != plan["modes"][rel]:
            out.append(f"  PERM DRIFT: {target / rel} 实际 {mode:04o} "
                       f"应为 {plan['modes'][rel]:04o}")
    return out


def classify_drift(plan: dict, deployed: Path, rels: list[str]) -> str:
    """Return 'current' when the deployed payload matches the source byte for
    byte, 'behind' when it only lacks files, otherwise 'drifted'."""
    source = plan["skill_dir"]
    missing = False
    for rel in rels:
        at = deployed / rel
        if not at.exists() and not at.is_symlink():
            missing = True
            continue
        counterpart = source / rel
        if at.is_symlink() or not at.is_file() or not counterpart.is_file():
            return "drifted"
        if counterpart.read_bytes() != at.read_bytes():
            return "drifted"
    return "behind" if missing else "current"


def export_packages(root: Path, output: Path, names: list[str] | None,
                    fmt: str, force: bool, dry_run: bool,
                    commit: str | None = None) -> int:
    """Export every selected skill as a dependency-closure package.

    Both formats — ZIP (`workbuddy`) and directory (`office-raccoon` /
    `agents-standard`) — are built from the SAME staging layout: the skill's
    physical files, its required external dependency closure under
    `external/`, and the in-package manifest `.gpt-novel-deps.json`. A
    closure failure stops the export before anything is written.
    """
    plans = repo_plans(root, names)
    output = validate_target(output, root)
    if output.exists() and not force:
        raise DistributionError(f"output already exists: {output}; use --force to back it up")
    commit = commit or commit_stamp(root)
    print(f"output: {output}; format: {fmt}; skills: {len(plans)}; commit: {commit}")
    for plan in plans:
        digest, count = files_digest(plan["skill_dir"], plan["rels"])
        print(f"{plan['name']}: {count} payload files sha256={digest}")
    if dry_run:
        return 0
    backup = None
    if output.exists():
        backup = backup_name(output)
        os.replace(output, backup)
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".gpt-novel-export-", dir=str(output.parent)))
    try:
        for plan in plans:
            stage_closure_package(root, plan, staging, commit)
        if fmt == "directory":
            final_staging = staging
        else:
            final_staging = Path(tempfile.mkdtemp(prefix=".gpt-novel-zip-", dir=str(output.parent)))
            try:
                for plan in plans:
                    name = plan["name"]
                    archive = final_staging / f"{name}.zip"
                    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                        staged_skill = staging / name
                        for path in sorted(staged_skill.rglob("*"),
                                          key=lambda p: p.relative_to(staged_skill).as_posix()):
                            if path.is_file():
                                zf.write(path, (Path(name) /
                                                path.relative_to(staged_skill)).as_posix())
            finally:
                if fmt != "directory":
                    remove_path(staging)
            staging = final_staging
        os.replace(staging, output)
    except Exception:
        remove_path(staging)
        if backup and backup.exists():
            os.replace(backup, output)
        raise
    print(f"ok: exported to {output}")
    if backup:
        print(f"backup: {backup}")
    return 0


def command_list(root: Path, names: list[str] | None) -> int:
    for plan in repo_plans(root, names):
        digest, count = files_digest(plan["skill_dir"], plan["rels"])
        print(f"{plan['name']}\t{count} files\tsha256={digest}")
    return 0


def fetch_remote(repo: str, ref: str, destination: Path,
                 subdir: str = "system/skills", timeout: int = 300) -> int:
    """Clone an explicit ref from a Git remote into a staging directory.

    The remote is the authoritative source of truth. `repo` must be an explicit
    git URL or owner/name; `ref` must be an explicit branch, tag, or commit SHA.
    The resolved commit SHA is printed and recorded so every deployment can be
    traced back to an immutable revision.
    """
    if not repo or not ref:
        raise DistributionError("fetch requires both --repo and --ref")
    destination = validate_target(destination, ROOT)
    if destination.exists() and any(destination.iterdir()):
        raise DistributionError(f"fetch destination already exists and is not empty: {destination}")

    url = repo
    if "://" not in url and not url.startswith("git@"):
        url = f"https://github.com/{repo}.git"

    def run_git(args: list[str], cwd: Path | None = None) -> str:
        proc = subprocess.run(["git", *args], cwd=str(cwd) if cwd else None,
                              capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            raise DistributionError(f"git {' '.join(args)} failed: {proc.stderr.strip()[:400]}")
        return proc.stdout.strip()

    staging = Path(tempfile.mkdtemp(prefix=".gpt-novel-fetch-", dir=str(destination.parent)))
    try:
        run_git(["init", "--quiet", str(staging)])
        run_git(["remote", "add", "origin", url], cwd=staging)
        # Fetch the explicit ref only; never fall back to a default branch.
        run_git(["fetch", "--depth", "1", "origin", ref], cwd=staging)
        resolved = run_git(["rev-parse", "FETCH_HEAD"], cwd=staging)
        run_git(["checkout", "--quiet", "--detach", resolved], cwd=staging)
        run_git(["submodule", "update", "--init", "--recursive", "--depth", "1"], cwd=staging)

        skills_root = staging / subdir
        if not skills_root.is_dir():
            raise DistributionError(f"fetched tree has no '{subdir}/' directory at {ref} ({resolved})")
        if subdir != "system/skills":
            # 分发规格里的 truth 登记与包路径都按 system/skills/<name> 写死；换目录等于换真源，
            # 与其按目录内容猜，不如显式拒绝。
            raise DistributionError(
                f"fetch 只在 --subdir system/skills 下解析 {package_spec.SPEC_REL.as_posix()}，"
                f"收到 {subdir!r}")
        # 载荷集合按被 fetch 的那个 commit 自带的规格解析：远端 commit 才是真源，
        # 本地工作区里改到一半的 packages.json 不参与（G1）。
        check_repo_identity(staging)
        plans = repo_plans(staging, None)
        if not plans:
            raise DistributionError(f"fetched spec declares no client packages at {ref} ({resolved})")

        destination.mkdir(parents=True, exist_ok=True)
        recorded = {}
        for plan in plans:
            name = plan["name"]
            copy_plan(plan, destination / name)
            digest, count = files_digest(destination / name, plan["rels"])
            recorded[name] = {
                "files": count,
                "sha256": digest,
                "payload": plan["rels"],
                "modes": {rel: format(mode, "04o") for rel, mode in plan["modes"].items()},
            }
            print(f"fetched {name}: {count} files sha256={digest}")

        manifest = {
            "schema_version": 2,
            "source": {"repo": repo, "url": url, "ref": ref, "resolved_commit": resolved},
            "subdir": subdir,
            "spec_sha256": hashlib.sha256(
                (staging / package_spec.SPEC_REL.as_posix()).read_bytes()).hexdigest(),
            "skills": recorded,
        }
        (destination / ".fetch-manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"resolved_commit: {resolved}")
        print(f"ok: fetched {len(plans)} skill(s) into {destination}")
        return 0
    finally:
        remove_path(staging)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Distribute GPT Novel skills from the repository source of truth.")
    parser.add_argument("--repo-root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=True)
    listing = sub.add_parser("list", help="list declared client payload packages and hashes")
    listing.add_argument("--skill", action="append", dest="skills")
    payload = sub.add_parser(
        "payload", help="打印一个包声明的载荷相对路径（每行一个），供校验器复用同一条解析")
    payload.add_argument("--skill", required=True)
    payload.add_argument(
        "--buckets", action="store_true",
        help="按 载荷/声明不下发/不判定 三堆输出「堆名<TAB>路径」，校验器不必另写排除规则")
    syncer = sub.add_parser(
        "sync", help="按 packages.json 把包同步到声明落点（安装器薄壳的唯一入口）")
    syncer.add_argument("--skill", action="append", dest="skills", required=True)
    syncer.add_argument("--home", type=Path, default=Path.home(),
                        help="安装位根的基准目录（预演时指向假 HOME，默认 $HOME）")
    syncer.add_argument("--landing", action="append", dest="landings",
                        help="只同步指定落点 id；默认同步该包声明的全部落点")
    syncer.add_argument("--dry-run", action="store_true")
    pkg_check = sub.add_parser(
        "check", help="只读校验安装位与真源载荷集合（字节＋权限＋未登记额外件）")
    pkg_check.add_argument("--skill", action="append", dest="skills", required=True)
    pkg_check.add_argument("--home", type=Path, default=Path.home())
    pkg_check.add_argument("--landing", action="append", dest="landings")
    installer = sub.add_parser("install", help="deploy to a local skill discovery directory")
    installer.add_argument("--client", required=True, help="client key from system/distribution/clients.json")
    installer.add_argument("--target", type=Path, help="override the manifest target path")
    installer.add_argument("--mode", choices=("copy", "symlink"), help="deployment mode; default from manifest")
    installer.add_argument("--skill", action="append", dest="skills")
    installer.add_argument("--from", dest="source", type=Path, default=None,
                           help="install packages produced by `fetch` (verifies its manifest) instead of the local repo")
    installer.add_argument("--force", action="store_true", help="back up existing skill directories before replacement")
    installer.add_argument("--dry-run", action="store_true")
    checker = sub.add_parser("verify", help="compare deployed packages against repository sources")
    checker.add_argument("--client", required=True)
    checker.add_argument("--target", type=Path)
    checker.add_argument("--skill", action="append", dest="skills")
    checker.add_argument("--from", dest="source", type=Path, default=None,
                         help="verify against packages produced by `fetch` (verifies its manifest)")
    exporter = sub.add_parser("export", help="prepare packages for clients that require manual import")
    exporter.add_argument("--client", required=True)
    exporter.add_argument("--output", type=Path, required=True)
    exporter.add_argument("--skill", action="append", dest="skills")
    exporter.add_argument("--force", action="store_true")
    exporter.add_argument("--dry-run", action="store_true")
    fetcher = sub.add_parser("fetch", help="clone an explicit ref from a Git remote and stage complete skill packages")
    fetcher.add_argument("--repo", required=True, help="git URL or owner/name (GitHub is the source of truth)")
    fetcher.add_argument("--ref", required=True, help="explicit branch, tag, or commit SHA; never a default branch")
    fetcher.add_argument("--dest", type=Path, required=True, help="staging directory to receive complete skill packages")
    fetcher.add_argument("--subdir", default="system/skills", help="path to the skills directory inside the remote tree")
    return parser


def validate_home(home: Path) -> Path:
    """同步基准目录：真实 $HOME 是正当用法（落点在 packages.json 里声明），
    但 / 与仓库内目录一律拒绝——薄壳不该有机会往工作区里写安装位。"""
    resolved = home.expanduser().resolve(strict=False)
    repo = ROOT.resolve()
    if resolved == Path("/") or resolved == repo or repo in resolved.parents:
        raise DistributionError(f"refusing unsafe install-root home directory: {resolved}")
    return resolved


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = args.repo_root.expanduser().resolve()
    try:
        if args.command == "list":
            return command_list(root, args.skills)
        if args.command == "payload":
            plan = build_plan(root, args.skill)
            if not args.buckets:
                for rel in plan["rels"]:
                    print(rel)
                return 0
            # 三堆一次给全：校验器要的是「载荷 / 声明不下发 / 不判定」这条边界本身，
            # 边界只由 package_spec.truth_inventory 定义一次（G1，薄壳不再另写排除清单）。
            inv = package_spec.truth_inventory(plan["entry"], plan["skill_dir"], plan["rels"])
            for tag, key in (("payload", "payload"), ("held", "held_out"), ("noise", "noise")):
                for rel in inv[key]:
                    print(f"{tag}\t{rel}")
            # keep 是「允许留在安装位、不判定、不清理」的保留件（skillctl.is_retained 同一口径）；
            # 它们也在 held_out 里，校验器须先按本堆扣除，否则会把保留件当残留点名。
            for rel in sorted(set(plan["keep"])):
                print(f"keep\t{rel}")
            return 0
        if args.command == "fetch":
            return fetch_remote(args.repo, args.ref, args.dest, args.subdir)
        if args.command in {"sync", "check"}:
            home = validate_home(args.home)
            rc = 0
            for name in dict.fromkeys(args.skills):
                if args.command == "sync":
                    rc |= sync_package(root, name, home, args.landings, args.dry_run)
                else:
                    rc |= check_package(root, name, home, args.landings)
            return rc
        clients = load_clients(root)
        client = clients.get(args.client)
        if client is None:
            raise DistributionError(f"unknown client {args.client!r}; configured: {', '.join(sorted(clients))}")
        if args.command == "install":
            if client.get("kind") != "directory":
                raise DistributionError(f"{args.client} requires package export/import, not direct installation")
            target = args.target or Path(client["path"])
            mode = args.mode or client.get("default_mode", "copy")
            return install(root, target, args.skills, mode, args.force, args.dry_run,
                           source=args.source)
        if args.command == "verify":
            if client.get("kind") != "directory":
                raise DistributionError(f"{args.client} has no directly verifiable local directory; use export")
            target = args.target or Path(client["path"])
            return verify(root, target, args.skills, source=args.source,
                          client_key=None if args.source else args.client)
        if args.command == "export":
            fmt = client.get("export_format")
            if fmt not in {"directory", "zip"}:
                raise DistributionError(f"{args.client} does not define an export format")
            return export_packages(root, args.output, args.skills, fmt, args.force, args.dry_run)
        parser.error("unsupported command")
    except DistributionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"ERROR: filesystem operation failed: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
