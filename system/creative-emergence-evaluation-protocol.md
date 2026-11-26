# Creative Emergence Evaluation Protocol

> Status: mandatory cross-skill protocol v1.0
> Scope: work planning, volume planning, chapter planning, prose creation, independent review, and production orchestration.
> Authority: adopted by SYS-DEC-009; implementation status must be assessed separately under SYS-DEC-008.

## 1. Four classes of facts and proposals

| Class | Definition | Effect |
|---|---|---|
| Planning expectation | A direction the current plan intends to pursue | May be challenged by new evidence; deviation alone is not a defect |
| Prose fact | A story fact in the currently valid, project-accepted prose | Later writing must maintain continuity; changing it requires an explicit revision or authorized reconstruction |
| Author hard constraint | A condition the author explicitly marks as non-negotiable | No skill may override it; a proposed change requires the author's explicit approval |
| PLANNER_ACCEPTED | An evidence-supported planning version accepted and published by the planning role at the corresponding level within its delegated remit | Does not mean item-by-item author approval; remains subordinate to author hard constraints and accepted prose facts |
| Emergence proposal | A new fact or direction generated during writing but not yet evaluated or authorized | A candidate, not automatically a long-term plan or approved setting |

“Written” and “accepted as a valid project fact” are different states. While prose remains under review or ingestion, new facts must be marked as candidate facts; accidental draft content must not be propagated as canon.

### 1.1 Atomic facts and epistemic boundaries

Each fact must be decomposed into the smallest independently verifiable claim and tagged with `claim_type`:
- `event`: an event that actually occurred in the story world.
- `observation`: what a viewpoint character or reader directly observes; observation does not automatically prove its interpretation.
- `interpretation`: an explanation of an observation, evidence, or event; it must be registered separately.
- `character_belief`: what a character believes, mistakes, or suspects; confirming the belief does not confirm its content as objective truth.

Decision records must follow `system/templates/planning-decision.example.json` and include a unique decision_id, verdict, source_ref, evidence_refs, and rationale. For ACCEPT, fact_id must be included in changed_fact_ids, which lists all fact-state changes in the decision. HOLD must bind to fact_id. Changing an author hard constraint requires an authorization_ref matching the author's identity, approved status, and constraint_ids scope.

Fact states are registered in `planning_state.json`: `draft_candidate`, `accepted_fact`, `accepted_interpretation`, `uncertain_interpretation`, and `rejected`. For example, “the note visibly bears the character 沈” and “the note points to the father” are separate claims.

## 2. Core principles

The evaluation target is the contribution of a new development to the whole story, not whether the writer obeyed an old plan.

- Deviation from a plan is neither an automatic reward nor an automatic penalty.
- Novelty, surprise, cruelty, and reversal magnitude are not quality by themselves.
- Conformity to a plan does not guarantee quality.
- Evaluation must compare the original plan, the new development, and a feasible third option.
- Claims must be anchored in prose, established facts, or causal evidence; “exciting” and “illogical” are not sufficient.
- Immediate chapter excitement cannot compensate for damage to long-term character, world rules, or causal structure.

## 3. Six evaluation dimensions

Rate each dimension STRONG / ADEQUATE / WEAK / BROKEN / UNCERTAIN and attach evidence. Do not calculate a simple average.

1. **Causal validity**: Does the development follow from established causes, actions, information, and costs? Does it rely on coincidence, authorial convenience, or ad hoc world-building?
2. **Character validity**: Does the choice fit the character's current desires, fears, knowledge, abilities, relationships, and circumstances? Is there sufficient process for a change?
3. **Conflict gain**: Does it add meaningful resistance, dilemmas, costs, or shifts in power? Does it merely remove a problem conveniently?
4. **Cognitive gain**: Does it create meaningful understanding, reinterpret established facts, or change the reader's judgment? Mere concealment of information is not automatically a gain.
5. **Generative continuation**: Does it create sustainable, actionable future behavior and conflict, or only a one-off shock?
6. **Global compatibility**: Does it strengthen the work's promise, themes, world rules, and character arcs? Are costs to other characters, foreshadowing, volume endings, and cross-volume structure acceptable?

### 3.1 Hard blockers

The current version cannot be rated as a high-quality emergence if any of the following holds:

- It violates an active author hard constraint without the author's explicit approval.
- It directly contradicts an accepted prose fact without a clearly proposed and executed revision/reconstruction plan.
- Its core causal chain is broken, or a key action lacks viable motivation or necessary capability.
- It depends on a convenient exception to established world rules without a credible explanation or cost.
- It causes major continuity damage that cannot be resolved through reasonable local repair.

A hard blocker does not make an idea permanently unusable. It may be submitted to the author for reconsideration or transformed into a third option, but it cannot take effect automatically.

## 4. Three-path counterfactual comparison

For every emergence with medium or greater impact, compare at least:

- **A — Original plan**: what the original approach solves, its weaknesses, and the cost of continuing it.
- **B — Emergent path**: what actually appeared in the prose, the value it adds, and the losses it introduces.
- **C — Third option**: whether the most valuable part of the new development can be retained while repairing its weaknesses, or whether a better combination exists.

If B beats A only by being more surprising, that is not sufficient for acceptance. A third option need not be invented when none is viable; state why.

## 5. Three dispositions and actions

### ACCEPT — valuable emergence

Minimum conditions: neither causal validity nor character validity is BROKEN; no unresolved hard blocker; at least two of conflict gain, cognitive gain, generative continuation, and global compatibility show concrete benefit; benefits exceed identified costs.

