# System Decisions — Design Layer (系统设计决策)

> 状态：系统设计层决策登记。记录系统目标、产品架构、功能子系统、产品边界与验收语义等 **DESIGN** 决策。
> 最后更新：2026-12-01（#58 修订批：SYS-DEC-002/003/005 降级 PROVISIONAL、006/009 状态注记；此前 2026-11-26）
> 规范源：本文件是设计层决策的规范正文。工程治理决策见 [`engineering/SYSTEM_DECISIONS.md`](../engineering/SYSTEM_DECISIONS.md)。
>
> **双层决策归属**：两层共用 `SYS-DEC` 统一编号空间，全局唯一、不重复。本文件只承载标注 **DESIGN** 的决策；标注 **ENGINEERING** 的决策正文在工程层。原设计层 `DEC-00x` 编号保留为历史引用、不重排、不复用；`SYS-DEC-010` 已退役、禁止复用。旧编号 → 新编号映射表见 [`system/development/README.md`](../README.md) 统一决策索引。

## 决策状态

- **CONFIRMED** — 作者明确确认。
- **PROVISIONAL** — 工作提案，未经作者批准。
- **DEFERRED** — 有意推迟；非当前阻塞项。
- **OPEN** — 需未来决策。
- **SUPERSEDED** — 已被后续决策取代；保留历史。

> 语言说明：本层同时含中文（源自设计基线）与英文（源自工程基线但属设计职责）的 DESIGN 决策正文，按裁定不强制统一语言、不为英文风格牺牲设计信息。

## SYS-DEC-001 — End-to-end autonomous novel production is the ultimate target

- **领域：** DESIGN
- **状态：** CONFIRMED
- **历史引用：** ≈ 设计层 DEC-002（作者可介入或不介入端到端生产）；同一决策。
- **决策：** The system's ultimate target is to autonomously take an author's creative idea through analysis, planning, platform adaptation, continuous writing, quality evaluation/revision, work creation, formal publication, and serialized updates. The author may intervene at any stage, but routine human approval is not a prerequisite.
- **依据：** The desired product is an end-to-end production system, not merely a collection of writing utilities or a test harness. 作者 2026-11-25 确认；Issue #58。
- **后果：** Requirements and architecture must account for the whole lifecycle. Current implementation must be assessed separately; this decision is not an implementation claim.

## SYS-DEC-002 — Support both author-selected and system-selected platforms

- **领域：** DESIGN
- **状态：** PROVISIONAL（工程基线转述；#58 票面与 001 裁定录均无作者确认原句——按「不得把建议写成已批准决策」原则降级，待作者确认后恢复 CONFIRMED）
- **决策：** If the author specifies a platform, adapt to it. If not, analyze work characteristics and platform/audience fit, select or recommend a suitable platform, and record the rationale. Differentiated multi-platform adaptations may be supported where appropriate.
- **依据：** The system must work both with explicit author direction and with autonomous platform selection.
- **后果：** Platform strategy is a system capability, not a mandatory author input.

## SYS-DEC-003 — Routine platform selection may proceed without an approval gate

- **领域：** DESIGN
- **状态：** PROVISIONAL（工程基线转述，无作者确认原句；降级待确认。注：与 SYS-DEC-004 的「重大外部动作须显式授权」并存——平台选择本身可自动，其后果性动作仍受控）
- **决策：** When the author has not specified a platform, the system may select one and proceed into planning and creation without waiting for another approval. The author may override platform, readership positioning, or creative direction at any stage.
- **依据：** Routine autonomous work should not be blocked by repeated confirmation requests.
- **后果：** The workflow needs a visible override mechanism and a record of the selection rationale. Consequential external actions remain separately controlled.

## SYS-DEC-004 — Consequential external actions require an explicit authorization policy

- **领域：** DESIGN
- **状态：** CONFIRMED（原则层）；细则 OPEN
- **历史引用：** ≈ 设计层 DEC-003（平台操作受授权与规则约束）；同一决策。
- **决策：** Formal work creation, copyright declarations, monetization/rights settings, account-level operations, and formal publication/release are governed by explicit authorization. The policy must distinguish standing authorization from actions requiring per-action confirmation.
- **依据：** Internal creative autonomy does not imply unrestricted authority to act on external accounts or make legal/financial commitments. 作者 2026-11-25 确认；Issue #58。
- **后果：** Define authorization scopes, revocation, audit evidence, and failure handling before implementing these operations. 无合法可验证接口或路径时标记 NOT_IMPLEMENTED / UNKNOWN，不伪造成功、不绕过控制。

