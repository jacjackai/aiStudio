# System Requirements

> Status: initial requirements baseline. This document records confirmed target-level requirements and identifies areas that still need decomposition.
> Last updated: 2026-11-25
> Related: [System Charter](SYSTEM_CHARTER.md) · [System Architecture](SYSTEM_ARCHITECTURE.md) · [System Decisions](SYSTEM_DECISIONS.md) · [System Validation](SYSTEM_VALIDATION.md) · [Design Memo](SYSTEM_DESIGN_MEMO.md)

## 1. Purpose and status vocabulary

This document translates the system charter into a traceable capability and requirement baseline. It does not claim that listed capabilities are implemented.

Requirement status:
- **CONFIRMED** — author-approved target or policy.
- **PENDING** — required decomposition or decision has not yet been completed.
- **UNVERIFIED** — implementation may exist, but current evidence has not been checked.
- **IMPLEMENTED / PARTIAL / MISSING** — use only after repository and runtime evidence is inspected.

## 2. End-to-end capability chain

The target workflow is:

1. **Creative intake and analysis** — receive an author's idea, identify intent, constraints, genre and creative opportunities.
2. **Creative development and planning** — develop premise, conflicts, characters, structure, outline and production plan.
3. **Platform and audience strategy** — adapt to an author-specified platform or select a suitable platform when unspecified.
4. **Production setup** — establish project state, story facts, continuity references, task plans and production resources.
5. **Manuscript creation** — produce chapters or other work units continuously according to the approved creative direction.
6. **Quality evaluation** — assess work primarily against the author's structured judgment and stated creative intent.
7. **Diagnosis and revision** — locate defects, revise, and verify effects without silently overriding author intent.
8. **Work packaging and platform preparation** — prepare platform-specific metadata, format, assets and release units.
9. **Work creation and publication** — perform authorized external operations through lawful and stable technical paths.
10. **Serialization and ongoing operation** — release updates, track progress, handle failures and continue production.

The sequence is a capability map, not a prescribed implementation schedule or mandatory path for every request. The capabilities are grouped into eight independently invokable subsystems—creative development, work construction, production planning, manuscript creation, independent review, work assembly, platform adaptation, and publication/serialization. A user may directly invoke the subsystem relevant to existing material; a workflow orchestrator may optionally combine several subsystems when the requested outcome requires it. Stage boundaries and detailed dependencies remain pending.

## 3. Confirmed product-level requirements

| ID | Requirement | Status |
|---|---|---|
| SYS-F-001 | The system shall target end-to-end autonomous novel production from creative idea through ongoing serialized publication. | CONFIRMED |
| SYS-F-002 | The author shall be able to intervene and redirect the work at any stage. | CONFIRMED |
| SYS-F-003 | The system shall support author-specified platform adaptation. | CONFIRMED |
| SYS-F-004 | When no platform is specified, the system shall be able to analyze fit, select or recommend a platform, record its rationale, and proceed into planning/creation without routine approval gates. | CONFIRMED |
| SYS-F-005 | Where appropriate, the system may support differentiated adaptations for multiple platforms. | CONFIRMED |
| SYS-F-006 | Consequential external actions shall be governed by an explicit authorization policy. | CONFIRMED; policy details PENDING |
| SYS-F-007 | The system shall report when lawful, stable publication automation is unavailable and shall not misrepresent an external action as successful. | CONFIRMED |
| SYS-F-008 | Each of the eight novel-production capability areas shall be independently invokable, developed, debugged, and validated within its responsibility boundary. | CONFIRMED |
| SYS-F-009 | A user shall be able to provide existing material directly to the relevant subsystem (for example, an existing novel to independent review) without being forced through unrelated upstream capabilities. | CONFIRMED |
| SYS-F-010 | A workflow orchestrator may select, order, and combine subsystems for a user goal, while remaining optional and not monopolizing subsystem entry points. | CONFIRMED |
| SYS-F-011 | Cross-subsystem handoffs shall use explicit input/output artifacts, version dependencies, preconditions, authorization boundaries, and failure semantics rather than implicit coupling. | CONFIRMED |
| SYS-Q-001 | Author assessment shall be the primary basis for work-quality evaluation. | CONFIRMED |
| SYS-Q-002 | Reader feedback and platform analytics may supplement evaluation but shall not be treated as primary intrinsic-quality criteria or core acceptance measures. | CONFIRMED |
| SYS-Q-003 | Capability claims shall be bounded by the scope of the evidence actually obtained. | CONFIRMED |
| SYS-Q-004 | The design should avoid unnecessary complexity and premature infrastructure. | CONFIRMED |

## 4. Requirement areas needing decomposition

The following areas are part of the target capability chain, but their detailed functional and non-functional requirements have not yet been approved:

- creative-intake data and supported input forms;
- planning artifacts and consistency constraints;
- platform analysis criteria and evidence sources;
- project state, story facts and continuity management;
- manuscript production workflow and recovery behavior;
- quality review, revision loops and author-feedback handling;
- platform packaging, metadata and release preparation;
- authorization scopes, audit trail and external-action recovery;
- serialization schedule, failure handling and operational monitoring;
- security, privacy, reliability, maintainability and cost constraints.

Do not invent detailed requirements for these areas. Add them when the relevant design work is scheduled.

## 5. Dependencies and constraints

- Platform publication depends on platform terms, account permissions, and a lawful, stable technical interface or controlled operation.
- External actions depend on the authorization policy.
- Quality evaluation depends on an author-approved rubric; detailed rubric design is deferred.
- End-to-end acceptance depends on an integrated workflow and evidence spanning the relevant stages, not isolated unit tests.
- Current implementation status depends on repository archaeology and runtime verification; it is not inferred from this target baseline.

## 6. Development stages

A staged development plan is required, but the stage count, ordering, scope, milestones, and exit criteria have not yet been confirmed.

The end-to-end capability chain in Section 2 must not be mistaken for the stage plan. Stage planning should prioritize a small, useful, verifiable increment while preserving a path toward the ultimate target.

## 7. Traceability rules

- Every detailed requirement should have a stable ID.
- Requirements should link to the decision or author instruction that establishes them.
- Implementation status should link to the relevant code and runtime evidence.
- Acceptance criteria should link to `SYSTEM_VALIDATION.md`.
- When a requirement changes, record the rationale and impact in `SYSTEM_DECISIONS.md`.
- Do not label a requirement IMPLEMENTED merely because a file, skill, script, or test exists.

## 8. Deferred items

The detailed author-evaluation dimensions, scoring scales, weighting, and the system's default authority to diagnose and revise in response to author feedback are deferred to a later development phase. This deferral does not weaken the confirmed requirement that author assessment is the primary quality-evaluation basis.
