# NUC-COORD 唤醒投递链迁移设计 v4（P1-C，v3 复核五点返修稿）

> v3 修订（2026-11-27）：按 LEAD 二轮复核五项返修清单逐项落实（基线时机/rc 通道分类/恢复失败状态/SKIP_FILL 完整校验/预算对齐）；v2 五点修订与 v1 作废部分以本版为准。
> v2 修订（2026-11-27）：按 LEAD 复核（REVISION REQUIRED）五点逐项落实。
> 状态：设计稿 v4（v3 复核五点返修稿），待 LEAD 复核；**未获放行不施工**。

## 〇、v1→v2 修订对照

| LEAD 复核点 | v1 缺陷 | v2 修订 |
|---|---|---|
| 1 适配层与 nudge.sh 真实 CLI 契约缺失 | 误把逻辑参数（--event-id 等）当成 nudge.sh 已有接口 | 新增 §二「适配层 CLI 契约」：临时文件、先导航、真实参数调用、清理、末行 JSON |
| 2 读回判据误判 | `innerText.includes(EVENT_ID)` 会被自己刚发的用户消息立即命中 | §四改为 assistant 节点作用域读回＋E2E 反例正例 |
| 3 上下文耗尽方案不成立 | 「换 session 重开同一 URL」不能恢复耗尽对话 | §五改为原生新聊天→新线程承载→捕获新 URL→按 generation/ACTIVE 契约更新权威目标；不可安全自动化即 fail-closed |
| 4 rc=5 映射不完整 | 仅按 rc 判状态，混淆自测失败与投递未确认 | §六完整映射表：按 rc＋阶段标记（stderr 标记串）区分六类，任何「可能已发送」→SENT_UNCONFIRMED 禁盲重发 |
| 5 控制流未成文 | 停止/重试/finally 责任模糊 | §七可执行控制流（伪代码）：明确每方 stop 责任、单次重试、总超时预算 |

## 一、调用链（不变，重申）

```
迁移前：planner_wake_hook.py → bsk_gpt_nudge_with_migration.py → bsk_gpt_nudge.py
        （execCommand 注入＋innerText 回读——退役路径）
迁移后：planner_wake_hook.py（hook：事件/去重/代次门/状态机/session 生命周期/预算）
        → nuc_coord_adapter.py（新适配层：导航→临时文件→nudge.sh→阶段判定→assistant 读回→清理→末行 JSON）
        → novel-chapter-collab/scripts/nudge.sh（唯一标准网页投递）
迁移完成处置：bsk_gpt_nudge*.py 转历史归档，不再被现役 hook 调用（文件保留作证据）
```

## 二、适配层 CLI 契约（真实接口，非逻辑参数）

### nudge.sh 真实接口（现役实测）

```
nudge.sh <消息文本文件> <bsk短码> [--dry-run] [--force]
```

- 只投递，**不导航**：目标页面必须已在该短码会话的标签页上打开
- 自带：十项自检（A—J，rc=5 自测未过）、单行校验（rc=6）、chip 挂载、发送前硬校验（正文头/全长/chip/思考四项 rc=3）、点击发送、投递确认轮询 12 次（rc=5 投递未确认）、DELIVERY CONFIRMED（rc=0）
- 输出：stdout 人类可读过程行＋阶段标记串（`ABORT: …（未发送）`／`DELIVERY CONFIRMED`／`SYNC_DENIED`）；stderr 同步告警

### nuc_coord_adapter.py 接口（新适配层）

```
nuc_coord_adapter.py --config <planner_target.json> --target-url <URL>
                     --session <bsk短码> --event-id <EVENT_ID>
                     --wait <读回窗口秒> [--browser <id>] [--dry-run]
```

内部流程（顺序即控制流）：

1. 读 config（load_target 同源解析），校验 target_url/generation
2. **导航＋确认目标线程加载**：`bsk open <target_url> --session <短码>`（nudge.sh 不导航，此步必须先行）；观测确认 URL 含 /c/<conversation_uuid> 且线程内容可读——v4 修订：baseline 采集必须在导航确认之后
3. **baseline 采集（adapter 全责，一次性，发送前）**：assistant_snapshot＝`[data-message-author-role="assistant"]` 节点数＋末节点文本 SHA-256——此刻页面已是目标线程页，基线真实有效（v3 缺陷根除：hook 采集时 adapter 尚未导航，页面不保证是目标线程；hook 不再采集/传入 baseline）；自采 fallback 同样只采一次、仍在发送前
4. 构造单行消息（§三映射规则）→ `mktemp` 写入临时文件（0600 权限），记录路径
5. 调用 `nudge.sh <临时文件> <短码>`，capture rc＋stdout＋stderr
6. 按 §六映射表判定阶段与状态
7. **assistant 作用域读回**（§四）——以步骤 3 的同一 baseline 轮询，仅当判定为投递已确认
7. `rm -f` 临时文件（finally 保证）
8. stdout **末行**输出 JSON：`{"status": ..., "event_id": ..., "evidence": ..., "new_target_url": ...?}`（兼容 run_hook 现役末行解析器）

