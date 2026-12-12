---
name: novel-chapter-collab
description: 小说单章生产编排器。负责在规划、写作、独立审查、机械验收和入库之间路由，传递版本化制品并控制状态机；不亲自写正文、不亲自作文学判决、不复制专项技能判据。触发：写下一章、章节协作、章节生产闭环、/novel-chapter-collab。
---

# Novel Chapter Collab — 单章生产编排器

## 0. 定位

本技能是**流程编排器**，不是写作技能，也不是审查技能。只负责：阶段路由、调用顺序、制品传递、交接校验、确定性脚本调用、异常暂停和结果回报。

| 能力 | 唯一规则源 / 执行技能 |
|---|---|
| 卷级规划、逐章分配、节奏、伏笔与结构任务 | `novel-spine-architect` |
| 单章正文创作与获准修订 | `novel-chapter-writer` |
| 正文内容审查与验收记录 | `novel-chapter-review` |
| 对话判据与八项对话验收 | `novel-dialogue`（由章节审查调用） |
| 通用验收判据 | `general-acceptance-ten-questions`（由章节审查调用） |
| 提取、哈希、机械校验、状态迁移、commit 绑定 | 本技能调用的脚本；脚本是执行真源 |

**禁止复制规则**：本技能只写调用条件和交接契约。专业判据正文只存在于对应技能；项目专属值只存在于项目文件（如 `<书>/验收变量.md`、`pipeline_config.json`）。

## 1. 任务路由

- 卷纲、章节大纲、人物关系结构、节奏带、伏笔反转分布、章节卡设计：调用 `novel-spine-architect`。结构级方向未获作者拍板时，只讨论，不改项目文件。
- 单章首次创作：规划输入就绪后调用 `novel-chapter-writer`。
- 正文已交付、需要审查：调用 `novel-chapter-review`。
- F 级修订：将审查记录中明确的 F 级问题和修订边界交给 `novel-chapter-writer`；写手交完整修订版，再从正文提取开始重新验收。
- 普通质量反馈：记录到下一张章节卡，不打回当前稿。
- 独立的对话质量问题：可直接调用 `novel-dialogue`；章节验收时由 `novel-chapter-review` 强制调用。
- 独立通用审稿：可直接调用 `general-acceptance-ten-questions`；章节闭环中由 `novel-chapter-review` 按现行模式调用。

不得因某个阶段失败而跳过前置阶段或让一个技能越权接管另一阶段。

### 1.1 涌现评估语义路由

跨技能涌现判定以 `system/creative-emergence-evaluation-protocol.md` 为共同语义真源；编排器不得自行评定文学价值，也不得只把脚本接受的 verdict 当作充分判据。

- 审查席识别正文新事实、规划偏离与证据，给出 ACCEPT / REJECT / HOLD 初步建议；不自行完成上层规划回写。
- 对应层级规划技能按协议执行六维评估、A/B/C 反事实比较和硬性阻断检查，并在职责范围内作最终规划判定。
- ACCEPT：由对应规划技能发布新规划版本，并按事实依赖定向传播 STALE；不得将 ACCEPT 直接等同于章节 PASS 或 committed。
- REJECT：由编排器将带正文定位、证据、修复目标和范围的修订令交给写手，随后重新提取与审查。
- HOLD：登记候选事实和缺失证据，只隔离明确依赖该候选事实的任务；无关任务继续。
- 只有拟修改明确有效的作者硬约束，且需作者授权时，才升级作者；不得把常规规划选择变成逐项审批。

编排器负责路由、制品版本和状态传播；`planning_state.json` 的事实依赖闸由对应脚本执行。任何脚本通过都不能替代协议规定的语义判定。

## 2. 单章标准流程

