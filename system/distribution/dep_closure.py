#!/usr/bin/env python3
"""Dependency-closure resolver for GPT Novel skill distribution packages.

Standard contract (ADR-008, issue #59):
  - Every skill may ship a manifest ``system/skills/<name>/dependencies.json``:
      {name, contract_version, dependencies: [
          {id, path, owner, purpose, kind: required|optional}]}
    where ``path`` is a repository-relative CONCRETE FILE under a whitelist
    root (``system/skills/*`` or ``system/*``). Directory-level declarations are
    not part of the whitelist: a closure must be verifiable per-file
    (is_file + per-file sha256 audit), which only concrete entries give.
  - The closure of a skill = its physical package files + every ``required``
    dependency + the transitive dependencies of any referenced skill
    (when the owning skill has its own ``dependencies.json`` under
    ``system/skills/<owner>/``, that manifest is followed recursively).
  - Resolution is fail-closed with distinct error codes:
      DEP_MISSING        a required path does not exist / is not a file
      DEP_OUT_OF_BOUNDS  a path escapes the whitelist roots (system/skills/* +
                         system/*), or a `dest` is not a clean package-relative
                         path under the payload whitelist, or a `dest` would be
                         written through an existing symlink
      DEP_CYCLE          required-edge cycle among referenced skills
      DEP_DUPLICATE      one concrete file claimed as REQUIRED by two
                         different manifests (ambiguous ownership), the
                         same manifest declares one path twice, or two
                         resources land on the same `dest`
      DEP_COLLIDE        a `dest` is already occupied by the skill's own
                         package file (the build would silently create a
                         second source of truth)
  - ``optional`` entries are soft: present => carried (its owner's manifest
    is followed recursively; an out-of-whitelist path that EXISTS still
    fails closed) ; absent => recorded as unresolved, never a blocker.
    This is how external skills outside the five-skill set stay expressible
    without turning client-preinstalled packages into hard install blockers.

Deliberately NOT done: whole-repository text scanning for referenced paths.
Scanning would mis-classify runtime data (projects/, outline/, manuscript/)
as package content. Only declared whitelisted paths are resolved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REQUIRED = "required"
OPTIONAL = "optional"

ALLOWED_TOPS = ("system",)
# dest 白名单：外部资源进包时只允许落到包内这些顶层目录。清单只有这一份——
# 构建方与校验方都读本常量，避免安装器和校验器各持一份目录清单然后漂移。
ALLOWED_DEST_TOPS = ("scripts", "templates")
MANIFEST_NAME = "dependencies.json"


class DependencyError(RuntimeError):
    """Fail-closed dependency resolution error carrying a stable code."""

    def __init__(self, code: str, detail: str):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _normalize(rel: str, context: str) -> str:
    """Normalize a declared path; reject anything that is not a clean
    repository-relative path (absolute, home, or '..' segments) — an
    absolute path must fail closed, never be rewritten into a plausible
    relative one."""
    s = str(rel).replace("\\", "/")
    if s.startswith("/") or s.startswith("~"):
        raise DependencyError(
            "DEP_OUT_OF_BOUNDS",
            f"{context}: path {rel!r} is absolute/home — declarations must "
            f"be repository-relative under {list(ALLOWED_TOPS)}")
    if ".." in s.split("/"):
        raise DependencyError(
            "DEP_OUT_OF_BOUNDS",
            f"{context}: path {rel!r} contains a '..' segment")
    return s


_OWNER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _dest_guard(raw, context: str) -> str:
    """结构核验一个可选的 ``dest``（包内落点）。全部在写盘之前判定：

    - 绝对路径 / ``~`` 起头 / 含 ``..`` 或空段（``.``、``//``、尾斜杠）→ 拒绝；
      空段必须拒绝，否则 ``scripts//x`` 与 ``scripts/x`` 会被当成两个落点，
      去重与逐文件校验就会用到两个不同的路径。
    - 首段不在载荷白名单（``ALLOWED_DEST_TOPS``）→ 拒绝。落点只能是安装位里
      技能自有的载荷目录；``external/`` 只是缺省落点，不由声明者指定。
    """
    s = str(raw).replace("\\", "/")
    if s.startswith("/") or s.startswith("~"):
        raise DependencyError(
            "DEP_OUT_OF_BOUNDS",
            f"{context}: dest {raw!r} is absolute/home — dest must be a "
            f"package-relative path under {list(ALLOWED_DEST_TOPS)}")
    segs = s.split("/")
    if any(not seg or seg == "." for seg in segs):
        raise DependencyError(
            "DEP_OUT_OF_BOUNDS",
            f"{context}: dest {raw!r} is not a canonical path "
            f"(empty, '.' or trailing-slash segment)")
    if ".." in segs:
        raise DependencyError(
            "DEP_OUT_OF_BOUNDS", f"{context}: dest {raw!r} contains a '..' segment")
    if segs[0] not in ALLOWED_DEST_TOPS:
        raise DependencyError(
            "DEP_OUT_OF_BOUNDS",
            f"{context}: dest {raw!r} is outside the payload whitelist "
            f"{list(ALLOWED_DEST_TOPS)}")
    return "/".join(segs)


def _owner_guard(owner_key: str, root: Path, context: str) -> Path:
    """Owner recursion may only follow a single-level skill id that resolves
    to a direct child of ``root/system/skills/``. No absolute paths, no '/' or
    '..' segments, no symlink escapes — violations raise DEP_OUT_OF_BOUNDS
    (never silently skipped) BEFORE any owner manifest is read."""
    if not _OWNER_RE.match(str(owner_key)):
        raise DependencyError(
            "DEP_OUT_OF_BOUNDS",
            f"{context}: owner {owner_key!r} is not a single-level skill id "
            f"(no paths, no '.'/'..' segments)")
    skills_root = (root / "system" / "skills").resolve()
    owner_dir = (root / "system" / "skills" / str(owner_key)).resolve()
    if owner_dir.parent != skills_root or owner_dir == skills_root:
        raise DependencyError(
            "DEP_OUT_OF_BOUNDS",
            f"{context}: owner {owner_key!r} does not resolve to a direct "
            f"child of system/skills/")
    return owner_dir


def _resolve_in_bounds(root: Path, rel: str, context: str,
                       kind: str = REQUIRED) -> Path | None:
    """Resolve a declared path. Returns the Path, or None when the path is
    simply absent — which is only legal for OPTIONAL entries AND only when
    the path is lexically inside the whitelist roots (optional may relax
    "file absent", never the path boundary). Raises fail-closed:
    DEP_MISSING for a missing/invalid required path, DEP_OUT_OF_BOUNDS when
    a path escapes the whitelist roots lexically, or when an existing file
    (or a symlink target) sits outside the whitelist — a hard error for
    any kind."""
    tops = tuple(root / top for top in ALLOWED_TOPS)
    target = (root / rel).resolve()
    inside = any(target == top or top in target.parents for top in tops)
    exists = target.is_file()
    lexical_inside = any(rel.startswith(f"{top}/") for top in ALLOWED_TOPS)
    if not lexical_inside:
        suffix = " (file exists outside the whitelist)" if exists else ""
        raise DependencyError(
            "DEP_OUT_OF_BOUNDS",
            f"{context}: path {rel!r} is outside the whitelist roots "
            f"{list(ALLOWED_TOPS)}{suffix}")
    if not inside:
        # The resolved target escapes the whitelist (symlink or traversal).
        # Reject regardless of existence and regardless of kind: a DANGLING
        # symlink pointing outside must not be absorbed as an "optional
        # missing" pass — optional may relax "file absent", never the
        # boundary a path resolves to.
        raise DependencyError(
            "DEP_OUT_OF_BOUNDS",
            f"{context}: path {rel!r} resolves to {target} outside the "
            f"whitelist roots {list(ALLOWED_TOPS)} (symlink or traversal)")
    if not exists:
        if kind == OPTIONAL:
            return None  # optional skill simply not present in this checkout
        raise DependencyError(
            "DEP_MISSING", f"{context}: required path {rel!r} is not a file "
                           f"(expected under {target})")
    return target


def load_manifest(root: Path, skill_dir: Path) -> dict | None:
    """Read a skill's dependencies.json; None when the skill declares none."""
    path = skill_dir / MANIFEST_NAME
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DependencyError("DEP_MISSING", f"unreadable manifest {path}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("dependencies"), list):
        raise DependencyError(
            "DEP_MISSING",
            f"manifest {path} lacks the standard shape "
            "{name, contract_version, dependencies:[{id,path,owner,purpose,kind}]}",
        )
    seen_paths: set[str] = set()
    for dep in data["dependencies"]:
        kind = dep.get("kind", REQUIRED)
        if kind not in (REQUIRED, OPTIONAL):
            raise DependencyError(
                "DEP_MISSING", f"manifest {path}: unsupported kind {kind!r}")
        ctx = f"manifest {path}"
        rel = _normalize(dep.get("path", ""), ctx)
        if not rel:
            raise DependencyError("DEP_MISSING", f"manifest {path}: empty path")
        # Both kinds must clear the lexical whitelist boundary at manifest
        # load time (optional may only later relax "file absent", never the
        # boundary itself — enforced again at resolution).
        if not any(rel.startswith(f"{top}/") for top in ALLOWED_TOPS):
            raise DependencyError(
                "DEP_OUT_OF_BOUNDS",
                f"manifest {path}: path {rel!r} is outside the whitelist "
                f"roots {list(ALLOWED_TOPS)}")
        if kind == REQUIRED:
            target = (root / rel).resolve()
            inside = any(target == t or t in target.parents
                         for t in (root / top for top in ALLOWED_TOPS))
            if not inside:
                raise DependencyError(
                    "DEP_OUT_OF_BOUNDS",
                    f"manifest {path}: required path {rel!r} resolves "
                    f"outside the whitelist roots {list(ALLOWED_TOPS)}",
                )
            if rel in seen_paths:
                raise DependencyError(
                    "DEP_DUPLICATE",
                    f"manifest {path} declares the same path twice: {rel!r}",
                )
            seen_paths.add(rel)
        # dest 是声明式落点（阶段 3a，#85）：结构在这里验，包内冲突在
        # resolve_closure 里验——冲突要看"正在打包的是谁"，load_manifest 不知道。
        # 两种 kind 都验：optional 一旦被带上包，落点同样不能越界。
        if dep.get("dest") is not None:
            dep["dest"] = _dest_guard(dep["dest"], f"manifest {path}: entry {dep.get('id', rel)!r}")
    return data


def resolve_closure(root: Path, skill_dir: Path) -> dict:
    """Resolve one skill's declared-dependency closure; fail closed before
    the caller writes anything.

    Returns ``{"resources": {rel: resource}, "optional_unresolved": [...]}``
    where resource = {"path","source","owner","purpose","kind","sha256"}.
    ``source`` is the manifest whose entry produced the resource, so a
    ZIP/directory manifest can name where every external file came from.
    """
    root = root.resolve()
    skill_dir = skill_dir.resolve()
    skill_name = skill_dir.name

    result: dict = {"resources": {}, "optional_unresolved": []}
    # 落点登记表：包内 dest -> 声明它的资源（source + 源路径），报错时能指名
    # 是谁占了谁的位置。核验全在写盘之前，导出侧因此可以承诺零副作用。
    landing: dict[str, dict] = {}

    def _guard_landing(entry: dict) -> str:
        """核验一条资源在包内的落点（写盘之前，全部 fail-closed）：

        - 与技能自有件同名 → DEP_COLLIDE：构建会顶掉技能自己的文件，
          同一个名字就有了两份可独立漂移的源码，正是 #85 要消灭的形态；
        - 落点的任一前缀（含落点自身）在包里已是软链 → DEP_OUT_OF_BOUNDS：
          写下去会顺着软链落到包根之外（逃逸包根）；
        - resolve 后不在包根内 → DEP_OUT_OF_BOUNDS（ traversal 兜底）；
        - 两条资源同一落点 → DEP_DUPLICATE（覆盖另一个依赖项）。
        """
        dest = entry.get("dest") or entry["path"]
        who = f"{entry['source']!r} → {entry['source_path']!r}"
        parts = dest.split("/")
        for i in range(len(parts)):
            probe = skill_dir.joinpath(*parts[: i + 1])
            if probe.is_symlink():
                raise DependencyError(
                    "DEP_OUT_OF_BOUNDS",
                    f"package path {'/'.join(parts[: i + 1])!r} of resource {who} is a "
                    f"symlink — writing through it escapes the package root {skill_dir}")
        own = skill_dir / dest
        if own.exists():
            raise DependencyError(
                "DEP_COLLIDE",
                f"resource {who} lands on {dest!r}, but the skill already ships a file "
                f"there; the build would overwrite the skill's own copy (dual source)")
        resolved = own.resolve(strict=False)
        if resolved != skill_dir and skill_dir not in resolved.parents:
            raise DependencyError(
                "DEP_OUT_OF_BOUNDS",
                f"resource {who} lands on {dest!r} which resolves to {resolved}, "
                f"outside the package root {skill_dir}")
        holder = landing.get(dest)
        if holder is not None:
            raise DependencyError(
                "DEP_DUPLICATE",
                f"two resources claim the same package dest {dest!r}: "
                f"{holder['source']!r} → {holder['source_path']!r} and "
                f"{entry['source']!r} → {entry['source_path']!r}")
        return dest

    def _claim_landing(entry: dict, dest: str) -> None:
        # declared_dest 存声明者写下的原文（None = 没声明，用缺省 external/<rel>），
        # dest 存最终生效落点。两份要分开记：判断"两个声明打架"只能比原文，
        # 比生效值会把「一个声明、一个没声明」误判成冲突。
        entry["declared_dest"] = entry.get("dest")
        entry["dest"] = dest
        landing[dest] = entry

    def collect(owner: str, stack: list[str]) -> None:
        manifest = load_manifest(root, root / "system" / "skills" / owner)
        if manifest is None:
            return
        if owner in stack:
            chain = " -> ".join([*stack, owner])
            raise DependencyError("DEP_CYCLE", f"required dependency cycle: {chain}")
        stack = [*stack, owner]
        def _entry(owner: str, dep: dict, rel: str, target: Path, kind: str) -> dict:
            entry = {"path": "external/" + rel, "source_path": rel,
                     "source": owner,
                     "owner": str(dep.get("owner", "unknown")),
                     "purpose": str(dep.get("purpose", "")),
                     "kind": kind, "sha256": _sha256(target)}
            if dep.get("dest") is not None:
                entry["dest"] = dep["dest"]
            return entry

        for dep in manifest["dependencies"]:
            rel = _normalize(dep.get("path", ""), f"manifest of {owner!r}")
            kind = dep.get("kind", REQUIRED)
            context = f"manifest of {owner!r}: entry {dep.get('id', rel)!r}"
            target = _resolve_in_bounds(root, rel, context, kind)
            if kind == OPTIONAL and target is None:
                result["optional_unresolved"].append({
                    "path": rel, "source": owner,
                    "owner": str(dep.get("owner", "unknown")),
                })
                continue
            entry = _entry(owner, dep, rel, target, kind)
            _merge(result, entry)
            if kind == OPTIONAL:
                _recurse_optional(entry, stack)
            else:
                _recurse_required(entry, stack)

    def _recurse_required(entry: dict, stack: list[str]) -> None:
        # A required resource owned by a different skill pulls that skill's
        # manifest into the closure — that is how DEP_DUPLICATE surfaces:
        # every skill whose manifest claims the same file as REQUIRED must
        # be reachable through one closure.
        owner_key = entry["owner"]
        if owner_key == entry["source"]:
            return
        ctx = f"manifest of {entry['source']!r}: owner of resource {entry['source_path']!r}"
        owner_dir = _owner_guard(owner_key, root, ctx)
        if not (owner_dir / MANIFEST_NAME).is_file():
            # Owner's manifest may be absent: nothing further to follow.
            # A missing owner skill is not itself an error unless its files
            # were declared REQUIRED (already checked in load_manifest).
            return
        collect(owner_key, stack)

    def _recurse_optional(entry: dict, stack: list[str]) -> None:
        owner_key = entry["owner"]
        if owner_key == entry["source"]:
            return
        ctx = f"manifest of {entry['source']!r}: owner of resource {entry['source_path']!r}"
        owner_dir = _owner_guard(owner_key, root, ctx)
        if not (owner_dir / MANIFEST_NAME).is_file():
            return
        if owner_key in stack:
            chain = " -> ".join([*stack, owner_key])
            raise DependencyError("DEP_CYCLE",
                                  f"optional dependency cycle via {chain}")
        collect(owner_key, stack)

    def _merge(result: dict, entry: dict) -> None:
        rel = entry["path"]
        existing = result["resources"].get(rel)
        if existing is not None:
            # Two skills sharing one REQUIRED file under ONE owner is legitimate
            # (shared truth source). A collision means two REQUIRED claims with
            # DIFFERENT owners for the same file — then the package cannot say
            # whose copy ships, and the closure is ambiguous.
            if existing["kind"] == REQUIRED and entry["kind"] == REQUIRED \
                    and existing["owner"] != entry["owner"]:
                raise DependencyError(
                    "DEP_DUPLICATE",
                    f"file {entry['source_path']!r} is required with different "
                    f"owners: {existing['owner']!r} (claimed by {existing['source']!r}) "
                    f"vs {entry['owner']!r} (claimed by {entry['source']!r}); "
                    f"ownership is ambiguous",
                )
            # 落点冲突要分三种，且只能比「声明原文」：生效值里缺省位（external/<rel>）
            # 和显式声明长得不一样，直接比生效值会把合法共享误判成冲突。
            mine, theirs = entry.get("dest"), existing.get("declared_dest")
            if mine is not None and theirs is not None and mine != theirs:
                # 同一个源文件被两条声明要求落在包内不同位置：包里只能落一次，
                # 挑哪一份都是猜，所以按歧义拒绝。
                raise DependencyError(
                    "DEP_DUPLICATE",
                    f"file {entry['source_path']!r} is declared with conflicting "
                    f"dests: {theirs!r} (by {existing['source']!r}) "
                    f"vs {mine!r} (by {entry['source']!r})",
                )
            if mine is not None and theirs is None:
                # 先来那条没声明（占了缺省位），后来这条明确要求落别处：采信显式
                # 声明——缺省不能把声明吃掉。先退掉缺省登记，再对新位置重走一遍
                # 全部核验（同落点／自有件／软链前缀），所以仍然零副作用。
                landing.pop(existing["dest"], None)
                existing["dest"] = mine
                _claim_landing(existing, _guard_landing(existing))
            # Same-owner repeat or optional shadowing a required: keep first.
            return
        _claim_landing(entry, _guard_landing(entry))
        result["resources"][rel] = entry

    collect(skill_name, [])
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Resolve and audit a skill's dependency closure (fail-closed).")
    parser.add_argument("--repo-root", type=Path, default=Path.cwd(),
                        help="gpt-novel repository root")
    parser.add_argument("--skill", default=None,
                        help="skill directory name; omit to audit every manifest")
    args = parser.parse_args(argv)
    root = args.repo_root.expanduser().resolve()
    if args.skill:
        skill_dir = root / "system" / "skills" / args.skill
        if not skill_dir.is_dir():
            print(f"ERROR: unknown skill {args.skill!r}", file=sys.stderr)
            return 2
        try:
            closure = resolve_closure(root, skill_dir)
        except DependencyError as exc:
            print(f"[FAIL] {exc}", file=sys.stderr)
            return 2
        for rel, res in sorted(closure["resources"].items()):
            print(f"[{res['kind'].upper()}] {rel} dest={res['dest']} "
                  f"source={res['source']} owner={res['owner']} "
                  f"sha256={res['sha256']}")
        for opt in closure["optional_unresolved"]:
            print(f"[OPTIONAL-UNRESOLVED] {opt['path']} source={opt['source']} "
                  f"(client-preinstalled; closure proceeds without it)")
        print(f"[PASS] closure of {args.skill}: "
              f"{len(closure['resources'])} declared resource(s)")
        return 0
    skills_root = root / "system" / "skills"
    if not skills_root.is_dir():
        print(f"ERROR: no skills directory under {skills_root}", file=sys.stderr)
        return 2
    failures = 0
    for skill in sorted(skills_root.iterdir()):
        if not skill.is_dir() or not (skill / MANIFEST_NAME).is_file():
            continue
        try:
            closure = resolve_closure(root, skill)
        except DependencyError as exc:
            print(f"[FAIL] {skill.name}: {exc}", file=sys.stderr)
            failures += 1
            continue
        print(f"[PASS] {skill.name}: {len(closure['resources'])} declared resource(s)")
    if failures:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
