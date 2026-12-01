#!/usr/bin/env python3
"""Fail-closed installer preflight: novel-chapter-writer dependency closure.

Resolves the transitive dependency closure with the distribution resolver
(`system/distribution/dep_closure.py`) when it is available under
``--repo-root``; otherwise degrades to a per-file required-path preflight,
which is still fail-closed on missing files. Mirrors the
novel-spine-architect check_dependencies.py precedent.

Exit codes: 0 = closure satisfied; 2 = missing required dependency, cycle,
out-of-whitelist path, or ambiguous ownership; 3 = manifest absent/unreadable.

Usage:
    python3 scripts/check_dependencies.py --repo-root <gpt-novel-root>
"""
import argparse
import importlib.util
import json
import pathlib
import sys

REQUIRED = "required"
OPTIONAL = "optional"


def _load_manifest(skill_dir: pathlib.Path) -> dict | None:
    path = skill_dir / "dependencies.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print("[FAIL] dependency manifest unreadable: {}: {}".format(path, exc))
        return None
    if not isinstance(data, dict) or not isinstance(data.get("dependencies"), list):
        print("[FAIL] dependency manifest malformed: {}".format(path))
        return None
    return data


def _preflight_paths(repo_root: pathlib.Path, manifest: dict) -> int:
    """Per-file required check (fallback when the closure resolver is absent)."""
    missing = []
    for dep in manifest["dependencies"]:
        rel = str(dep.get("path", ""))
        kind = dep.get("kind", REQUIRED)
        if kind != REQUIRED:
            continue
        target = repo_root / rel
        if not rel or not target.is_file():
            missing.append((rel or "<empty>", dep.get("owner", "unknown")))
    if missing:
        print("[FAIL] {} required dependencies are incomplete:".format(len(missing)))
        for rel, owner in missing:
            print("  - missing: {} | owner: {}".format(rel, owner))
        return 2
    print("[PASS] per-file required preflight satisfied")
    return 0


def main():
    parser = argparse.ArgumentParser(description="novel-chapter-writer dependency preflight")
    parser.add_argument("--repo-root", required=True, help="gpt-novel repository root")
    args = parser.parse_args()
    repo_root = pathlib.Path(args.repo_root).expanduser().resolve()
    skill_dir = repo_root / "skills" / "novel-chapter-writer"
    manifest = _load_manifest(skill_dir)
    if manifest is None:
        if (skill_dir / "dependencies.json").is_file():
            return 3
        print("[PASS] novel-chapter-writer declares no external dependencies")
        return 0

    resolver = repo_root / "system" / "distribution" / "dep_closure.py"
    if resolver.is_file():
        spec = importlib.util.spec_from_file_location("dep_closure", resolver)
        dep_closure = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dep_closure)
        try:
            res = dep_closure.resolve_closure(repo_root, skill_dir)
        except dep_closure.DependencyError as exc:
            print("[FAIL] dependency closure: {}".format(exc))
            return 2
        print("[PASS] closure: {} resource(s), {} optional unresolved".format(
            len(res["resources"]), len(res["optional_unresolved"])))
        return 0

    print("[WARN] distribution resolver not found at {}; "
          "falling back to per-file preflight".format(resolver))
    return _preflight_paths(repo_root, manifest)


if __name__ == "__main__":
    sys.exit(main())
