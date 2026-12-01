#!/usr/bin/env python3
"""Validate client-emitted skill target reports and route them to skillctl."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import skillctl


class ClientReportError(RuntimeError):
    pass


def load_report(report_path: Path, root: Path) -> tuple[dict, Path]:
    try:
        report = json.loads(report_path.expanduser().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ClientReportError(f"cannot read client report: {exc}") from exc

    if not isinstance(report, dict) or report.get("schema_version") != 1:
        raise ClientReportError("unsupported client report schema; expected schema_version=1")

    required = {"client_id", "client_version", "platform", "reported_at", "discovery"}
    missing = sorted(required - set(report))
    if missing:
        raise ClientReportError("client report missing fields: " + ", ".join(missing))

    for field in ("client_id", "client_version", "platform", "reported_at"):
        if not isinstance(report[field], str) or not report[field].strip():
            raise ClientReportError(f"client report field {field!r} must be a non-empty string")

    try:
        reported_at = datetime.fromisoformat(report["reported_at"].replace("Z", "+00:00"))
    except ValueError as exc:
        raise ClientReportError("reported_at must be an ISO-8601 timestamp with timezone") from exc
    if reported_at.tzinfo is None or reported_at.utcoffset() is None:
        raise ClientReportError("reported_at must include an explicit timezone")

    clients = skillctl.load_clients(root)
    client_id = report["client_id"]
    client = clients.get(client_id)
    if client is None:
        raise ClientReportError(f"unregistered client_id: {client_id!r}")
    if client.get("kind") != "directory":
        raise ClientReportError(
            f"{client_id} uses {client.get('kind')!r} delivery; direct directory reports are not supported")

    discovery = report["discovery"]
    if not isinstance(discovery, dict):
        raise ClientReportError("discovery must be an object")
    if discovery.get("kind") != "directory":
        raise ClientReportError("discovery.kind must be 'directory'")
    if discovery.get("evidence") != "runtime-observed":
        raise ClientReportError(
            "installation requires discovery.evidence='runtime-observed'; documentation/manual paths are not sufficient")
    if discovery.get("install_mode") != "copy":
        raise ClientReportError("only install_mode='copy' is supported by client report v1")
    if not isinstance(discovery.get("source"), str) or not discovery["source"].strip():
        raise ClientReportError("discovery.source must identify the client probe/API that reported the path")
    if not isinstance(discovery.get("reload_required"), bool):
        raise ClientReportError("discovery.reload_required must be boolean")

    raw_path = discovery.get("path")
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ClientReportError("discovery.path must be a non-empty absolute path")
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        raise ClientReportError("discovery.path must be absolute; '~' and relative paths are not accepted")

    if candidate.is_symlink():
        raise ClientReportError("reported target itself must not be a symlink")
    target = candidate.resolve(strict=False)
    home = Path.home().resolve()
    repo = root.resolve()
    if target == home or home not in target.parents:
        raise ClientReportError(f"reported target must be a user-owned subdirectory of home: {target}")
    if target == repo or repo in target.parents:
        raise ClientReportError(f"reported target must not be inside the source repository: {target}")

    if target.exists() and not target.is_dir():
        raise ClientReportError(f"reported target exists but is not a directory: {target}")
    ancestor = target if target.exists() else target.parent
    while not ancestor.exists() and ancestor != ancestor.parent:
        ancestor = ancestor.parent
    if not ancestor.is_dir() or not os.access(ancestor, os.W_OK):
        raise ClientReportError(f"reported target has no writable existing parent: {ancestor}")

    return report, target


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate a client-emitted discovery report before directing skill deployment.")
    parser.add_argument("--repo-root", type=Path, default=skillctl.ROOT, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=True)

    validator = sub.add_parser("validate", help="validate a client report without writing files")
    validator.add_argument("--report", type=Path, required=True)

    for command, help_text in (
        ("install", "install to the runtime-observed target in a client report"),
        ("verify", "verify installed skills against canonical or fetched sources"),
    ):
        item = sub.add_parser(command, help=help_text)
        item.add_argument("--report", type=Path, required=True)
        item.add_argument("--skill", action="append", dest="skills")
        item.add_argument("--from", dest="source", type=Path, default=None,
                          help="use packages produced by skillctl fetch")
        if command == "install":
            item.add_argument("--force", action="store_true")
            item.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = args.repo_root.expanduser().resolve()
    try:
        report, target = load_report(args.report, root)
        if args.command == "validate":
            print(f"PASS report: client={report['client_id']} version={report['client_version']}")
            print(f"target: {target}")
            print(f"evidence: {report['discovery']['evidence']} via {report['discovery']['source']}")
            print(f"reload_required: {str(report['discovery']['reload_required']).lower()}")
            return 0
        if args.command == "install":
            return skillctl.install(root, target, args.skills, "copy", args.force,
                                    args.dry_run, source=args.source)
        if args.command == "verify":
            return skillctl.verify(root, target, args.skills, source=args.source)
        parser.error("unsupported command")
    except (ClientReportError, skillctl.DistributionError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"ERROR: filesystem operation failed: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
