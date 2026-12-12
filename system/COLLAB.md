# COLLAB.md — zcode × qoder × ChatGPT 网页写手 三席协作契约（双席协议 v1 · 2026-11-05 落笔；三席拓扑 2026-11-14 起，席位拓扑与通道现状唯一口径＝[席位运维手册](seat-operations-manual.md) §1—§3）

> 本工作区是 cli-seat-bus 技能的实例（真源 `~/myProject/collab/cli-seat-bus/`，全局安装件
> `~/.agents/skills/cli-seat-bus/scripts/collab_bus.sh`）。协议升级只改技能真源，本文件只记本工作区口径。

任何席位会话开工前必读本文件。修改本契约须在对方收件箱留言说明。
**通道配方、CLI 环境事实、故障处置等易变实测**见 [席位运维手册](seat-operations-manual.md)——用对应工具/通道时先查其对应节（本文件不复制运维细节，冲突以手册验证状态为准）。

## 1. 席位与投递方向（事实口径 2026-11-05）

> **【2026-11-16 #34 S-02 双真源收敛注记】** 本节通道事实（CLI 版本/登录态/headless 可用性）为 2026-11-05 快照；**通道与配方的现行口径唯一真源＝[席位运维手册](seat-operations-manual.md) §1—§3**（实测随时变，手册带验证日期/状态），本节只保留席位拓扑与契约，**下方事实表＝2026-11-05 快照（随通道演进以手册为准，不再更新本表）**；冲突以手册为准。席位拓扑 2026-11-14 起：规划/验收席（当前执行会话）× ChatGPT 网页写手席（裸写管线）× 传输席（CLI 协作，CN 席投递走 GUI 可视化，见手册 §1）。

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

- 写集行：`WRITE_SET:` 或 `写集：`，可带列表符号/加粗；`dir/` 表整目录，`*` 为 glob。条目多时可让 `WRITE_SET:` 单独成行，下面每行一条（编号或缩进列表；每行只能是路径与分隔符，可带行尾括注）；写集之后的说明文字前空一行，夹在写集正下方的散文不会被计入写集。多提交任务在 `COMMIT:` 后**列全部提交的 SHA**，不只写冻结头。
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

> **【2026-11-16 #34 S-02 历史快照标注】** 下方命令与退出码表＝**2026-11-05 实测历史快照**（qoder CLI 直达通道；CN 席后投递已改 GUI 可视化，CLI 直达对 CN 席不可用）；**通道配方/登录态/可投递性的现行口径唯一真源＝`seat-operations-manual.md` §1—§3**（带验证日期与 ✅/⚠️ 状态），本节不再随通道演进维护；总线布局（§2）与契约条款（§3/§4/§7/§8）仍为现行契约。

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
5. **身份与写集留痕（机检闸）**：提交须带 `Task:`/`Seat:` trailer；CLAIM 须含写集、先于提交发布；改动路径不得越出写集；不得与其他席位未释放 CLAIM 的写集重叠；DONE 须以 `COMMIT:` 覆盖提交 SHA；改动技能载荷件的提交须有 `SKILL_SYNC` 读数（第 8 条）。交付前跑：

   ```bash
   gh issue view <任务票号> --repo jacjackai/gpt-novel --json comments > /tmp/c.json
   python3 ~/.agents/skills/cli-seat-bus/scripts/check_collab_receipt.py . \
     --from <基线SHA> --comments /tmp/c.json \
     --skill-sync system/skills \
     --skill-payload-resolver "python3 system/distribution/skillctl.py payload --skill"
   ```

   最后两行参数自 2026-12-05 起为必带：不带就不查第 8 条。读数可落在任何席位、任何票的评论里，任务涉及多张票时重复给 `--comments`。违例 rc=2，该提交不得算交付。输出里的「豁免」行（技能未登记分发）须核对该技能确属不可分发——解析器命令写错也会表现为全部豁免。闸证明**流程可追溯**，不证明密码学身份：同一 OS 用户下各席共用 git 身份，真身份隔离需独立账号/签名（另立方案）。
