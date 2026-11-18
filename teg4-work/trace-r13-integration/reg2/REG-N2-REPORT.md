# REG-N2 重造报告（集成候选上验证 hash gate）

依据：LEAD 判词 6967850090 §二「REG-N2 必须重造，不能算通过」

## 1. 为什么要重造

原 REG-N2 实测 rc=1，因为该章**已在台账**，`start` 在更早阶段就拒绝，**未到达 hash gate**。
rc=1 不是 hash gate 的行为，不能算通过。

## 2. 重造设计（按 LEAD 六步）

| 步 | 做法 | 结果 |
|---|---|---|
| 1 | 起始状态确保目标章不在 ledger（用第 03 章，events/ledger 全空） | ✅ ledger.json 不存在 |
| 2 | 生成合法 review record 并冻结 card hash | ✅ `record.card_sha256 = 852e2a514a78ded4…` |
| 3 | 修改卡片使当前 hash 与 record 不一致 | ✅ `current = 7e2dba68bc91dd3e…` |
| 4 | 执行 start，确认到达 hash gate 且 **rc=2** | ✅ rc=2 |
| 5 | 验证 events/ledger 无不应发生的变化 | ✅ 见 §3 |
| 6 | 保存 before/after、stdout、stderr、rc、SHA | ✅ 本目录 |

## 3. 前置基线（证明 gate 本身可放行）

在改卡之前，同一 fixture 用合法 record 跑 `start 03`：

```
rc=0
[WAIT_DISPATCH·暂停] 章 03 启动（正文未提取，待写手交付）。
```

然后清空 events/ledger 回到「章不在台账」，再改卡。

## 4. REG-N2 实测结果

```
$ bash chapter_pipeline.sh start 03
rc=2

stdout: PASS — 事实依赖与规划版本可派工
stderr:
[BLOCKED] card_sha256 不匹配，旧 PASS 不得复用
[BLOCKED] dispatch_preflight 审查记录缺失或未通过；不写 start event。
```

**这次确实到达 hash gate**：错误信息是 `card_sha256 不匹配`，
且规划依赖闸已先 PASS（说明走到了审查记录校验这一步）。

## 5. 零副作用

| 项 | 结果 |
|---|---|
| `events.jsonl` 前后 diff | **逐字节相同** |
| `ledger.json` 前后 | **均为 0 字节**（before 0 / after 0） |
| 是否写入 ledger 条目 | **无**（该章从未进入台账） |

## 6. 与期望对照

| 项 | 期望 | 实测 | 结论 |
|---|---|---|---|
| rc | 2 | **2** | ✅ |
| 错误落点 | hash gate | `card_sha256 不匹配` | ✅ |
| events | 零变化 | 逐字节相同 | ✅ |
| ledger | 无条目 | 空 | ✅ |

## 7. 未放宽任何条件

- 未改 gate 代码
- 未改错误码
- 未绕过前置条件（而是正确设置起始状态使流程自然到达被测环节）
