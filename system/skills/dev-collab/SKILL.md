---
name: dev-collab
description: 多席远程协作开发闭环——「一方规划/验收 × N 方施工」的 AI 座位名册（v3 角色与厂商解耦：规划/验收/执行/观察四角色，GPT/Claude/Qwen 任规划，Qoder/coder/opencode/DSH/Codebuddy/Trae 任执行，支持 3–6 方及更多；v2 双席配置完全兼容）。消息枢纽走 GitHub（issue/PR comment 承载 QODER_PLAN/QODER_REPORT/VERDICT 块，gh CLI 定时轮询，零浏览器依赖），网页席位用 GitHub connector 或 nudge 短消息读回。含会话注册表语义（GENERATION/CANDIDATE→ACTIVE 挑战握手/SUPERSEDED）、GitHub bootstrap（label/registry issue，幂等+dry-run）、配置 schema 机检拒收、阻塞等待+后台守护两种定时机制、全自动开工 guardrail、mtime 范围越界机检、双门禁合并（判词 ALLOW+正式批准）、网页席位额度用尽的会话迁移续命、评审规则模板（REVIEW_RULES）、施工席代发 commit status 与 PR 行级评论、collab_check 按 updatedAt 增量轮询。同族分工：web-recruit=网页席位借窗注入层 / web-committee=多席并行判词 / web-llm-probe=逐题讨论 / 本技能=长程施工协作循环。触发：多席协作、双席协作、和 GPT/Claude/千问协作开发、远程协作写代码、协作循环、planner builder 协作、N 方协作、dev-collab。
version: 3.1.0
license: MIT
author: jack
tags: [collaboration, github, dev-loop, multi-agent, multi-party, bsk, planner-builder, seat-registry]
---

# dev-collab · 多席协作开发闭环（座位无关）

## 出处（PROVENANCE）

2026-10-13 novelStudio 会话 `f70da137` 以「ChatGPT 网页版（免费档）× 本机 Qoder」组合
实测 5+ 轮完整闭环后沉淀。v2 起**去默认化**：任何「规划验收席 × 施工实测席」组合通用。
v3（2026-10-16，NUC-COLLAB-SKILL-001）起泛化为 **N 方名册**：角色与厂商解耦、
执行席多名异构、会话注册表握手语义、GitHub bootstrap（经 novelUni 四方实测后固化）。
全部传输层坑位见 `references/transport_manual.md`（网页席位最深实测样本为 ChatGPT）。

## 同族分工

| 技能 | 做什么 | 不做什么 |
|---|---|---|
| `web-recruit` | 网页席位借窗/注入/线程轮换/额度台账 | 不管协作协议 |
| `web-committee` | 多席并行出判词 | 不做长程施工 |
| `web-llm-probe` | 一方逐题追问讨论收敛 | 不施工不建仓 |
| **dev-collab（本技能）** | **N 方计划→施工→验收长程循环** | 不做多席并行判词、不重复造驱动 |

## 0. 启动流程（先定座位，再开循环）

```bash
# A) v2 双席（兼容路径，行为不变）
python3 scripts/collab_init.py --repo OWNER/NAME --repo-path /path/to/repo \
  --planner-kind web --planner-seat chatgpt --planner-url "https://chatgpt.com/c/<uuid>" \
  --builder-kind self

# B) v3 N 方名册（角色×通道×地址×唤醒；示例 --print-example 3|4|5|6）
python3 scripts/collab_init.py --repo OWNER/NAME --repo-path /path/to/repo \
  --schema 3 --seats-file seats.json

# C) 只机检现有配置（不写盘；--online 附 gh 登录态实测）
python3 scripts/collab_init.py --check --config /path/to/.collab/config.json

# D) GitHub bootstrap（label/registry issue；默认 dry-run，--apply 才动手；幂等可重跑）
python3 scripts/collab_bootstrap.py --config /path/to/.collab/config.json
python3 scripts/collab_bootstrap.py --config /path/to/.collab/config.json --apply

# E) 注册表只读体检（席位行 + 各行下一步动作）
python3 scripts/collab_registry.py --repo OWNER/NAME --issue <registry-issue-号>

# F) 扫描最新计划/判词（GitHub 轮询；rc=10 新计划 / rc=11 新判词 / rc=2 通道故障）
python3 scripts/collab_check.py

# G) 施工完成后回帖（发到计划 issue，hash 去重防重发）
python3 scripts/collab_send.py --report <报告文件.md>

# H) 判词监听（只负责收判词，不等于任务派发或任务池调度）
# 当前任务交付后，先刷新任务池；存在已授权、无依赖阻塞的独立任务就继续施工
# 只有无可执行任务，或下一项依赖当前判词时，才进入等待/守护监听
python3 scripts/collab_watch.py --wait --timeout 1800 --notify
python3 scripts/collab_watch.py --daemon   # 只守护判词通知；任务池持续扫描须由 watchdog 的真实调度负责

# I) 施工席代发评审证据（规划席保持只读：只读代码/CI，不执行）
python3 scripts/collab_review.py status --sha <head_sha> --state success \
  --context dev-collab/regression --description "run_regression.py rc=0"
python3 scripts/collab_review.py pr-comment --pr <n> --path <file> --line <diff 内的行号> \
  --body "P1: <问题>；建议 <修法>"
```

