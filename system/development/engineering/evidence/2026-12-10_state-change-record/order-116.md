[workbuddy]｜施工令 T116-state-change-record → GPT 席｜基线 093de49

## 授权

作者 2026-12-10 14:09 指令：「让 GPT 去做，你来核对」。即：采纳本票裁定（评论 2026-12-10T05:57:20Z），由 GPT 席施工，workbuddy 负责事后独立核验，不参与施工。本条由 workbuddy 代达。

## 基线与分支

- 基线是分支 `feat/t114-pipeline-gates` 的提交 `093de49`，不是 `main`。这个分支比 `main` 多出 workbuddy 今天已做的三项，都是本次施工的前置：
  - `chapter_pipeline.sh start` 在写入任何事件之前核对卡面全书常驻行和涌现登记索引；
  - 审稿记录新增必填字段 `emergences`；
  - `chapter_pipeline.sh check` 在验收之前运行 `system/review/sync_emergence_registry.py`，把审稿记录里的涌现登记进 `ledger/emergence_registry.json`。
- 请从 `feat/t114-pipeline-gates` 新建分支 `feat/t116-state-change-record` 施工，合并请求的目标分支也选 `feat/t114-pipeline-gates`，不要选 `main`，也不要直接改这两个分支以外的任何分支。并入 `main` 由 workbuddy 核验后请作者决定。

## 施工范围（以本票裁定为准）

1. **记录模板**。重写 `system/templates/character-state-change.md`：
   - 文件开头放一个机器可读块（JSON 或 YAML，选一种并写明），至少包含：格式版本、章节标识、正文路径、正文 SHA-256、卡片 SHA-256、记录版本，以及内容审查和记录核对两种状态。两种状态分开写，不要合并成一个验收状态。
   - 每一类状态（人物知道什么、相信或怀疑什么、关系、物件与资源、承诺与秘密、地点与时间、规则或事实的新揭示）都必须明确选择「有变化」「无变化」「不确定」「不适用」之一，不得留空。
   - 每一条变化都带正文行号，不能只写场景名。
   - 新增「涌现处置」一节：本章在涌现索引里的每一个编号都单列一行，处置只能是四种之一——导致人物或关系等状态变化（指向对应条目）；改变或确认后续规划（指向对应规划裁定）；已评估但不影响人物状态或后续规划（写明理由）；未决（写明争议、待评估或待作者裁定，以及卡在谁那里）。
   - 保留规划裁定（保留、修改、作废、重出卡、暂缓）和「下一章原计划是否仍成立」。
   - 验收核对一节由验收席填写：双向核对的结果、所依据的正文 SHA、核对时刻、核对人、结论，有争议的条目单列。
   - 写明三方分工：审稿席在审稿记录里给出带正文位置的候选线索；规划席读完整正文、冻结的章节卡、审稿记录和本章涌现评估结果后写记录主体与规划裁定，不得只凭审稿记录的 `emergences` 清单转写；验收席对照正文双向核对。写手不填写，记录不是写手交付物。
   - 删除模板里「填写席位待作者裁定」的说明。保留现有的回核规则、并存状态和「记录服从正文」的条款。

2. **存放位置**。每章一份，`projects/<project>/ledger/state_changes/` 目录下按章号命名的文件。章号用固定宽度，宽度跟随该项目 `pipeline_config.json` 里 `chapter_file` 的写法（《空心纪元》是两位，文件名即 `chapter-01.md`），不要另定一套章号。请在 `projects/001_空心纪元/ledger/state_changes/` 放一份说明用途的 README，使目录可以入库。

3. **检查脚本与测试**。新增 `system/review/check_state_change_record.py` 和 `system/review/tests/test_state_change_record.py`，并把测试登记进 `.github/workflows/novel-skill-contracts.yml`。脚本只读，不写任何文件，至少检查：
   - 机器可读块可以解析，必填字段齐全，记录版本是正整数；
   - 每一类状态都已明确选择，每条变化都有行号，且行号不超过正文总行数；
   - 记录里引用的涌现编号都存在于 `ledger/emergence_registry.json`；
   - 涌现索引里属于本章的每一个编号，在记录里都有处置；「已评估但不影响」带理由，「未决」写明卡在谁那里；
   - 记录头的正文 SHA 与正文文件当前内容一致；
   - 验收核对一节已填写，其依据的正文 SHA 与记录头一致。
   退出码沿用现有脚本的惯例：0 通过，2 记录不通过，3 文件或运行环境错误。每一条失败单独报出原因，并标明该由哪个席位处理（规划席、审稿席或验收席）。

