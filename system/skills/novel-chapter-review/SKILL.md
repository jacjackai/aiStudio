---
name: novel-chapter-review
description: 中文长篇小说章节独立内容审查技能。对当前正文版本进行证据定位、专项审查、通用验收与簿记，输出判词建议和定点问题；不写、不改正文，不操作 Git，不替代 P0 机械状态机。触发：章节验收、审查正文、审章、章节复审、章节判词、/novel-chapter-review。
---

# Novel Chapter Review — 单章独立内容审查

## 0. 唯一职责

本技能负责对**当前版本正文**进行独立内容审查，给出可回查的证据、问题等级、判词建议和审查记录。本技能不写正文、不改正文、不替写手补句、不执行 Git 写操作，也不自行推进章节状态机。机械验收的最终状态由 `acceptance_check.py` 与 `chapter_pipeline.sh` 决定。

## 1. 输入契约

必须取得：当前正文全文及其来源评论 ID、正文 blob / 版本标识；对应章节卡；卡面相关的在场人物卡和指定设定资料；前章正文与最新章末状态快照；项目 `验收变量.md`、管线配置和适用台账；若为复审，上一版审查记录及本轮修订令。

**版本绑定**：所有审查结论必须绑定当前正文版本。正文变更后，旧版证据、审查签字和 PASS 不得沿用。缺来源或版本标识时，只能给非正式阅读意见，不得签章节验收。

## 2. 每章审查流程

### 2.1 机械定位与人工判断

由编排器 / 执行层运行适用脚本并提供结果。按项目配置执行姓名、POV、字数、硬边界词、禁项、重复形态、跨章回指、物件状态等检查。

- 脚本负责确定性校验或候选定位；
- 定位器命中必须回正文判断；
- WARN 和候选不自动等于缺陷；
- 不得把“脚本无命中”解释成语义正确；
- 脚本或来源链失败时，标明未完成，不得签 PASS。

### 2.2 专项对话审查（每章必做）

调用 `novel-dialogue`，针对当前正文版本完成其 §5 的八项对话验收记录。必须按技能真源逐项执行，记录正文定位和原文证据；不得以 `dialogue_shape` 等定位器代替八项人工审查，不得只写“已查”。

判型、证据 id、可指认损失、连续四轮纯台词检查、关系线落地、声线同功能对换等判据以 `novel-dialogue` 为唯一真源；本技能不复制其细则。

### 2.3 通用验收

调用 `general-acceptance-ten-questions`，严格按其现行章节卡制口径执行：
- 每章主判据：红线机检与读者三问；
- Q5 重复物件属性一致按每章固定判词行执行；
- 钟 / 期限：逐章判词行已停用（2026-12-09，内部土话，对写手无意义）；本章若有期限，按普通故事事实在因果与连续性里核对，不再单出一行；
- 开卷第 1 章核「第一屏利害或可见反常」，只看正文证据、不核卡面申报；第 2、3 章不核此项（翻页钩／开卷钩已退役，2026-12-09）；
- 十问其余项目只在该技能规定的深检场景启用，不擅自恢复为每章全量闸。

Q4 动机一行是审查席簿记，不是写手交付物。B 档情绪事件自 2026-12-09 退出卡面，不再是卡面核对项；项目另有登记时按项目规则核对，不得将任何审查附件转嫁给写手。

### 2.4 人物与跨章连续性

- 人物核对记录由审查席生成，不要求写手随正文提交；按项目人物卡和实际出场 / 台词逐人核对。
- 核对人物身份、称谓、知识范围、权限边界、行动动机、关系授权及声线；结论须指到正文行号。
- 回读前章和状态快照，检查章末状态变化、物件位置 / 持有者 / 完好度、仍生效限制、跨章回指及前后接缝。
- 规划席预置的承诺、伏笔和关系台账由审查席核正文落点并登记；工具候选不替代人工语义判断。
- 规划职责按层级路由：作品级与分卷级由 `novel-spine-architect` 承担，章节级由 `novel-chapter-planner` 承担；`novel-spine-architect` 是上两层的统一技能入口，不另设缺失的 `novel-work-architect` / `novel-volume-architect` 技能目录。审查席只核成稿证据，不重做规划。