Action: record the reason for acceptance, fact state, impact level, changed fact IDs, and downstream scope. Planning roles have default delegated authority to make structural changes within their remit; author authorization is required only when an active author hard constraint would be changed or another reserved authority boundary is reached.

### REJECT — harmful emergence

Use when the new development has a clear defect, or provides no net benefit over the original plan while damaging story logic or quality.

Action: return it to the writer for correction. The revision instruction must include the prose location, evidence, violated fact or causal relation, repair objective, and permitted change scope. “It deviates from the outline; restore the old draft” is not sufficient.

### HOLD — unresolved emergence

Use when value is plausible but evidence is insufficient, downstream effects are unclear, or a key dimension is UNCERTAIN.

Action: register HOLD automatically; do not write it into long-term planning. List missing evidence, the minimum way to obtain it, a safe trial-writing scope, and trigger conditions. Block only tasks that explicitly depend on the candidate fact; unrelated work continues. Escalate to the author only when no safe alternative exists and the issue touches an author hard constraint or another reserved author decision.

## 6. Impact levels and change propagation

- **Chapter level**: changes only local events, scenes, or chapter-end state without changing volume chapter order or core causality.
- **Volume level**: changes a character's survival, a major relationship, chapter order, volume causality, pacing, foreshadowing payoff, or volume-end state.
- **Work level**: changes the core concept, fundamental world rules, main plot, core character arcs, cross-volume promises, or ending direction.
- `projects/<project>/ledger/planning_state.json` is the single machine-readable source of truth for planning facts, dependencies, and artifact state; chapter cards must declare complete fact dependencies.
- After ACCEPT, mark only downstream artifacts dependent on changed facts as STALE. Artifacts with complete dependency declarations and no overlap with changed facts are automatically recorded as compatible; do not invalidate the entire repository. Artifacts with incomplete dependency declarations are treated as STALE.
- Run `check_planning_dependencies.py` before dispatch. Missing fact IDs, unaccepted required dependencies, STALE cards, or incomplete compatibility review must fail closed.

## 7. Minimum evaluation record

Record: emergence_id, chapter, prose_ref, source_anchor, change_summary, change_class, fact_id, claim_type, fact_status, evidence_refs, A/B/C comparison, six-dimension assessment, hard_blockers, verdict, rationale, required_actions, changed_fact_ids, affected_artifacts, and author_escalation_required. Markdown or YAML may be used, but field meanings must not be omitted. The standard record template is `system/templates/emergence-assessment.md`; a local improvisation need not fill every field.

## 8. Fact-state transitions

- New facts in prose begin as `draft_candidate`; writer completion does not automatically make them canon.
- After independent content review, existing mechanical acceptance, and project commit, events and observations in the chapter may be registered as `accepted_fact`. Interpretations require independent evidence and a planning decision before becoming `accepted_interpretation`.
- A character stating or believing a judgment directly proves only the statement or belief, not the objective truth of its content.
- ACCEPT means “this development is worth incorporating into subsequent planning.” It is not chapter acceptance PASS and does not automatically change author hard constraints. The corresponding planning role may update plans autonomously within its remit.
- HOLD is not written into long-term planning. It blocks only downstream dispatches explicitly dependent on the candidate fact; independent tasks continue. Re-evaluate when the required evidence is available; do not require item-by-item author confirmation.
- A REJECTED prose version is not an accepted fact source. After revision and re-review, reassess fact states against the new prose version.
- Reconstruction of accepted facts requires an explicit change record identifying the disposition of old facts, prose requiring revision, and version bindings.

## 9. Authority boundaries

- Writers may create, discover, and propose; they may not certify their own work.
- Review skills identify facts, deviations, quality problems, and potential emergence. They provide evidence-based judgments but do not write structural changes back in place of the planning role.
- The corresponding planning role has default delegated decision authority within its remit: when evidence satisfies ACCEPT, it may update planning without per-change author approval. Cross-level changes must be escalated to the corresponding planning role; no role may exceed its remit.
- The author's structured assessment is the primary quality input under SYS-DEC-005. The system must translate that feedback into evidence-based diagnosis, counterfactual options, and routine corrective planning/revision within delegated scope; it must not reduce author feedback to a request for hard-constraint approval.
- Only the author may explicitly authorize changes to author hard constraints. Ordinary planning expectations, unconfirmed parameters, and planner preferences must not be misrepresented as author hard constraints.
- Routine internal planning, drafting, review, and revision are delegated under SYS-DEC-009. Formal publication/release, copyright or rights declarations, monetization, account-level operations, and other consequential or irreversible external actions remain subject to SYS-DEC-004 and its explicit authorization policy; this protocol does not grant those permissions.
- When sources conflict or provenance is unknown, mark UNCERTAIN and isolate dependent work rather than silently choosing a source. Do not escalate routine uncertainty to the author by default. Escalate when no safe alternative exists and an author hard constraint or reserved author decision is implicated.
- The orchestrator routes work and propagates state and versions; it does not independently judge literary value.
- Review independence must be preserved. If a reviewer also performed the current round of writing or revision, mark the review as self-review.

## 10. Relationship to the production state machine

Emergence evaluation is the content-decision layer; it does not replace mechanical acceptance, source extraction, hash binding, commit, or the project state machine. ACCEPT cannot directly set a chapter to PASS/committed; REJECT cannot bypass the existing revision and re-review chain. Planning facts and dependency state are managed by `planning_state.json`; it does not replace the prose production state machine's events/ledger.
