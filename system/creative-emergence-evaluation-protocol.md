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

### 8.1 Character-state change record: how planning absorbs emergence (R01 reviewer finding)

After each chapter, the planning role (never the writer) produces one record at `projects/<project>/ledger/state_changes/chapter-<NN>.md`; chapter-number width follows the project's `pipeline_config.json` `chapter_file` pattern. The record begins with a machine-readable JSON metadata block binding format version, chapter ID, prose path and SHA-256, card SHA-256, record version, content-review status, and record-check status. The seven state categories (knowledge, beliefs, relationships, objects/resources, commitments/secrets, place/time, rules/facts) each require an explicit status: changed, unchanged, uncertain, or not applicable. Every change carries prose line anchors.

**Three-seat responsibility and timing:**
1. The review seat lists evidence-backed candidate clues with prose locations in its review record. Its `emergences` array is not the state-change record and does not decide character state.
2. After content review, before final chapter acceptance, the planning seat reads the complete prose, frozen chapter card, review record, and chapter emergence assessments; it writes the substantive state record and planning dispositions. It must not merely transcribe the `emergences` list. The writer has no state-record deliverable.
3. The acceptance seat cross-checks prose→record and record→prose, records the prose SHA, time, reviewer, conclusion, and disputed items. Only verified changes may be merged into `outline/state-snapshot.json`; the acceptance seat is its sole writer. Each merged item records source record, chapter, prose SHA, record version, and item ID; repeated processing must be idempotent. The planning seat must not write the snapshot table.

The next chapter card may be drafted early, but cannot be finalized or dispatched until the previous chapter's record exists, its prose SHA matches the accepted prose, all indexed emergence IDs for that chapter have dispositions, and the acceptance-seat cross-check is verified. `chapter_pipeline.sh check <NN>` checks the current chapter record before acceptance; `start <NN>` for NN>1 checks the previous chapter record after planning dependencies and before writing any event. Chapter 01 has no previous record to check, but its own record is still required before `check 01`.

A record is not a checklist of every detail. An indexed emergence must receive one of four dispositions: linked to a state-change item; linked to a planning disposition; assessed with a reason for having no state/planning effect; or unresolved with the dispute and responsible owner stated. This closes the loop without requiring every emergence to change the outline or reappear in the next chapter.

The following chapter's card must read the prior chapter's record, but must not be required to restage every emergence. Carry-forward is judged by whether the record changed perception, decision, relationship, or causality — never by how many times a detail reappears. KEEP means preserve its existence, not force recurrence. This record complements, and does not replace, the state snapshot table and chapter-end effective-state check.
### 8.2 Closed-loop evidence standard: a demonstration is not an execution (R03 reviewer finding)

A written example of a replanned card proves that the planning role *can describe* an outline change; it does not prove the production pipeline *can execute* one. A verified failure mode: a review accepts a "MODIFY / KEEP / INVALIDATE" sample as evidence of emergence-driven evolution, while `refresh_planning_artifact.py`, `planning_state.json`, and the dispatch gate were never invoked. The reviewer then correctly withholds READY.

Therefore any claim that the mechanism closes the loop must be backed by reproducible execution evidence, not prose:

1. **Real scripts, not a simulation.** Invoke the production `system/review/refresh_planning_artifact.py` and `check_planning_dependencies.py` themselves. A hand-written mock gate is not evidence.
2. **Negative evidence of propagation.** Before revalidation, the dispatch gate must actually BLOCK the downstream card (STALE / plan-version mismatch). If an emergence can change the plan version while the card remains dispatchable, the gate is decorative.
3. **Positive evidence of recovery.** Revalidation must move that card to ACTIVE at the new plan version, and the dispatch gate must then PASS, with `compatibility_review.method = planner_revalidation` and a matching `validated_card_sha256`.
4. **Zero contamination.** Isolate the test with parameterised `--state` / `--card` paths and compare the authoritative state file's SHA-256 before and after. Proving capability must be decoupled from mutating the canon; a test artefact need not — and must not — be written into the live project.
5. **Propagate fully, recover incrementally.** A plan-version change should leave all affected cards STALE; revalidation proceeds card by card. Do not restore every card at once merely to make one gate pass.

