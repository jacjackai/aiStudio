# COLLAB.md — zcode × qoder × ChatGPT 网页写手 三席协作契约（双席协议 v1 · 2026-11-05 落笔；三席拓扑 2026-11-14 起，席位拓扑与通道现状唯一口径＝[席位运维手册](docs/seat-ops-handbook.md) §1—§3）

> 本工作区是 cli-seat-bus 技能的实例（真源 `~/myProject/collab/cli-seat-bus/`，全局安装件
> `~/.agents/skills/cli-seat-bus/scripts/collab_bus.sh`）。协议升级只改技能真源，本文件只记本工作区口径。

任何席位会话开工前必读本文件。修改本契约须在对方收件箱留言说明。
**通道配方、CLI 环境事实、故障处置等易变实测**见 [席位运维手册](docs/seat-ops-handbook.md)——用对应工具/通道时先查其对应节（本文件不复制运维细节，冲突以手册验证状态为准）。

## 1. 席位与投递方向（事实口径 2026-11-05）

> **【2026-11-16 #34 S-02 双真源收敛注记】** 本节通道事实（CLI 版本/登录态/headless 可用性）为 2026-11-05 快照；**通道与配方的现行口径唯一真源＝[席位运维手册](docs/seat-ops-handbook.md) §1—§3**（实测随时变，手册带验证日期/状态），本节只保留席位拓扑与契约，**下方事实表＝2026-11-05 快照（随通道演进以手册为准，不再更新本表）**；冲突以手册为准。席位拓扑 2026-11-14 起：zcode 席（规划/验收）× ChatGPT 网页写手席（裸写管线）× qoder 席（CLI 协作，CN 席投递走 GUI 可视化，见手册 §1）。

| 方向 | 通道 | 事实依据 |
|---|---|---|
| zcode → qoder | CLI 直达：`task`（新会话）/ `resume`（既有会话） | qodercli-1.1.57 实测：`-p`、`-r`、`-o json` 回包含 `session_id`、`--permission-mode auto` 无人值守 |
| qoder → zcode | 仅文件邮箱 `.collab/inbox/zcode/` | 2026-11-05 复核：PATH 无 zcode、系统无 node、`~/.zcode/ipc` 空 → zcode headless 未证实，**fail-closed，不假设 CLI 存在** |

- qoder 席的可投递地址 = `-o json` 回包的 `session_id`（事实源），登记在 `.collab/registry.json`。
- 本地会话 UUID 不是可投递地址；无回读证据不升 ACTIVE（UNVERIFIED 是合法状态）。

## 2. 总线布局

```
.collab/
  registry.json   # 席位 × session_id × 心跳 × 状态（寻址事实源）
  state.json      # 已发任务/留言的回执台账（task_id → receipt）
  inbox/zcode/    # 给 zcode 的异步留言
  inbox/qoder/    # 给 qoder 的异步留言
  tasks/          # 任务票（投递前先落票）
  replies/        # 每次投递的原始回包 JSON（审计/故障留证，不入库）
```

## 3. 任务票（方案 B：新会话 = 任务票）

`.collab/tasks/<task-id>.md`，YAML 头 + 机读块（复用 dev-collab 块格式）：

```markdown
---
task_id: T-20261105-01-probe
from: zcode
to: qoder
created: 2026-11-05T00:00:00Z
status: open
---

QODER_PLAN_BEGIN
（任务正文：目标、范围红线、验收口径）
QODER_PLAN_END
```

- task-id 规则 `T-YYYYMMDD-NN-短名`；同票重发须换新 id。
- 执行席完工输出 `QODER_REPORT_BEGIN/END` 报告块；**整个回复最后一行必须是**
  `RECEIPT: DONE` 或 `RECEIPT: FAILED`（FAILED 同行附一句原因）。
- 验收/返工由发起席回 `VERDICT: PASS|FAIL|REWORK|HOLD|UNCERTAIN`（dev-collab 判词词表）。

### 3.1 机读回执行（2026-11-06 起）

CLAIM / DONE 评论除标签外必须带机读行，供回执闸校验：

```markdown
[qoder2]｜CLAIM F1b @qoder2｜基线 a4a6f1a
- **写集**：`outline/全书悬疑与证据链.md`、`outline/全书旅程与阶段势力.md`
```

```markdown
[qoder2]｜DONE F1b @qoder2｜commit 6ccd248
COMMIT: 6ccd248
```

- 写集行：`WRITE_SET:` 或 `写集：`，可带列表符号/加粗；`dir/` 表整目录，`*` 为 glob；多提交任务在 `COMMIT:` 后列多个 SHA。
- 每个提交信息带 trailer：`git commit -m "主题" -m "Task: F1b" -m "Seat: qoder2"`。
- 校验命令与边界见 §7 第 5 条。

## 4. 异步留言（通道 C：邮箱）

`.collab/inbox/<to>/<msg-id>.md`：

```markdown
---
msg_id: M-20261105-xxxx
from: qoder
to: zcode
created: 2026-11-05T00:00:00Z
in_reply_to: T-20261105-01-probe   # 可选
---

正文。需要对方确认收到时加一行：`ack: requested`。
```

- 只写对方收件箱（from 谁 → 写谁的收件箱就错）；处理完的留言由收件方删除或移入 `inbox/<seat>/_done/`。

## 5. 投递命令（zcode → qoder）

> **【2026-11-16 #34 S-02 历史快照标注】** 下方命令与退出码表＝**2026-11-05 实测历史快照**（qoder CLI 直达通道；CN 席后投递已改 GUI 可视化，CLI 直达对 CN 席不可用）；**通道配方/登录态/可投递性的现行口径唯一真源＝`docs/seat-ops-handbook.md` §1—§3**（带验证日期与 ✅/⚠️ 状态），本节不再随通道演进维护；总线布局（§2）与契约条款（§3/§4/§7/§8）仍为现行契约。