```text
规划席产出章节卡与项目资料引用
  → 卡面机械校验
  → 派工 / CLAIM
  → novel-chapter-writer：只交正文全文
  → 来源提取与 blob 绑定
  → novel-chapter-review：内容审查与证据记录（emergences 仅为候选线索）
       ├─ F 级硬伤 → writer 定点修订 → 重新提取、重新审查
       └─ 无 F 级硬伤 → 规划席读完整正文、冻结卡、审稿记录及涌现评估结果，填写逐章状态变化记录
  → 验收席对照正文双向核对记录并签署核对状态
  → chapter_pipeline.sh check <NN>
  → 判词签认 / REVIEW_REQUIRED 处理
  → chapter_pipeline.sh committed <NN>
  → 核实真实 commit 与正文 blob 绑定
  → 回报完成
```

状态机真实状态与参数以 `scripts/chapter_pipeline.sh` 当前实现为准；不得仅凭本技能文字推断状态或伪造 PASS。P0 闸由 `acceptance_check.py` 执行，失败、证据缺失或 checker 基线不可信时按脚本返回状态停止。

### 2.1 卡先行：卡片必须先完备再写作（2026-11-18 实测教训）

**顺序**：建卡 → 独立完整性检查 → **冻结卡片 SHA** → writer 按卡写 → reviewer 按卡验收。
卡若需补，**停本轮、改卡、重新冻结**，不边写边补。

**为什么**：若先写正文、再让 reviewer 找卡漏了什么，reviewer 会退化成「需求发现器」——
每补一轮就发现更细的新漏项，永不收敛。实测两轮各找出 4 项与 2 项新漏项，第三轮仍在冒。

**冻结的含义**：
- 卡片 SHA-256 记入冻结记录，writer / reviewer 均以此为准
- reviewer **只按冻结卡验收，不得自行扩大范围**
- 正文**超出卡内容**是允许的（自由区），**不算漏项**；只有「卡声明了但正文没写」才算缺
- 卡片若因夹具元数据等技术原因必须重冻，须留 `refreeze_history`，不得声称「冻结后一字未动」

**建卡时须自查的典型缺口**（都在这轮真实踩到过）：
- 量化基线不完整（只给差额，未给采样时刻、比较窗口、允许误差）
- 量化口径互相矛盾（说某值异常，但该值落在自己给定的正常区间内）
- 卡片红线与承重事实冲突（要求写某个词，而该词在禁词表里）
- 章末状态不可验收（「多一行」未定字段）
- 人物代价空缺（只写机构后果，未写主角个人承担什么）

## 3. 交接契约

每次跨技能交接必须明确：`project`（仓库与作品目录）、`chapter`（章号）、`task_type`（规划 / 初稿 / 修订 / 审查）、`source_ref`（输入文件路径及 Git ref / blob SHA）、`inputs`（本阶段允许读取的资料清单）、`constraints`（章节卡红线、作者裁定、修订范围）、`expected_output`（唯一交付物）、`upstream_version`（正文或审查记录版本）。

来源不明、引用文件未同步、blob 不一致、章节号不一致时停止交接，先修复来源链。

### 写作交接

调用 `novel-chapter-writer` 时，只传本章章节卡、卡面列明的在场人物卡、卡指定世界观 / 设定读单、已写前章正文及章末状态快照、必要的作品层写作总则与项目变量。若为修订，附审查记录中已授权的 F 级定点修改令。

写手工作集不包含原始大纲。若卡片缺少完成任务所必需的信息，返回规划席补卡，不让写手自行补设定或重做规划。

### 审查交接

调用 `novel-chapter-review` 时，传当前提取正文、来源评论 ID / blob、章节卡、必要人物与设定资料、前章及状态快照、上版未关闭问题。审查必须针对当前正文版本，不能沿用旧版审查记录。

## 4. 权限与质量纪律

- 唯一正文作者是写手席；审查席不得起草、补写、润色或直接修改正文。
- 审查技能只提交证据、问题等级、判词建议和修订要求；不代替脚本推进 P0 状态机。
- 写手交付物始终只有**正文全文**。六列对照表、人物核对、对话任务单、动机一行、交稿自查等旧附件均不恢复为写手交付要求。
- 质量反馈只进入后续规划；只有明确认定的 F 级问题才进入当前稿修订。修订令必须包含正文位置、问题性质、修复目标和范围边界。
- 规划、写作、审查不得由同一席位对同一版本自我替代独立判词；独立性不足时如实标注，不伪造独立验收。

