# System Decisions

> Status: initial decision register. Entries below record author-confirmed system-level decisions; unresolved details remain explicitly open.
> Last updated: 2026-11-25
> Related: [System Charter](SYSTEM_CHARTER.md) · [System Requirements](SYSTEM_REQUIREMENTS.md) · [System Architecture](SYSTEM_ARCHITECTURE.md) · [System Validation](SYSTEM_VALIDATION.md) · [Design Memo](SYSTEM_DESIGN_MEMO.md)

## Decision status

- **CONFIRMED** — explicitly accepted by the author.
- **PROVISIONAL** — a working proposal, not yet author-approved.
- **DEFERRED** — intentionally postponed; not a current blocker.
- **OPEN** — requires a future decision.
- **SUPERSEDED** — replaced by a later decision; retain for history.

## SYS-DEC-001 — End-to-end autonomous novel production is the ultimate target

- **Status:** CONFIRMED
- **Decision:** The system's ultimate target is to autonomously take an author's creative idea through analysis, planning, platform adaptation, continuous writing, quality evaluation/revision, work creation, formal publication, and serialized updates. The author may intervene at any stage, but routine human approval is not a prerequisite.
- **Rationale:** The desired product is an end-to-end production system, not merely a collection of writing utilities or a test harness.
- **Consequences:** Requirements and architecture must account for the whole lifecycle. Current implementation must be assessed separately; this decision is not an implementation claim.

## SYS-DEC-002 — Support both author-selected and system-selected platforms

- **Status:** CONFIRMED
- **Decision:** If the author specifies a platform, adapt to it. If not, analyze work characteristics and platform/audience fit, select or recommend a suitable platform, and record the rationale. Differentiated multi-platform adaptations may be supported where appropriate.
- **Rationale:** The system must work both with explicit author direction and with autonomous platform selection.
- **Consequences:** Platform strategy is a system capability, not a mandatory author input.

## SYS-DEC-003 — Routine platform selection may proceed without an approval gate

- **Status:** CONFIRMED
- **Decision:** When the author has not specified a platform, the system may select one and proceed into planning and creation without waiting for another approval. The author may override platform, readership positioning, or creative direction at any stage.
- **Rationale:** Routine autonomous work should not be blocked by repeated confirmation requests.
- **Consequences:** The workflow needs a visible override mechanism and a record of the selection rationale. Consequential external actions remain separately controlled.

## SYS-DEC-004 — Consequential external actions require an explicit authorization policy

- **Status:** CONFIRMED at principle level; detailed policy OPEN
- **Decision:** Formal work creation, copyright declarations, monetization/rights settings, account-level operations, and formal publication/release are governed by explicit authorization. The policy must distinguish standing authorization from actions requiring per-action confirmation.
- **Rationale:** Internal creative autonomy does not imply unrestricted authority to act on external accounts or make legal/financial commitments.
- **Consequences:** Define authorization scopes, revocation, audit evidence, and failure handling before implementing these operations.

## SYS-DEC-005 — Author assessment is the primary work-quality evaluation basis

- **Status:** CONFIRMED
- **Decision:** The author's structured assessment is the primary basis for evaluating the work. Reader feedback and platform analytics are optional supplementary evidence, not primary intrinsic-quality criteria or core system acceptance targets.
- **Rationale:** Platform traffic and engagement are affected by account age, traffic support, promotions, platform events, and changing algorithms/rules; these confound attribution to work quality.
- **Consequences:** System quality evaluation must be designed around author judgment and creative intent. Author assessments must trigger evidence-based diagnosis and, within delegated scope, autonomous corrective planning/revision; they are not reduced to approval of hard-constraint changes. Do not promise commercial success.

## SYS-DEC-006 — Defer the detailed evaluation rubric and autonomous revision authority

- **Status:** SUPERSEDED by SYS-DEC-009
- **Decision:** Detailed evaluation dimensions, definitions, scoring, weighting, and the system's default authority to diagnose and revise from author feedback were postponed to a later development phase.
- **Rationale:** This was the earlier deferral. It is superseded because the end-to-end autonomous production target requires an operational evaluation and revision authority model.
- **Consequences:** Retained for decision history only. The active rubric and delegated-authority policy are defined by SYS-DEC-009 and the Creative Emergence Evaluation Protocol.

## SYS-DEC-007 — Keep system-level and module-level documentation distinct