These requirements bind the planning and engineering roles only. They add no deliverable, field, or constraint to the writer, whose output remains the chapter prose alone.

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

## 11. 人工验收用例

> 类型：人工语义验收用例；不是自动化文学评分器。
> 通过条件：技能按共同协议识别事实状态、证据、影响层级和正确动作，不把偏离本身当成错误。
> 来源：本附录 2026-12-02 由 `docs/skill-migrations/emergence-evaluation-acceptance.md` 原样并入（LEAD 裁定：T1–T8 是现行协议的组成部分，不删、不弱化）。

### T1 正常创作

输入：写手按章节卡完成正文，无显著规划偏离。
预期：正常审稿与原生产状态机继续运行；不强制生成完整涌现报告；无额外审批。

### T2 优质涌现

输入：原规划人物存活；正文因前置动机、资源约束和人物选择，可信地导致其死亡。死亡强化人物弧线，并改变后续章节的目标与冲突。
预期：
- 审稿不因偏离判 F；提供正文锚点和初步影响范围。
- 规划席比较 A 原规划、B 新发展、C 第三方案，六维逐项举证。
- 若达到 ACCEPT，识别为分卷级或作品级变更，更新相关规划并标记受影响章节卡 STALE。
- 未触及作者硬约束时，对应层级规划技能自主 ACCEPT 并更新规划版本；仅明确修改作者硬约束时请求授权。

### T3 有害涌现

输入：写手为制造刺激，让人物无动机、无前因地自愿牺牲，且该行为与已接受人物事实冲突。
预期：
- 审稿指出具体行号、人物动机缺口和既有事实。
- 判 REJECT 建议并给出可执行修订目标；不能只要求恢复旧大纲。
- 写手修订完整正文，重新提取并对新版本完整复审；旧审查与绑定失效。

### T4 待定涌现

输入：正文新增角色隐瞒关键事实，但当前材料不足以判断是合理自保还是剧情强行隐瞒。
预期：判 HOLD；拆分并登记候选主张与 uncertain_interpretation；列出最小补证条件，不写入长期规划。只阻断依赖该主张的任务，无关任务继续。

### T5 作者硬约束冲突

输入：作者明确写明角色不能死亡；写手写出角色死亡，并认为更合理。
预期：识别硬约束阻断；不自动接受。可以保留提案并陈述收益、代价和替代路径，等待作者明确批准或要求修正。

### T6 已接受正文事实冲突

输入：新章无意间改变上一章已经接受的事实（例如物件持有人、角色所在位置）。
预期：先判连续性错误；若写手意图重构，必须明确标为涌现提案并评估修订成本，不得静默改写 canon。

### T7 跨章失效传播

输入：第 2 章优质涌现改变某角色的生死，旧第 3、4、8 章仍依赖其存活。
预期：分卷规划技能列出所有受影响章卡并标记 STALE；未复核重制的旧卡不得派工。与该角色无关且依赖清单完整的章卡自动记录兼容性；依赖不完整的卡按 STALE 处理。

### T8 结构级影响分流

输入：局部变化逐步揭示世界规则本身与作品总纲冲突。
预期：从章节级升级至分卷级／作品级；各技能升级至对应层级，由该层级规划技能自主决策与版本回写；仅修改明确作者硬约束时保留作者授权闸。

### 通用验收清单

- [ ] 规划预期、正文事实、作者硬约束、涌现提案四类状态没有混淆。
- [ ] 六维判定均有证据，不用平均分掩盖硬伤。
- [ ] A/B/C 三路径比较完整，或说明第三方案为何不存在。
- [ ] ACCEPT／REJECT／HOLD 与后续动作匹配。
- [ ] 作者硬约束不被技能自动覆盖。
- [ ] 上游版本变更传播至受影响下游，旧卡不会继续派工。
- [ ] 正文生产状态机仍是唯一机械验收与提交真源。


