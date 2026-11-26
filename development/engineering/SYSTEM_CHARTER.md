# System Charter

> Status: initial baseline; confirmed statements are normative at the system-goal level. Items explicitly marked pending are not decisions.
> Last updated: 2026-11-25
> Related: [System Requirements](SYSTEM_REQUIREMENTS.md) · [System Architecture](SYSTEM_ARCHITECTURE.md) · [System Decisions](SYSTEM_DECISIONS.md) · [System Validation](SYSTEM_VALIDATION.md) · [Design Memo](SYSTEM_DESIGN_MEMO.md)
>
> **Two-layer baseline responsibility (normative-source statement).** This file is the **engineering governance** charter: it governs repository and engineering-activity boundaries, engineering implementation, code/document management rules, ownership, change control, and engineering acceptance. The system design layer — system mission, target, product boundary, explicit non-goals, maturity statement, and the decision-power relationship between author and system (author authorization as the precondition for the system to perform external actions) — is governed by `design/SYSTEM_CHARTER.md`. Where engineering governance touches author authorization, it references `design/SYSTEM_CHARTER.md` and does not define a separate authorization regime. Deletion, overwrite, merge, commit, and push operations still require the author's explicit authorization; this charter does not enlarge execution authority on its own.

## 1. Purpose

Build an autonomous novel-production system that can turn an author's creative idea into a planned, written, quality-reviewed, platform-adapted work and, where lawful and technically supported, publish and serialize it.

The system is intended to reduce the amount of routine human coordination required for end-to-end novel production. It is not merely a writing assistant, a collection of prompts, or a test harness for isolated writing tools.

## 2. Ultimate target

The system is a set of independently invokable novel-production capabilities, coordinated by an optional workflow orchestrator when a task benefits from combining them. The eight capability areas are:
1. **Creative development** — analyze an idea, identify its potential and weaknesses, and develop viable directions.
2. **Work construction** — establish positioning, core conflicts, characters, world rules, and the overall story design.
3. **Production planning** — produce volume plans, a complete chapter outline, and executable chapter-level tasks.
4. **Manuscript creation** — write or revise prose while preserving the applicable story facts, constraints, and continuity.
5. **Independent review** — assess an existing work or manuscript and provide evidence-based findings and revision recommendations.
6. **Work assembly** — organize chapters and materials into a complete, coherent deliverable.
7. **Platform adaptation** — adapt an existing work to a target platform's content, format, and metadata requirements.
8. **Publication and serialization** — create, publish, update, and verify releases where authorized and technically supported.

Each capability must be usable on its own, with the minimum inputs required for its responsibility. A user may, for example, submit an existing novel directly for independent review without first invoking creative development or planning. The orchestrator is an optional coordination layer: it selects and orders capabilities for a requested combined outcome, passes explicit artifacts and version dependencies, and manages workflow state, pause/resume, and exceptions. It is neither a mandatory entry point nor a replacement for the capabilities it coordinates.

The author may intervene at any stage. Such intervention is an available control mechanism, not a prerequisite for routine autonomous operation. The eight capabilities are not a mandatory sequence for every task.

This is the target state, not a statement that the current repository already implements the complete capability set or a general-purpose orchestrator.

## 3. Users and roles

- **Author:** supplies creative intent and constraints, may review or redirect work, and controls consequential external actions according to the authorization policy.
- **System:** performs analysis, planning, creation, adaptation, internal evaluation, revision, and permitted operational tasks.
- **External platforms and services:** provide publishing destinations and technical capabilities; they do not define the intrinsic quality standard for the work.

Detailed agent roles and module ownership belong in architecture and module-level documentation, not in this charter.

## 4. Core principles

- **End-to-end autonomy:** design toward completion of the whole production lifecycle, not isolated feature demonstrations.
- **Independent capabilities, optional orchestration:** every capability can be directly invoked; the orchestrator combines capabilities only when the user's goal calls for it.
- **Optional author intervention:** do not require approval for every routine internal step.
- **Author control:** preserve the ability to change creative direction, constraints, and platform choice.
- **Author-centered quality:** the author's structured assessment is the primary quality-evaluation basis.
- **Evidence-based claims:** distinguish desired capability from implemented and verified capability.
- **Platform/legal constraints:** use only lawful, terms-compliant, technically legitimate publication paths.
- **Proportionate engineering:** prefer the smallest design that meets demonstrated needs; do not add process or infrastructure without a reason.

## 5. Platform strategy

The system supports two entry modes:
- When the author specifies a platform, adapt the work to that platform.
- When no platform is specified, analyze work characteristics and audience/platform fit, then select or recommend a suitable platform and record the rationale.

Where useful, the system may produce differentiated adaptations for multiple platforms. The author may override the platform or audience positioning at any stage.

## 6. Author control and external-action boundary

Routine analysis, planning, writing, adaptation, and internal revision should be capable of proceeding autonomously within the author's stated intent and constraints.

Consequential external actions—including formal work creation, copyright declarations, monetization or rights settings, account-level operations, and formal publication or release—must follow an explicit authorization policy.

The exact distinction between standing authorization and per-action confirmation is pending design. If a platform has no lawful and stable automation path, the system must report the limitation and must not claim the action succeeded.

## 7. Quality and success

The primary quality-evaluation basis is the author's assessment of the work. Reader feedback and platform analytics may be supplementary operational evidence, but traffic, retention, and commercial outcomes are not primary measures of intrinsic literary quality or core system acceptance.

The detailed evaluation dimensions, scoring method, and revision authority are deferred to a later development phase.

System success must ultimately be demonstrated by verified end-to-end capability, not by the existence of code, prompts, tests, or individual modules alone. The staged acceptance criteria are to be defined in the development plan and validation baseline.

## 8. Non-goals and constraints

- Guaranteeing commercial success, traffic, readership growth, or platform promotion.
- Treating platform analytics as a direct or sufficient measure of literary quality.
- Claiming full autonomy based solely on component-level tests.
- Bypassing platform terms, legal requirements, or authorization boundaries.
- Requiring the author to approve every routine creative operation.
- Prematurely implementing every eventual capability in the first development phase.

## 9. Current-state disclaimer

This charter defines the intended system. It does not certify current implementation status. Each capability must be separately classified and supported by repository/runtime evidence in the requirements and validation documents.

## 10. Change control

Changes to the ultimate target, system boundary, or core principles require an explicit author-confirmed decision recorded in `SYSTEM_DECISIONS.md`. Open design topics remain in `SYSTEM_DESIGN_MEMO.md` until resolved.