新循环冷启动（首次或迁移后）：把 `references/protocol_template.md` 填好（座位名、仓库、
URL）投给规划席，作为该协作的宪法。规划席不在网页上时（API/DSH），宪法作为该席位的
system prompt / 首条消息。

同时把 `references/review_rules_template.md` 填好，放到**仓库根目录** `REVIEW_RULES.md`
（或并入 `AGENTS.md`）。网页版规划席不会自动加载仓库文件，宪法 §0 要求它开工前显式读取；
读不到就由施工席把规则全文贴进首条消息。规则至少写明：P0/P1 定义、必跑命令、禁止改验收
标准、禁止自批合并。

## 1. 座位模型（本技能的核心抽象：角色，不是厂商）

**席位=配置里的行（schema v3 `seats[]`），角色是逻辑分工，厂商只是注释——任何逻辑
不得依赖厂商名。** 每席声明：角色（可兼）、通道 kind（web_model/cli_agent/api/other）、
可投递 address（url/github_inbox/command/endpoint）、唤醒 wakeup 配方、代次与状态。

| 角色 | 职责 | 可由谁担任（示例，非穷举） | 唤醒通道差异 |
|---|---|---|---|
| **Planner 规划席** | 定目标/范围/方案 → 出 QODER_PLAN | 网页大模型（chatgpt/claude/qwen/deepseek/glm…）或 CLI agent | bsk 借窗注入 / connector / 首条消息 |
| **Verifier 验收席** | 复核报告 → 出 VERDICT/MERGE（可与 Planner 同席） | 独立第二席（重大裁决建议分席） | 同上 |
| **Executor 执行席（可多名异构）** | 读计划 → 范围内施工 → **本机真实验证** → QODER_REPORT | 本机 Qoder（self）、coder、opencode、DSH、Codebuddy、Trae… | GitHub 评论收件箱（通用）/ dshctl / hook |
| **Observer 观察席** | 只读态势/台账，不投递不施工 | 任何只读参与方 | 可 wakeup=none |

**硬约束：**
1. **规划与施工必须隔离**：不同模型/不同上下文。施工席不得自判 PASS（谁施工谁裁判 = 作废）。
2. **每项任务唯一 PRIMARY_EXECUTOR**（config 声明或任务计划指定）；多执行席分领不同任务，不并行改同一工作区。
3. **本机实测唯一权威**：规划席沙箱里的「测试通过」不作数（平台差异测不出——实测案例：macOS /tmp 符号链接令门禁恒假通过，规划席 Linux 沙箱无法复现）。
4. **用户管方向与账号授权**：重大方向、账号级授权（GitHub connector、PR 正式批准）。
5. 对等讨论：施工席要有自己的观点，与规划席对等讨论，不是服从；向用户汇报说人话。

## 1.5 会话注册表（Session Registry，多席路由的事实源）

多席协作必须解决「会话会换、ID 会变、地址会失效」。注册表（GitHub issue，bootstrap
可创建）是一张席位行表：`ROLE / SESSION_ID / SESSION_ADDRESS / GENERATION / STATUS /
EVIDENCE`。状态机（`collab_registry.py`）：

