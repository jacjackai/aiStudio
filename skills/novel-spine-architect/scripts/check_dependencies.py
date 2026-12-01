#!/usr/bin/env python3
"""Validate repository-local dependencies required by novel-spine-architect.

This is an installation preflight, not an installer for sibling skills.
"""
import argparse
import json
import pathlib
import sys


def check(repo_root: pathlib.Path, manifest_path: pathlib.Path, closure: bool = False):
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print("[FAIL] dependency manifest unavailable or invalid: {}".format(exc))
        return 2

    missing_required = []
    missing_optional = []
    for dep in manifest.get("dependencies", []):
        rel = dep.get("path", "")
        owner = dep.get("owner", "unknown")
        purpose = dep.get("purpose", "")
        kind = dep.get("kind", "required")
        target = repo_root / rel
        if not rel or not target.is_file():
            if kind == "optional":
                missing_optional.append((rel, owner, purpose))
            else:
                missing_required.append((rel, owner, purpose))
        else:
            print("[PASS] {} ({}) [{}]".format(rel, owner, kind))

    for rel, owner, purpose in missing_optional:
        # Optional entries are carried when present, never a blocker:
        # absence degrades to a warning, presence is already [PASS].
        print("[WARN] optional {} not available ({}); client-preinstalled or out of closure".format(
            rel or "<empty path>", owner))

    if missing_required:
        print("[FAIL] novel-spine-architect dependencies are incomplete.")
        for rel, owner, purpose in missing_required:
            print("  - missing: {} | owner: {} | {}".format(rel or "<empty path>", owner, purpose))
        print("Install from a complete gpt-novel checkout; this skill does not vendor or install sibling dependencies.")
        return 2

    # --closure: run the distribution closure resolver (cycle / out-of-bounds /
    # duplicate / transitive) when it is available from a repository checkout.
    # Installed locations ship only this script, so closure checks degrade to
    # the per-file preflight above (already fail-closed on missing files).
    if closure:
        closure_mod = repo_root / "system" / "distribution" / "dep_closure.py"
        if closure_mod.is_file():
            import importlib.util
            spec = importlib.util.spec_from_file_location("dep_closure", closure_mod)
            dep_closure = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(dep_closure)
            try:
                res = dep_closure.resolve_closure(repo_root, manifest_path.parent)
            except dep_closure.DependencyError as exc:
                print("[FAIL] dependency closure of novel-spine-architect: {}".format(exc))
                return 2
            print("[PASS] closure: {} resource(s), {} optional unresolved".format(
                len(res["resources"]), len(res["optional_unresolved"])))

    print("[PASS] dependency contract v{} satisfied".format(manifest.get("contract_version", "unknown")))
    return 0


def main():
    parser = argparse.ArgumentParser(description="novel-spine-architect dependency preflight")
    parser.add_argument("--repo-root", required=True, help="gpt-novel repository root")
    parser.add_argument("--closure", action="store_true",
                        help="also resolve the full transitive dependency closure "
                             "(cycle / out-of-bounds / duplicate checks) when the "
                             "distribution resolver is present under the repo root")
    parser.add_argument(
        "--manifest",
        default=str(pathlib.Path(__file__).resolve().parents[1] / "dependencies.json"),
        help="dependency manifest path",
    )
    args = parser.parse_args()
    return check(pathlib.Path(args.repo_root).resolve(), pathlib.Path(args.manifest).resolve(),
                 closure=args.closure)


if __name__ == "__main__":
    sys.exit(main())