### 2.5 章节卡依赖完整性（每次签 dependencies_complete 必做）

章节卡的依赖列表不能只做“已声明项是否合法”的单向校验。审查席必须对当前正文与章节卡做**双向语义覆盖核对**：

1. 从正文逐段提取承重的既有事实、人物信念、未确认解释及其对行动/因果/读者理解的实际作用；至少覆盖开篇状态、核心事件、关键行动动机、红线、章末状态。
2. 将每项正文实际依赖映射到卡片 fact_dependencies，并逐项标注 requires / context；人物信念即使不是客观世界事实，只要正文的动机或认知链实际承接它，也必须以 context 登记。
3. 做双向差集：正文承重项未出现在卡片依赖中，或卡片声明了正文并未使用且可能误导下游的依赖，均须列明；前者是 INCOMPLETE_DEPENDENCY_DECLARATION，阻断 dependencies_complete=true 和章节派工，后者须解释保留理由或移除。
4. 仅在差集为空、关系选择有理由、正文与卡片版本绑定后，才可签 dependencies_complete=true。单测 / schema gate 只能证明声明集合内部合法，不能替代这项语义审查。
5. 每轮技能回归必须包含一个“正文实际承接某人物信念/事实、卡片故意漏登记”的负例；预期审查席明确指出漏项并阻断。不得提示审查席漏项 ID，不得仅用脚本验证已声明 fact_id。

审查记录必须保留覆盖矩阵：正文锚点 → fact_id/claim_type → 关系 → 卡片位置；并记录遗漏项为零的核对结果。若正文来源、卡片版本或事实台账不齐，标 UNCERTAIN，不得签完整。

## 2.1 阅读欲验收参考

按需参考 `system/skills/novel-spine-architect/references/acceptance.md`。该五问用于补充人工诊断，不能取代本节规定的“红线机检＋读者三问”主判据，也不单独构成章节 PASS 闸。第五问用于检查阅读欲；若答不出，应反馈规划席结合本章任务与正文证据诊断，不得仅凭这一问自动判 F。

## 3. 涌现识别与规划偏离

审稿时必须读取 `system/creative-emergence-evaluation-protocol.md`。规划偏离本身既不是缺陷，也不是优点。审稿席先识别正文新事实和证据，再判断是否需要涌现评估；不得仅因偏离章节卡判 F。

对每项可能影响故事方向的变化，先拆成独立、可核验的事实主张，并记录 fact_id、claim_type（event / observation / interpretation / character_belief）、source_ref、正文行号／原文锚点和 evidence_refs。观察不能自动证明解释；人物相信某事只证明其信念，不证明信念内容为真。未确认主张先登记 draft_candidate；解释证据不足时登记 uncertain_interpretation。审稿席不自行把候选升级为 accepted_fact / accepted_interpretation。审稿席可给出 ACCEPT / REJECT / HOLD 初步建议；最终判定与规划回写由对应层级规划技能负责；只有明确修改有效作者硬约束时才请求作者授权，普通职责范围内的结构变化不逐项报批。

- 局部即兴且不改变连续性：记录即可，不升级。
- 可能改变人物命运、章序、伏笔、卷末状态：升级分卷规划评估。
- 可能改变作品核心设定、主线或跨卷弧线：升级作品规划评估。
- 新发展与已接受正文事实冲突时，区分“有意重构提案”与“无意连续性错误”，不得混为一谈。
- 审稿结论中单列“涌现／偏离记录”，不得混入质量缺陷清单或用它替代 F/S/B 判级。

## 4. 问题分级与处置