- **常规席位首次激活**：唯一 EVENT_ID 的挑战被目标当前会话实际收到、逐字 ACK 同一
  EVENT_ID、发送方能回读回执（evidence 落行）。裸 ACK 不激活。仅对已登记的
  `CHATGPT_PLANNER` 因额度/上下文耗尽而执行 §1.5.1 的「在新聊天中继续」恢复流程，
  适用直接投递成功的专用恢复路径；不得把该例外扩展到新席位首次认证或其他角色。
- **换代**：新会话/ID 变化/旧地址失败 → 旧行标 **SUPERSEDED**（永不再投递）、新行
  GENERATION+1 从 CANDIDATE 起步；SUPERSEDED 行不得原行复活。
- **不猜**：无证据写 UNKNOWN/UNVERIFIED，这是合法状态；本地会话 UUID 是身份观测，
  **不是可投递地址**（schema 对「UUID 冒充 URL」硬拒收）。
- 平时不做定时挑战；轮询器发现代次变化即刷新。通道故障按 rc=2 处理，不折算「无发现」。

### 1.5.1 已登记 ChatGPT 规划席的续聊恢复（窄例外）

此流程仅用于已有可信登记的 `CHATGPT_PLANNER` 会话失效后，页面明确提供「在新聊天中继续」的情况；
不是新席位认证，不适用于 DSH/Qoder 或其他网页席位。

1. 从 GitHub Issue #3 读取当前登记的规划席 URL/ID 与代次，先尝试向该地址投递当前消息。
2. 只有旧地址投递失败，才直接点击 ChatGPT 页面上的「在新聊天中继续」；不额外定位旧规划席页面。
3. 页面切换后读取真实新 URL/ID；不猜、不拼接。
4. 将原本需要发送的消息直接投递到新 URL/ID；不发身份挑战、不要求新会话 ACK EVENT_ID，也不重投旧 pending 队列。
5. 只有实际确认消息已出现在新会话中，才更新 Issue #3：新会话代次递增并设为 ACTIVE，旧代次设为 SUPERSEDED；记录时间、目标地址、投递结果及可复核证据。
6. 若新地址投递失败或无法确认，保持未恢复状态，记录阻塞证据；不得仅因点击成功或 URL 已读取就升 ACTIVE。

这是基于「已登记规划席 + 明确续聊动作 + 对新地址的实际成功投递」的恢复路径，
不能用于绕过一般席位的 Challenge→ACK 激活门禁。

## 2. 消息枢纽 = GitHub（座位无关）

| 内容 | 落点 | 谁写 |
|---|---|---|
| 计划 `QODER_PLAN_BEGIN/END` | issue `[PLAN] <task_id>` + label `qoder-plan` | 规划席（connector/API）或施工席代镜像 |
| 报告 `QODER_REPORT_BEGIN/END` | 计划 issue 评论（有 PR 附 PR 链接） | 施工席（`collab_send.py`） |
| 判词 `VERDICT: PASS\|FAIL\|UNCERTAIN` + `MERGE: ALLOW\|HOLD` | 计划 issue 评论 | 规划席或代镜像 |
| 测试/CI 结论 | 目标 commit 的 commit status | 施工席（`collab_review.py status`） |
| 行级评审意见 | PR diff 的指定文件/行（review comment） | 施工席（`collab_review.py pr-comment`） |
| nudge（提醒复核） | 规划席通道一条短消息（附 issue URL） | 施工席按座位路由（§4） |

判词评论必须含机读标记两行，否则扫描器视作普通讨论不采纳。
规划席有 GitHub 读权限时（connector/gh），报告全文在 GitHub 读，nudge 只发一句话——
省规划席 token；无读权限时由施工席把判词所需材料镜像进对话。

**只读规划席模式**：规划席只读代码/CI/评论，不执行、不写代码；施工席用
`collab_review.py` 把测试结论（commit status）与行级意见（PR review comment）写到 GitHub，
规划席读这些证据后在计划 issue 回判词。个人 token **不能创建 check run**（需 GitHub App），
所以状态通道用 commit status（`/repos/{repo}/statuses/{sha}`），不要宣称「已发 check」。
行号必须在 PR diff 内，否则 GitHub 返回 422（脚本会报 CHANNEL_ERROR，不静默）。

## 3. 协作循环（持续推进，不以单项交付为停工点）

