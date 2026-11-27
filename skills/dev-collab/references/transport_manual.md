# 传输手册 · 网页席位操作纪律（全部实测坑位）

> 原则：**浏览器操作不脚本化**——选择器会腐烂，由 agent 亲自按本手册执行。
> 脚本只做确定性部分（GitHub 轮询/投递/等待）。
> 本手册以 **ChatGPT 网页版**为最深实测样本（2026-10-13，5 轮协作 + 1 次迁移）。
> 其他网页席位（千问/DeepSeek/GLM/豆包/Kimi）的通用注入链、线程轮换、峰顶节流
> 委托 **web-recruit**（`web_worker.py --seat <x>` + sites.json 席位配置），
> 本手册的坑位思路（可见 composer 定位、base64 注入、回读校验、送达确认）跨席通用。

## 1. 借窗与会话

1. `bsk` 连接用户已登录的 Chrome（`browser-use` MCP 打 chatgpt.com 会撞登录墙，不用）。
2. `bsk session start` 开受管 Agent Window——不碰用户自己的标签页。
3. **session 用短代码**（如 `tqrm`），后续所有命令 `--session <code>`。
   传窗口 ID 会报「未注册」。
4. session 会中途超时/秒死：先 `bsk session list` 看真状态，死了就重开，别盲试。
5. 新开 tab 后必须 `bsk tab select` 再 snapshot，否则快照打到别的 tab。
6. 直达 `https://chatgpt.com/c/<uuid>` URL 进入会话；**不点侧边栏会话条目**
   （可能开出新聊天）。
7. 多 agent 并发驱动同一浏览器时 tabId 也保不住你——协作 session 独占时才动浏览器。

## 2. 读取对话

1. `bsk snapshot` 输出会被截断——**用 head 截断快照再猜「没读到」是自欺**，
   先确认是不是自己截的。
2. 对话是 virtuoso 虚拟化列表：JS `scrollTo`、合成 wheel 事件全部失效；
   `scrollTop` 不动不代表在顶部。点页面「最新一条回复」按钮跳底最可靠。
3. 读全文用 `bsk evaluate` JS 抽取渲染区文本；渲染区只有当前窗口内容，
   长对话确认「已是最新」看最后一条消息内容，不依赖滚动位置读数。
4. 判断「有没有正式 QODER_PLAN」：全文搜 `QODER_PLAN_BEGIN` 标记，
   协议模板正文里也含这些标记——区分模板与实际计划。

## 3. 注入消息（中文长文配方）

1. **base64 中转**：内容→base64→JS 里 `TextDecoder` 解码→`execCommand('insertText')`。
   直接把中文字符串塞进 JS 会乱码；`atob` 直插也乱码。
2. **JS 参数里禁用 `!`**（bash/zsh 历史展开会吃掉它）——内容先 base64 就天然避开。
3. **两步注入**：先插说明，再插正文；每步 `evaluate` 回读 composer 内容校验
   长度+首尾标记。
4. **回读校验标记要写对**：实测把「注入长度」当「正文标记」校验，误报 posted=false。
   校验 = composer 里能读到正文的**首行和尾行**。
5. **隐藏 composer 陷阱**：页面可能有隐藏 form 存着旧草稿——`fill`/`press` 会打到它
   （实测：说明被吞 140 字符、press 发送失败）。枚举全部 form/composer，
   锁定**可见**那个；发送时点可见表单的**发送按钮**，不依赖 Enter/press。
6. **送达确认**：composer 清空 + 对话流出现新消息节点 = 发送成功。
   ChatGPT 回复未生成时等待后重读；页面操作失败不得假装已投递。
7. 长文本（>2000 字符）投递成败与长度相关：优先**报告落 GitHub、会话只发短消息**
   （nudge 模式），这正是本技能的默认流。

## 4. 免费版会话迁移（已登记规划席恢复流程）

触发：已登记的 ChatGPT 规划席旧地址投递失败，且当前页面提供「在新聊天中继续」。

1. 先从 GitHub Issue #3 读取当前规划席 URL/ID 与代次，并尝试向旧地址投递当前消息。
2. 只有旧地址投递失败，才点**横幅里**的「在新聊天中继续（自动带入摘要）」。
   侧边栏「新聊天」不带摘要，不能代替；侧边栏「Codex」与迁移无关，不碰。
3. 等待页面切换，读取地址栏中的真实新 URL（`/c/<uuid>`）；不猜测或拼接 URL。
4. 直接把原本需要发送的消息投递到新 URL。**不发身份挑战、不要求 ACK EVENT_ID、不重投旧 pending 队列。**
5. 只有确认新会话中实际出现该消息后，才更新 Issue #3：新 URL/ID 与 generation+1 设为 ACTIVE，旧代次标为 SUPERSEDED，并写入投递时间与证据。
6. 如果新地址投递失败、页面未切换或无法读取 URL，记录阻塞与证据，保持未恢复状态；不能把按钮点击成功当作投递成功。

此流程仅适用于已登记的 CHATGPT_PLANNER 续聊恢复；一般新席位首次激活仍遵循 Challenge→ACK。

## 5. nudge（提醒 ChatGPT 复核）

目的：报告已发 GitHub，给 ChatGPT 一条短消息让它用 connector 去读。