## SYS-DEC-005 — Author assessment is the primary work-quality evaluation basis

- **领域：** DESIGN
- **状态：** PROVISIONAL（工程基线转述；作者评估优先的质量观与 001 裁定录 §3 对话观方向一致，但本条表述未经作者对本文句确认——按票面原则降级，待作者确认后恢复 CONFIRMED）
- **决策：** The author's structured assessment is the primary basis for evaluating the work. Reader feedback and platform analytics are optional supplementary evidence, not primary intrinsic-quality criteria or core system acceptance targets.
- **依据：** Platform traffic and engagement are affected by account age, traffic support, promotions, platform events, and changing algorithms/rules; these confound attribution to work quality.
- **后果：** System quality evaluation must be designed around author judgment and creative intent. Do not promise commercial success.

## SYS-DEC-006 — Defer the detailed evaluation rubric and autonomous revision authority

- **领域：** DESIGN
- **状态：** SUPERSEDED by SYS-DEC-009（本条原为 DEFERRED 历史决策，非作者确认项；保留为决策史。#58 复核注记：不得据本条或 009 的后续演进外推作者对评估细则的逐项批准）
- **决策：** Detailed evaluation dimensions, definitions, scoring, weighting, and the system's default authority to diagnose and revise from author feedback were postponed to a later development phase.
- **依据：** This was the earlier deferral; superseded because the end-to-end autonomous production target requires an operational evaluation and revision authority model.
- **后果：** Retained for decision history only. The active rubric and delegated-authority policy are defined by SYS-DEC-009.

## SYS-DEC-009 — Adopt evidence-based creative evaluation and bounded autonomous planning authority

- **领域：** DESIGN
- **状态：** CONFIRMED（限定：协议采纳与有界自主权限分句经确认；「作者结构化评估为首要质量输入」分句依赖 SYS-DEC-005（现 PROVISIONAL 未确认）——该分句随 005 状态，在 005 获作者确认前不得视为已批准决策，不得据此反向推定 005 已确认）
- **决策：** Adopt `system/creative-emergence-evaluation-protocol.md` as the cross-skill evaluation and planning-decision protocol; its six evaluation dimensions, five evidence ratings, hard blockers, A/B/C counterfactual comparison, and ACCEPT / REJECT / HOLD dispositions are normative.
- **决策：** Author structured assessment remains the primary work-quality input under SYS-DEC-005; the system must use it to diagnose quality gaps, compare corrective paths, and carry out routine revisions within delegated creative scope.
- **决策：** Work-, volume-, and chapter-level planning roles may accept evidence-supported changes within their own remit without per-change author approval; they may not cross their remit, override accepted prose facts, or alter explicit author hard constraints.
- **决策：** Explicit author hard constraints change only with the author's clear authorization. Uncertain evidence, unresolved hard blockers, or material cross-level conflicts require HOLD/escalation.
- **决策：** Routine internal planning/drafting/evaluation/revision are delegated; formal publication, copyright/rights declarations, monetization, account-level operations, and other consequential or irreversible external actions remain governed by SYS-DEC-004.
- **依据：** Resolves the earlier SYS-DEC-006 deferral and implements SYS-DEC-001 while preserving author primacy, hard constraints, traceability, and external-action controls.
- **后果：** Skills and orchestration must follow the protocol; each material planning decision retains evidence and provenance. Verification remains governed by SYS-DEC-008.

## SYS-DEC-011 — Eight capability subsystems are independent; workflow orchestration is optional