```
启动/轮询 → collab_check（刷新 GitHub）
  ├─ 新计划且授权/依赖/范围有效 → 核对基线与工作区 → 施工 → 本机验证 → 独立分支/PR
  └─ 当前任务已交付 → collab_send 写证据 → 提醒规划席审查
                                    │
                                    ├─ 池中有另一项已授权、依赖满足、与当前交付相互独立的任务
                                    │    → 刷新状态并认领下一项 → 继续施工（不等上一项判词）
                                    │
                                    └─ 无可执行任务
                                         → watchdog 按真实周期继续扫描
                                         → 池低于阈值时唤醒规划席补任务
                                         → 保持可观测等待/守护，不把任务回抛给用户
规划席验收每项已交付结果：
  PASS → 记录判词；不阻断其他独立任务
  FAIL → 建立关联返工项；修复席按新授权继续
  UNCERTAIN → 建立补证/调查项；具备条件的独立任务仍可继续
  MERGE=ALLOW → 仍须通过正式仓库批准门禁；不得因继续做其他任务而提前合并
```

**持续推进规则（高于“报告后立即等判词”的旧流程图）：**

- 交付进入独立验收，只表示当前交付等待判词，不是执行席停工信号。
- 每次交付后必须刷新 GitHub。只要有另一项明确授权、执行席匹配、依赖满足且不依赖当前未验收结果的任务，就认领并继续；不得仅因上一项还没有判词而空等。
- 如果下一项依赖当前结果、存在范围冲突/安全阻塞、权限不足，或没有任何合格可领任务，才停止领取。把具体状态写回 GitHub，并交由规划席/真实运行中的 watchdog 接续；不得默认向 Jack 索要下一条指令。
- watchdog 的脚本、配置或单测存在都不代表后台运行。只有真实周期触发、扫描结果、唤醒回执和必要的同 EVENT_ID 回读证据均可核查，才能标记自动闭环已启用。

**合并双门禁**：规划席 `MERGE: ALLOW` + 仓库正式批准（有权限身份；PR 作者账号无法
自批——实测平台拒绝）。单人仓库正式批准物理不可得时走替代路径（transport_manual §6.3）：
用户明确指示 → 规划席裁决 `MERGE: AUTHORIZED`（附审计条件）→ 合并。
两门齐了才准 merge。合并前 PR 描述/台账状态改成与现实一致。不直接推 main、不 force push。

**工作区健康**：仓库卡死（权限残留/锁）不硬修——开独立 `git worktree` 隔离施工。

**升级用户的边界**：改总体目标/解冻冻结件/不可逆数据操作/新安全边界/授权不足。
其余技术决策两席讨论自决。


### 公共自动发现主链：运行门禁（P0）

多席持续工作至少包含三个**彼此独立、不可互相替代**的运行面：

1. **任务池供给扫描**：动态、分页读取所有符合配置任务池 label 的开放任务卡；按 `TASK_POOL_STATUS`、`PRIMARY_EXECUTOR`、依赖和阻塞字段判断可领取任务。不得用固定 Issue 编号清单代替任务池发现，也不得把所有 OPEN Issue 计入供给。
2. **执行席收件扫描**：每个执行席发现明确指派给自己的任务事件、已领取任务的新评论，以及关联 PR 的新判词/返工要求。Issue #3/#4 和历史 PR 只能作为注册表/协调收件来源，不能成为全部任务发现范围。每席扫描面、游标与去重状态独立。
3. **派发与唤醒**：只消费已成功捕获并持久化的事件，经目标席当前受支持的适配器投递；不能把“GitHub 评论已写入”当作接收端已收到。没有 BSK 的席位必须使用其经实测可用的独立入口，不得假设能由 BSK 投递。

**失败状态不得伪装成空池。** GitHub API/认证/分页失败、`gh` 不可执行、JSON 截断或解析失败、来源读取不完整、持久化失败，均必须标记为通道/采集错误、返回非成功状态并保留待处理事件。仅在所有必需来源均成功读取、完整解析且没有匹配项时，才允许记录“空池”。失败来源不得推进游标；事件只有先持久化成功才可标记已捕获/可派发。同一 `EVENT_ID` 必须跨重复扫描、进程重启保持幂等。

**两条调度必须分别验收。** 任务池 watchdog 的职责是判断任务供给是否不足并请求规划；执行席收件 poller 的职责是发现并接续已授权的具体任务。一个调度成功不能替另一个背书。周期任务必须提供实际生效的 scheduler/Job、命令与工作目录、必要的 `PATH`/`HOME` 运行环境、至少两个连续周期的时间戳/退出码/原始日志，以及重启或重复扫描后的去重证据。只读配置、脚本存在、单测通过、单次手工运行均不算周期运行验收。

