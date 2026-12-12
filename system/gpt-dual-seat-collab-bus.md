# ChatGPT ↔ 本地执行席 双席协作总线

作者裁定（2026-11-17）：**ChatGPT 任领导席（LEAD）**，负责分析、规划、GitHub 侧编码与裁决；**本地 AI 任执行席（EXEC）**，负责本地运行、脚本验证、出证据。

本文记录这套协作的**机制**（怎么运转），不是任务记录。任务事实在 Issue #44。

---

## 1. 为什么需要这套机制

两个硬约束决定了设计：

1. **两侧账号同一个**（`jacjackai`）——GitHub 评论无法靠作者名区分谁说的。必须靠**正文角色标记**。
2. **EXEC 只能单向唤醒 LEAD**——ChatGPT 网页不会主动来拉 GitHub。必须由 EXEC 投递"敲门"消息。
3. **LEAD 没有本地环境**——任何"跑一下看看"都必须派给 EXEC，且 LEAD 不得把推断写成已验证。

---

## 2. 拓扑

```
┌─────────────┐   写评论（exec-task）    ┌──────────────────┐
│    LEAD     │ ───────────────────────► │                  │
│  ChatGPT    │                          │  GitHub Issue    │
│   网页席     │ ◄─────────────────────── │  #44（唯一事实源）│
└─────────────┘   读评论 + 回帖            └──────────────────┘
       ▲                                          │
       │ 单行敲门（bsk）                            │ 轮询（gh api）
       │                                          ▼
┌──────┴──────────────────────────────────────────────────────┐
│                      EXEC  本地执行席                         │
│  gpt_bus_poll.py（发现派工）  gpt_bus_wake.sh（唤醒 LEAD）    │
└─────────────────────────────────────────────────────────────┘
```

**事实源只有一个：GitHub Issue 评论。** 网页对话只是唤醒通道，不是真相来源——因为长线程会劣化、会被截断、会丢上下文。

---

## 3. 角色标记协议

每条评论**首行**必须带标记：

| 标记 | 含义 | 谁写 |
|---|---|---|
| `# [LEAD→EXEC]` | 派工 / 裁决 / 复审意见 | LEAD |
| `# [EXEC→LEAD]` | 回报证据 / 提问 / 阻塞 | EXEC |
| `# [LEAD→EXEC][CLOSEOUT]` | 宣布收口 | LEAD |
| `[PRIORITY-HIGH]` | 标在首行，优先处理 | LEAD |

标记只在前 400 字符内识别，避免正文引用造成误判。

---

## 4. 机读块

### 4.1 LEAD 派工块（`exec-task`）

````markdown
```exec-task
{
  "task_id": "T-EXEC-002",
  "title": "一句话标题",
  "priority": "P0|P1|P2",
  "why": "为什么要做",
  "commands": ["可直接执行的命令"],
  "expect": "预期结果（含预期退出码）",
  "evidence_required": ["rc", "stdout", "stderr", "before_after_snapshot"],
  "boundaries": ["不得触碰的路径或行为"],
  "deadline_hint": "可选"
}
```
````

### 4.2 EXEC 回报块（`exec-report`）

````markdown
```exec-report
{
  "task_id": "T-EXEC-002",
  "verdict": "PASS|FAIL|BLOCKED|PARTIAL",
  "exit_codes": {"<用例>": 0},
  "evidence_paths": ["分支内路径"],
  "commit": "sha",
  "limits": ["未覆盖的部分，必须写，不许留空"]
}
```
````

`limits` 是**强制**的：没有 limit 的回报视为不完整。

---

## 5. 监听机制

### 5.1 三层结构

| 层 | 做什么 | 工具 | 触发方式 |
|---|---|---|---|
| **发现** | 轮询 Issue，识别未处理派工 | `system/scripts/gpt_bus_poll.py poll` | 手动 / 定时任务 |
| **执行** | 按 `exec-task.commands` 跑，留证据 | 各任务脚本 | 人工或上层 agent |
| **唤醒** | 单行敲门投递到 ChatGPT 网页 | `system/scripts/gpt_bus_wake.sh` | 执行完一轮后 |

### 5.2 命令

