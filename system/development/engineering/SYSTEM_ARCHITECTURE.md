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
| `system/development/` | Central development documentation | System architecture, module design, development rules, contracts, ADRs, validation evidence |
| `system/skills/` | Agent skill source of truth | Skill instructions and skill-owned resources |
| `projects/` | Novel/project source material | Worldbuilding, outlines, manuscripts, project-specific rules and acceptance records |

## 3. Code/documentation separation

Each system module has a code location and a corresponding documentation location:
- Implementation: `system/<module>/`
- Development documentation: `system/development/<module>/`

For example, Distribution implementation is in `system/distribution/`, while its development documentation is in `system/development/distribution/`. Tests that execute or validate a module are code and live beside that module, normally under `system/<module>/tests/` or as module-local test files.

## 4. Ownership rules

1. `system/` owns shared runtime rules and system-level implementation; it is not a catch-all for design documents.
2. `system/development/` owns engineering documentation; it is not a second home for source code or runtime configuration.
   （2026-12-03 作者裁定，issue #87 阶段 2：工程文档目录整体收进 `system/` 下，仓库根不再保留 `development/`。
   本节与 §2/§3/§5 的路径写法随之改写；布局条款的正式修订与 SYS-DEC 登记归 #85 设计门，不在本 commit 自批。）
3. `system/skills/` owns canonical skill content. Distribution tools may package it but must not duplicate or author it.
4. `projects/` owns novel-specific content. System rules must not absorb project-specific names, paths, or plot assumptions.
5. Generated artifacts and client installations are outputs, not canonical sources.
6. Module-specific documentation remains authoritative for module-specific contracts and decisions; system-level documents summarize cross-module relationships and link to module sources rather than duplicating them.
7. New system and development documents use English filenames; prefer stable, descriptive names that are tool- and platform-friendly. Document body language may remain Chinese or be multilingual. Existing legacy filenames are not bulk-renamed without a separate migration decision.

## 5. Adding a module

A new system module must:
- create its implementation under `system/<module>/`;
- create its documentation under `system/development/<module>/`;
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
- The five-question acceptance reference is available at `system/skills/novel-spine-architect/references/acceptance.md`; reviewer guidance now identifies it as supplemental diagnosis, subordinate to the three-question chapter main criterion.
- Some review instructions still name `novel-work-architect` and `novel-volume-architect`; those skill directories are not present in the current tree and remain an unresolved architecture/ownership question.

The above path corrections do not certify runtime behavior. In particular, the dispatch-sheet planning-dependency marker contract still requires isolated runtime verification.

## 8. Target functional architecture — independent subsystems and optional orchestration

The target product exposes eight functional subsystems. These are capability boundaries, not mandatory sequential stages:

| Subsystem | Responsibility | Example direct input | Primary output |
|---|---|---|---|
| Creative development | Analyze creative potential, weaknesses, conflicts, and development directions | Idea, premise, story seed | Creative analysis and viable directions |
| Work construction | Establish work positioning, core conflicts, characters, world rules, and story structure | Idea or existing project materials | Work-design package and structural decisions |
| Production planning | Translate work intent into volume plans, complete chapter outlines, and executable chapter tasks | Existing work design or outline | Versioned plans and chapter tasks |
| Manuscript creation | Write or revise prose within the supplied intent, facts, and constraints | Chapter task or sufficiently specified revision request | Manuscript version |
| Independent review | Review an existing work or manuscript without requiring the system to have produced it | Existing work, manuscript, or specified excerpt | Evidence-based review and recommendations |
| Work assembly | Consolidate chapters, front/back matter, and delivery materials | Partial or complete manuscript set | Coherent complete-work package |
| Platform adaptation | Adapt content, format, and metadata to a target platform | Existing work package and platform target | Platform-specific adaptation package |
| Publication and serialization | Create, publish, update, and verify releases within authorization and technical limits | Adapted package and valid authorization | Release record and verified publication outcome |

A user may invoke any applicable subsystem directly. For example, a user-supplied novel can go directly to independent review; an existing manuscript can go directly to work assembly or platform adaptation. Only the minimum inputs necessary for the selected responsibility may be required. Missing prerequisites must be reported specifically; they must not be used to force unrelated upstream work.

The workflow orchestrator is an optional coordination layer, not a ninth specialist subsystem and not the system's sole entry point. When the user's goal requires multiple capabilities, it:

1. identifies the requested outcome, existing materials, and authorization scope;
2. selects and orders only the applicable subsystems;
3. checks each subsystem's minimum inputs and passes explicit artifacts, context, and version dependencies;
4. manages combined-workflow state, checkpoints, pause/resume, retries, and exception escalation;
5. pauses at required author-decision or external-authorization boundaries;
6. records input/output versions so subsystem results can be reused independently.

The orchestrator must not duplicate specialist criteria, block direct subsystem invocation, or impose a full creative-to-publication pipeline on a focused task. Existing `novel-chapter-collab` is a chapter-production orchestrator; it is not evidence of a general orchestrator spanning all eight subsystems.

Independent subsystem validation and composed-workflow validation are separate acceptance tracks. A subsystem passing its own direct-use tests does not prove orchestration works; an end-to-end workflow passing does not prove every subsystem can be invoked independently.

## 9. Architecture principles

- Keep module boundaries aligned with real responsibilities and ownership.
- Define interfaces where modules actually exchange data or control.
- Keep canonical source data distinct from generated packages and client-side copies.
- Make state transitions and artifact lineage inspectable where they affect correctness.
- Design for the end-to-end target without assuming all target capabilities exist today.
- Prefer the smallest architecture that supports the next verified development increment; avoid speculative layers.

## 10. Change control

Cross-system architecture decisions and alternatives belong in `SYSTEM_DECISIONS.md`. Module-specific architecture belongs in the module's own documentation. When a module boundary or interface changes, update the module source of truth and this document only if the cross-system map or contract is affected.