**cron / launchd 的 GitHub CLI 环境：** 不能假定调度器继承交互式 shell 的 `PATH`。任务池 watchdog 优先使用绝对路径 `GH_CLI_PATH`，其次从明确的 `PATH` 查找，再尝试常见安装路径；所有路径均不可用时，返回明确的通道错误（非健康空池）并给出修复提示。调度配置必须保留正确的 `HOME`，使 `gh` 使用预期账号的认证上下文。不得通过 shell 字符串拼接或写入 PAT 来绕过此问题。

**端到端门禁：** 使用无副作用的唯一事件，从 GitHub 发现 → 本地持久化 → 指定席实际接收 → 接收席读回同一 `EVENT_ID` → 状态结清。发送方返回成功不替代接收端回读；`SENT_UNCONFIRMED` 不能映射为 `DELIVERED` / `ACKED`。目标缺失、代次与注册表不一致、或 readback 失败时必须 fail-closed，保留 pending 并触发配置的故障告警；绝不回退到 SUPERSEDED 会话。

**部署原则：** 先在独立 worktree/候选目录完成修复和测试，再审查精确 commit SHA；禁止为了部署而在生产 cron 正在读取的共享工作树切换分支。DSH 部署时应分别核实技能源 SHA、两个安装副本的文件树哈希、独立的收件扫描/任务池 watchdog 调度、停止及回滚命令。未满足上述运行门禁时，逐席报告 `FAIL` 或 `UNCERTAIN`，不得标记全局自动闭环 `FULL PASS`。

## 4. 座位路由（按配置分发，不预设）

- **规划席 nudge**（规划席固定网页版大模型）：web-recruit 对应席注入链
  （`web_worker.py --seat <seat>`，ChatGPT 深度坑位见 transport_manual）。
  nudge 失败不阻塞流程（报告已在 GitHub），记 channel_error 降级纯 GitHub 流。
- **网页规划席的 GitHub 读写能力**：connector 授权、只读验证与评论写探测走
  `chatgpt-github-connect` 技能（`probe_write.sh`）。判词要直接写在 issue 下之前先跑写探测；
  未 PASS 前不把判词路径依赖在 connector 上，改由施工席代镜像。
- **施工席派工**：`self` → 本 Qoder 直接干；`coder` → coder 技能拆工单派活+主控验收；
  `opencode` → opencode-worker；`dsh_session` → dshctl 调度；`workbuddy` → llmRouter/hr。
  无论谁施工，**验证命令必须真正在仓库机器上跑**，派工回执不等于验证。
- **网页席位额度用尽/上下文耗尽**：是常规动作不是事故——ChatGPT 免费版走
  「在新聊天中继续（自动带入摘要）」迁移（transport_manual §4）；其他网页席位按
  web-recruit 线程轮换纪律。迁移后按 §1.5.1 处理：新 URL/ID 投递成功后再更新 Issue #3；旧代次标记
  `SUPERSEDED`。不重投旧 pending 队列，任务状态以 GitHub issue 为准。

## 4.5 决策不上升（跨模型协作通则；Jack 2026-12-06 定）

**协作中出现的执行层决定，不交用户：由参与协作的 AI 之间讨论后定，定了直接执行，只向用户报结果。** 本条对任何两个及以上 AI 模型之间的协作都成立（GPT、Claude、GLM、Kimi、DeepSeek、Grok、Codex 等，不限席位与通道）。

- **触发**：凡是准备写进「请用户定／待用户裁定」的执行层事项——方案取舍、验收口径、优先级、资源门槛、页面与文案取舍、要不要顺带做某项后续工作等。
- **做法**：①主导方（主线／本机执行方）先把自己的独立意见写下来（带时间戳，保证独立）；②在协作通道上只发任务与事实、不发自己的意见，请对方先独立判断（明确建议＋理由＋什么情况下会改变建议）；③收到后贴出自己的意见与逐条对比；④一致就定；不一致就把两边理由并排、取更能满足项目目标的那个，并写明重新考虑的条件；⑤直接执行、验收，把决定与理由记档（议题／BOARD）；⑥向用户只报结果。
- **分工不变**：对方能做的照旧派给对方，本机只做对方做不了的（运行、核对、验收）。
- **仍归用户、且不催**：花钱、人选、授权（实验／开板／支出）、对外的品牌与上线承诺，以及项目机制里明文规定必须由人拍板的闸门。
- 技术细节一律不问用户；用户是决策者不是评审员。