适配层**永不**执行：session stop（归 hook）、DOM 文本写入（禁止 execCommand）、状态机写库（归 hook）。

## 三、消息格式（单行映射规则）

- 多行模板→单行：分节以「；」拼接；去除 markdown 装饰与空行
- 必含字段：EVENT_ID（回读锚点，不得截断）、claimable_issue_numbers、threshold、label 指引（qoder-plan＋STATUS: CLAIMABLE）
- 截断顺序（超长时）：问候/说明段→任务池解释→保底段（「任务池低于阈值；claimable=N；EVENT_ID=<id>；label qoder-plan STATUS: CLAIMABLE」不可截断）
- 长度上限：UTF-16 ≤500（nudge 硬校验安全余量）
- EVENT_ID 出现次数恰为 1——仅作为读回锚点与判词引用，不做装饰重复

## 四、读回机制（assistant 作用域，修 v1 缺陷）

v1 缺陷：`body.innerText.includes(EVENT_ID)` 会被**自己刚投出的用户消息**立即命中（EVENT_ID 本来就在消息里），不构成 assistant echo 证明。

v2 读回算法：

1. **投递前基线（adapter 于导航确认后、发送前采集一次）**：记录 `(assistant_count, last_assistant_text_hash)`——DOM 查询 `[data-message-author-role="assistant"]` 节点数与末节点文本 SHA-256；hook 不采集/不传入（v4 所有权修订：hook 采集时页面未导航，基线无效）
2. 投递确认后（rc=0），进入读回窗口（--wait，默认 300s，步进 15s），以步骤 1 同一基线比对
3. 每轮：重新查询 assistant 节点集。**确认条件＝(新增 assistant 节点) ∧ (新增节点文本含 EVENT_ID)**。仅 `document.body.innerText.includes(EVENT_ID)` 不构成确认
4. 窗口耗尽未命中 → SENT_UNCONFIRMED（unverified）

E2E 反例/正例（强制）：

- 反例：仅用户消息含 EVENT_ID、无新 assistant 节点 → 状态保持 SENT_UNCONFIRMED
- 正例：assistant 新节点 echo 同一 EVENT_ID → READBACK_CONFIRMED

## 五、上下文耗尽恢复（无 execCommand，修 v1 缺陷）

v1 缺陷：同一 canonical URL 换 session 不恢复容量；旧包装器的「新会话＋execCommand 注入 init」路径退役后必须有无 execCommand 的替代。

v2 恢复流（检测→新线程→承载→新 URL→权威目标更新）：

