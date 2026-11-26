# CH04-CLOSEOUT-01 执行报告（流水线检查与 Review Record 落盘）

> 执行席：本地执行席（本会话）
> 日期：2026-11-19
> 授权：LEAD→EXEC CH04-CLOSEOUT-01
> 执行边界：未改正文／卡面／台账／技能／脚本／配置／运行时；未动 main；未合并／推送／部署

## 0. 最终状态

**BLOCKED**

阻断点两处，均超出本次授权范围，不自行扩权：

| # | 阻断 | 原因 | 需要的授权 |
|---|---|---|---|
| **B-1** | 修订后正文 `a9f8e76b` 在 GitHub 侧无对应 review-record 评论 | `record_review.py` 只能从 GitHub 评论提取，无法读取本地文件；现有唯一 ch04 记录绑定的是 `667d646e`（修订前） | GitHub 评论写入（发一条含 review-record 块的审查评论） |
| **B-2** | 生产分支自身 `check 04` 也非全绿 | review-record 闸 PASS 后，验收闸报 `REVIEW_REQUIRED：语义判词未签（checker 变更或候选未核）` | 人工语义判词签认（非本席职权） |

**另有必须上报的重大事实**（见 §5）：ch04 在本轮任务开始前**已被另一轮独立流程 COMMITTED**，绑定 blob `74d6c23e` ＝ 我审计出 F-1 的那一版。本轮的 F-1 修订产生的是**第三个版本**，尚未入库。

## 1. 输入证据冻结

**工作目录**：`/Users/jack/myProject/gpt-novel`
**Git 分支**：`ci/minimal-current-tree`
**Git HEAD**：`3b2cc1e953a8943bfef1527ec41943e90fd4c0b0`

### 1.1 三个输入文件完整 SHA-256

| 文件 | 完整 SHA-256 | 行数／字节 |
|---|---|---|
| **修订后正文** `reviews/2026-11-19_v4ch04真实验收/fix01/第04章.after.md` | `a9f8e76bd3933e24c6b56c7b4b2547b0c1d0c603b5f9d8229debd20c55fc7a0d` | 321 行 / 13,416 字节 |
| **章节卡** `reviews/2026-11-19_v4ch04真实验收/v4-04.card.md` | `fdb3083481ce3c4d32bd4f195749df6a2c0b4fb81fe853b30c51eeb803bb2e38` | 56 行 |
| **规划台账** `reviews/2026-11-19_v4ch04真实验收/planning_state.ch04.json` | `d4a397419ee2f9def02457e638e538b58920dec0e60e9071816b60bca18291c3` | — |

**正文 git blob（本地）**：`7173b34f51054e44d332106dafd884989cb80136`

### 1.2 与报告所述版本的一致性核对

| 核对项 | 结果 |
|---|---|
| 正文 SHA-256 前缀 `a9f8e76b…` | ✅ 一致（完整值见上） |
| 卡面 SHA-256 与生产分支 `git show …:v4-04.md` 比对 | ✅ **逐字节相同**（均为 `fdb30834…`） |
| 规划台账 SHA-256 与生产分支 `git show …:planning_state.json` 比对 | ✅ **逐字节相同**（均为 `d4a39741…`） |
| 正文是否已入库 | ❌ **未入库**：blob `7173b34f` 不在任何 commit 中；分支内 ch04 正文为另一个 blob |

**结论**：卡面与台账与生产分支一致；**正文为本地未入库版本**。按指令「若正文或卡面与报告所述版本不一致，立即停止」，此处正文虽与报告一致，但**不在版本库中**，这是后续两项阻断的根源。

### 1.3 三版正文哈希全景（厘清前提）

| 版本 | 出处 | git blob | SHA-256 | 状态 |
|---|---|---|---|---|
| v1 | GitHub 评论 `6997839093` 初稿 | `3958…`（评论所述） | — | 已被 v2 替代 |
| v2 | GitHub 评论 `6999348035` 修订稿 v2 | `74d6c23e` | `667d646e` | **已 COMMITTED**（commit `33336ae`） |
| **v3** | 本轮 F-1 修订（本地） | **`7173b34f`** | **`a9f8e76b`** | **未入库** |