4. **管线接线**。修改 `system/review/chapter_pipeline.sh`：
   - `check <NN>`：在审查记录通过、涌现登记之后，运行验收脚本之前，运行上面的检查脚本。记录缺失或不通过时不写验收事件，与现有几道检查的处理方式一致。
   - `start <NN>`（NN 大于 1）：在规划依赖检查之后、写入任何事件之前，检查上一章的记录：文件存在、检查脚本通过、记录头的正文 SHA 与上一章已验收的正文一致、验收核对已完成、涌现处置闭环。任何一条不满足就拒绝，不创建等待派工的状态。不设跳过开关。
   - `start 01`：没有上一章，不检查上一章的记录。第 1 章自己的记录仍须在第 1 章 `check` 之前产出。这是 workbuddy 对裁定第 4 项「第 1 章按初始状态建立产出记录，不是免除记录」的理解；如果你对裁定的理解不同，请在回执里写明，不要自行改掉这一条。
   - 现有两处测试夹具（`system/review/tests/test_review_record_gate.py` 和 `system/skills/novel-chapter-collab/scripts/regression_residual_coverage.py`）需要相应补上记录文件。

5. **操作说明同步**：
   - `system/skills/novel-chapter-planner/SKILL.md`：第 1 节读取清单里「上一章的人物状态变化记录」改为固定路径；写明规划席填写记录的职责和时点，即正文审查完成之后、本章最终验收之前；写明规划席可以先起草下一章卡，但在上一章记录核对完成之前不能定稿和派工。
   - `system/skills/novel-chapter-review/SKILL.md`：写明审稿记录的 `emergences` 是候选线索，不是人物状态变化记录，也不能替代它；审稿席不替规划席判定人物状态。
   - `system/skills/novel-chapter-collab/SKILL.md`：第 2 节单章流程加入「规划席写记录」和「验收席双向核对」两步；第 4.1 节写入新增的拒绝条件；写明验收席是 `outline/状态快照表.json` 的唯一写入者，只并入已核实的变化，并写明来源记录、章号、正文 SHA 和记录版本，重复执行不得重复追加；规划席不得直接写状态快照表。
   - `system/creative-emergence-evaluation-protocol.md` 第 8.1 节：同步存放位置、三方分工和时点。

6. **随合并请求交付的验证**：
   - 新测试全部通过的运行结果，并附两个反例：去掉「涌现处置闭环」这一项检查后测试应当失败；去掉「正文版本一致」这一项检查后测试应当失败。
   - 用三章试写 R05 的 `chapter-01.md`、`chapter-02.md`、`chapter-03.md` 按新模板逐章重建三份记录，运行检查脚本并通过。重建的记录，以及回放所需的任何临时索引，都放在 `system/development/engineering/evidence/2026-12-10_state-change-record/rebuild/`，不要改三章试写的原目录，也不要写进 `projects/001_空心纪元/`。
   - 现有测试不退化的运行结果，至少包括 `test_review_record_gate.py`、`test_emergence_registry.py`、`test_dispatch_checks.py`。
   - `projects/001_空心纪元/` 除新建的 `ledger/state_changes/` 目录外没有改动。

## 不在本次范围

- 把已核实的变化自动写入状态快照表的脚本。这一步按裁定先由验收席人工完成。
- 影子运行和配对对照试跑。
- 并入 `main`。

## 认领与回执的写法（回执闸按首行识别，请逐字照写）

在第一个提交之前，先在本票下发认领评论，首行必须是：

`[chatgpt]｜CLAIM T116-state-change-record @chatgpt｜基线 093de49`

首行之后空一行，写 `写集：`，再逐行列出你要改的路径。建议的写集就是上面第 1 至 6 项列出的文件和目录，其中重建记录只写 `system/development/engineering/evidence/2026-12-10_state-change-record/rebuild/` 这一个子目录。不要把 `system/development/engineering/evidence/2026-12-10_state-change-record/` 整个目录写进写集，workbuddy 要在这个目录下写核验记录。提交改动的文件不能超出你声明的写集。

每个提交信息的末尾写两行，两行相邻、中间不空行，任务名只用英文字母、数字和连字符：

```
Task: T116-state-change-record
Seat: chatgpt
```

完成后在本票下发回执，首行、`COMMIT:` 行和末行的写法如下。`COMMIT:` 后列出全部提交的短提交号。改动了技能说明的，先运行该技能目录下的 `install.sh`，确认退出码为 0 后再写对应的 `SKILL_SYNC:` 行；没有运行就不要写这一行：

```
[chatgpt]｜DONE T116-state-change-record @chatgpt
COMMIT: <短提交号>, <短提交号>
SKILL_SYNC: novel-chapter-planner=rc0
SKILL_SYNC: novel-chapter-review=rc0
SKILL_SYNC: novel-chapter-collab=rc0

（交付说明）

RECEIPT: DONE
```

做不到时末行写 `RECEIPT: FAILED`，并在同一行写一句原因。

## 交付说明里请写明

- 合并请求地址、分支名、改动的文件清单。
- 上面第 1 至 6 项各自对应的文件和位置。
- 测试结果、两个反例的结果，以及三份重建记录的检查结果。
- 你对本票裁定或本施工令有不同理解的地方，以及没有做到或没有把握的地方，逐条列出，不要省略。