1. **检测**：满足任一即判定上下文耗尽——①线程 innerText 含「聊天上下文已用完」横幅标记；②nudge rc=3 且 stderr 含「通道已死」标记（后者同时要求迁移会话，一并走本流）
2. **新线程**：原生路径——`bsk snapshot` 取「新聊天」按钮 ref → 原生 `click`（无 execCommand）→ 空白新 composer
3. **承载**：单行消息重写临时文件（内容同 §三），重调 `nudge.sh`——投递后 URL 自动变为 `/c/<新id>`（新线程承载本次唤醒）
4. **捕获新 URL**：`bsk read location.href`
5. **权威目标更新**：按现行 target generation 与注册表契约——config JSON 文件更新（纯文件写，无 execCommand）＋registry 行更新（gh 评论或 registry 文件，按 ACTIVE 配置）
6. **权威目标更新（两阶段协议，落到 planner_wake_hook.py L37-38 现行 config 机制）**：
   - 权威目标唯一来源＝config 文件（canonical `docs/coordination/GPT_PLANNER_BSK_TARGET.json` 或本地覆盖 `.local/nuc/gpt_planner_bsk_target.json`，按 L37-38 现行解析序：canonical 存在即用 canonical）；`GPT_PLANNER_BSK_TARGET.generation`（正整数）为唯一权威代数；**registry（novelUni #21）为诊断数据源（bsk_gpt_nudge.py L229-246 注释明言 diagnostic, not a delivery prerequisite），投递链不更新它、不宣称 CAS**（LEAD 点3：不支持 CAS 的后端不得宣称 CAS）
   - 阶段 A（写入策略按 L37-38 真实解析序，v5 修订——LEAD 点3）：解析序＝canonical 存在（或 local 不存在）即读 canonical。因此阶段 A **双写**：①canonical `docs/coordination/GPT_PLANNER_BSK_TARGET.json`＝分支提交（migration 分支，随迁移线入库）②本地覆盖 `.local/nuc/...`＝原子写（立即生效冗余）。generation CAS：写前重读目标文件现存 generation，大于启动快照即并发冲突→中止进 fail-closed。两处 generation 同源同值（CAS 基线取自 active_target_generation() 同源读取）
   - 阶段 B（canonical 入库，非投递阻塞）：`docs/coordination/GPT_PLANNER_BSK_TARGET.json` 的更新＝一次普通分支提交（按现行分支流提交推送），**不阻塞投递与状态迁移**；未能提交时本地覆盖已承载权威值（L37-38 解析序保证本地覆盖优先生效），差额在下次分支提交补齐——两阶段落盘顺序＝本地覆盖先行（立即生效）→canonical 提交随后（持久化），generation 以**已落盘文件中的最大值**为准
   - **失败状态判定**：新线程投递已确认而阶段 A 未完成 → **SENT_UNCONFIRMED**（evidence=context_exhausted_handover_incomplete），**不得进 FAILED**——wake_event_store.py L38 实测 FAILED→PENDING_SEND 自动重发，会造成同 EVENT_ID 重复唤醒，违反「可能已发送禁盲重发」
   - 仅当能证明新线程消息**确定未发送**时才允许 FAILED
   - 部分成功恢复：阶段 A 完成（本地覆盖已写，CAS 幂等可重跑）→ 下一周期补阶段 B（canonical 提交幂等）；SENT_UNCONFIRMED 保持直至读回或 GAVE_UP
7. **有界重试**：全流最多一次；第二次仍失败 → SENT_UNCONFIRMED（不得 FAILED）

## 六、退出码/阶段→状态映射表（修 v1 缺陷）

nudge.sh 真实 rc 与阶段标记（stderr/stdout 标记串为准，非仅 rc）：

| rc | 阶段标记（stderr/stdout 特征串） | 判定 | WakeEventStore 状态 | 允许后续 |
|---|---|---|---|---|
| 0 | `DELIVERY CONFIRMED` | 投递已确认 | SENT_UNCONFIRMED→(读回)READBACK_CONFIRMED | 进入 §四读回 |
| 0 | `DRY-RUN: …未发送` | 干跑，无副作用 | 不写库 | 仅测试 |
| 5 | **stdout** 含「ABORT: 自测未过，未发送」或「SELF-TEST FAIL」（nudge.sh L154/L160 均 stdout） | **确定未发送**（预检失败） | 不写库（或 FAILED why=self_test） | 修 nudge.sh 后可重试 |
| 5 | **stderr** 含「ABORT: 投递未确认（thread 未命中或 composer 未清空）」（nudge.sh L411 带 `>&2`） | **可能已发送但未证实** | SENT_UNCONFIRMED(unverified) | **禁止盲目重发**；人工/读回复核 |