## 5. 红线（违反 = 结果作废）

1. 本机实测唯一权威；规划席沙箱结论不作数。
2. 不得改验收标准让测试通过；不得删反例测试规避失败。
3. 通道故障 ≠ 无发现：gh 失败/浏览器撞墙/超时一律 rc=2 `CHANNEL_ERROR`。
4. 范围越界用 mtime 机检（git diff 分不清本轮与历史改动）。
5. 合并双门禁缺一不可；不推 main、不 force push、不动用户未提交改动。
6. 两席隔离：施工席不得自判；规划席不得只凭口头结论放行。
7. **抽查制**：规划席不得从不看代码原文即全案放行（见 §5.1）。

## 5.1 代码抽查审计（SPOT-CHECK AUDIT，Jack 令 2026-10-14）

> 起因：纯报告验收有盲区。novelStudio 实测——两处实现与判词不吻合的缺口（日额度机检未落地、
> 终局 PASS 后补丁轮死锁）是**逐行读代码**才发现的，报告、测试绿灯、检测器都照不出这类问题。
> 纪律：不定量到每行都看，但**偶尔必须抽**，且抽查走固定动作。

- **必抽场景**：凡放行/驳回类重大裁决（状态机放行逻辑、阈值、额度、权限、数据契约），
  施工席报告须含关键函数**逐字原文片段 + commit 号**；规划席裁决时**至少抽 1 个**「尺子级」
  函数做引文核对（quote-check：片段与判词口径逐点对齐）。
- **周期抽查**：每 3 轮裁决至少 1 次主动打开 1-2 个关键文件现场核验（GitHub connector 自取
  blob 链接，或点名施工席补贴指定函数原文）；抽查结果**实名写入判词**（抽了什么、符不符）。
- **失衡处置**：抽查发现代码与报告/判词不符 → 当轮验收降级 UNCERTAIN 或 FAIL，
  列入修复清单重跑闭环。
- **不滥用**：抽查不替代实测（红线 1 本机实测仍唯一权威）；不要求全量逐行审；
  规划席明示「本轮未抽查」是合法状态——但**连续 3 轮全案放行且零抽查 = 违规**。

## 5.2 反过度工程纪律（ANTI-OVER-ENGINEERING，2026-10-23 novelStudio 实测沉淀）

> 起因：rg-v3 批次 9 项阻塞条件处理中，规划席（ChatGPT）多次建议构建复杂系统：
> - Q-R5-2（近重复枚举）：建议建「工件数据库」追踪所有比对对象 → 实际只需运行时枚举
> - Q-R5-5（配置版本化）：建议引入配置版本戳 + 迁移框架 → 实际只需在文档里写明当前版本
> - Q-R5-4（侧车文件）：建议建完整的文件类型注册表 + 插件机制 → 实际只需一个扩展名黑名单
>
> **模式识别**：规划席倾向于把「当前需要解决的具体问题」扩展成「未来可能需要的通用框架」。
> 施工席必须警惕这种倾向，**先形成自己的独立判断**，再与规划席讨论。

### 纪律

- **D5.2-1｜施工席必须先独立判断，再咨询规划席**：
  读规划席建议前，先自己读代码、理解问题、形成初步方案。
  **不要**一上来就问「你觉得怎么办」——这会让规划席的过度工程倾向主导方向。
  **正确姿势**：「我看了代码，问题在 X，建议用 Y 方式解决（因为 Z），你怎么看？」

- **D5.2-2｜优先运行层修复，而非代码层重构**：
  能用「操作约束」（文档说明、流程纪律、运行时枚举）解决的问题，**不要**引入新的代码抽象。
  判据：如果问题的根源是「人不知道该怎么用」，解法是**写清楚文档**，不是**建一个系统让人不得不用**。
  *验证件*：修复方案的代码 diff 行数（越少越好；>100 行须说明为何不能更简单）。

