# NUC-COORD 唤醒投递链迁移设计 v2（P1-C，按 LEAD 复核五点修订）

> v2 修订（2026-11-27）：按 LEAD 复核（REVISION REQUIRED）五点逐项落实；v1 作废以本版为准。
> 状态：设计稿 v2，待 LEAD 复核；**未获放行不施工**。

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
2. **导航**：`bsk open <target_url> --session <短码>`（nudge.sh 不导航，此步必须先行）；同步观测确认线程已加载
3. 构造单行消息（§三映射规则）→ `mktemp` 写入临时文件（0600 权限），记录路径
4. 调用 `nudge.sh <临时文件> <短码>`，capture rc＋stdout＋stderr
5. 按 §六映射表判定阶段与状态
6. **assistant 作用域读回**（§四）——仅当判定为投递已确认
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

1. **投递前基线**：记录 `(assistant_count, last_assistant_text_hash)`——DOM 查询 `[data-message-author-role="assistant"]` 节点数与末节点文本 SHA-256
2. 投递确认后（rc=0），进入读回窗口（--wait，默认 300s，步进 15s）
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
6. **fail-closed**：若第 5 步任一写入失败或校验不符 → `FAILED`（why=context_exhausted_handover_incomplete）＋回报既有目标切换流程，**不得**把「重开同一 URL」计为恢复成功
7. **有界重试**：全流最多一次；第二次仍失败 → FAILED

## 六、退出码/阶段→状态映射表（修 v1 缺陷）

nudge.sh 真实 rc 与阶段标记（stderr/stdout 标记串为准，非仅 rc）：

| rc | 阶段标记（stderr/stdout 特征串） | 判定 | WakeEventStore 状态 | 允许后续 |
|---|---|---|---|---|
| 0 | `DELIVERY CONFIRMED` | 投递已确认 | SENT_UNCONFIRMED→(读回)READBACK_CONFIRMED | 进入 §四读回 |
| 0 | `DRY-RUN: …未发送` | 干跑，无副作用 | 不写库 | 仅测试 |
| 5 | stderr 含「自测未过」 | **确定未发送**（预检失败） | 不写库（或 FAILED why=self_test） | 修 nudge.sh 后可重试 |
| 5 | stderr 含「投递未确认」 | **可能已发送但未证实** | SENT_UNCONFIRMED(unverified) | **禁止盲目重发**；人工/读回复核 |
| 3 | 「无 GitHub chip／正文开头不符／正文全长不符／思考未开／paste 回读不符／清场未确认／页面找不到元素」 | 确定未发送（发送前硬校验） | FAILED(why=pre_send_abort) 或不写库 | 修条件后有界重试 |
| 3 | 「思考按钮 disabled＝通道已死」 | 确定未发送＋需迁移会话 | FAILED(why=channel_dead) | 触发 §五恢复流 |
| 4 | `SYNC_DENIED`／`RETRIED_FAIL` | 页面态未知，未发送（composer 可能残留草稿） | 不写库（FAILED 可选 why=page_unknown） | 清场后重试 |
| 6 | 用法/文件错误 | 配置/输入错误 | FAILED(why=usage) | 修调用方 |
| — | composer `SKIP_FILL`（已有本条消息） | 视同已填充 | 不写库 | 继续 chip/发送阶段 |

硬规则：任何「可能已发送」路径 → SENT_UNCONFIRMED 且该 EVENT_ID 禁止盲目重发；「确定未发送」路径方可有界重试。

## 七、可执行控制流（伪代码，修 v1 缺陷）

```text
hook(planner_wake_hook.run_hook):
  解析事件 → store.begin 去重 → 代次门
  session_start(own responsibility)
  rc, result = adapter.run(session=短码, target_url, event_id, wait=300,
                           budget=nudge 420s + readback 300s + slack 60s)
  # adapter 内部完成：导航/临时文件/nudge/阶段判定/读回/上下文耗尽恢复(≤1次)/清理
  session_stop(finally，无论 adapter 结果)      # 停止责任唯一归 hook
  store.transition(按 §六映射) → return

adapter.run:
  navigate(target_url)                          # 步骤②
  write_temp(single_line_msg)                   # 步骤③
  rc, out, err = nudge.sh(tempfile, session)    # 步骤④（超时=预算内 TimeoutExpired）
  classify(rc, err, out) -> 阶段                # §六映射表
  if 阶段==投递已确认:
      baseline = assistant_snapshot()           # §四步骤1
      if readback_loop(wait, baseline): return READBACK_CONFIRMED
      return SENT_UNCONFIRMED(unverified)
  if 阶段==上下文耗尽:
      if retried_yet: return FAILED(context_exhausted)
      native_new_chat_click()                   # 原生点击，无 execCommand
      rewrite_temp(); rc2 = nudge.sh(...)       # 一次重试
      classify(rc2) 同上（不再二次恢复）
      if 投递已确认: capture new_target_url; update_config_and_registry()
                    if update 失败: return FAILED(handover_incomplete)  # fail-closed
      进入读回…
  else: return 按 §六映射                        # 确定未发送→立即返回

stop 责任：adapter 不 stop；hook finally 唯一 stop（重试在 adapter 内同 session 完成，
          不存在「重试前漏 stop」与「双重 stop」）
预算：nudge ≤420s + 读回 ≤300s + 恢复流 ≤300s + slack 60s；超预算＝子进程超时处理（SENT_UNCONFIRMED）
```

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

## 九、明确不做（不变）

不建第二套原生注入；不合并监听器；不删历史文件；不改 WakeEventStore 状态机语义；R15/T3 硬门禁不被本设计覆盖。