通道与最终退出码纪律（实测 nudge.sh 源）：
- stdout 与 stderr 由 subprocess capture_output 分开捕获，**先按通道、再按标记串**分类；两类 rc=5 标记互斥且各不出现在对侧通道（已对源核验）
- **全 exit 位点枚举（v4，逐行实测）**：bash 函数内 `exit` 同样终止整脚本——每个 exit 位点都是最终路径。全表：rc6＝L36/L40/L163/L164/L167（usage/文件缺失/含换行，皆顶层，任何页面交互前）；rc5＝L160（自测未过，**stdout** plain echo，顶层，任何页面交互之前）＋L412（投递未确认，**stderr** `>&2`，发送点击之后轮询期）；rc3＝L235（act 内元素未失）＋L303/L318/L332（清场三处）＋L349（chip）＋L364（通道死）＋L369—L372（发送前硬校验四项）——**全部位于发送点击之前**；rc4＝**唯一顶层路径 L254**（初始 composer_state 的 SYNC_DENIED/RETRIED_FAIL，此时尚未填充任何内容、无页面副作用）；rc7＝L267；rc0＝L374 dry-run／L413 DELIVERY CONFIRMED
- 内部函数返回值（SYNC_DENIED/RETRIED_FAIL 字符串经 read_js/act 返回给顶层 case）由顶层 handler 决定最终 exit——适配层分类只看**最终 rc＋该 rc 位点的输出通道与标记串**，不猜内部路径
- 发送点击（L377 click）之后的可能终态**只有两个**：rc0（DELIVERY CONFIRMED）／rc5-stderr（投递未确认）——rc3/rc4 在点击后不可能出现（已对源逐行核验）
| 3 | 「无 GitHub chip／正文开头不符／正文全长不符／思考未开／paste 回读不符／清场未确认／页面找不到元素」 | 确定未发送（发送前硬校验） | FAILED(why=pre_send_abort) 或不写库 | 修条件后有界重试 |
| 3 | 「思考按钮 disabled＝通道已死」 | 确定未发送＋需迁移会话 | FAILED(why=channel_dead) | 触发 §五恢复流 |
| 4 | 唯一顶层路径 L254：初始 composer_state 拿不到页面 | **确定未发送**（尚未填充任何内容、无页面副作用） | 不写库 | 直接重试（无清场义务） |
| 7 | L267：composer 有**别席草稿**（非本条消息） | **确定未发送**（别席草稿占位） | 不写库 | 适配层**禁用 --force**（不得清他席草稿）→ FAILED(why=foreign_draft_present) 交人工处置 |
| 6 | 用法/文件错误 | 配置/输入错误 | FAILED(why=usage) | 修调用方 |
| — | composer `SKIP_FILL`（nudge.sh 现行仅比对「前 16 字符＋总长度」——L258 实证） | **证据不足，不得视同已填充**（前缀＋长度相同正文不同的草稿会被误判并继续发送错误正文） | 不写库 | **双防线纳入本次迁移施工**：①适配层前置完整正文哈希守卫 ②nudge.sh SKIP_FILL 判定升级为完整正文哈希相等（同批施工，E2E 覆盖检查—发送竞态） |

硬规则：任何「可能已发送」路径 → SENT_UNCONFIRMED 且该 EVENT_ID 禁止盲目重发；「确定未发送」路径方可有界重试。

## 七、可执行控制流（伪代码，修 v1 缺陷）

```text
hook(planner_wake_hook.run_hook)  [外层超时 timeout_adapter=1200s，替代现 nudge_timeout=420s；必做验收项，施工时同步改 L83/L145]
  解析事件 → store.begin 去重 → 代次门
  generation_snapshot = active_target_generation()      # CAS 基线（阶段 A 用，来源＝L37-38 解析出的权威 config）
  session_start(own responsibility)
  rc, result = adapter.run(session=短码, target_url, event_id,
                           wait=300, generation_snapshot=generation_snapshot,
                           budget=nudge 420s + 恢复 300s + slack 60s)
  # ★ v5 修订（LEAD 点1/4）：baseline 不经 hook、不经 CLI 参数——adapter 导航确认目标线程后、
  #   发送前自采一次（§二流程步骤3）；解决「hook 在未导航页面采集→传入无效基线」的自相矛盾
  session_stop(finally，唯一 stop 责任；TimeoutExpired 时 subprocess.run 已 kill 子进程，
               finally 照常执行 session stop 与状态归档——三条路径（超时/异常/正常）全覆盖)
  状态归档按 adapter 末行 JSON 的 status+stage 字段（§六映射表）：
    PRE_SEND_TIMEOUT      → FAILED(retryable, why=presend_timeout)      # 发送前超时：证据不同，可重试
    SENT_UNCONFIRMED      → SENT_UNCONFIRMED（读回待定/恢复中/投递未确认）
    READBACK_CONFIRMED    → READBACK_CONFIRMED
    FAILED                → FAILED(retryable 或 terminal 按 why)
  # 修5：外层 1200s ≥ 适配层总预算 1080s——预算走完前 hook 不会先杀
  #      （420→1200 列为必做验收项，施工时同步修改 L83/L145）

adapter.run:
  navigate(target_url)                          # 步骤② 先行
  confirm_target_thread()                       # URL 含 /c/<uuid> 且内容可读
  baseline = assistant_snapshot()               # ★导航确认后、发送前自采（唯一所有权，修1）
  SKIP_FILL 守卫：composer 全文 hash vs 消息全文 hash
      相等 → 视为本条已在（SKIP_VERIFIED，继续 chip/发送）
      不同且非空 → 停止回报（适配层守卫先于 nudge 弱判定；
                  nudge.sh SKIP_FILL 升级完整哈希为本批施工项，见 §六注）
  write_temp(single_line_msg)
  rc, out, err = nudge.sh(tempfile, session)    # ≤420s
  classify(rc, err, out) -> 阶段                # §六通道+标记映射（修2）
  if 阶段==投递已确认:
      if readback_loop(wait=300, baseline): return READBACK_CONFIRMED
      return SENT_UNCONFIRMED(unverified)
  if 阶段==上下文耗尽:
      if retried_yet: return SENT_UNCONFIRMED(context_exhausted_handover_incomplete)  # 修3：不进 FAILED
      native_new_chat_click()
      rewrite_temp(); rc2 = nudge.sh(...)
      classify(rc2)（不再二次恢复）
      if 投递已确认:
          new_url = location.href
          两阶段权威目标更新（generation CAS＋registry 契约，修3）
          if 更新未完成: return SENT_UNCONFIRMED(handover_incomplete)   # 修3
      进入读回…
  if 阶段==确定未发送:
      return FAILED(retryable, why=阶段标记) 或按映射不写库
  超时分支（adapter 自身各阶段超时）:
      发送前超时 → PRE_SEND_TIMEOUT（FAILED retryable）   # 与发送后超时分别归档（修5）
      发送后未确认/读回窗口耗尽 → SENT_UNCONFIRMED
  永不：stop session、execCommand、写 WakeEventStore

预算：nudge ≤420s ＋ 恢复 ≤300s ＋ slack 60s ＝ 适配层 780s；hook 外层 1200s ≥ 780s＋读回 300s＝1080s ✓
```