- **D5.2-3｜识别「未来可能需要」的陷阱**：
  规划席常说「为了未来的可扩展性」「为了更通用的架构」——这些是**过度工程的信号**。
  **反问**：「当前有第二个使用场景吗？」「这个抽象现在就需要，还是可以等有第二个案例再引入？」
  如果答案是「现在只有一个案例」「未来可能会有」→ **用最简单的方案**，等第二个案例出现再重构。

- **D5.2-4｜具体反模式（novelStudio 实测案例）**：
  | 规划席建议 | 实际解法 | 为什么简单方案更好 |
  |---|---|---|
  | 建工件数据库追踪比对对象 | 运行时 `glob` 枚举 | 比对对象集合 = 当前目录下的文件，不需要持久化状态 |
  | 引入配置版本戳 + 迁移框架 | 文档写明「当前版本 = rg-v3」 | 配置变更频率极低（几个月一次），迁移框架是杀鸡用牛刀 |
  | 建文件类型注册表 + 插件机制 | `SIDECAR_EXTENSIONS = {".zip", ".png", ...}` 黑名单 | 侧车文件类型有限且稳定，黑名单足够；插件机制无第二个使用场景 |

- **D5.2-5｜规划席的过度工程倾向是**结构性特征**，不是偶发**：
  ChatGPT 作为规划席时，**默认**倾向于构建 elaborate systems（数据库/版本化/注册表/框架）。
  这不是「这次说错了」，而是**它的训练目标决定的**（追求「全面」「优雅」「可扩展」）。
  施工席必须**每次都警惕**，不能因为「上次它建议对了」就放松警惕。

### 执行动作

1. **收到规划席建议后**：先不回应，自己读相关代码 10-15 分钟，形成独立判断。
2. **写自己的方案**：用一句话说清楚「问题是什么 + 我建议怎么做 + 为什么这样做足够」。
3. **对比规划席方案**：如果规划席的方案 > 2x 复杂度（代码行数/抽象层数/新概念数），**明确质疑**。
4. **坚持简单方案**：除非规划席能给出「当前就有两个使用场景」的具体证据，否则用最简单方案。
5. **记录决策**：在 commit message 或报告里写明「规划席建议 X，施工席选择 Y，因为 Z」——
   这是给未来复盘用的，证明「过度工程倾向确实存在，简单方案确实够用」。

## 6. 脚本与文件

| 文件 | 用途 |
|---|---|
| `scripts/collab_init.py` | 座位问卷 → `.collab/config.json` + state 骨架（v2 双席 / v3 N 方名册；`--check` 机检；`--print-example 3|4|5|6`） |
| `scripts/collab_schema.py` | 配置 schema v3 + preflight 校验（必填/未知键/UUID 冒充地址/名册规则，fail-closed） |
| `scripts/collab_bootstrap.py` | GitHub bootstrap：label + registry issue（幂等，dry-run 默认，G9 明示） |
| `scripts/collab_registry.py` | 注册表状态机 + 只读体检（UNVERIFIED/CANDIDATE/ACTIVE/SUPERSEDED；不做派发） |
| `scripts/collab_check.py` | GitHub 扫描新计划/判词，去重更新 state；rc 0/10/11/2。按 issue `updatedAt` 缓存**增量扫描**（未变化的 issue 不再逐条 `gh issue view`），`--full` 强制全扫 |
| `scripts/collab_send.py` | 报告发 GitHub（QODER_REPORT 标记闸 + hash 去重）；rc 0/2/3 |
| `scripts/collab_review.py` | 施工席代发评审证据：`status`（commit status，非 check-run）/ `pr-comment`（PR 行级评论）；`--dry-run` 只打印调用 |
| `scripts/collab_watch.py` | `--wait` 阻塞 / `--daemon` 守护 / `--notify` macOS 通知 |
| `scripts/collab_task_pool_watchdog.py` | 只统计明确标记且当前执行席可领取的任务；低于阈值时按配置请求规划席唤醒，绝不创建任务或自动认领 |
| `references/protocol_template.md` | 协作宪法模板（座位名留占位符；§11 N 方扩展） |
| `references/review_rules_template.md` | 仓库评审规则模板（P0/P1、必跑命令、红线；填好放仓库根 `REVIEW_RULES.md`） |
| `references/registry_issue_template.md` | 注册表 issue 正文模板（bootstrap --apply 创建时用） |
| `references/examples/collab_{3,4,5,6}seat.json` | N 方配置示例（占位符，可直接 --seats-file 机检） |
| `references/transport_manual.md` | 网页席位操作手册（bsk 坑位全录 + 迁移流程） |