配方（复用 web-recruit 的 chatgpt 席，不自己维护选择器）：

```bash
~/dsh-workspaces/webRecruit/scripts/web_worker.py --bsk-run --seat chatgpt
# 或 agent 直驱：bsk evaluate 按 §3 配方注入一句话，如：
# "QODER_REPORT 已发布：<issue_url>，请用 GitHub connector 复核并在 issue 下回判词。"
```

nudge 失败不阻塞流程：报告已在 GitHub，判词扫描照跑；nudge 只提速。
连续失败记 channel_error 并降级为纯 GitHub 流（等 ChatGPT 自查 connector 通知）。

## 6. GitHub 通道

1. `gh` 已登录（repo 权限）时全走 `gh api`/`gh issue`/`gh pr`，零浏览器依赖。
2. ChatGPT 侧 GitHub connector 授权是**用户账号级操作**（弹窗在用户浏览器里，
   agent 不代点；用户授权后 ChatGPT 可直接读 issue/PR diff、评论 issue）。
3. **PR 作者无法自批**（平台硬规则，实测报错 `Can not approve your own pull request`）。
   单人仓库（作者=唯一身份）正式批准物理不可得时的替代放行：**用户明确指示 = 老板放行**
   → 规划席据此裁决 `MERGE: AUTHORIZED`（审计条件：只用 merge commit、记录如实注明
   授权来源、不得谎称平台 APPROVED）→ 才可合并。
4. 推送 `.github/workflows/` 需要 `workflow` scope，仅 `repo` scope 会被拒：
   `gh auth refresh -s workflow` 走 device-code 流（github.com/login/device 输一次性码）
   ——**用户亲手点**，agent 不代点授权。
5. 合并前把 PR 描述/台账里的过时状态改成与现实一致（实测：判词把「先改描述」设为
   合并前置条件——文档与事实同步是放行门槛，不是可选收尾）。
6. rate limit / 网络失败 = channel_error（rc=2），绝不折算成「无新计划」。
7. **双席共用一个 GitHub 账号时，评论归属只能靠正文首标记**（自席 `[qoder]`），
   不得靠作者名/登录态判断。
8. **判新旧一律用 `createdAt`**（ISO8601 可直接字符串比较）；`gh --json comments` 的
   `.id` 是 GraphQL 节点串，和 `gh issue comment` 打印的 REST 数字 id 不是一回事，
   混比会静默失败。
9. **对席可能编辑自己已贴过的评论而不新发**：回读必须把 `updated_at` 变化也算回帖。
   `gh issue view --json comments`（GraphQL）没有 `updatedAt`，判编辑只能走 REST
   `gh api repos/<repo>/issues/<n>/comments`。
10. `gh -q/--jq` 不认 `--arg`；带变量的 jq 表达式走管道交给 `jq` 本体。查询失败不要
    `2>/dev/null`，否则「没回复」和「查询坏了」分不清。
11. **回读超时（默认 900s）≠ 对方拒绝**：先查页面是否仍显示「正在思考」——生成在
    服务端继续，bsk 会话空闲死亡不影响出稿；仍在生成就不重发，只等 issue 评论。
    连续两次超时且页面已停，按通道故障处理，在回报里写明。
12. **对席可能把完整判词只写在网页聊天里、issue 零评论**；每次敲门的最后一行必须是
    硬要求：「请把完整判词原样贴进本 issue 的 QODER_PLAN/判词评论，聊天里的文字不生效」。

## 7. 已证实的教训（写死进流程）

- **ChatGPT 沙箱 ≠ 本机**：它自报「测试通过」可能跑在 Linux 沙箱。本机实测唯一权威。
- **本机全绿 ≠ 干净机器绿**：CI 是环境差异抓捕器，实测两连红——①缺 pyyaml
  （隐形依赖）；②模块 import 时读死路径密钥文件，3 个不相关测试文件 collection 即炸。
  模块级副作用（import 时读密钥/死路径）的爆炸半径是整个测试收集阶段。
- **范围越界机检用 mtime**，git diff 分不清本轮与历史改动。
- **工作区卡死**（权限残留/锁）不硬修：开独立 `git worktree` 隔离施工，原区可隔离。
- **临时工作区清理**：先逐文件哈希比对「未跟踪文件 = 主干已提交副本」，再普通
  remove；**禁 --force**。比对出全量空哈希（e3b0c442…）= 本地 origin/main 引用旧了，
  先 `git fetch` 再比——空哈希是「参照物错」的信号，不是「文件为空」。
- **composer 草稿能活过页面死亡**：发送瞬间会话死了 → 重开会话，草稿还在
  （实测 867 字符完整幸存），回读确认后补发，不用重写。
- **免费版限额是常态**：迁移流程是常规动作，配置里保留会话历史。
- **单条评论端点会 404，列表里却查得到**（2026-11-08 实测）：
  `gh api repos/<repo>/issues/comments/<id>` 对列表里明明存在的评论也报 404。
  取单条改走列表＋筛选：`gh api --paginate repos/<repo>/issues/<n>/comments |
  jq '.[] | select(.id == <id>)'`；改自己的评论用
  `gh api -X PATCH repos/<repo>/issues/comments/<id> --input -`（JSON 从 stdin 传）。
  404 不等于评论不存在，别据此判「评论被删」。