- **Status:** CONFIRMED as current documentation principle
- **Decision:** System-level documents define cross-system goals, requirements, architecture, decisions and validation. Existing module documentation remains authoritative for module-specific details; system documents reference rather than duplicate it.
- **Rationale:** Avoid competing sources of truth and unnecessary duplication.
- **Consequences:** Module changes should update module documentation; system-level documents change only when cross-system contracts or decisions are affected.

## SYS-DEC-008 — Separate target capability from verified implementation

- **Status:** CONFIRMED
- **Decision:** A target requirement, historical project activity, code artifact, or passing test must not be represented as proof of complete end-to-end implementation. Claims must match the scope of current evidence.
- **Rationale:** Prevent capability inflation and preserve reliable project status.
- **Consequences:** Requirements and validation records must use explicit implementation/evidence states.

## SYS-DEC-009 — Adopt evidence-based creative evaluation and bounded autonomous planning authority

- **Status:** CONFIRMED
- **Decision:** Adopt `system/creative-emergence-evaluation-protocol.md` as the cross-skill evaluation and planning-decision protocol. The protocol's six evaluation dimensions, five evidence ratings, hard blockers, A/B/C counterfactual comparison, and ACCEPT / REJECT / HOLD dispositions are normative.
- **Decision:** Author structured assessment remains the primary work-quality input under SYS-DEC-005. The system must use it to diagnose quality gaps, compare corrective paths, and carry out routine revisions within delegated creative scope; author feedback is not limited to approval of hard-constraint changes.
- **Decision:** Corresponding work-, volume-, and chapter-level planning roles may accept and propagate evidence-supported changes within their own remit without per-change author approval. They may not cross their remit, override accepted prose facts, or alter explicit author hard constraints.
- **Decision:** Explicit author hard constraints can be changed only with the author's clear authorization. Uncertain evidence, unresolved hard blockers, or material cross-level conflicts require HOLD/escalation rather than silent acceptance.
- **Decision:** Routine internal planning, drafting, evaluation, and revision are delegated. Formal publication/release, copyright or rights declarations, monetization, account-level operations, and other consequential or irreversible external actions remain governed by SYS-DEC-004 and require the applicable explicit authorization.
- **Rationale:** This resolves the earlier SYS-DEC-006 deferral and implements the autonomous production target in SYS-DEC-001 while preserving author primacy, hard constraints, traceability, and external-action controls.
- **Consequences:** Skills and orchestration must follow the protocol; each material planning decision must retain evidence and provenance. Protocol adoption is a system-level target/contract, not proof that every runtime gate or workflow is already implemented. Verification remains governed by SYS-DEC-008.

## SYS-DEC-011 — Eight capability subsystems are independent; workflow orchestration is optional

- **Status:** CONFIRMED
- **Decision:** Creative development, work construction, production planning, manuscript creation, independent review, work assembly, platform adaptation, and publication/serialization are eight distinct functional subsystems. Each may be invoked, developed, debugged, and validated independently within its responsibility boundary. A workflow orchestrator may combine them according to the user's goal, but is not a mandatory entry point and must not monopolize their capabilities.
- **Direct invocation:** Existing works may go directly to independent review; existing outlines or manuscripts may go directly to the relevant planning or writing capability; completed works may go directly to assembly, platform adaptation, or publication preparation. Each subsystem asks only for inputs necessary to perform its own responsibility.
- **Handoffs:** Data dependencies are allowed, but must be expressed through explicit input/output artifacts, version dependencies, preconditions, authorization boundaries, and failure semantics. Hidden workflow coupling is not an acceptable substitute for a contract.
- **Orchestrator responsibility:** Understand the requested outcome, select and order applicable subsystems, pass artifacts and context, manage combined-workflow state, pause/resume, and handle exceptions. It does not replace specialist subsystem responsibilities or become the only route into them.
- **Rationale:** The system must support both focused use of one capability on existing material and autonomous multi-capability production without forcing every task through a fixed pipeline.
- **Consequences:** Requirements, architecture, and validation must separately cover independent subsystem use and composed workflows. A PASS in one mode does not prove the other.

## OPEN DECISIONS

- **OPEN:** Development stage count, order, deliverables, and exit criteria.
- **OPEN:** Detailed authorization policy for external actions under SYS-DEC-004.
- **OPEN:** Full product runtime architecture and module contracts.
- **OPEN:** Minimum end-to-end acceptance scenario and release-readiness definition.

## Decision maintenance

Add a new numbered decision when the author confirms a material system-level choice. Do not silently rewrite history; mark replaced decisions SUPERSEDED and link the replacement. Module-specific decisions remain in their module decision records.
