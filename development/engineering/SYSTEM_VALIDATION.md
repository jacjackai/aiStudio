# System Validation

> Status: initial validation principles and evidence contract. Detailed test plans and stage gates remain pending.
> Last updated: 2026-11-25
> Related: [System Charter](SYSTEM_CHARTER.md) · [System Requirements](SYSTEM_REQUIREMENTS.md) · [System Architecture](SYSTEM_ARCHITECTURE.md) · [System Decisions](SYSTEM_DECISIONS.md) · [Design Memo](SYSTEM_DESIGN_MEMO.md)

## 1. Purpose

Define how system capability and quality claims are verified. Validation must distinguish component correctness from integrated workflow capability and from successful external publication.

This document establishes evidence rules; it does not certify the current system or define unapproved stage gates.

## 2. Validation principles

1. **Verify the claim actually made.** Evidence must support the exact capability and scope stated.
2. **Separate target from implementation.** A requirement is not implemented merely because it is documented.
3. **Separate code presence from execution.** A script, skill, configuration, or test file does not prove that the intended runtime path executed.
4. **Separate component and end-to-end evidence.** Passing unit or regression tests does not prove an integrated autonomous workflow.
5. **Use real runtime evidence where required.** Claims about client execution, platform interaction, skill loading, or publication need evidence from the relevant runtime and environment.
6. **Do not overclaim external success.** A successful local preparation step is not a successful platform creation, publication, or release.
7. **Preserve uncertainty.** If evidence is absent, incomplete, stale, or contradictory, report UNCERTAIN rather than infer PASS.

## 3. Validation layers

The following layers are a conceptual taxonomy, not yet a mandatory execution order:

| Layer | Validation target | Typical evidence |
|---|---|---|
| V1 — Artifact/static | Files, schemas, configuration, contracts and structural invariants | Exact file/blob, static checks, schema validation |
| V2 — Component | Individual functions, modules, skills and adapters | Unit tests, focused integration tests, execution logs |
| V3 — Runtime | Actual behavior in the intended runtime/client/environment | Runtime traces, observed inputs/outputs, environment/version record |
| V4 — Workflow integration | Handoffs and state transitions across multiple modules | End-to-end workflow trace, persisted state, artifact lineage |
| V5 — Product outcome | A complete useful work unit or lifecycle outcome | Accepted work artifact, traceable quality review, completion evidence |
| V6 — External operation | Actual work creation, publication and serialized release on a platform | Platform-side confirmation and independently inspectable release state |

A validation report must identify the layer tested. Higher-layer claims require evidence at the corresponding layer; lower-layer tests cannot substitute for them.

## 4. Independent subsystem and composed-workflow validation

Validation must run on two distinct tracks:

### 4.1 Independent subsystem validation

For each of the eight subsystems, verify that it:
- can be invoked through its own entry point without unrelated upstream stages;
- accepts the minimum valid direct input for its responsibility, including existing user-supplied material where applicable;
- identifies missing mandatory inputs precisely and requests only what is needed;
- produces a traceable output artifact with clear version, source, authorization, and failure information;
- can be tested and debugged independently;
- does not silently overwrite another subsystem's authoritative data or replace an author decision.

A required negative-control scenario is an externally authored complete novel submitted only for independent review. The review capability must work without forcing creative development, work construction, or production planning first.

### 4.2 Optional orchestration validation

Separately verify that the orchestrator:
- selects and orders subsystems according to the user's goal and available materials;
- can skip irrelevant capabilities while preserving genuine prerequisites;
- passes artifacts and version dependencies correctly;
- supports pause, resume, author intervention, and exception handling;
- respects authorization boundaries and prevents duplicate or destructive external actions.

At minimum, test both a multi-capability path starting from a creative seed and a focused path starting from an existing work. Report subsystem results and orchestration results separately. Neither track substitutes for the other.

## 5. Result vocabulary

- **PASS:** the stated acceptance criteria were executed and met, with evidence covering the full declared scope.
- **FAIL:** the criteria were executed and one or more required conditions were not met.
- **BLOCKED:** validation could not be completed because a stated prerequisite or dependency was unavailable.
- **UNCERTAIN:** available evidence cannot establish PASS or FAIL, including missing, incomplete, ambiguous, or non-reproducible evidence.
- **NOT RUN:** no validation execution was performed.

Do not use PASS without identifying the target revision, environment where relevant, exact test/operation, and evidence location.

## 6. Evidence record minimum

A validation record should include, as applicable:
- requirement or decision ID being validated;
- repository, branch, commit SHA and relevant file/blob;
- runtime/client/environment and version;
- exact command, workflow, or operation performed;
- observed result, exit code, logs, and generated artifacts;
- test scope and explicit exclusions;
- validator and execution date;
- PASS / FAIL / BLOCKED / UNCERTAIN / NOT RUN verdict.

For external platform actions, record the platform-side result. A local success response alone is insufficient to claim publication or release.

## 7. Quality evaluation

The author's assessment is the primary basis for evaluating the literary work. Validation should eventually support a structured review tied to the author's creative intent and the relevant work artifact.

The detailed dimensions, scales, weighting, and autonomous revision/reevaluation permissions are deferred to a later development phase. Reader feedback and platform analytics may be retained as supplementary context, but are not primary system acceptance criteria.

## 8. Stage gates and acceptance

The development stage plan and its exit criteria have not yet been defined. Once approved, each stage should have:
- a bounded objective and scope;
- deliverables;
- requirements covered;
- dependencies and exclusions;
- reproducible acceptance checks;
- evidence locations;
- explicit exit verdict.

Do not create stage-specific gates before the stage plan is agreed. Do not treat completion of an early stage as proof of the ultimate end-to-end target.

## 9. Current validation status

This document is a validation framework baseline only. It does not report that any current module or end-to-end capability has passed. Current implementation and runtime status must be established through repository archaeology and targeted execution.
