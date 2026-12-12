# System Design Memo

> Status: living discussion record; not yet a normative specification.
> Purpose: preserve confirmed goals, rationale, open questions, and historical evidence while system design is discussed.
> Update rule: add decisions as soon as they are confirmed; distinguish confirmed facts, proposals, unresolved questions, and historical claims. Do not silently convert assumptions into requirements.

## 1. Confirmed system purpose

### 1.1 Ultimate target

The system's ultimate target is end-to-end autonomous novel creation and publication:

> Given an author's creative idea, the system can autonomously complete the process from creative analysis, work planning, platform adaptation, continuous writing, quality evaluation and revision, through work creation, formal publication, and serialized updates. The author may intervene at any stage; human intervention is an optional control mechanism, not a prerequisite for autonomous operation.

This is the target capability, not a claim that the current implementation already achieves it.

### 1.2 Work quality and evaluation priority

The primary quality-evaluation basis is the author's assessment of the work, not market-performance metrics. The system should support structured, multi-dimensional author evaluation so that feedback can guide diagnosis, revision, and improvement.

Candidate dimensions for discussion include:
- story appeal and dramatic engagement;
- language force, precision, and stylistic control;
- richness and effectiveness of description;
- plot logic, causal coherence, and arrangement;
- character credibility, motivation, and development;
- pacing, tension, and chapter-level progression;
- consistency with the author's premise, intent, and established story facts.

This list is a starting proposal, not a finalized rubric. The dimensions, definitions, scales, and weighting remain to be discussed with the author.

Reader feedback and platform analytics may be retained as optional supplementary evidence. They are not core system-development goals or primary acceptance criteria. Platform traffic and engagement data are confounded by factors such as account age, traffic support, promotional activities, platform events, and algorithm/rule changes; they should not be treated as direct measures of intrinsic work quality. Commercial success is not guaranteed.

### 1.3 Publication boundary

Publication automation is subject to author authorization, platform terms, and legitimate technical interfaces or controlled operations. If a platform has no lawful and stable automation path, the system must report the limitation rather than claim publication succeeded.

High-impact actions (such as copyright declarations, monetization settings, and account-level operations) may require explicit confirmation under a defined authorization policy. The exact policy remains to be designed.

## 2. Confirmed platform-selection policy

The system must support both modes:

1. **Author-specified platform:** when the author names a target platform, adapt the work's plot structure, length, pacing, narrative presentation, and publishing strategy to that platform.
2. **System-selected platform:** when the author does not specify a platform, analyze the work's characteristics and relevant market/audience fit, then recommend or select a suitable platform autonomously.
3. **Multi-platform possibility:** where appropriate, support differentiated adaptations for multiple platforms rather than assuming one identical manuscript fits all platforms.

This policy is confirmed at the product-goal level. The selection algorithm, evidence sources, degree of autonomous commitment, and author override behavior remain open design details.

### 2.1 Autonomous platform selection and progression

**Confirmed:** when the author has not specified a platform, the system may analyze platform/audience fit, select a platform, record the selection rationale, and proceed directly into work planning and creation without waiting for an additional approval. Routine creative and adaptation steps do not require step-by-step author confirmation.

The author may intervene at any stage to replace the platform, change readership positioning, or redirect the creative work. This is an override path, not a mandatory approval gate.

The autonomy boundary is at consequential external actions. Formal work creation on a platform, copyright declarations, monetization/rights settings, and formal publication or serialized release must follow an explicit authorization policy. The exact standing-authorization model and which actions require per-action confirmation remain to be designed. Platform terms and lawful, stable technical access remain mandatory constraints.

## 3. Design principles and guardrails

- **Autonomy is the target; intervention is optional.** Do not design a workflow that requires the author to approve every routine step.
- **Human control remains available.** The author can intervene at any stage and revise creative direction or constraints.
- **Evidence before capability claims.** Passing tests proves only the tested scope; it does not prove end-to-end novel production or successful publication.
- **Separate target state from current state.** Requirements and validation must label capabilities as implemented, partial, missing, or unverified.
- **No fabricated historical rationale.** If historical records do not support a claimed reason or decision, mark it as unverified.
- **Keep the system small enough to ship.** Add architecture, policies, and gates when they solve a demonstrated need; avoid process for its own sake.

## 4. Historical evidence and interpretation

### 4.1 Historical statement requiring scope correction

A historical statement in audit issue #51 reportedly says:

> “小说正文只是系统测试载体，不是本项目的最终交付目标。”

This conflicts with the author's currently confirmed ultimate goal if read as a permanent product charter. Preserve it as a historical, phase-specific statement about an earlier engineering/audit stage unless stronger context establishes otherwise. It must not override the current author-confirmed target.

**Evidence status:** issue #51 wording was surfaced in prior project discussion; exact issue context and surrounding comments should be re-fetched before using it as a formal historical citation.

### 4.2 Historical capability areas identified so far (not proof of completion)

Prior project work has involved:
- planning/execution/author-review collaboration roles;
- skills for chapter planning, novel spine, chapter collaboration, and writing;
- quality gates for outline alignment, continuity/fact checks, chapter acceptance, and revision/re-review;
- Python automation around chapter state, fact dependencies, and task gates;
- CI/regression tests and real-runtime validation;
- cross-client skill distribution.