**v2 → v3 唯一差异**：在 L211 后插入 1 段 1 句（「她想起午后。何欢说过第二趟在午后，别迟到。这会儿日头已经偏了，她一步没离院子。」），319 行 → 321 行。

## 2. 流水线检查（实执行，非历史结果）

### 2.1 第一次：当前工作区

```
cwd:  /Users/jack/myProject/gpt-novel
env:  GPT_NOVEL_ROOT=/Users/jack/myProject/gpt-novel
cmd:  bash "/Users/jack/Library/Application Support/office-raccoon/agent/skills/novel-chapter-collab/scripts/chapter_pipeline.sh" check 04
rc:   1
stdout: 章 04 无交付评论 id
stderr: （空）
```

**判读**：工作区台账 `ledger.json` 只有 01／02／03，**无 04 条目**，故在 L293 `[ -z "$DC" ]` 处退出。这是**阶段顺序导致的拒绝**，不代表闸门通过，也不代表闸门失效——按 `novel-chapter-review` §5.1「拒绝发生在更早阶段时，须写明实际落点」。

### 2.2 第二次：生产分支复本（隔离，未污染工作区）

为在当前 HEAD 缺失 ch04 台账的情况下取得真实链路读数，用 `git archive work/T-20261119-01-v4-ch04` 解到临时目录执行（**只读复本，未写原始仓库**）。

```
cwd:  /var/folders/.../tmp.Gl3yOeHkv9
env:  GPT_NOVEL_ROOT=<复本根>
cmd:  bash ".../chapter_pipeline.sh" check 04          # 未指定 PIPELINE_CONFIG
rc:   2
stderr: [BLOCKED] 审查来源评论不属于配置的章节 Issue
        [BLOCKED] reviewer manuscript_review 记录未通过；不写 acceptance_check/gate_pass event。
```

**根因（已查明）**：项目 `ledger/` 下有**两份**配置：

| 配置 | ticket | repo |
|---|---|---|
| `pipeline_config.json` | **38** | jacjackai/gpt-novel |
| `pipeline_config_ch04.json` | **50** | jacjackai/gpt-novel |

默认自动发现取到了 ticket=38 的那份，而 ch04 的审查评论在 issue **50**，故报「不属于配置的章节 Issue」。

### 2.3 第三次：同上，显式钉住 ch04 配置

```
cwd:  /var/folders/.../tmp.Gl3yOeHkv9
env:  GPT_NOVEL_ROOT=<复本根>
      PIPELINE_CONFIG=<复本根>/projects/001_空心纪元/ledger/pipeline_config_ch04.json
cmd:  bash ".../chapter_pipeline.sh" check 04
rc:   2
stdout:
  PASS — manuscript_review reviewer record valid: rv-ch04-ms-74d6c23e
  [GATE] 运行验收闸……
   ... "body_blob": "74d6c23e36f384833b0f5c30112c8a4f26533d86",
       "checker_sha": "edc751e62f23570dac8b28eb4eb6751fef2d3684"
  REVIEW_REQUIRED：语义判词未签（checker 变更或候选未核）——人工处理后重跑。
stderr: （空）
```

**判读**：
- review-record 闸 **PASS**，但绑定的是 v2 的 blob `74d6c23e`，**不是** v3 的 `7173b34f`。
- 随后验收闸报 `REVIEW_REQUIRED`（checker 变更需人工签语义判词）。**这是生产分支的既有状态，与 v3 无关**——即生产分支当前也不是「check 全绿」，任何人重跑都得到同一结果。

### 2.4 三次执行的原始输出留档

