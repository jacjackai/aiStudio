# Distribution System Decision Record

This file records decisions that future implementation work must preserve unless the user explicitly changes them.

## ADR-001 — Repository is the canonical source

**Status:** Accepted

Skill content is maintained in the repository. Client installations are generated deployment outputs and must not become independent authoring sources.

**Consequence:** Fixes are made in canonical source and redistributed. No permanent manual edits in installed copies.

## ADR-002 — Installation and distribution are system capabilities

**Status:** Accepted

Discovery, dependency resolution, packaging, installation, verification, update, rollback, and uninstall belong to the shared distribution subsystem. They do not belong to individual skills.

**Consequence:** One engine serves all clients. Skills declare requirements; clients provide adapters.

## ADR-003 — One engine, thin client adapters

**Status:** Accepted

Client-specific differences are configuration or narrowly scoped adapters over a shared deployment plan.

**Consequence:** Do not fork the engine or maintain separate per-client installer implementations.

## ADR-004 — No whole-skill-directory symlinks for client discovery

**Status:** Accepted

Office Raccoon's tested runtime does not discover a skill when the entire skill directory is a symlink.

**Consequence:** A skill root installed into a client discovery directory must be a real directory.

## ADR-005 — File-level symlinks are allowed only with verified target semantics

**Status:** Accepted with constraints

Office Raccoon has passed isolated discovery, reading, and real ACP script execution with file-level symlinks inside a real skill directory.

**Consequence:** File-level symlinks are a valid Office Raccoon runtime mechanism. The engine must verify link targets after deployment. A raw preserve-symlink copy is not sufficient if a relative target becomes invalid after relocation. Directory symlinks remain prohibited.

## ADR-006 — Skill scripts must not depend on process cwd

**Status:** Accepted

Office Raccoon runs skill scripts with the user's workspace as process cwd, not the skill directory.

**Consequence:** Scripts resolve their own resources relative to __file__ or a discovered skill root. A script that only works when launched from the skill directory is defective.

## ADR-007 — GUI import is not the default deployment contract

**Status:** Accepted

If a client exposes a verified, writable skill directory, direct filesystem deployment is preferred. A GUI import path is only an adapter when direct deployment is unavailable or unsupported.

**Consequence:** Office Raccoon GUI “Install from Local” need not be tested if direct deployment is selected and its exact production target path, permissions, and runtime discovery are verified. No production write is authorized by this decision alone.

## ADR-008 — Dependency closure is required for portability

**Status:** Accepted

An individual skill directory hash does not prove that external resources are available. Dependencies outside the skill directory must be declared and resolved.

**Consequence:** Generate dependency-closed artifacts when a client cannot access canonical repository paths. Generated copies carry provenance and hashes; no manually maintained duplicate source files.

## ADR-009 — Client validation is independent

**Status:** Accepted

Office Raccoon evidence cannot be used as evidence for WorkBuddy, Qoder, or generic Agent Skills clients.

**Consequence:** Test one client at a time. Preserve UNCERTAIN until that client's own runtime evidence exists.

## ADR-010 — No production deployment or merge without authorization

**Status:** Accepted

Isolated validation and documentation do not authorize writes to real client skill directories, main branch changes, or PR merge.

**Consequence:** Every production deployment or merge requires explicit user approval after evidence review.

## ADR-011 — Direct install targets come from runtime client reports

**Status:** Accepted for protocol v1; client emitters remain separately gated

For direct-directory clients, the active discovery target must be supplied by a client adapter report rather than assumed from a static path in the distribution manifest.

**Consequence:** The distribution engine validates the report and independently enforces user-home path containment, non-symlink target, directory type, write access, registered client identity, and copy-only deployment. The report's runtime-observed label is an adapter assertion, not cryptographic attestation. A client remains UNCERTAIN for self-reporting until its emitter is implemented and tested. Bundle/import clients continue through their artifact adapters.

## ADR-012 — A dependency may declare its in-package landing (`dest`)

**Status:** Accepted (issue #85 stage 3a, LEAD verdict of 2026-12-03)

Repository-side layout and installed-package layout are not the same tree: runtime engine files are authoritative under `system/review/` yet clients discover them as `scripts/` inside a package. Copying them into both places would create a second, independently editable source.

**Consequence:** A `dependencies.json` entry may carry an optional `dest` — a package-relative path whose first segment must be a payload directory (`scripts`, `templates`; the list lives in one constant read by both builder and validator). The resource then ships at `dest` instead of the default `external/<repo-path>`, and `.gpt-novel-deps.json` records both. Every landing check runs before any write: non-canonical or parent-traversal or absolute `dest` → `DEP_OUT_OF_BOUNDS`; writing through an existing package symlink → `DEP_OUT_OF_BOUNDS`; landing already occupied by the skill's own file → `DEP_COLLIDE`; two resources on one landing → `DEP_DUPLICATE`. Undeclared entries keep today's bytes-identical `external/` behaviour, so existing manifests need no change.

## Supersession

If a decision changes, do not silently edit history. Mark the old ADR as superseded, add a new ADR with rationale, migration impact, and the approving decision, and update the architecture/development rules if necessary.
