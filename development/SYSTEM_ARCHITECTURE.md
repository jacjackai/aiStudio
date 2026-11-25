# System Architecture

> Status: initial architecture baseline. Repository ownership rules are confirmed; the complete product/runtime architecture remains to be mapped and verified.
> Last updated: 2026-11-25
> Related: [System Charter](SYSTEM_CHARTER.md) · [System Requirements](SYSTEM_REQUIREMENTS.md) · [System Decisions](SYSTEM_DECISIONS.md) · [System Validation](SYSTEM_VALIDATION.md) · [Design Memo](SYSTEM_DESIGN_MEMO.md)

## 1. Purpose and scope

This document has two distinct responsibilities:
1. define the repository's development-time boundaries and sources of truth;
2. progressively document the product's runtime architecture, modules, interfaces, data flows, and operational boundaries.

The repository structure below is an established documentation/ownership rule. It must not be mistaken for a complete description of the running product. Runtime components and interactions must be added only after inspecting current implementation and evidence.

## 2. Repository layers and ownership

| Directory | Responsibility | Content |
|---|---|---|
| `system/` | Shared system rules and executable system modules | Cross-project rules, module code, configuration, tests |
| `development/` | Central development documentation | System architecture, module design, development rules, contracts, ADRs, validation evidence |
| `skills/` | Agent skill source of truth | Skill instructions and skill-owned resources |
| `projects/` | Novel/project source material | Worldbuilding, outlines, manuscripts, project-specific rules and acceptance records |

## 3. Code/documentation separation

Each system module has a code location and a corresponding documentation location:
- Implementation: `system/<module>/`
- Development documentation: `development/<module>/`

For example, Distribution implementation is in `system/distribution/`, while its development documentation is in `development/distribution/`. Tests that execute or validate a module are code and live beside that module, normally under `system/<module>/tests/` or as module-local test files.

## 4. Ownership rules

1. `system/` owns shared runtime rules and system-level implementation; it is not a catch-all for design documents.
2. `development/` owns engineering documentation; it is not a second home for source code or runtime configuration.
3. `skills/` owns canonical skill content. Distribution tools may package it but must not duplicate or author it.
4. `projects/` owns novel-specific content. System rules must not absorb project-specific names, paths, or plot assumptions.
5. Generated artifacts and client installations are outputs, not canonical sources.
6. Module-specific documentation remains authoritative for module-specific contracts and decisions; system-level documents summarize cross-module relationships and link to module sources rather than duplicating them.
7. New system and development documents use English filenames; prefer stable, descriptive names that are tool- and platform-friendly. Document body language may remain Chinese or be multilingual. Existing legacy filenames are not bulk-renamed without a separate migration decision.

## 5. Adding a module

A new system module must:
- create its implementation under `system/<module>/`;
- create its documentation under `development/<module>/`;
- register both in the relevant directory indexes;
- document dependencies, interfaces, and ownership boundaries;
- add module-local tests with exact validation evidence.

Do not create separate root-level documentation directories for individual modules, and do not place module design documents beside executable code.

## 6. Product/runtime architecture — pending investigation

The system's target lifecycle is defined in `SYSTEM_CHARTER.md` and decomposed at capability level in `SYSTEM_REQUIREMENTS.md`. Those lifecycle steps are not yet a verified module diagram.

The following architecture elements still need repository archaeology and, where necessary, runtime observation:

- runtime entry points and orchestration/control flow;
- creative analysis, planning, platform strategy, writing, evaluation/revision, packaging and publication responsibilities;
- agent/skill invocation boundaries and their actual execution environments;
- Python services, scripts, state machines, persistence and data ownership;
- handoff protocols, task state, retry/error recovery and scheduling;
- external platform adapters and authorization checks;
- sources of truth for project state, story facts, manuscript artifacts and validation records;
- deployment/distribution paths and differences between development-time and production runtime.

For each confirmed module or flow, record its source paths, responsibility, inputs/outputs, dependencies, state ownership, failure behavior, and evidence. Mark unknown or inferred details as PENDING or UNVERIFIED; do not reverse-engineer intended design solely from code shape.

## 7. Repository inventory observed on 2026-11-25

The following is a path-level inventory of the current branch, not a claim that every listed asset is production-ready or actively used.

### 7.1 System implementation areas

- `system/distribution/`: the currently documented executable system module; contains the shared distribution implementation, client manifest, and module test.
- `system/templates/`: shared planning template/example artifacts.
- `system/vocabulary/`: shared planning vocabulary documentation.
- Root-level files under `system/`: cross-project writing/collaboration rules and supporting documentation.

No other clearly separated executable system module directory was identified in the current tree. This is a repository observation, not proof that no additional runtime responsibilities exist.

### 7.2 Skill layer

The current tree contains ten skill directories:
`evidence-acceptance`, `general-acceptance-ten-questions`, `novel-chapter-collab`, `novel-chapter-planner`, `novel-chapter-review`, `novel-chapter-writer`, `novel-dialogue`, `novel-spine-architect`, `person-calibrate`, and `skill-edit-sync`.

Skills are independently versioned instruction/resource packages, not automatically equivalent to system modules. Their orchestration and runtime invocation must be mapped from their actual contracts and execution evidence.

### 7.3 Existing module documentation

Distribution is the only module with a complete dedicated engineering-document set currently visible under `development/`:
- `ARCHITECTURE.md`
- `DEVELOPMENT_RULES.md`
- `CLIENT_CONTRACT.md`
- `DECISIONS.md`
- `README.md`

The system-level architecture should link to these documents and avoid copying their detailed invariants.

### 7.4 Reference gaps requiring verification

A path-level comparison between current skill instructions and the current branch tree identified references that need checking before any architecture claim is made:
- The complete emergence protocol has been restored as `system/creative-emergence-evaluation-protocol.md`; planner, reviewer, writer, and collab references now use this English path.
- The five-question acceptance reference is available at `skills/novel-spine-architect/references/acceptance.md`; reviewer guidance now identifies it as supplemental diagnosis, subordinate to the three-question chapter main criterion.
- Some review instructions still name `novel-work-architect` and `novel-volume-architect`; those skill directories are not present in the current tree and remain an unresolved architecture/ownership question.

The above path corrections do not certify runtime behavior. In particular, the dispatch-sheet planning-dependency marker contract still requires isolated runtime verification.

## 8. Architecture principles

- Keep module boundaries aligned with real responsibilities and ownership.
- Define interfaces where modules actually exchange data or control.
- Keep canonical source data distinct from generated packages and client-side copies.
- Make state transitions and artifact lineage inspectable where they affect correctness.
- Design for the end-to-end target without assuming all target capabilities exist today.
- Prefer the smallest architecture that supports the next verified development increment; avoid speculative layers.

## 9. Change control

Cross-system architecture decisions and alternatives belong in `SYSTEM_DECISIONS.md`. Module-specific architecture belongs in the module's own documentation. When a module boundary or interface changes, update the module source of truth and this document only if the cross-system map or contract is affected.