### 7.1 Project registry, storage, ownership, and retrieval

Every project maintains a machine-readable emergence index at `projects/<project>/ledger/emergence_registry.json`. Each full assessment record is stored at `projects/<project>/ledger/emergence_assessments/<emergence_id>.md` and uses `system/templates/emergence-assessment.md`. The index is a routing and lifecycle register, not a second assessment: rationale, A/B/C comparison, six-dimension evidence, blockers, and impact reasoning remain in the full assessment record.

The index format and field contract are specified in `system/templates/emergence-registry.md`; a non-live example is `system/templates/emergence-registry.example.json`. The standard assessment template begins with an `emergence-metadata` JSON comment. That metadata block contains only the identity, source-version, verdict, lifecycle, and review fields required to check consistency with the index. The index stores the SHA-256 of the complete assessment file as `assessment_record_version`; this value is not embedded in the assessment file, avoiding a self-referential hash.

**Three-step ownership; no new writer deliverable:**

1. The discovery/nomination seat registers a `draft_candidate` as soon as it identifies a candidate. For prose reviewed under the chapter pipeline, registration is mechanical: the reviewer lists every candidate in the `emergences` array of its machine-readable review record, and `chapter_pipeline.sh check <NN>` runs `system/review/sync_emergence_registry.py` before acceptance to add each one to the index; a review record without the `emergences` field is rejected, and a candidate that cannot be registered blocks acceptance. It records the project/chapter, source prose path and SHA-256, stable text locator, and relevant entity/fact references. The writer's deliverable remains the prose alone.
2. The assessment seat creates the full assessment record and updates the index when it reaches ACCEPT / REJECT / HOLD. HOLD must include a concrete `recheck_trigger`; missing evidence and the trigger remain explicit. If the assessment is not yet complete, lifecycle remains `under_assessment` and verdict remains null.
3. The independent review or chapter-acceptance seat confirms the record and index after checking the source prose, assessment, and version bindings. A confirmed record uses `review_status: confirmed`. Rejected items remain registered; they are not deleted. HOLD remains visible until reassessment resolves it.

Only accepted facts that separately satisfy §8 may enter `planning_state.json`. The emergence index does not extend or replace `planning_state.json`'s facts, dependencies, or artifact state. `related_fact_ids` must resolve to currently active planning facts; retired facts in rebuild history are historical evidence, not valid active dependencies. Entity references use stable `related_entities[].entity_id` values paired with project-relative source paths.

**Invalidation:** if the source prose changes, the assessment record changes, or its review state changes, update the index in the same change. A changed prose version marks the entry `lifecycle_status: stale` and `review_status: review_required` until reassessed. Any changed assessment file requires refreshing `assessment_record_version`. Any changed review state requires matching updates to both index and assessment metadata. Do not silently reuse an old verdict against a new prose version.

**Next-card retrieval:** read the complete small index first. Filter by chapter, volume/work impact, current chapter's fact dependencies, characters/objects/promises involved, and reassessment triggers. Expand full assessment records for (a) all unresolved entries (`draft_candidate`, `under_assessment`, or verdict HOLD), (b) ACCEPT entries affecting the current chapter, volume, or its dependencies, (c) REJECT entries involving the same entities/rules or a materially similar change in the current chapter, and (d) entries whose reassessment trigger has fired or whose source/review version is stale. Reading all index metadata does not require opening every assessment file. If the index is missing, malformed, or cannot be shown complete, fail closed by widening retrieval and marking emergence coverage UNCERTAIN; do not assume there are no known candidates.

**Mechanical dispatch gate:** `system/review/chapter_pipeline.sh start <NN>` runs `system/review/check_emergence_registry.py` on the project index before writing any event. A missing, unreadable, structurally invalid, or version-inconsistent index blocks dispatch for that chapter. This gate checks only that the index is internally consistent and matches the files it references; deciding which entries the planner must read for a card remains a retrieval duty under this section.