```bash
BUS=~/.agents/skills/cli-seat-bus/scripts/collab_bus.sh
$BUS task .collab/tasks/<task-id>.md                        # 开新 qoder 会话执行票
$BUS resume <session_id> "<消息>"                            # 向既有会话直达投递
$BUS inbox [seat]                                            # 读收件箱（默认 zcode）
$BUS show                                                    # 注册表 + 台账摘要
$BUS register <seat> <session_id> [状态]                     # 手工登记/换代
```

退出码：`0`=回执 DONE；`6`=回执 FAILED；`3`=有回包但回执缺失（结果未自证，不得当交付）；`2`=通道错误（CLI 失败 / 回包不可解析 / is_error / `<tool_call>` 起手，fail-closed）。

**通道失败 ≠ 无发现**；每次投递原始回包存 `.collab/replies/`。

## 6. 注册表语义（沿用 dev-collab §1.5 简版）

- 新会话回包 `session_id` 且回执可回读 → 该席 `ACTIVE`（同步回执即 ACK 证据）。
- 换代：新 id 生效后旧 id 记入 `history[]` 标 `SUPERSEDED`，永不原行复活、不再投递。
- 心跳：每次成功投递刷新 `heartbeat`；`-r` 回包若返回不同 session_id，以回包为准换代并警告。

## 7. 运行纪律

1. **单写者**：同一时刻只允许一个投递在跑（人工接力模式；后台守护未获用户拍板前不建）。
2. **qoder→zcode 唤醒 = 人工接力**：jack 或被叫起的 zcode 会话先跑 `inbox zcode`；不做定时轮询。
3. 不动对方席位未提交的改动；`COLLAB.md`/`registry.json` 属契约层，改动须留言说明。
4. fail-closed：通道故障、回执缺失、解析失败必须如实报告，不得写成正常值。
5. **身份与写集留痕（机检闸）**：提交须带 `Task:`/`Seat:` trailer；CLAIM 须含写集、先于提交发布；改动路径不得越出写集；不得与其他席位未释放 CLAIM 的写集重叠；DONE 须以 `COMMIT:` 覆盖提交 SHA。交付前跑：

   ```bash
   gh issue view 20 --repo jacjackai/gpt-novel --json comments > /tmp/c.json
   python3 ~/.agents/skills/cli-seat-bus/scripts/check_collab_receipt.py . \
     --from <基线SHA> --comments /tmp/c.json
   ```

   违例 rc=2，该提交不得算交付。闸证明**流程可追溯**，不证明密码学身份：同一 OS 用户下各席共用 git 身份，真身份隔离需独立账号/签名（另立方案）。
6. **决策归属与指针**：每个决定只有一个家（本仓当前：#19 设定裁决、#20 任务与状态、#21 正文评审）；决定发布后须在其他活跃看板补一行指针（链接＋一句话），否则视为未发布。席位每轮开工先读自己的订阅看板与指针。
7. **承接唯一判据（2026-11-08，v9-01 派工口头确认空转 37 分钟事故后新增）**：跨席派工的执行触发只认任务 issue 上的机读 CLAIM（§3.1 格式）；会话页面里的口头确认不是回执。敲门模板须内嵌 CLAIM/DONE 机读指令（模板见 `novel-chapter-collab` SKILL §1）；监听分两段：承接段 `wait_reply.sh --claim --reknock`（超时按探针分诊自动补敲，卡死/通道死 rc 5 升级席位或人工），交付段用普通判据。

## 8. 安全红线

- **不读取 `~/.zcode/cli/config.json`**（含明文 API key）：任何自动化、任何席不得读、不得回显、不入库。
- qoder 调用一律 `--config-dir ~/.qoder` 复用登录态，且先 `env -u QODER_AGENT_SDK_ENTRYPOINT -u QODER_AGENT_SDK_DAEMON -u QODER_AGENT_SDK_VERSION`。
- 凭据不回显、不入库、不进日志；`.collab/replies/` 只含回包内容，不含凭据。

### 8.1 删除前先做证据保全（2026-11-18 立）

删除类操作不可逆。任何「删除/移出/取消跟踪」动作执行前，必须：

1. **确认真身**：要删的东西是什么、由哪个 commit 引入、是否曾被引用（`git log -- <path>`）。
2. **确认有副本**：若该内容是证据/审查记录/交付物，先核对别处是否有**逐字节相同**的副本
   （`shasum -a 256` 比对，不能只看文件名或字节数）。
3. **确认范围**：列出待删清单并计数，删除后核对「只删了这些」。
4. **确认不含敏感或生产内容**：删之前扫一遍，避免把该保留的正文/凭据连带删掉。

实测用例：清理误提交的 fixture 目录前，先验证其中两份审查记录在 `trace-r9-gchain/` 下有
sha256 完全一致的副本，才执行删除——8 个文件删完，185 个证据文件零损失。

**不自行改写已推送历史**：rebase / force push 属破坏性操作，须作者明确授权；
默认只做「新增删除提交」，历史保留可查。

## 9. 挂起决策（等用户拍板，席位不得自行默认）

1. **zcode 有无 headless CLI** → 决定 qoder→zcode 是否升级 CLI 直达（当前按邮箱轮询实现）。
2. **无人值守 vs 人工接力** → 当前人工接力；是否加后台唤醒守护待评估。
3. **`.collab/` 是否提交 git** → **已拍板（2026-11-06，作者）**：registry/tasks/state 提交留痕；inbox、replies、`*.stderr` 继续 gitignore。