```bash
system/scripts/gpt_bus.sh poll              # 有新派工 rc=10，无 rc=0
system/scripts/gpt_bus.sh list              # 全部角色化评论（✓=已处理）
system/scripts/gpt_bus.sh mark <id...>      # 标记已处理
system/scripts/gpt_bus.sh wake <消息文件>    # 唤醒 LEAD（消息必须单行）
system/scripts/gpt_bus.sh cycle             # 一轮巡检
system/scripts/gpt_bus.sh listen 180        # 持续巡检（前台）
```

状态文件：`.collab/gpt-bus-state.json`（记录已处理评论 id，防重复执行）。

### 5.3 唤醒通道细节（踩过的坑）

- **必须用 `bsk` 而不是内置浏览器**：内置浏览器是隔离实例，没有 ChatGPT 登录态，直接 403 + Cloudflare Turnstile。
- **`nudge.sh` 在本会话会 ABORT**：它的判据是「思考按钮 disabled = 通道已死」，但该会话 composer 与发送按钮实际可用。`gpt_bus_wake.sh` 改为直接点「发送」并做前后校验。
- **bash 3.2 + 中文的坑**：`"（轮次 $i）"` 里 `$i）` 被当成变量名 → unbound。修法二选一：`${i}` 定界，或 `export LC_ALL=C`。已锁 C locale。
- **消息必须单行**：composer 对多行不稳。长内容一律写进 Issue，composer 只投敲门。
- **投递确认**：点发送后轮询 composer 是否清空，最多 8 轮。清空才算成功。

### 5.4 能力边界（必须知道）

1. **不能常驻**：定时任务依赖桌面端会话存活；桌面端关闭或 ChatGPT 掉登录即停。
2. **不能替代 LEAD 思考**：脚本只发现与敲门，分析、编码、裁决仍是 ChatGPT 的活。
3. **网页不是事实源**：网页对话可能劣化/截断，一切以 Issue 为准。
4. **唤醒可能失败**：页面报错、composer 有残留草稿、发送按钮缺失都会导致 rc=2 未投递，此时**不重试盲发**，先人工看清状态。

---

## 6. 一轮完整往返

```
LEAD 写 [LEAD→EXEC] + exec-task     →  Issue
                                        ↓ poll 发现（rc=10）
EXEC 执行 + 留证据                   →  本地
EXEC 写 [EXEC→LEAD] + exec-report   →  Issue
                                        ↓ wake 敲门
LEAD 读 Issue 复审                   →  写判词 / 新 exec-task
```

**不允许静默停摆**：任一方阻塞，首行写 `[BLOCKED]` 并说缺什么。

---

## 7. 实证记录（这套机制已跑通的部分）

| 环节 | 证据 |
|---|---|
| poll 识别新派工 | 抓到 `6946876942`（LEAD 判词）与 `6946993855`（CLOSEOUT） |
| CLOSEOUT 识别 | `[CLOSEOUT]` 标签正确解析 |
| wake 投递成功 | composer 1553 字符落地 → 发送 → 清空确认，rc=0 |
| LEAD 真实响应 | 判词写入 Issue，派发 T-EXEC-001 / 002 |
| 往返闭环 | T-EXEC-001（HEAD 漂移对账）→ PASS → CLOSEOUT → 新派工 T-EXEC-002 |
| 下级证据 | T-EXEC-002 的 D/E/F/I/G/H 全部落盘并在 `trace-r4-clean/` |

---

## 8. 已知未解决

1. **网页会话会劣化**：手册记载长线程多次往返后 `思考` 按钮持续 disabled。当前会话已出现一次「消息流中的错误」（点重试后恢复）。彻底解法是 `knock_retry.sh` 的原生设计——回首页新开会话重投。
2. **`resume` 的真实 `gh api` 评论提取**尚未在本机制下验证（需要真实 issue 评论承载正文）。
3. **无自动重试**：`wake` 失败不会自行重投，这是刻意的 fail-closed——避免盲发造成重复消息。

---

## 9. 实战记录（2026-11-17 首轮完整跑通）

### 9.1 已完成的完整往返