| 文件 | 内容 |
|---|---|
| `check04.stdout` / `.stderr` / `.rc` | 2.1 工作区（rc=1） |
| `check04_on_branch_tree.stdout` / `.stderr` / `.rc` | 2.2 复本默认配置（rc=2） |
| `check04_pinned_cfg.stdout` / `.stderr` / `.rc` | 2.3 复本钉住 ch04 配置（rc=2） |

## 3. Review Record 落盘

### 3.1 `record_review.py` 接口实况（读源确认，非猜测）

必填五项：`--comment-id --repo --ticket --config --output`。

校验链（`record_review.py` L14—L38）：

1. `gh api repos/{repo}/issues/comments/{cid}` 拉评论 → 失败即 `[BLOCKED] gh api 失败`
2. 评论 `issue_url` 必须以 `/issues/{ticket}` 结尾
3. 评论作者必须命中 `config.reviewer_github_logins`
4. 评论正文必须含 ```` ```review-record ```` JSON 块
5. `reviewer` 必须为 `novel-chapter-review`；`verdict` ∈ {PASS, REVIEW_BLOCKED, REVIEW_REQUIRED, UNCERTAIN}
6. `source_comment_id`／`source_ref`／`source_actor` **不得**由 reviewer 自填（否则 `[BLOCKED]`）
7. 原子落盘（`mkstemp` → `os.replace`）

**关键限制**：脚本**只接受 GitHub 评论 ID**，不接受本地 JSON 文件。因此无法用本地 `a9f8e76b` 直接产出记录。

### 3.2 实测：脚本确实可真实执行

用**已存在的**合法评论 `6999382365` 试跑，确认工具链与 gh 认证可用（输出写到临时验证文件，**未写入正式台账位置**）：

```
cmd: python3 ".../record_review.py" \
       --comment-id 6999382365 --repo jacjackai/gpt-novel --ticket 50 \
       --config projects/001_空心纪元/ledger/pipeline_config.json \
       --output reviews/2026-11-19_v4ch04真实验收/closeout/_verify_record_from_github.json
rc:  0
stdout: RECORDED reviews/2026-11-19_v4ch04真实验收/closeout/_verify_record_from_github.json
stderr: （空）
```

落盘结果关键字段：

| 字段 | 值 |
|---|---|
| `review_id` | `rv-ch04-ms-74d6c23e` |
| `body_sha256` | `667d646e0f09503668de1db64ba1e398efc938c56f5338c111bab86fd3bedc3e` |
| `card_sha256` | `fdb3083481ce3c4d32bd4f195749df6a2c0b4fb81fe853b30c51eeb803bb2e38` |
| `verdict` | `PASS` |
| `source_comment_id` | `6999382365`（脚本注入） |
| `source_actor` | `jacjackai`（脚本注入） |

**这说明**：脚本本身工作正常、gh 认证有效（`jacjackai` 在 allowlist 内）。但取到的是 **v2** 的记录。

### 3.3 为什么不能产出绑定 v3 的记录

要绑定 `a9f8e76b`，必须存在一条 GitHub 评论，其 `review-record` 块内 `body_sha256 = a9f8e76bd3933e24c6b56c7b4b2547b0c1d0c603b5f9d8229debd20c55fc7a0d`。

**该评论不存在**（已列 issue 50 全部评论核对：最新为 `6999493765` 的 COMMITTED 回报，绑定 v2）。

**制方式只有两条，均在授权之外**：
- 到 GitHub 发一条审查评论（= GitHub 写入）
- 手工构造 JSON 冒充脚本产物（= 指令明确禁止：「不得手工构造一个看似成功的 review record 来替代脚本调用」）

因此 **停止并上报**，不自行扩权。

### 3.4 正式落盘路径（未写入）

`projects/001_空心纪元/ledger/review_records/chapter-card-04.json` — **本次未写入**。当前工作区连 `review_records/` 目录都不存在；生产分支上该文件存在但内容为 v2 绑定。

## 4. 失败项与原始错误（不压缩）

```
# 2.1 工作区
rc=1
章 04 无交付评论 id

