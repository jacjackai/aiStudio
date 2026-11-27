# NUC-COORD 唤醒投递链迁移设计（P1-C 链处置，LEAD 方案一）

> 状态：设计稿，待 LEAD 复核后施工。作者令：GPT 出设计框架（已出），EXEC 按票面裁定实现。
> 依据：#51 深讨线程 LEAD 裁定（方案一：迁移到 nudge.sh，不建第二套 NUC-COORD 原生注入）。

## 一、调用链

### 迁移前（现状，含退役注入）

```
watchdog / hook_command
  → planner_wake_hook.py  run_hook()：事件解析、EVENT_ID 去重（WakeEventStore.begin）、
                          代次门（active_target_generation）、session start/stop、状态机迁移
    → subprocess: bsk_gpt_nudge_with_migration.py（包装）
      → 上下文耗尽时：新建 bsk session + execCommand 注入 init 消息（退役路径）
      → bsk_gpt_nudge.py  send_nudge()：execCommand('insertText') 注入（退役路径）
        + 点击发送 + innerText 轮询找 EVENT_ID（回读）
```

### 迁移后（目标）

```
watchdog / hook_command
  → planner_wake_hook.py  run_hook()：事件解析、去重、代次门、session 生命周期、状态机（不变）
    → subprocess: nuc_coord_adapter.py（新适配层）
      → 组单行消息（含 EVENT_ID 回读锚点）
      → 调用 novel-chapter-collab/scripts/nudge.sh（唯一标准网页投递）
      → 投递确认（nudge 自带：in_thread + composer 清空）
      → 回读轮询：只读 evaluate 检查规划席回复是否 echo 同一 EVENT_ID
    → 上下文耗尽检测：hook 层处理（session stop/start + 重开 URL + 有界重试一次），无 execCommand
  → bsk_gpt_nudge*.py：迁移完成后转入历史归档，不再被现役 hook 调用
```

## 二、消息格式

- nudge.sh 硬约束：**单行**（换行会被当提交键）；UTF-16 长度上限按 nudge 硬校验（≤700，实测安全值 ≤500）。
- 现行 bsk_gpt_nudge.py 的唤醒消息为多行模板（角色/事件/任务池说明分节）。
- 迁移映射：单行化规则＝分节改「；」拼接；去掉 markdown 装饰；**EVENT_ID 必须保留在消息正文中**（规划席回读锚点）；`claimable_issue_numbers`/`threshold` 数字保留；长度超限时的截断顺序＝装饰语→说明段→仅保留「任务池低于阈值＋claimable 数＋EVENT_ID＋label 指引」。
- chip 挂载、发送前硬校验（正文头/全长/chip/思考四项）、投递确认轮询（12 次有界）由 nudge.sh 自带，适配层不重复实现。

## 三、回读机制

- 两类确认严格区分：
  1. **投递确认**＝nudge.sh 的 DELIVERY CONFIRMED（用户消息进入 thread＋composer 清空）——只证明投出。
  2. **读回确认**＝规划席回复正文 echo 同一 EVENT_ID——这才允许状态机迁入 READBACK_CONFIRMED。
- 迁移后回读：适配层在 nudge 投递确认后，于 wait 窗口内（继承 300s）每 15s 用只读 `bsk evaluate`（`document.body.innerText.includes(EVENT_ID)`）轮询线程；命中即 READBACK_CONFIRMED。
- 窗口耗尽未读回＝SENT_UNCONFIRMED（unverified），不得盲目重发。

## 四、状态迁移（WakeEventStore 语义不变）

| 状态 | 触发 | 迁移后差异 |
|---|---|---|
| begin/dedup | store.begin（READBACK_CONFIRMED 跳过；SENT_UNCONFIRMED 重发窗口内跳过；GAVE_UP/超次数跳过） | 无差异 |
| SENT_UNCONFIRMED | nudge 投递确认后先落此态 | 触发源从旧脚本 JSON 改为适配层 JSON（末行兼容 run_hook 解析器） |
| READBACK_CONFIRMED | 读回命中同一 EVENT_ID | 回读实现从旧脚本内置轮询改为适配层只读轮询 |
| FAILED | CONFIG_ERROR/CHANNEL_ERROR/session_start_failed/超次数 | 上下文耗尽重试失败也归 FAILED（带 why） |
| GAVE_UP | 达最大尝试次数 | 无差异 |

适配层输出契约：与现役 run_hook 解析器兼容——stdout **末行**为 JSON，含 `status`（READBACK_CONFIRMED/SENT_UNCONFIRMED/FAILED…）与 `event_id`。

## 五、上下文耗尽处理

- 现行：包装脚本检测错误码后新建 session 并用 **execCommand 注入 init 消息**（退役路径）——迁移后此路径整体消失。
- 迁移后：nudge.sh 报 ABORT/发送失败且线程文本含「聊天上下文已用完」横幅标记时，适配层返回专用错误码；**hook 层**（run_hook）执行：session stop → session start → 重开目标 URL → 有界重试一次（重试仍失败＝FAILED SENT_UNCONFIRMED）。init 消息的注入需求随新会话自然消失（新会话 composer 为空，无需预注入）。

## 六、测试方案（GPT 要求的基线先行）

### 基线（迁移前锁定现行行为）

1. 去重：相同 EVENT_ID 二次调用 → DEDUP_SKIPPED
2. 状态迁移：SENT_UNCONFIRMED→READBACK_CONFIRMED 全链
3. 超时：nudge 子进程超时 → SENT_UNCONFIRMED(unverified)
4. session 清理：finally 中 session stop 必达
5. 上下文耗尽：横幅标记检测 → session 重建路径
6. 相同 EVENT_ID 回读：echo 命中判定

### 迁移后（P1 终验）

7. 适配层单行化：多行载荷→单行合法消息（含 EVENT_ID，长度合规）
8. 回读：只读轮询命中同一 EVENT_ID → READBACK_CONFIRMED
9. 上下文耗尽：横幅检测→重建→有界重试一次
10. 旧链退役：planner_wake_hook 不再引用 bsk_gpt_nudge*（grep 零命中）
11. E2E：真实线程端到端一次（投递确认＋读回确认两证齐全）

## 七、明确不做

- 不建第二套 NUC-COORD 原生注入实现（LEAD 方案一裁定）
- 不把 wait_reply.sh/gh51_watch.sh 与本链合并（职责不同，统一的是身份/游标/错误语义）
- 不删 bsk_gpt_nudge*.py 历史文件（转历史归档，保留证据）
- 不改 WakeEventStore 状态机语义
