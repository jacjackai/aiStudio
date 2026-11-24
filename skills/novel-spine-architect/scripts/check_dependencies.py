#!/usr/bin/env python3
"""Validate repository-local dependencies required by novel-spine-architect.

This is an installation preflight, not an installer for sibling skills.
"""
import argparse
import json
import pathlib
import sys


def check(repo_root: pathlib.Path, manifest_path: pathlib.Path):
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print("[FAIL] dependency manifest unavailable or invalid: {}".format(exc))
        return 2

    missing = []
    for dep in manifest.get("dependencies", []):
        rel = dep.get("path", "")
        owner = dep.get("owner", "unknown")
        purpose = dep.get("purpose", "")
        target = repo_root / rel
        if not rel or not target.is_file():
            missing.append((rel, owner, purpose))
        else:
            print("[PASS] {} ({})".format(rel, owner))

    if missing:
        print("[FAIL] novel-spine-architect dependencies are incomplete.")
        for rel, owner, purpose in missing:
            print("  - missing: {} | owner: {} | {}".format(rel or "<empty path>", owner, purpose))
        print("Install from a complete gpt-novel checkout; this skill does not vendor or install sibling dependencies.")
        return 2

    print("[PASS] dependency contract v{} satisfied".format(manifest.get("contract_version", "unknown")))
    return 0


def main():
    parser = argparse.ArgumentParser(description="novel-spine-architect dependency preflight")
    parser.add_argument("--repo-root", required=True, help="gpt-novel repository root")
    parser.add_argument(
        "--manifest",
        default=str(pathlib.Path(__file__).resolve().parents[1] / "dependencies.json"),
        help="dependency manifest path",
    )
    args = parser.parse_args()
    return check(pathlib.Path(args.repo_root).resolve(), pathlib.Path(args.manifest).resolve())


if __name__ == "__main__":
    sys.exit(main())