> §二 CLI 契约同步修订：适配层参数＝--config/--target-url/--session/--event-id/--wait/--browser/--dry-run
> （**无 baseline 参数**——所有权在 adapter，§二流程步骤3 即其采集点）。```

> 注：外层 timeout_adapter 从 420s 改 1200s 属 planner_wake_hook.py 实现项（迁移施工内容，非设计变更）；
> 现值 420s 与 v2 预算不兼容即 LEAD 返修第 5 项——设计按 1200s 对齐，施工时同步修改。```

## 八、测试方案（含 LEAD 补充反例）

### 基线 6 项（迁移前，锁定现行行为）

1 相同 EVENT_ID 去重；2 SENT_UNCONFIRMED→READBACK_CONFIRMED 全链；3 子进程超时；4 session 清理必达；5 上下文耗尽检测；6 相同 EVENT_ID 回读判定

### 迁移后（P1 终验）

7 单行化：多行载荷→合法单行（EVENT_ID 在、长度合规）
8 读回正例：assistant 新节点 echo → READBACK_CONFIRMED
9 **读回反例（LEAD 补）**：仅用户消息含 EVENT_ID、无新 assistant 节点 → 保持 SENT_UNCONFIRMED
10 **rc=5 双相（LEAD 补）**：自测未过→确定未发送；投递未确认→SENT_UNCONFIRMED——两相不得互混
11 上下文耗尽（LEAD 补）：恢复切换到**新 conversation URL＋合法 generation**，非同 URL 换 session
12 旧链退役 grep：planner_wake_hook/hook 现役路径 bsk_gpt_nudge* 零引用
13 CLI 契约：临时文件创建/清理、导航先行、末行 JSON 三字段在位
14 E2E：真实线程端到端（投递确认＋读回确认双证）
15 基线竞态（LEAD 修1）：assistant 回复在投递确认前后快速出现——基线前置后不漏读、不把旧节点当新证据
16 分阶段超时（LEAD 修5）：发送前超时→FAILED(retryable)；发送后超时→SENT_UNCONFIRMED；读回窗口耗尽→SENT_UNCONFIRMED——三态证据不互混
17 重复唤醒防线（LEAD 修3）：handover_incomplete 状态下 store.begin 重入→仍 SENT_UNCONFIRMED，不自动重发

## 九、明确不做（不变）

不建第二套原生注入；不合并监听器；不删历史文件；不改 WakeEventStore 状态机语义；R15/T3 硬门禁不被本设计覆盖；不做范围外功能扩张——但 nudge.sh SKIP_FILL 完整正文哈希化**在本次施工范围内**（LEAD 点4：消除检查—发送竞态，E2E 覆盖）。
