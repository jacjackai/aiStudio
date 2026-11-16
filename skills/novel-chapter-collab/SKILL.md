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

## 2. 单章标准流程

```text
规划席产出章节卡与项目资料引用
  → 卡面机械校验
  → 派工 / CLAIM
  → novel-chapter-writer：只交正文全文
  → 来源提取与 blob 绑定
  → novel-chapter-review：内容审查与证据记录
       ├─ F 级硬伤 → writer 定点修订 → 重新提取、重新审查
       └─ 无 F 级硬伤 → 进入机械验收闸
  → chapter_pipeline.sh check <NN>
  → 判词签认 / REVIEW_REQUIRED 处理
  → chapter_pipeline.sh committed <NN>
  → 核实真实 commit 与正文 blob 绑定
  → 回报完成
```

状态机真实状态与参数以 `scripts/chapter_pipeline.sh` 当前实现为准；不得仅凭本技能文字推断状态或伪造 PASS。P0 闸由 `acceptance_check.py` 执行，失败、证据缺失或 checker 基线不可信时按脚本返回状态停止。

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
- `scripts/check_dispatch.py`：章节卡结构与占位符校验。
- `scripts/acceptance_check.py`：P0 验收闸；不得绕过。
- 其他定位器 / 统计器：仅按审查技能和项目配置调用；定位器候选不是语义判决。

## 8. 历史迁移

拆分前 458 行版本完整归档于 `docs/skill-migrations/novel-chapter-collab-pre-split-783a201.md`。归档仅供追溯，不是现行指令源；与现行技能或作者裁定冲突时，以现行技能和项目作者裁定为准。