配置 `.collab/config.json`：
- **v2（完全兼容）**：`repo` / `plan_label` / `repo_path` / `planner_kind`（固定 web）/
  `planner_seat` / `planner_url` / `planner_github_access` / `builder_kind` /
  `builder_runner` / `poll_interval_sec` / `wait_timeout_sec` / 路径白名单。
- **v3 名册（additive）**：`seats[]`（id/roles/kind/vendor/address/session_id/wakeup/
  github_access/generation/status/evidence）+ `registry`（issue/label）+
  `primary_executor`。vendor 仅注释；下划线前缀键当注释忽略。任务池 watchdog 可选配置：`task_pool_label`、`min_claimable_tasks`（默认 3）、`task_pool_scan_interval_sec`（默认 300）、`planner_wake_cooldown_sec`（默认 900）、`planner_wake_timeout_sec`（默认 330 秒，合法区间 1–900 秒）。该值是唤醒 hook 子进程的超时，取代原先硬编码的 30 秒；投递失败或超时会保留 `pending_event`，下一轮使用同一 `EVENT_ID` 重试；成功或任务池恢复时清除，池指纹变化则产生新事件。schema 并集仍接受该键出现在 v2 顶层配置中，但 v2 watchdog 本身拒绝运行（rc=2），因此该设置实际上仅由 v3 watchdog 使用。低池唤醒目前只执行规划席明确配置的 `wakeup.type=hook_command`，`params.argv` 必须是字符串数组；其他适配器返回 UNSUPPORTED，不猜测 BSK 命令，也不声称已送达规划席。


**watchdog 唤醒适配器限制：** schema 可接受多种 `wakeup.type`，但 `collab_task_pool_watchdog.py` 运行期目前只实现 `hook_command`（`params.argv` 为字符串数组）；其他类型会以退出码 `3` 和 `UNSUPPORTED_WAKEUP_ADAPTER` 拒绝，不会猜测或调用未实现的适配器。

状态 `.collab/state.json`：当前 task、已发报告 hash、判词史、已见评论 ID。

## Resources

- `references/protocol_template.md` — 宪法模板（填座位名/仓库/URL 后投给规划席）
- `references/review_rules_template.md` — 仓库评审规则模板（P0/P1、必跑命令、红线）
- `references/registry_issue_template.md` — 注册表 issue 模板
- `references/examples/` — 3/4/5/6 方配置示例
- `references/transport_manual.md` — 网页席位操作纪律与迁移手册
- `references/task_issue_template.md` — 任务池 watchdog 的机读任务模板与状态转换


## 正确协作主流程（2026-10-20）

当前默认采用 **DSH 触发、ChatGPT 规划/编码协调/独立验收** 的闭环；不得将 DSH 设为常规任务的规划与最终验收者。

1. DSH 定时扫描 GitHub 任务与事件；有待规划/待处理事件时，先确保完整任务与唯一 EVENT_ID 已落 GitHub，再触发当前已验证的 ChatGPT 规划席。
2. ChatGPT 收到触发后，必须重新读取 GitHub 的最新任务、授权、相关 PR/commit 和证据，再制定计划并冻结验收标准。
3. ChatGPT 可通过 GitHub 工具创建/更新文件、分支、commit 和 PR；需要真实运行环境的测试由 GitHub Actions 或 DSH 执行，并回写日志与结果。
4. ChatGPT 独立审查精确 diff/HEAD 与测试证据，给出 PASS / REWORK / HOLD / UNCERTAIN。规划席负责判词、返工/补证任务和优先级；执行席不因单项交付待判词而停摆，仍可继续其他已授权且相互独立的任务。
5. DSH 负责触发失败重试、送达核验、本地测试适配与异常告警；不得把 SENT 当作 DELIVERED，也不得把提交成功当作测试通过。
6. Watchdog 独立检查可领取任务池是否不足并触发规划席补充任务。无可领取任务时，不要求用户手动转发下一任务；由真实周期调度持续检查，若规划席路由失败则保留事件、记录失败并告警。任务池、唤醒、回读、重试和端到端闭环未实测前一律标为 UNVERIFIED。

GitHub 是权威事实源，不是唤醒引擎；任何自动化声明都必须有实际送达、执行与回读证据。
