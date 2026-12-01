#!/usr/bin/env python3
"""Portable installer/exporter for GPT Novel Agent Skills.

The repository's skills/<name>/ directories are canonical. This tool deploys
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
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dep_closure  # noqa: E402  (sibling module; keep stdlib-only, no packaging)

ROOT = Path(__file__).resolve().parents[2]
TRANSIENT_DIRS = {"__pycache__"}
TRANSIENT_FILES = {".DS_Store"}
TRANSIENT_SUFFIXES = {".pyc", ".pyo"}
MANIFEST_FILENAME = ".gpt-novel-deps.json"


class DistributionError(RuntimeError):
    pass


def load_clients(root: Path) -> dict:
    path = root / "system" / "distribution" / "clients.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DistributionError(f"cannot read client manifest {path}: {exc}") from exc
    if data.get("schema_version") != 1 or not isinstance(data.get("clients"), dict):
        raise DistributionError(f"unsupported client manifest: {path}")
    return data["clients"]


def discover_skills(root: Path) -> list[Path]:
    skills_root = root / "skills"
    if not skills_root.is_dir():
        raise DistributionError(f"missing skills directory: {skills_root}")
    found = sorted(p for p in skills_root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
    if not found:
        raise DistributionError(f"no skill packages found under {skills_root}")
    return found


def package_files(skill_dir: Path) -> list[Path]:
    files = []
    for current, dirs, names in os.walk(skill_dir, topdown=True, followlinks=False):
        current_path = Path(current)
        for dirname in dirs:
            if (current_path / dirname).is_symlink():
                raise DistributionError(f"symlink directory inside skill package is unsupported: {current_path / dirname}")
        dirs[:] = sorted(d for d in dirs if d not in TRANSIENT_DIRS)
        for name in sorted(names):
            path = current_path / name
            if path.is_symlink():
                raise DistributionError(f"symlink inside skill package is unsupported: {path}")
            rel = path.relative_to(skill_dir)
            if rel == Path("install.sh") or name in TRANSIENT_FILES:
                continue
            if path.suffix in TRANSIENT_SUFFIXES or not path.is_file():
                continue
            files.append(path)
    return sorted(files, key=lambda p: p.relative_to(skill_dir).as_posix())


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

    One entry per external resource: its package-relative path, the skill it
    was declared by (source), its owner, and a content sha256. Both export
    formats (ZIP and directory) embed the exact same bytes.
    """
    entries = [
        {
            "path": res["path"],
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


def package_digest(skill_dir: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    files = package_files(skill_dir)
    for path in files:
        rel = path.relative_to(skill_dir).as_posix().encode("utf-8")
        payload = path.read_bytes()
        digest.update(len(rel).to_bytes(8, "big"))
        digest.update(rel)
        digest.update(len(payload).to_bytes(8, "big"))
        digest.update(payload)
    return digest.hexdigest(), len(files)


def skills_from_fetch(source: Path, names: list[str] | None) -> tuple[list[Path], dict]:
    """Resolve skill packages produced by `fetch`, verifying its manifest.

    This is what closes the GitHub -> install -> verify loop: the packages that
    were pulled from an explicit commit are the ones deployed, and the manifest
    proves which commit they came from.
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

    packages = []
    for name in sorted(recorded):
        pkg = source / name
        if not (pkg / "SKILL.md").is_file():
            raise DistributionError(f"fetched package missing SKILL.md: {pkg}")
        digest, count = package_digest(pkg)
        expected = recorded[name]
        if digest != expected.get("sha256") or count != expected.get("files"):
            raise DistributionError(
                f"fetched package does not match its manifest: {name} "
                f"actual={digest}/{count} manifest={expected.get('sha256')}/{expected.get('files')}")
        packages.append(pkg)
    if names:
        wanted = set(names)
        unknown = sorted(wanted - set(recorded))
        if unknown:
            raise DistributionError(f"skill(s) not present in fetched set: {', '.join(unknown)}")
        packages = [p for p in packages if p.name in wanted]
    return packages, manifest


def selected_skills(root: Path, names: list[str] | None) -> list[Path]:
    skills = discover_skills(root)
    if not names:
        return skills
    by_name = {p.name: p for p in skills}
    missing = sorted(set(names) - set(by_name))
    if missing:
        raise DistributionError("unknown skill(s): " + ", ".join(missing))
    return [by_name[name] for name in names]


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


def copy_package(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=False)
    for path in package_files(source):
        rel = path.relative_to(source)
        target = destination / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def stage_closure_package(root: Path, skill_dir: Path, staging: Path,
                         commit: str) -> str:
    """Materialize the auditable package: skill physical files + external
    dependency closure (under `external/`, preserving repo-relative paths) +
    the in-package manifest. Returns the manifest text. Raises before writing
    when the closure does not resolve (fail closed, zero side effects).
    """
    resources, optional = closure_resources(root, skill_dir)
    manifest_text = render_package_manifest(skill_dir, resources, optional, commit)
    destination = staging / skill_dir.name
    copy_package(skill_dir, destination)
    for key, res in sorted(resources.items()):
        target = destination / key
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
    if source is not None:
        skills, manifest = skills_from_fetch(source, names)
        origin = manifest.get("source", {})
        print(f"source: fetched repo={origin.get('repo')} ref={origin.get('ref')} "
              f"commit={origin.get('resolved_commit')}")
    else:
        skills = selected_skills(root, names)
    existing = [target_root / p.name for p in skills
                if (target_root / p.name).exists() or (target_root / p.name).is_symlink()]
    if existing and not force:
        raise DistributionError(
            "target(s) already exist; no files changed. Re-run with --force to back up and replace: "
            + ", ".join(str(p) for p in existing)
        )
    print(f"target: {target_root}")
    print(f"mode: {mode}; skills: {len(skills)}; dry_run: {str(dry_run).lower()}")
    for skill in skills:
        digest, count = package_digest(skill)
        print(f"{'would install' if dry_run else 'install'} {skill.name}: {count} files sha256={digest}")
    if dry_run:
        return 0

    target_root.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".gpt-novel-stage-", dir=str(target_root)))
    backups: dict[Path, Path] = {}
    installed: list[Path] = []
    try:
        for skill in skills:
            staged = stage / skill.name
            if mode == "symlink":
                staged.symlink_to(skill.resolve(), target_is_directory=True)
            else:
                copy_package(skill, staged)
                expected_digest, expected_count = package_digest(skill)
                staged_digest, staged_count = package_digest(staged)
                if (expected_digest, expected_count) != (staged_digest, staged_count):
                    raise DistributionError(f"staged package verification failed: {skill.name}")
        for skill in skills:
            target = target_root / skill.name
            if target.exists() or target.is_symlink():
                backup = backup_name(target)
                backup.parent.mkdir(parents=True, exist_ok=True)
                os.replace(target, backup)
                backups[target] = backup
            os.replace(stage / skill.name, target)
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
           source: Path | None = None) -> int:
    target_root = validate_target(target_root, root)
    if source is not None:
        skills, manifest = skills_from_fetch(source, names)
        origin = manifest.get("source", {})
        print(f"source: fetched repo={origin.get('repo')} ref={origin.get('ref')} "
              f"commit={origin.get('resolved_commit')}")
    else:
        skills = selected_skills(root, names)
    failed = False
    summary = {"current": 0, "behind": 0, "drifted": 0, "missing": 0}
    for skill in skills:
        target = target_root / skill.name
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
            if resolved != skill.resolve():
                print(f"DRIFT: {target} -> {resolved}; expected {skill.resolve()}")
                summary["drifted"] += 1
                failed = True
                continue
            print(f"CURRENT symlink: {skill.name}")
            summary["current"] += 1
            continue
        if not target.is_dir():
            print(f"NOT A DIRECTORY: {target}")
            summary["drifted"] += 1
            failed = True
            continue
        expected, expected_count = package_digest(skill)
        actual, actual_count = package_digest(target)
        if expected == actual and expected_count == actual_count:
            print(f"CURRENT copy: {skill.name} files={actual_count} sha256={actual}")
            summary["current"] += 1
            continue
        # Distinguish "behind" (deployed content is a strict subset of the source,
        # i.e. files were only ever removed/omitted) from general "drifted"
        # (content differs in ways a mere addition cannot explain).
        state = classify_drift(skill, target)
        print(f"{state.upper()}: {skill.name} expected={expected}/{expected_count} "
              f"actual={actual}/{actual_count}")
        summary["behind" if state == "behind" else "drifted"] += 1
        failed = True
    print("SUMMARY: " + ", ".join(f"{k}={v}" for k, v in summary.items()))
    return 1 if failed else 0


def classify_drift(source: Path, deployed: Path) -> str:
    """Return 'behind' when every deployed file also exists identically in the
    source (the copy is only missing files); otherwise 'drifted'."""
    try:
        deployed_files = package_files(deployed)
    except DistributionError:
        return "drifted"
    for path in deployed_files:
        counterpart = source / path.relative_to(deployed)
        if not counterpart.is_file():
            return "drifted"
        if counterpart.read_bytes() != path.read_bytes():
            return "drifted"
    return "behind"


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
    skills = selected_skills(root, names)
    output = validate_target(output, root)
    if output.exists() and not force:
        raise DistributionError(f"output already exists: {output}; use --force to back it up")
    commit = commit or commit_stamp(root)
    print(f"output: {output}; format: {fmt}; skills: {len(skills)}; commit: {commit}")
    for skill in skills:
        digest, count = package_digest(skill)
        print(f"{skill.name}: {count} physical files sha256={digest}")
    if dry_run:
        return 0
    backup = None
    if output.exists():
        backup = backup_name(output)
        os.replace(output, backup)
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".gpt-novel-export-", dir=str(output.parent)))
    try:
        for skill in skills:
            stage_closure_package(root, skill, staging, commit)
        if fmt == "directory":
            final_staging = staging
        else:
            final_staging = Path(tempfile.mkdtemp(prefix=".gpt-novel-zip-", dir=str(output.parent)))
            try:
                for skill in skills:
                    archive = final_staging / f"{skill.name}.zip"
                    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                        staged_skill = staging / skill.name
                        for path in sorted(staged_skill.rglob("*"),
                                          key=lambda p: p.relative_to(staged_skill).as_posix()):
                            if path.is_file():
                                zf.write(path, (Path(skill.name) /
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
    for skill in selected_skills(root, names):
        digest, count = package_digest(skill)
        print(f"{skill.name}\t{count} files\tsha256={digest}")
    return 0


def fetch_remote(repo: str, ref: str, destination: Path,
                 subdir: str = "skills", timeout: int = 300) -> int:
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
        packages = sorted(p for p in skills_root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
        if not packages:
            raise DistributionError(f"no skill packages found under {subdir}/ at {ref} ({resolved})")

        destination.mkdir(parents=True, exist_ok=True)
        for pkg in packages:
            copy_package(pkg, destination / pkg.name)
            digest, count = package_digest(destination / pkg.name)
            print(f"fetched {pkg.name}: {count} files sha256={digest}")

        manifest = {
            "source": {"repo": repo, "url": url, "ref": ref, "resolved_commit": resolved},
            "subdir": subdir,
            "skills": {p.name: {"files": package_digest(p)[1], "sha256": package_digest(p)[0]}
                       for p in packages},
        }
        (destination / ".fetch-manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"resolved_commit: {resolved}")
        print(f"ok: fetched {len(packages)} skill(s) into {destination}")
        return 0
    finally:
        remove_path(staging)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Distribute GPT Novel skills from the repository source of truth.")
    parser.add_argument("--repo-root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=True)
    listing = sub.add_parser("list", help="list discovered skill packages and hashes")
    listing.add_argument("--skill", action="append", dest="skills")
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
    fetcher.add_argument("--subdir", default="skills", help="path to the skills directory inside the remote tree")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = args.repo_root.expanduser().resolve()
    try:
        if args.command == "list":
            return command_list(root, args.skills)
        if args.command == "fetch":
            return fetch_remote(args.repo, args.ref, args.dest, args.subdir)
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
            return verify(root, target, args.skills, source=args.source)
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