### 4.1 审查记录持久化与派工闸（P1 #45）

**审查记录是派工的必要机器条件，不是事后留痕。**

- 审稿席必须在其 GitHub 审查评论中输出 `` ```review-record `` JSON 块；collab 随后调用
  `scripts/record_review.py --comment-id <review-comment-id> --repo <repo> --ticket <chapter-issue>
  --config <pipeline_config.json> --output <project-ledger>/review_records/<artifact_id>.json`。
- `record_review.py` **只提取** reviewer 原始 JSON，并从 GitHub 评论元数据**注入来源身份**
  （`source_comment_id` / `source_ref` / `source_actor`）；不得改写 reviewer / verdict / hash。
  记录写入失败即停止，不得继续调用 `chapter_pipeline.sh check`。
- 记录 schema、verdict 取值、hash 与版本绑定以 `novel-chapter-review` §5.1 为准。
  collab / planner / writer 不得伪造或沿用旧 PASS。

**双时点**：
- `dispatch_preflight`：首次 `start` 必须有，正文不存在时记录 `body_state=absent`、
  `body_sha256=null`，**只授权进入写作派工**，不代表正文审查通过；正文已存在时还须绑定正文 SHA。
- `manuscript_review`：正文交付后必须执行完整审查（含 §2.5 双向语义覆盖核对），
  必须绑定当前 artifact / chapter / plan_version。

**闸门位置与失败语义**：
- `chapter_pipeline.sh start <NN>` 在**任何事件写入之前**执行
  `check_review_record.py --scope dispatch_preflight`。
- `start <NN>` 在同一段内、同样先于任何事件写入，另有两道只读核对（2026-12-10 接入）：
  `prefill_card_constants.py <卡> --config <pipeline_config.json> --check` 核对卡面「全书常驻」行
  是否与配置一致；`check_emergence_registry.py --registry <项目 ledger>/emergence_registry.json
  --project-root <项目根>` 核对涌现登记索引的结构、引用与版本绑定。两道核对都不写卡、不写索引；
  任一道不过即拒绝派工。卡面该行须由规划席出卡后用 `prefill_card_constants.py`（不带 `--check`）生成，
  且必须先于审查记录：该脚本写卡会改变卡面 SHA。
- `check <NN>` 在 `acceptance_check.py` **之前**执行 `--scope manuscript_review`。
- `check <NN>` 在审查记录通过之后、`acceptance_check.py` 之前，先运行 `sync_emergence_registry.py`
  把审查记录 `emergences` 里的每一项登记为项目涌现索引的候选条目，再运行 `check_emergence_registry.py`
  核对索引（2026-12-10 接入）。登记失败或索引不一致时不写验收事件。审查记录缺 `emergences` 字段即判为未通过，
  所以正文审查发现的每一项涌现都会进入索引。
- 缺记录、`REVIEW_BLOCKED`、非法 reviewer、plan_version / artifact / card / body hash 不匹配，
  以及卡面常量行与配置不一致、涌现登记索引缺失或不一致、审查记录列出的涌现未能登记，
  **一律 fail-closed**；拒绝路径不得新增 events 或 ledger 条目。
- 拒绝发生在更早阶段（如「章已在台账」）时，不代表闸门本身通过——报告里须写明实际落点。

**规划台账配套闸**：
- `scripts/check_planning_dependencies.py`：事实依赖、HOLD 隔离与 STALE 派工闸。
- `scripts/refresh_planning_artifact.py`：规划席重规划后必须提供 `--review-record`，
  含 artifact_id、reviewer、source_ref、当前 plan_version、`verdict=REPLAN_PASS`、
  review_record_ref，以及待复核卡片当前内容的 `card_sha256`；
  缺失、旧版本、hash 不符或无新复核记录一律拒绝恢复。
- 决策 JSON 格式以 `system/templates/planning-decision.example.json` 为准；
  新增证据须先登记到 `planning_state.evidence_registry` 再引用 `evidence_id`。

### 4.2 人物状态变化记录（T116）

- 每章记录固定为 `<project>/ledger/state_changes/chapter-<NN>.md`，章号宽度遵循项目 `pipeline_config.json`。
- 正文审查通过后由规划席填写；验收席在最终验收前对照正文双向核对。写手不填写、不新增交付物。
- `chapter_pipeline.sh check <NN>` 在验收之前检查本章记录；`start <NN>`（NN>1）在规划依赖检查之后、任何事件写入之前检查上一章记录。缺失、正文／冻结卡版本失配、涌现处置未闭环、争议条目进入规划裁定或核对未完成均拒绝。
- 验收席是 `outline/state-snapshot.json` 的唯一写入者，只并入已核实变化，并记录来源记录路径、章号、正文 SHA-256、记录版本和条目 ID；重复执行不得重复追加。规划席不得直接写状态快照表。**写入只走 `system/review/update_state_snapshot.py`**（先跑 `check_state_change_record.py` 全参数，fail-closed、原子替换、幂等键冲突拒绝；契约 `system/contracts/state-snapshot.schema.json`）；手工编辑不是受支持路径。

## 5. 传输与 GitHub

本技能只编排业务阶段。投递、CLAIM、DONE、探针、监听等传输协议继续由仓库现有传输工具与 `dev-collab` / `chatgpt-web-composer-inject` 负责；不得把页面口头确认当作 GitHub 回执。

写手交付以 GitHub issue 评论为来源；通过 `check_chapter_source.py --card` 逐字提取，写入本地正文并登记 sidecar。不得手工复制、改写或润色提取结果。正文变更后旧审查、旧签字和旧 commit 绑定全部失效，按状态机重跑。

脚本路径以技能目录下 `scripts/` 为准；项目根目录由 `GPT_NOVEL_ROOT` 或脚本参数指定。项目配置不得硬编码到通用技能。

## 6. 暂停与异常

遇到以下情况必须暂停，不得猜测或绕过：作者尚未拍板的结构级方向变更；章节卡、人物卡、资料指针缺失或互相冲突；写手来源评论不存在、章节号不匹配或正文提取失败；正文 blob / HEAD / sidecar / 验收绑定不一致；审查结论为 F 级尚未完成修订复验；机械闸返回 BLOCKED 或 REVIEW_REQUIRED；最新验收记录、checker SHA 或 commit 绑定无法确认。

普通 WARN、定位器候选和自由参考反馈不得擅自升级为阻断项；按各技能原判据处理。

## 7. 脚本入口

- `scripts/chapter_pipeline.sh`：章节生命周期状态机（start / resume / check / committed 等子命令；具体参数以脚本 `--help` 和当前实现为准）。
- `scripts/check_chapter_source.py`：来源评论提取、正文一致性核验；现行裸正文走 `--card`。
- `scripts/check_dispatch.py`：章节卡结构与占位符校验；带 `--config <pipeline_config.json>` 时同时核对红线段「全书常驻」行与配置是否一致（不带则不核对这一项，`chapter_pipeline.sh start` 仍会核对）。
- `scripts/acceptance_check.py`：P0 验收闸；不得绕过。
- 其他定位器 / 统计器：仅按审查技能和项目配置调用；定位器候选不是语义判决。

## 8. 历史迁移

拆分前 458 行版本保存在 Git 历史：提交 `783a201`（路径 `skills/novel-chapter-collab/SKILL.md`，blob `e8fc75c9e6`）；需追溯时用 `git show 783a201:skills/novel-chapter-collab/SKILL.md` 恢复（2026-12-02 LEAD 裁定：删除 `docs/skill-migrations/` 重复归档件，引用改写为本恢复指令）。历史件仅供追溯，不是现行指令源；与现行技能或作者裁定冲突时，以现行技能和项目作者裁定为准。