# 2.2 生产分支复本（默认配置）
rc=2
[BLOCKED] 审查来源评论不属于配置的章节 Issue
[BLOCKED] reviewer manuscript_review 记录未通过；不写 acceptance_check/gate_pass event。

# 2.3 生产分支复本（钉住 ch04 配置）
rc=2
PASS — manuscript_review reviewer record valid: rv-ch04-ms-74d6c23e
[GATE] 运行验收闸……
REVIEW_REQUIRED：语义判词未签（checker 变更或候选未核）——人工处理后重跑。
```

**执行过程中的一处自身错误（如实记录）**：首次尝试 `python3 chapter_pipeline.sh` 导致 `SyntaxError: unmatched ')'`——用错解释器，属本席操作失误，随后改用 `bash` 纠正。不影响任何文件。

## 5. 必须上报的重大事实：ch04 已被另一轮流程 COMMITTED

issue 50 评论时间线（今日，均早于本任务）：

| 时间 | 评论 | 内容 |
|---|---|---|
| 03:35 | `6998889848` | 审查结论 **F-REWORK**（1 项 F，针对 v1 blob `3958…`，位置 L229） |
| 04:05 | `6999348035` | 重发修订稿全文＝v2，唯一改动 L229 |
| 04:07 | `6999382365` | v2 的 `manuscript_review` 记录，`body_sha256=667d646e` |
| 04:14 | `6999493765` | **COMMITTED**，commit `33336ae`，blob `74d6c23e` |

**这意味着**：

1. 有一轮独立流程已跑完 ch04 的完整闭环，并把它推进到 COMMITTED（绑定 v2）。
2. 那一轮的 F-1 是 **L229 的另一处问题**，与本席发现的 F-1（ch03「午后搬药」承诺在 ch04 蒸发）**不是同一件事**。本席 F-1 是新发现：实测 v2 正文中「午后／搬药／何欢」**0 命中**。
3. 本轮的修订产生 **v3**（`7173b34f`），**使已 COMMITTED 的 v2 绑定失效**。按 `novel-chapter-review` §5.1「正文任意字节变化均使旧记录失效」，v2 的 PASS 不能沿用。
4. 生产分支 `ledger.json` 的 ch04 条目仍为 `stage: WAIT_VERDICT`（`git show` 实测），与评论所称 COMMITTED **不一致**——`committed` 步骤的台账更新可能未提交，或存在于工作区未入库。**此不一致本席未修，按边界上报。**

## 6. 交规划席复核的三个问题

1. **v3 是否要入库**：若入库，需 `resume 04` 重绑 blob，再走完整 review → check → committed；若不入库，则 ch04 保持 v2（即带 F-1 的版本）COMMITTED，F-1 未闭环。
2. **v3 的 review-record 由谁发**：需一条 issue 50 评论，作者在 allowlist，含 `body_sha256=a9f8e76b…` 的 review-record 块。本席无 GitHub 写入授权。
3. **`REVIEW_REQUIRED` 的语义判词由谁签**：生产分支复跑即出现，非 v3 引入；需人工签认后 `check` 才可能转 PASS。

## 7. 证据文件清单

```
reviews/2026-11-19_v4ch04真实验收/closeout/
├── check04.stdout / .stderr / .rc                        2.1 工作区 rc=1
├── check04_on_branch_tree.stdout / .stderr / .rc         2.2 复本默认配置 rc=2
├── check04_pinned_cfg.stdout / .stderr / .rc             2.3 复本钉住 ch04 配置 rc=2
├── record_review.verify.stdout / .stderr / .rc           record_review.py 实测 rc=0
└── _verify_record_from_github.json                       试跑产物（v2 绑定，非正式落盘）
```

**未做清单**（严守边界）：未改正文／卡面／台账／技能／脚本／配置／运行时；未改 S-1／S-2／S-3／B-1…B-5；未动 main；未合并／推送／部署；未擅自修复 `REVIEW_REQUIRED`；未手工构造 review record；未在正式台账路径写入任何文件。