# System Decisions — Engineering Layer (工程治理决策)

> Status: engineering-governance decision register. Entries record **ENGINEERING** decisions: repository layering ownership, code/document separation, module addition, change control, and engineering acceptance.
> Last updated: 2026-11-26
> Related: [System Charter](SYSTEM_CHARTER.md) · [System Requirements](SYSTEM_REQUIREMENTS.md) · [System Architecture](SYSTEM_ARCHITECTURE.md) · [System Validation](SYSTEM_VALIDATION.md) · [Design Memo](SYSTEM_DESIGN_MEMO.md)
>
> **Two-layer decision ownership.** The design and engineering layers share a single global `SYS-DEC` numbering space (unique, no reuse). This file carries only the decisions tagged **ENGINEERING**. The decisions tagged **DESIGN** (system target, product architecture, functional subsystems, product boundary, validation semantics) live in [`design/SYSTEM_DECISIONS.md`](../design/SYSTEM_DECISIONS.md) and are listed here only as cross-references, not duplicated. Legacy `DEC-00x` IDs are retained as historical references, never renumbered or reused; `SYS-DEC-010` is retired and must not be reused. The full old→new mapping and unified decision index are in [`system/development/README.md`](../README.md).

## Decision status

- **CONFIRMED** — explicitly accepted by the author.
- **PROVISIONAL** — a working proposal, not yet author-approved.
- **DEFERRED** — intentionally postponed; not a current blocker.
- **OPEN** — requires a future decision.
- **SUPERSEDED** — replaced by a later decision; retain for history.

## ENGINEERING decisions

## SYS-DEC-007 — Keep system-level and module-level documentation distinct

- **领域：** ENGINEERING
- **Status:** CONFIRMED as current documentation principle
- **Historical reference:** principle shared with design-layer DEC-001/DEC-007 (one source of truth).
- **Decision:** System-level documents define cross-system goals, requirements, architecture, decisions and validation. Existing module documentation remains authoritative for module-specific details; system documents reference rather than duplicate it.
- **Rationale:** Avoid competing sources of truth and unnecessary duplication.
- **Consequences:** Module changes should update module documentation; system-level documents change only when cross-system contracts or decisions are affected.

## SYS-DEC-008 — Separate target capability from verified implementation

- **领域：** ENGINEERING (validation/evidence discipline)
- **Status:** CONFIRMED
- **Historical reference:** ≈ design-layer DEC-010 (current main is not an end-to-end automated publishing system); same decision.
- **Decision:** A target requirement, historical project activity, code artifact, or passing test must not be represented as proof of complete end-to-end implementation. Claims must match the scope of current evidence.
- **Rationale:** Prevent capability inflation and preserve reliable project status.
- **Consequences:** Requirements and validation records must use explicit implementation/evidence states.

## SYS-DEC-010 — (number reserved, not reusable)

- **领域：** ENGINEERING
- **Status:** SUPERSEDED (retired by SYS-DEC-009)
- **Historical reference:** the SYS-DEC-010 slot was occupied by an earlier deferred-evaluation decision later superseded by SYS-DEC-009.
- **Decision:** This number is retained for history and is explicitly not reusable for a new decision.

### Numbering count (shared SYS-DEC space)

The two layers share the numbering range `SYS-DEC-001`…`018` (18 numbering positions). Counting only decisions with a normative body:

| 类别 | 数量 |
|---|---|
| DESIGN 有效决策（正文在 `design/`） | 11 |
| ENGINEERING 有效决策（正文在本文件，不含 010） | 6 |
| 有效决策合计 | 17 |
| 已分配但退役的编号（保留记录、非有效决策、禁止复用） | 1（SYS-DEC-010） |
| 编号空间 | 001–018，共 18 个编号位置 |

`SYS-DEC-010` is a retained retired number, not an 18th valid decision.

## SYS-DEC-012 — General system assets and per-work material are layered

- **领域：** ENGINEERING
- **Status:** CONFIRMED
- **Historical reference:** migrated from design-layer DEC-001 (通用系统与作品资料分层).
- **Decision:** Cross-work rules live in `system/` and reusable capabilities in `system/skills/`; work-specific material lives in `projects/<编号_名称>/`. General capabilities must not hard-code work-specific names, paths, chapter numbers, banned-word lists, or numeric parameters; a missing project configuration must not silently fall back to another work's defaults.
- **Rationale:** Keep general system capability reusable across works and prevent cross-work contamination.
- **Consequences:** Adding a module or work follows the layered ownership rules; module documentation stays authoritative for module-specific detail (see SYS-DEC-007).

