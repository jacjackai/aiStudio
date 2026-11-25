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
- **Consequences:** System quality evaluation must be designed around author judgment and creative intent. Do not promise commercial success.

## SYS-DEC-006 — Defer the detailed evaluation rubric and autonomous revision authority

- **Status:** DEFERRED
- **Decision:** Detailed evaluation dimensions, definitions, scoring, weighting, and the system's default authority to diagnose and revise from author feedback are postponed to a later development phase.
- **Rationale:** These operational details are not the current priority and should be designed when the relevant phase and capabilities are clearer.
- **Consequences:** Preserve the primary-author-assessment principle now; do not prematurely define a rubric or revision permission model.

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

## OPEN DECISIONS

- **OPEN:** Development stage count, order, deliverables, and exit criteria.
- **OPEN:** Detailed authorization policy for external actions.
- **OPEN:** Full product runtime architecture and module contracts.
- **DEFERRED:** Author evaluation rubric and autonomous diagnosis/revision permissions.
- **OPEN:** Minimum end-to-end acceptance scenario and release-readiness definition.

## Decision maintenance

Add a new numbered decision when the author confirms a material system-level choice. Do not silently rewrite history; mark replaced decisions SUPERSEDED and link the replacement. Module-specific decisions remain in their module decision records.