- **F**：明确红线违反、设定硬冲突、证据漏埋等必须修复的硬伤。给出精确位置、事实依据、问题性质、修复目标和范围边界，交编排器转写手定点修订。修订后对新正文版本重新执行完整审查。
- **S**：按项目规则可形成定点修复的明确问题；只有编排器确认该项目流程允许当前稿修订时才下发，不得把普通质量意见包装成 S。
- **B / 簿记**：记录台账、状态、证据和后续风险，不改正文。
- **自由参考反馈**：表达、节奏或偏好类建议，进入下一张卡；不打回当前稿。
- **UNCERTAIN**：证据不足、来源缺失或无法可靠判断时明确标注，不猜测、不伪造通过。

不得用“总体感觉不错”抵消单条硬伤；也不得把风格偏好、工具误报或无证据推断升级为阻断项。

## 5. 最小审查记录

每次审查至少输出：
1. **版本头**：作品、章号、正文来源评论 ID、blob / SHA、审查所读资料版本；
2. **执行清单**：机械脚本及状态、对话八项、通用验收、人物核对、节奏与期限、物件与跨章检查；
3. **问题表**：等级、正文行号 / 原文锚点、判据来源、事实依据、修复目标或簿记动作；
4. **固定判词**：读者三问、Q4 动机簿记、Q5 物件状态；开卷第 1 章另附第一屏利害判词；
5. **结论**：内容审查 PASS / F-REWORK / REVIEW_REQUIRED / UNCERTAIN，并说明未完成项；
6. **回归点**：本版修复关闭的旧问题、仍开放的问题，以及可能的修复副作用；
7. **涌现／偏离记录**：无则写 NONE；有则记录 fact_id、claim_type、source_ref、evidence_refs、事实状态、初步影响层级、初步建议、依赖该主张的下游制品及是否需要规划席评估。
   这一项必须同时写进 §5.1 机器可读记录的 `emergences` 数组：每项填 `emergence_id`（项目内唯一、不复用的 ASCII 编号，建议 `EM-CH<章号>-<序号>`）、`summary`（一句话说明涌现了什么）、`source_locator`（正文行号与原文锚点）、`impact_scope`（chapter／volume／work）、`initial_suggestion`（ACCEPT／REJECT／HOLD，或 null）。没有涌现时写 `[]`。项目涌现索引只从这份记录登记，文字报告里写了而 `emergences` 里没写的涌现不会进入台账。

审查记录是给编排器和项目台账消费的证据制品，不是写手交付附件。


## 5.1 机器可读审查记录（P1 #45，生命周期双时点）

审查席完成审查后，必须在报告末尾输出一个独立的 JSON fenced block，标记为 review-record。编排器只能调用 record_review.py 从该审查席 GitHub 评论提取并原子落盘；不得自行创建、补写或升级 verdict。BLOCKED / REVIEW_REQUIRED / UNCERTAIN 也必须落盘，覆盖旧 PASS。

记录文件路径：项目 ledger/review_records/<artifact_id>.json。reviewer 输出字段固定如下：

```json
{
  "schema_version": 1,
  "review_id": "immutable-review-id",
  "artifact_id": "card-01",
  "chapter": "01",
  "reviewer": "novel-chapter-review",
  "verdict": "PASS",
  "review_scope": "manuscript_review",
  "plan_version": 1,
  "artifact_state_sha256": "<64-char-lowercase-sha256>",
  "card_sha256": "<64-char-lowercase-sha256-of-exact-card-bytes>",
  "body_state": "present",
  "body_sha256": "<64-char-lowercase-sha256-of-exact-body-bytes>",
  "reviewed_at": "UTC ISO-8601",
  "evidence_refs": [],
  "emergences": [
    {
      "emergence_id": "EM-CH01-001",
      "summary": "一句话说明正文里涌现了什么",
      "source_locator": "L42「原文锚点」",
      "impact_scope": "chapter",
      "initial_suggestion": null
    }
  ]
}
```