## SYS-DEC-016 — Rules, settings, and evidence have a single source of truth

- **领域：** ENGINEERING
- **Status:** CONFIRMED
- **Historical reference:** migrated from design-layer DEC-007 (规则、设定与证据只有一个真源).
- **Decision:** Each rule keeps exactly one authoritative text; other locations hold pointers. Discussion, proposals, and model speculation do not automatically escalate to author-confirmed fact.
- **Rationale:** Prevent dual sources of truth and silent override of confirmed rules.
- **Consequences:** On a dual-source or broken-reference conflict, mark the conflict first; do not copy a new rule over the existing one.

## SYS-DEC-017 — Acceptance is version-bound, evidence is re-checkable, and failure closes the gate

- **领域：** ENGINEERING (validation)
- **Status:** CONFIRMED
- **Historical reference:** migrated from design-layer DEC-008 (验收版本绑定、证据可复核、失败关闭).
- **Decision:** Reviews and mechanical gates target the current version; execution stops when source, hash, authorization, or dependency is missing; rejection-path side effects are verified by their real semantics.
- **Rationale:** reviewer/collab/evidence-acceptance skills; Issues #37/#44.
- **Consequences:** A local PASS must not be extrapolated into a complete acceptance.

## SYS-DEC-018 — Rule admission and complexity control

- **领域：** ENGINEERING
- **Status:** CONFIRMED
- **Historical reference:** migrated from design-layer DEC-009 (规则准入与复杂度控制).
- **Decision:** A new resident rule must correspond to a concrete defect and a locatable case; prefer revising execution routing; retired rules keep a historical record and are not silently deleted.
- **Rationale:** `system/writing-rules.md` §5, `system/material-maintenance-rules.md` §5, `system/creation-collaboration-rules.md` §2.
- **Consequences:** Do not add checks, skills, or process steps as the default solution.

## Cross-reference: DESIGN decisions (bodies in design layer)

The following decisions are tagged **DESIGN** and are normative in [`design/SYSTEM_DECISIONS.md`](../design/SYSTEM_DECISIONS.md); they are listed here only so this register is a complete map of the shared SYS-DEC space. Their decision bodies, rationale, and status are not duplicated here.

| SYS-DEC | Title | Legacy |
|---|---|---|
| SYS-DEC-001 | End-to-end autonomous novel production is the ultimate target | ≈ DEC-002 |
| SYS-DEC-002 | Support both author-selected and system-selected platforms | — |
| SYS-DEC-003 | Routine platform selection may proceed without an approval gate | — |
| SYS-DEC-004 | Consequential external actions require an explicit authorization policy | ≈ DEC-003 |
| SYS-DEC-005 | Author assessment is the primary work-quality evaluation basis | — |
| SYS-DEC-006 | Defer the detailed evaluation rubric (SUPERSEDED by 009) | — |
| SYS-DEC-009 | Adopt evidence-based creative evaluation and bounded autonomous planning authority | — |
| SYS-DEC-011 | Eight capability subsystems are independent; workflow orchestration is optional | = DEC-011 |
| SYS-DEC-013 | Creation planning is separated into hierarchy levels | DEC-004 |
| SYS-DEC-014 | The single-chapter writer delivers prose only; review is independent | DEC-005 |
| SYS-DEC-015 | Single-chapter production is sequenced by an orchestrator | DEC-006 |

## OPEN DECISIONS（工程层）

- **OPEN:** Full product runtime architecture and module contracts.
- **OPEN:** Minimum end-to-end acceptance scenario and release-readiness definition.

（设计层 OPEN 事项见 [`design/SYSTEM_DECISIONS.md`](../design/SYSTEM_DECISIONS.md) 的 OPEN DECISIONS。）

## Decision maintenance

Add a new numbered decision when the author confirms a material system-level choice; tag it **DESIGN** or **ENGINEERING** and place its body in the owning layer's register (`design/` or `engineering/`). Both layers share the global SYS-DEC space — numbers are unique across layers, `SYS-DEC-010` is retired and not reusable. Do not silently rewrite history; mark replaced decisions SUPERSEDED and link the replacement. Legacy design-layer `DEC-00x` IDs are retained as historical references and never reused. Module-specific decisions remain in their module decision records.