These are historical areas of work, not evidence that the end-to-end autonomous target has been achieved. Each capability needs a source link and current-state verification during the archaeology pass.

## 5. Proposed document set

> **路径勘误（2026-12-03，issue #87 阶段 2）**：本节与 §5.1/§9 表内的 `development/…` 写法是当时在册形态；
> 工程文档目录已整体迁入 `system/development/`，仓库根不再保留 `development/`。正文按下不动，读时自行加前缀。

The following five documents are proposed as the durable system-design baseline. Their outlines are not yet fully approved:

1. `development/SYSTEM_CHARTER.md` — purpose, users, value, ultimate target, non-goals, success definition.
2. `development/SYSTEM_REQUIREMENTS.md` — end-to-end capability tree, functional and quality requirements, dependencies, status, acceptance evidence.
3. `development/SYSTEM_DECISIONS.md` — system-wide architecture and process decisions, alternatives, rationale, revisions, consequences.
4. `development/SYSTEM_ARCHITECTURE.md` — modules, boundaries, interfaces, data flow, runtime/development-time separation, sources of truth.
5. `development/SYSTEM_VALIDATION.md` — validation layers, real-runtime evidence, quality evaluation, publication checks, PASS/FAIL/UNCERTAIN semantics.

Existing module-specific documentation (for example, `development/distribution/DECISIONS.md`) should remain authoritative for its module; system-level documents should reference rather than duplicate it.

## 5.1 Formal system-document baseline created

On 2026-11-25, the author asked that the five system-level documents be created now from the conclusions already available, rather than continuing discussion and risking loss of decisions. The following baseline documents were created or expanded on `refactor/system-development-layout`:

- [`SYSTEM_CHARTER.md`](SYSTEM_CHARTER.md) — purpose, ultimate target, principles, author control, constraints and success.
- [`SYSTEM_REQUIREMENTS.md`](SYSTEM_REQUIREMENTS.md) — end-to-end capability chain, confirmed requirements, pending decomposition and traceability.
- [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md) — existing repository ownership rules preserved and expanded; full runtime architecture explicitly remains pending investigation.
- [`SYSTEM_DECISIONS.md`](SYSTEM_DECISIONS.md) — author-confirmed system-level decisions and open/deferred decisions.
- [`SYSTEM_VALIDATION.md`](SYSTEM_VALIDATION.md) — validation layers, verdict vocabulary and minimum evidence record.

These are initial baselines, not declarations that all system design is complete. Confirmed conclusions are recorded as such; unresolved details are marked pending/open/deferred; historical implementation claims remain unverified until source and runtime evidence are checked.

## 5.2 Documentation inventory and source-of-truth audit

On 2026-11-25, the current branch tree and existing development/module/skill documents were inspected to establish navigation and avoid duplicating module rules.

**Confirmed repository layout:**
- `development/README.md` is now the documentation index.
- The five system-level documents define system-wide purpose, requirements, architecture, decisions, and validation.
- `development/distribution/` is the only dedicated module engineering-document set currently visible in this branch; its detailed contracts remain authoritative for Distribution.
- `system/distribution/` contains the distribution implementation, client manifest, and module test.
- Ten skill directories are present under `system/skills/`; skills are not automatically equivalent to system modules.
- `system/` also contains shared writing/collaboration rules, templates, and vocabulary resources; `projects/` remains the home of novel-specific source material.

**Reference gaps found during path-level audit (UNVERIFIED; do not repair by guessing):**
- `system/skills/novel-chapter-planner/SKILL.md` references `system/创作涌现评估协议.md`, which was not present in the inspected branch tree.
- `system/skills/novel-chapter-review/SKILL.md` references `system/planning-references/acceptance.md`, which was not present in the inspected branch tree.
- Some skill instructions refer to `novel-work-architect` and `novel-volume-architect`, but those directories were not among the ten skill directories in the inspected tree.
These may be stale references, moved resources, or incomplete branch content. They require targeted history/source verification before any corrective edit.

Changes made:
- Expanded `development/README.md` into a system/module/source-of-truth index.
- Expanded `SYSTEM_ARCHITECTURE.md` with the observed repository inventory and explicit reference gaps.
- No runtime code, skill instructions, project files, main branch, or production installation was changed.

## 5.3 Emergence protocol source verification and reference correction

A subsequent all-ref audit established that the complete protocol exists on the unmerged `work/emergence-planning-architecture` lineage and has no equivalent replacement in the current system-development branch. The final protocol blob was `3260a8a731f7d3d65ed444654fe5350e5a741ec1`; the earlier parallel protocol is not equivalent and was not used.

The protocol, its assessment template, and its T1–T8 manual acceptance matrix have been restored on the dedicated documentation branch. The protocol uses the English canonical path `system/creative-emergence-evaluation-protocol.md`. Skill references were aligned to that path. The five-question acceptance text already exists at `system/skills/novel-spine-architect/references/acceptance.md`; no duplicate copy was created. Reviewer guidance now states that the five questions are supplemental diagnosis and do not replace the three-question chapter main criterion.