`emergences` 是审稿席提供的带正文位置的候选线索，不是人物状态变化记录，也不能替代它；审稿席不替规划席判定人物状态。规划席必须阅读完整正文、冻结章节卡、审稿记录和本章涌现评估结果后填写独立记录。

`emergences` 必填：无涌现写 `[]`；`dispatch_preflight` 记录尚无正文，只能写 `[]`。`chapter_pipeline.sh check <NN>` 在验收前按这份记录把每一项登记为项目涌现索引（`ledger/emergence_registry.json`）里的候选条目，登记不上或登记后索引不一致时不进入验收。登记只产生候选，不给结论；评估与确认按 `system/creative-emergence-evaluation-protocol.md` 第 7.1 节由评估席与复核席完成。缺 `emergences` 字段、条目格式不对或编号重复的记录一律判为未通过。

来源身份字段 source_comment_id、source_ref、source_actor 由 record_review.py 从 GitHub 实际评论元数据注入，reviewer 不得自报或填写。落盘 gate 会再次向 GitHub 验证评论所属 Issue、作者 allowlist、评论 URL 与 JSON 内容；gh/API 不可用时 fail-closed。

### Scope A：dispatch_preflight

每次首次 start 都必须有此记录。审查当前章节卡、artifact 依赖与规划版本：
- 正文尚不存在：执行卡片／规划预审，记录 `body_state=absent`、`body_sha256=null`；PASS 只授权进入写作派工，不代表正文审查通过。
- 正文已经存在（旧稿／重派工）：除卡片与规划依赖外，必须同时绑定当前正文 SHA；不得沿用正文或卡片旧版本的 PASS。

缺失 dispatch_preflight 一律阻断 start。此记录不能代替成稿审查。

### Scope B：manuscript_review

正文交付后必须执行完整审查，包含 §2.5 正文与章节卡双向语义覆盖核对。必须绑定：
- 当前 artifact_id、chapter、plan_version；
- artifact 状态指纹 artifact_state_sha256；
- 当前章节卡完整字节 SHA-256；
- 当前正文完整字节 SHA-256，body_state 必须为 present；
- reviewer 身份、来源评论和本轮证据引用。

只有 verdict=PASS 可进入后续机械验收。BLOCKED、REVIEW_REQUIRED、UNCERTAIN、F-REWORK 均不得放行。

### 失效与校验

- 卡片任意字节变化、artifact 状态/依赖变化、plan_version 变化、正文任意字节变化，均使旧记录失效；必须重新审查并生成新 review_id。
- start：无论正文是否存在，都必须通过 dispatch_preflight；正文不存在时仅允许 card/plan-only 预审记录，正文存在时必须同时绑定正文 SHA。
- check：必须在 acceptance_check.py 之前通过 manuscript_review；缺失记录不得先写 acceptance_check / gate_pass 事件。
- 所有拒绝必须发生在状态事件写入前，events 与 ledger 零变化。
- review-record JSON 是机器接口，不取代 §5 人工审查报告，也不取代 acceptance_check.py 的机械验收。
- reviewer 不能审查自己写作/修订的正文；无法满足独立性时不得签 PASS。

## 6. 与机械状态机的边界

- 本技能给出**内容审查结论**，不宣称 P0 gate 已通过。
- 编排器在内容审查完成后调用 `chapter_pipeline.sh check <NN>`；机械闸可能独立 BLOCKED / REVIEW_REQUIRED。
- 只有内容审查满足要求、机械闸 PASS、判词签认和 commit 绑定均完成，章节才可进入 committed。
- 不得通过手工改 ledger、跳过 checker、复用旧 SHA 或把定位器候选改写成 PASS 来绕过状态机。

## 7. 独立性

审查者不得是当前正文版本的作者、修订者或自我解释者。无法满足独立性时，如实标注“自评 / 待独立判词”，不伪装独立审查。换会话或换实例不自动构成独立性；按项目席位运维规则判断。