- **领域：** DESIGN
- **状态：** CONFIRMED
- **历史引用：** 与设计层 DEC-011 完全相同（同一决策，作者 2026-11-26 确认，记录于 Issue #58）。
- **决策：** Creative development, work construction, production planning, manuscript creation, independent review, work assembly, platform adaptation, and publication/serialization are eight distinct functional subsystems. Each may be invoked, developed, debugged, and validated independently within its responsibility boundary. A workflow orchestrator may combine them according to the user's goal, but is not a mandatory entry point and must not monopolize their capabilities.
- **直接调用：** Existing works may go directly to independent review; existing outlines or manuscripts may go directly to the relevant planning or writing capability; completed works may go directly to assembly, platform adaptation, or publication preparation. Each subsystem asks only for inputs necessary to perform its own responsibility.
- **交接：** Data dependencies are allowed, but must be expressed through explicit input/output artifacts, version dependencies, preconditions, authorization boundaries, and failure semantics. Hidden workflow coupling is not an acceptable substitute for a contract.
- **编排器职责：** Understand the requested outcome, select and order applicable subsystems, pass artifacts and context, manage combined-workflow state, pause/resume, and handle exceptions. It does not replace specialist subsystem responsibilities or become the only route into them.
- **依据：** The system must support both focused use of one capability on existing material and autonomous multi-capability production without forcing every task through a fixed pipeline.
- **后果：** Requirements, architecture, and validation must separately cover independent subsystem use and composed workflows. A PASS in one mode does not prove the other.

## SYS-DEC-013 — Creation planning is separated into hierarchy levels

- **领域：** DESIGN
- **状态：** CONFIRMED（职责原则）；实现 PARTIAL
- **历史引用：** 迁自设计层 DEC-004（创作规划层级分离）。
- **决策：** 作品/系列/卷级规划、完整分章大纲、单章执行规划是不同层级；分章大纲与单章规划不得混为一谈。
- **依据：** 作者 2026-11-17 指出 spine 职责过大并要求分层。
- **后果：** 当前 spine 仍偏宽；具体技能命名、拆分和迁移仍属 PROPOSED。

## SYS-DEC-014 — The single-chapter writer delivers prose only; review is independent

- **领域：** DESIGN
- **状态：** CONFIRMED
- **历史引用：** 迁自设计层 DEC-005（单章写手只交正文，审查独立）。
- **决策：** writer 只交完整正文，不承担规划、验收、Git 提交或归档；reviewer 独立审查当前正文，不写、不改正文。
- **依据：** writer/reviewer 技能契约及 Issue #38。
- **后果：** 不恢复写手自查附件或自评 PASS；审查绑定正文版本。

## SYS-DEC-015 — Single-chapter production is sequenced by an orchestrator

- **领域：** DESIGN
- **状态：** CONFIRMED
- **历史引用：** 迁自设计层 DEC-006（单章生产由编排器串接）。
- **决策：** collab 负责路由、制品传递、脚本调用、暂停和恢复；writer、reviewer、专项判据和机械脚本各有独立职责。
- **依据：** `system/skills/novel-chapter-collab/SKILL.md`。
- **后果：** 编排器不复制专业判据，不跳过前置阶段。

## OPEN DECISIONS（设计层）

- **OPEN（原 UD-01）：** 作品级规划、分章大纲、单章规划的最终技能边界/命名 — 层级已确认；拆分顺序和兼容方案未定。
- **OPEN（原 UD-02）：** 第一目标平台、平台接口和授权流程 — 番茄、起点为目标示例；平台能力尚未考古。
- **OPEN（原 UD-03）：** 全稿装配、出版包和发布后更新的数据模型 — 平台能力调查后再设计。
- **OPEN（原 UD-04）：** 多题材规划包的完成标准 — spine 较完整，言情/奇幻/文学仍未验证。
- **OPEN（原 UD-05）：** 不同客户端正式加载、调用和更新技能的方式 — 仓库真源、安装副本和运行时必须区分。
- **OPEN：** Development stage count, order, deliverables, and exit criteria.
- **OPEN：** Detailed authorization policy for external actions under SYS-DEC-004.

## 决策维护

作者确认一项实质系统级选择时新增一条编号决策，并标注 **DESIGN** 或 **ENGINEERING**。不静默改写历史；被取代的决策标 SUPERSEDED 并链接替代项。设计层历史 `DEC-00x` 编号保留为历史引用、不复用。模块专属决策仍留在模块决策记录中。