6. **决策归属与指针**：每个决定只有一个家（本仓当前：#19 设定裁决、#20 任务与状态、#21 正文评审）；决定发布后须在其他活跃看板补一行指针（链接＋一句话），否则视为未发布。席位每轮开工先读自己的订阅看板与指针。
7. **承接唯一判据（2026-11-08，v9-01 派工口头确认空转 37 分钟事故后新增）**：跨席派工的执行触发只认任务 issue 上的机读 CLAIM（§3.1 格式）；会话页面里的口头确认不是回执。敲门模板须内嵌 CLAIM/DONE 机读指令（模板见 `novel-chapter-collab` SKILL §1）；监听分两段：承接段 `wait_reply.sh --claim --reknock`（超时按探针分诊自动补敲，卡死/通道死 rc 5 升级席位或人工），交付段用普通判据。
8. **技能改动必须下发并附读数（2026-12-05 作者批准；起因＝#98 融合合并后未下发，两处安装位停在 12-04 版，恢复的 `novel-dialogue` §2.05 落库后数小时未生效——同类第四次）**：本机合并或拉取到改动 `system/skills/<name>/` 载荷件的提交后，经手席位必须按 `skill-edit-sync` 规程下发（`bash system/skills/<name>/install.sh`）并复跑校验（`bash ~/.agents/skills/skill-edit-sync/scripts/check_skill_copies.sh <name>`），在收口处**每包附一行 `SKILL_SYNC: <name>=rc<退出码>`**（有任务在身＝DONE 评论内；无任务的拉取＝当轮报告）。**没有这行读数，不得写「已落库／已生效」。** 校验 rc≠0 先判漂移方向（安装位有独有改动先回写真源），不得直接覆盖。规程本身见 `seat-operations-manual.md` §6—§7 与 `skill-edit-sync` 技能；本条只定何时必须做、读数落在哪。
9. **投递前先核席位在役（2026-12-05 作者定）**：席位表和通道配方只代表写下时的现状，可能已过期。投递、敲门、派工、给对方席位留言之前，先核该席位是否在役：看近 14 天 `origin/main` 上有没有它的署名提交（命令如下）；写手网页席以 `knock_and_verify.sh` 的 DELIVERY CONFIRMED 为准。**不在役的不投递、不留言**，只在票面留痕，并在报告里点明「席位表已过期、某席不在役」。

   ```bash
   git fetch -q origin main && git log origin/main --since='14 days ago' --format='%(trailers:key=Seat,valueonly)' | grep -v '^$' | sort | uniq -c
   ```

10. **并发提交与共享 git 暂存区（2026-12-09 立；起因＝两席并发施工时，一席 `git add` 白名单文件尚未 commit，另一席 `git commit -a`／普通 commit 把这些已暂存文件一并带走，导致提交 trailer 的 `Seat:` 与实际内容归属不一致）**：多席位在同一工作区并发时，git 暂存区是**共享**的，`git add` 只把文件放进共享暂存区，普通 `git commit` 会提交暂存区里**全部**内容（含他人已暂存、尚未提交的文件）。纪律：
    - 提交一律用 **`git commit --only <本席白名单路径...> -m ...`**（`--only` 显式只提交指定路径，忽略暂存区里他人已暂存文件）；提交前先跑 `git diff --cached --name-only`，确认暂存区无他人文件，若有则**不提交、先留言协调**，绝不把他人暂存带走。
    - 不得用 `git commit -a`／`git add -A`／`git add .` 等全量暂存；每个提交的白名单路径须可逐条列出、可核对。
    - 若事故已发生（他人文件被自己提交带入）：**不 reset／不 rebase／不改写历史**（并发中破坏对方工作区）。在协调文件按 append-only 如实登记：哪个 commit 带走了哪些文件、这些文件的内容归属哪个席位（施工与验收归属不变、提交动作不冒领）、是否已入库、是否 push；受影响席位可用 `--allow-empty` 补一条带自身 `Seat:` trailer 的归属声明提交，或把归属并入其回执，不制造空转。
    - 提交 trailer 的 `Seat:` 只代表**该提交动作**的席位，不代表被顺带带入文件的施工归属；跨席归属以各自的回执／施工记录为准。
    - 本条约束所有协作席（规划／审阅／工程／协作／写手席之外的机制席），不新增写手交付物、不改正文、不接入派工链。

11. **带截止时间的活跃目标不可被普通中途消息提前清除（2026-12-09 立；起因＝Stop hook 目标硬含「持续后台工作到 09:00」，06:41 一条普通中途消息「开始收尾、退出自动化值守」被当成收工令，值守链路全退、提前写出收尾段，hook 回执 Not satisfied）**：当会话存在带 deadline 的活跃目标（Stop hook / goal）且要求「设定好后台监听、持续工作」时——
    - **只有两类信号能结束值守**：① **hook 级 override**（目标被显式清除）；② **到点的真实证据**（deadline 已到，且值守链路产出到点心跳／收口段等可核验留痕）。会话里的普通消息（含「收尾／汇报／退出值守」字样）**一律不是 hook 级 override**；无 override 时提前拆除监听＝目标未完成。
    - 收到疑似收工消息，先核验三件事再动手：`mode=list` 的自动化、后台守护进程、当前时刻与 deadline 的关系；**未到点且无 override 则不删自动化、不杀守护、不写「收口段不再执行」、不把 `exit` 当已完成**，继续值守并如实登记。
    - 若已误提前收尾：**不改写历史段**（保留作追溯），按 append-only 追加「该次收尾不成立／非 override」的回执，恢复值守链路（自动化＋守护＋防休眠），把到点收口段仍留给唯一执行者；不预写、不伪造到点证据、不擅自置 `exit=true`。
    - 后台监听须以**受管后台任务**启动脚本本体；`nohup … &` 放进受管任务会随 shell 退出被回收，`pgrep -f` 会命中沙箱 wrapper 自身命令行产生假阳性，存活判据以心跳日志＋精确脚本进程为准。
    - 本条为流程纪律，不新增写手交付物、不改正文、不接入派工链、不重开任何已收敛结论。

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
