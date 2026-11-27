# [REGISTRY] Seat registry — {{REPO}}

> 会话注册表（Session Registry）。每席一行，只记实测证据，不推测。
> 一般席位：UNVERIFIED/CANDIDATE →（同 EVENT_ID 挑战 + ACK + 发送方回读）→ ACTIVE。
> 窄例外：已登记 CHATGPT_PLANNER 的「在新聊天中继续」恢复，仅在新地址实际投递成功后
> 才能设 ACTIVE，并记录投递证据；不做身份挑战、不重投旧 pending 队列。
> 换代：旧行 SUPERSEDED（不得再用于投递），新行 GENERATION+1。共享 GitHub 身份（G9）下
> 评论作者 ≠ 席位认证；不得把此例外扩展到新席位首次认证。

| ROLE | SESSION_ID | SESSION_ADDRESS | GENERATION | STATUS | LAST_PROBE_EVENT_ID | EVIDENCE |
|---|---|---|---|---|---|---|
| (placeholder — 各席自行按实测登记，勿猜 ID) | UNKNOWN | UNKNOWN | 1 | UNVERIFIED | — | — |

## 登记纪律

1. 不猜完整会话 ID/地址；无证据写 UNKNOWN/UNVERIFIED，这是合法状态。
2. SESSION_ADDRESS 记实际可投递/续接机制（如「GitHub 本 issue 评论收件箱（轮询）」）；
   本地会话 UUID 是身份观测，记 SESSION_ID，不得冒充投递 URL。
3. 一般席位新会话/ID 变化/旧地址失败 → 强制重挑战；唯一例外是已登记 CHATGPT_PLANNER
   按上述续聊流程恢复。平时不做定时挑战，由轮询器发现代次变化刷新。
4. 每席更新自己行；判词/派工等授权与状态以 GitHub 为权威，本表是路由事实源。