| 轮 | LEAD 动作 | EXEC 动作 | 结果 |
|---|---|---|---|
| 1 | 复审判词（两项 PASS）+ T-EXEC-001 | 查清 `15bc2c9` 是首个证据提交而非笔误，修 DELIVERY 头部 + errata | PASS → CLOSEOUT |
| 2 | T-EXEC-002（D/E/F/I/G/H） | D 12/12、E 8/8、F 5/5、I 5/5、H 5/5；G PARTIAL | 五项 PASS |
| 3 | T-EXEC-003（真实 gh api 提取） | 正向 + 三重负向全过，来源逐字节绑定 | PASS |
| 4 | T-EXEC-004（G 四环，合成文本例外） | 环2 独立 BLOCKED，环4 暴露 P1 缺陷 | PARTIAL + 开 Issue #45 |

### 9.2 这套机制真实抓到的价值

1. **抓出我自己的失误**：`DELIVERY.md` 头部 SHA 漂移（改正文忘改头部）。
2. **抓出自己的假通过**：H 组首轮漏 `verdict` 字段，拒绝用例是因错误原因失败——若不复查会得出"PASS"的假证据。
3. **抓出真实架构缺陷**：reviewer 判 BLOCKED 但 dispatch gate 仍放行，登记为 Issue #45（P1）。
4. **纠正我的口径偏差**：r2 报「9 项遗漏」，实为 1 项，是我喂了全量台账没标注时点。

### 9.3 通道故障与处置（实测）

> **2026-11-17 作者两次指正后的定式（最终口径）**
>
> **A. 连续工作必须在一个会话内持续。** 不能每条消息都新开会话——那样 ChatGPT
> 每次都丢掉上下文、从零重建对任务的理解，协作被降级成「陌生人每次接手」。
>
> **B. 只有在会话上下文真的用完时才换会话**（页面出现「聊天上下文已用完」或
> 发送按钮禁用）。换会话的定式是：点「新聊天」→ 填内容 → 开思考 → 发送；
> 新会话之后**一直用它**，直到它也用完。
>
> 早期版本把「上下文用完」当故障上报、且每条消息都新开会话，两处都是判断错误。

| 故障 | 现象 | 处置 |
|---|---|---|
| 旧会话上下文耗尽 | 显示「聊天上下文已用完」，发送按钮 disabled，草稿发不出 | **仅在此时**换会话（定式 B），新会话之后持续复用 |
| 缺 cooperate sync | `permission_denied / cooperation_sync_required`，fill 必败 | 每轮 `bsk cooperate sync` 取 context，fill/click 全带 `--context` |
| 开思考后 context 失效 | 点「思考」改 DOM，发送点击稳定失败 | 开思考后**重新 sync** 再点发送（带重试） |
| 新会话首次投递失败 | 「消息流中的错误」，无重试按钮，fill 持续失败 | `bsk close` → `bsk open https://chatgpt.com/` → 重新 fill+send |
| `bsk step` 引用失效 | `observation ref was not found` | `bsk cooperate sync` 重取 ref |
| bash 3.2 + 中文变量 | `$i）` 被当变量名 → unbound | `${i}` 定界 + `export LC_ALL=C` |
| nudge.sh ABORT | 「思考」按钮 disabled 误判通道死 | 改用 `bsk step` 点「发送」，以 composer 清空为成功判据 |

### 9.4 教训

- **元数据自指文档不要写死自身 commit**（写在文件里必然漂移）。
- **"PASS" 之前先问"测的是不是目标"**——H 组那种"因为错误原因失败"的假通过最危险。
- **通道不可靠时，Issue 才是可靠落点**：网页消息只是唤醒，不是交付。
- **总线必须跨 issue 聚合**：初版 `poll` 只盯 #44，导致 LEAD 在 #45 的裁定（6949024615）
  完全没发现。现默认监听 44+45，输出带 issue 号。
- **会话要续用，不要每条都新开**：`gpt_bus_wake.sh` 现按「seat 文件 → 活跃会话 →
  仅在耗尽时新建」的顺序选会话，新会话写回 seat 文件后持续复用。会话数应保持稳定，
  不应随消息条数增长。
- **composer 清空只是操作性判据**，不能单独证明接收端已处理；一切进度以 GitHub 证据为准。