This documentation restoration does not certify the planning-dependency dispatch gate. The template/checker marker contract still requires isolated runtime verification before the branch is eligible for integration. The missing `novel-work-architect` and `novel-volume-architect` skills remain an unresolved architecture question.

## 5.4 Confirmed architecture: independent subsystems + optional orchestration

On 2026-11-26, the author confirmed that the system is composed of eight independently invokable functional subsystems: creative development, work construction, production planning, manuscript creation, independent review, work assembly, platform adaptation, and publication/serialization. Each subsystem may be called directly, developed, debugged, and validated independently within its own responsibility boundary.

The workflow orchestrator is optional. It selects and combines subsystems when the user's goal requires a multi-capability workflow; it is not a mandatory entry point and does not replace specialist subsystem responsibilities. Existing material may be supplied directly to the relevant subsystem—for example, an existing novel may go straight to independent review.

Subsystems may depend on one another's data, but handoffs must be explicit: input/output artifacts, version dependencies, preconditions, authorization boundaries, and failure semantics. Validation must separately prove direct subsystem invocation and composed workflow behavior. Neither validation track substitutes for the other.

This decision is recorded as `SYS-DEC-011` in `SYSTEM_DECISIONS.md` and reflected in `SYSTEM_CHARTER.md`, `SYSTEM_REQUIREMENTS.md`, `SYSTEM_ARCHITECTURE.md`, and `SYSTEM_VALIDATION.md`.

## 6. Open questions

- [ ] Which publication actions may proceed under standing authorization, and which always require per-action confirmation?
- [ ] **Deferred to a later development phase:** define the author-evaluation dimensions, scoring method, and the system's default authority to diagnose and revise in response to author feedback. This is not a current-phase priority or blocker. Retain the confirmed principle that author assessment is the primary quality-evaluation basis; finalize the operational rubric and revision permissions when the relevant system capabilities and phase boundaries are clearer.
- [ ] Which historical discussions/issues/commits substantiate the original motivations, rejected alternatives, and evolution of the current architecture?
- [ ] What is the minimum end-to-end demonstration that would prove the system can autonomously take an idea through a complete publishable work and authorized publication workflow?

## 7. Evidence index and source discipline

| Topic | Current evidence | Status / next action |
|---|---|---|
| Ultimate target: autonomous creation through publication | Author's explicit confirmation in current design discussion | **Confirmed**; use as current product target |
| Platform selection supports both author choice and system choice | Author explicitly agreed to the recommendation in current design discussion | **Confirmed** at policy level |
| Autonomous selection may proceed into planning/creation without waiting; author can override at any stage | Author explicitly confirmed the proposed autonomy/authorization boundary in current design discussion | **Confirmed** at policy level; detailed authorization rules remain open |
| Historical “manuscript is only a test carrier” statement | Audit issue #51, as previously surfaced | **Needs source re-fetch and context**; preserve as historical/phase-specific |
| Existing repository layering and ownership | `development/SYSTEM_ARCHITECTURE.md` on this branch | **Verified in current file**; currently repository architecture, not yet full product architecture |
| Distribution module architecture and decisions | `development/distribution/*` | **Existing module documentation**; do not duplicate at system level |
| Historical skills, Python automation, gates, CI/runtime validation | Prior project history summaries and earlier discussions | **Needs per-item source links and current-state verification** |
| Current end-to-end autonomy and platform publication | No sufficient end-to-end evidence recorded here | **Unverified**; do not claim implemented |

When adding evidence, prefer exact GitHub issue/PR/comment/commit/file links and identify what the source actually proves. A test report must not be used to support claims beyond its tested scope.

## 8. Change log

- 2026-11-25: Created the living memo. Recorded the author-confirmed end-to-end autonomous creation/publication target and the dual platform-selection policy. Added publication boundaries, evidence discipline, proposed five-document structure, and open questions.
- 2026-11-25: Author confirmed that autonomous platform selection may proceed directly into planning and creation without waiting for approval; author intervention remains available at any stage. Formal external actions remain subject to an explicit authorization policy.
- 2026-11-25: Author deferred detailed author-evaluation rubric design and the system's default autonomous diagnosis/revision authority to a later development phase. These are not current-phase priorities or blockers; the confirmed principle that author assessment is the primary quality-evaluation basis remains in force.
- 2026-11-25: Author set structured author assessment as the primary work-quality evaluation basis. Reader feedback and platform analytics are supplementary, not core development goals or primary acceptance criteria, because platform/account/promotion/algorithm factors confound performance data. Added a provisional multi-dimensional rubric proposal for further discussion.
- 2026-11-25: At the author's direction, created the five formal system-level baseline documents and expanded SYSTEM_ARCHITECTURE.md. The development-stage plan and detailed evaluation/revision policy remain deferred/open; no unconfirmed implementation claims were added.
- 2026-11-25: Audited the current repository documentation/skill inventory, expanded development/README.md as the documentation index, and recorded three unresolved skill-reference gaps in SYSTEM_ARCHITECTURE.md for source/history verification. No code or project content changed.
