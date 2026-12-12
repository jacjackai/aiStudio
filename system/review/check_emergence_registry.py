#!/usr/bin/env python3
"""Fail-closed structural and version checker for a project's emergence registry."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HEX64 = re.compile(r"^[0-9a-f]{64}$")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
LIFECYCLE = {"draft_candidate", "under_assessment", "confirmed", "superseded", "stale"}
VERDICTS = {"ACCEPT", "REJECT", "HOLD"}
REVIEW = {"not_reviewed", "pending", "confirmed", "review_required"}
META_RE = re.compile(r"<!--\s*emergence-metadata\s*(\{.*?\})\s*-->", re.S)


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_path(root, value, label, errors, required=True):
    if value in (None, "") and not required:
        return None
    if not isinstance(value, str) or not value:
        errors.append(f"{label}: expected a non-empty project-relative path")
        return None
    rel = Path(value)
    if rel.is_absolute() or ".." in rel.parts:
        errors.append(f"{label}: absolute paths and '..' are forbidden: {value!r}")
        return None
    path = (root / rel).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        errors.append(f"{label}: path escapes project root: {value!r}")
        return None
    if not path.is_file():
        errors.append(f"{label}: file does not exist: {value}")
        return None
    return path


def load_json(path, label, errors):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        errors.append(f"{label}: cannot read valid UTF-8 JSON: {exc}")
        return None


def active_fact_ids(project_root, errors):
    path = project_root / "ledger" / "planning_state.json"
    if not path.is_file():
        errors.append(f"planning_state: missing {path}")
        return set()
    state = load_json(path, "planning_state", errors)
    if not isinstance(state, dict):
        errors.append("planning_state: root must be an object")
        return set()
    facts = state.get("facts")
    if not isinstance(facts, list):
        errors.append("planning_state.facts: expected an array")
        return set()
    return {item.get("fact_id") for item in facts
            if isinstance(item, dict) and isinstance(item.get("fact_id"), str)}


def assessment_metadata(path, errors, emergence_id):
    try:
        body = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        errors.append(f"{emergence_id}: cannot read assessment record: {exc}")
        return None
    match = META_RE.search(body)
    if not match:
        errors.append(f"{emergence_id}: assessment record lacks emergence-metadata JSON block")
        return None
    try:
        metadata = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        errors.append(f"{emergence_id}: malformed assessment metadata JSON: {exc}")
        return None
    if not isinstance(metadata, dict):
        errors.append(f"{emergence_id}: assessment metadata must be an object")
        return None
    return metadata


def validate(registry_path, project_root):
    errors = []
    try:
        registry_path.resolve().relative_to(project_root.resolve())
    except ValueError:
        errors.append("registry path is outside the project root: %s" % registry_path)
    registry = load_json(registry_path, "registry", errors)
    if not isinstance(registry, dict):
        return errors or ["registry root must be an object"]
    if registry.get("schema_version") != 1:
        errors.append("registry.schema_version: expected 1")
    project_id = registry.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        errors.append("registry.project_id: expected a non-empty string")
    else:
        # Bind the declared project_id to the directory the registry lives in.
        # Copying one book's registry into another book's project must fail even
        # when every internal field is self-consistent.
        if project_root.parent.name != "projects":
            errors.append(
                "project root %r is not under a projects/ directory; cannot derive project_id"
                % project_root)
        else:
            expected_id = "projects/" + project_root.name
            if project_id != expected_id:
                errors.append(
                    "registry.project_id %r does not match project root %r (expected %r)"
                    % (project_id, project_root, expected_id))
    entries = registry.get("entries")
    if not isinstance(entries, list):
        errors.append("registry.entries: expected an array")
        return errors

    facts = active_fact_ids(project_root, errors)
    seen = set()
    for i, entry in enumerate(entries):
        where = f"entries[{i}]"
        if not isinstance(entry, dict):
            errors.append(f"{where}: expected an object")
            continue
        eid = entry.get("emergence_id")
        if not isinstance(eid, str) or not ID_RE.fullmatch(eid):
            errors.append(f"{where}.emergence_id: invalid or missing stable ID")
            continue
        if eid in seen:
            errors.append(f"{eid}: duplicate emergence_id")
        seen.add(eid)

        if entry.get("project_id") != project_id:
            errors.append(f"{eid}: project_id differs from registry root")
        if not isinstance(entry.get("chapter_id"), str) or not entry["chapter_id"]:
            errors.append(f"{eid}: chapter_id is required")
        if entry.get("impact_scope") not in {"chapter", "volume", "work"}:
            errors.append(f"{eid}: invalid impact_scope")

        prose_ref = entry.get("prose_ref")
        prose = safe_path(project_root, prose_ref, f"{eid}.prose_ref", errors)
        prose_version = entry.get("prose_version")
        if not isinstance(prose_version, str) or not HEX64.fullmatch(prose_version):
            errors.append(f"{eid}: prose_version must be a 64-character lowercase SHA-256")
        elif prose and entry.get("lifecycle_status") != "stale":
            if sha256(prose) != prose_version:
                errors.append(f"{eid}: prose version mismatch; mark stale/review_required and reassess")

        if not isinstance(entry.get("source_locator"), str) or not entry["source_locator"].strip():
            errors.append(f"{eid}: source_locator is required")
        lifecycle = entry.get("lifecycle_status")
        verdict = entry.get("verdict")
        review_status = entry.get("review_status")
        if lifecycle not in LIFECYCLE:
            errors.append(f"{eid}: invalid lifecycle_status")
        if verdict is not None and verdict not in VERDICTS:
            errors.append(f"{eid}: verdict must be ACCEPT, REJECT, HOLD, or null")
        if review_status not in REVIEW:
            errors.append(f"{eid}: invalid review_status")
        if lifecycle in {"draft_candidate", "under_assessment"} and verdict is not None:
            errors.append(f"{eid}: unassessed lifecycle cannot carry a verdict")
        if lifecycle in {"confirmed", "superseded"} and verdict is None:
            errors.append(f"{eid}: assessed lifecycle requires a verdict")
        if lifecycle == "confirmed" and review_status != "confirmed":
            errors.append(f"{eid}: confirmed lifecycle requires review_status=confirmed")
        if lifecycle == "stale" and review_status != "review_required":
            errors.append(f"{eid}: stale lifecycle requires review_status=review_required")
        if verdict == "HOLD" and not (isinstance(entry.get("recheck_trigger"), str)
                                      and entry["recheck_trigger"].strip()):
            errors.append(f"{eid}: HOLD requires a concrete recheck_trigger")

        fact_ids = entry.get("related_fact_ids", [])
        if not isinstance(fact_ids, list):
            errors.append(f"{eid}: related_fact_ids must be an array")
        else:
            for fact_id in fact_ids:
                if not isinstance(fact_id, str) or fact_id not in facts:
                    errors.append(f"{eid}: dangling or non-active related fact reference: {fact_id!r}")

        entities = entry.get("related_entities", [])
        if not isinstance(entities, list):
            errors.append(f"{eid}: related_entities must be an array")
        else:
            entity_ids = set()
            for entity in entities:
                if not isinstance(entity, dict):
                    errors.append(f"{eid}: related_entities item must be an object")
                    continue
                entity_id = entity.get("entity_id")
                if not isinstance(entity_id, str) or not entity_id.strip() or entity_id in entity_ids:
                    errors.append(f"{eid}: related entity ID is empty or duplicated: {entity_id!r}")
                    continue
                entity_ids.add(entity_id)
                safe_path(project_root, entity.get("source_ref"),
                          f"{eid}.related_entities[{entity_id}].source_ref", errors)
        if isinstance(entities, list) and any(not isinstance(x, dict) for x in entities):
            pass

        assessment_ref = entry.get("assessment_record_path")
        assessment_version = entry.get("assessment_record_version")
        needs_record = verdict is not None or assessment_ref is not None
        if needs_record:
            assessment = safe_path(project_root, assessment_ref,
                                   f"{eid}.assessment_record_path", errors)
            if assessment is None:
                if verdict is not None:
                    errors.append(f"{eid}: a verdict requires a full assessment record")
            else:
                if not isinstance(assessment_version, str) or not HEX64.fullmatch(assessment_version):
                    errors.append(f"{eid}: assessment_record_version must be a SHA-256")
                elif sha256(assessment) != assessment_version:
                    errors.append(f"{eid}: assessment record version mismatch")
                metadata = assessment_metadata(assessment, errors, eid)
                if metadata is not None:
                    expected = {
                        "emergence_id": eid,
                        "prose_ref": prose_ref,
                        "prose_version": prose_version,
                        "lifecycle_status": lifecycle,
                        "verdict": verdict,
                        "review_status": review_status,
                    }
                    for key, value in expected.items():
                        if metadata.get(key) != value:
                            errors.append(f"{eid}: assessment metadata {key} differs from registry")
        elif assessment_version is not None:
            errors.append(f"{eid}: assessment_record_version exists without a record path")

    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--project-root", required=True, type=Path)
    args = parser.parse_args()
    registry = args.registry.resolve()
    project_root = args.project_root.resolve()
    if not registry.is_file() or not project_root.is_dir():
        print("[FATAL] registry file or project root does not exist", file=sys.stderr)
        return 3
    errors = validate(registry, project_root)
    if errors:
        for error in errors:
            print(f"[FAIL] {error}")
        print(f"FAIL: {len(errors)} emergence registry issue(s)")
        return 1
    print("PASS: emergence registry structure, references, and version bindings are consistent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
