---
name: gpt-web-handoff
description: 与 ChatGPT 网页席（LEAD）协作交接的会话纪律。当需要向 GPT Web/LEAD 发送报告并等待其裁定、担心"监听器把会话占住导致发送失败"、在协作中途回来继续工作前需要确认"用户是否已亲自插话产生新断言"、或 Chrome/BSK 通道不可用需要改走 ZCode 内置浏览器时使用。核心是「发完再等、一次性等待、不常驻轮询、动手前先扫指纹、不抢 LEAD 的 GitHub 工作、协作期间电脑不休眠、两通道监听」。触发：BSK 协作、GPT 交接、会话忙、session_busy、监听器、轮询、插话、新断言、分工边界、内置浏览器、Chrome 关闭、防休眠、看门狗、GPT 没回复。
---

# GPT Web Handoff — 与网页席协作的会话纪律

## 0. 这个技能解决什么问题

用 BSK 驱动 ChatGPT 网页席协作者时，最容易犯的两个错，都会让协作停摆：

1. **开了常驻监听器**，它每 15 秒 snapshot 一次；等我要真正发送报告时，BSK 报
   `session already has an unfinished command` / `session_busy`，发送失败。
2. **没有主动等待**，发完报告就去干别的，而 GPT 只落盘、**不会主动通知**，
   结果报告躺在页面上没人处理，协作静默停滞。

这两件事同时源于一个错误认知：**把「监听」当成一个长期后台服务**。
实际正确形态是：**监听是一次性的、短命的、发完报告才开始、拿到回复就退出。**

## 0.5 决策不上升（跨模型协作通则；Jack 2026-12-06 定）

协作中的执行层决定**不交用户**：主导方先写下自己的独立意见，只把任务与事实发给对方、请它先独立判断，再对比、定案、直接执行，只向用户报结果。花钱、人选、授权、对外承诺，以及项目机制里明文规定的人审闸门，仍归用户（不催）。完整做法见 `dev-collab` 与 `github-relay-collab` 技能的「决策不上升」一节。

## 1. 铁律（违反就会重现 session_busy）

| # | 铁律 | 原因 |
|---|---|---|
| R1 | **先发报告，后开等待。** 顺序不可颠倒。 | 等待期间 BSK 独占会话，发送必然失败。 |
| R2 | **等待用一次性脚本，拿到回复立即退出。** 不常驻。 | 常驻监听器会长期占住会话。 |
| R3 | **同一时刻只允许一个等待实例**（flock / mkdir 锁）。 | 多实例并发轮询 = 互相抢占。 |
| R4 | **发送前若发现等待器在跑，先让它正常退出**（`kill -TERM`，脚本有 trap 会自动释放锁）；只有它确实不响应时才用 `kill -9`。 | 强制杀进程不是常规操作，可能留下未清状态。 |
| R5 | **等待必须有超时**，超时明确报告「未收到回复」，不得无限挂起。 | 防止整轮停滞。 |
| R6 | **不把「已在本地落盘的回复」当成新回复**：等待前先记录当前 hash 作为 baseline。 | 否则会立刻误报。 |

## 2. 标准流程

```
① 完成任务与本地验收
      ↓
② 【插入前扫描】比对会话指纹（§2.5）
      ├─ 一致 → 直接进入 ③
      └─ 不一致 → 先读增量，判断是否需要我执行
                 （需要 → 结合新断言执行，结果并入本轮报告）
      ↓
③ 发送报告（bsk cooperate sync → step fill → step click 发送）
      ↓
④ 发送确认（composer 清空 / 出现「停止」按钮 / 正文以 StaticText 出现）
      ↓
⑤ 启动一次性等待（前台或后台均可，但必须是一次的）
      ↓
⑥ 拿到回复 → 读内容 → 处理 → 本轮结束，等待器已自行退出
      ↓
⑦ 【离开前存基线】记录会话指纹（§2.5），供下次插入前比对
```

对应脚本：`scripts/wait-lead-reply.sh`

```bash
# 前台等待（推荐，最多阻塞 timeout 秒）
bash system/skills/gpt-web-handoff/scripts/wait-lead-reply.sh \
    --session <sid> --timeout 600 --interval 15

# 后台等待（需要继续做本地事时）
nohup bash system/skills/gpt-web-handoff/scripts/wait-lead-reply.sh \
    --session <sid> --timeout 900 > /tmp/gpt-novel-wait/out.log 2>&1 &
# 之后用 bash_output 或读 /tmp/gpt-novel-wait/lead_reply.txt 取结果
```

退出码语义：

| rc | 含义 | 应对 |
|---|---|---|
| 0 | 收到新回复，正文写入 `lead_reply.txt` | 读取并处理 |
| 2 | 超时未收到 | 报告 LEAD 无响应，或延长超时重试一次 |
| 3 | 会话/BSK 守护不可用 | 按 `system/seat-operations-manual.md` §2.1 修守护后重试 |
| 75 | 已有等待实例在跑 | 先杀掉旧的，不要并发 |

## 2.5 插入前扫描：用户可能亲自插过话

**这是本技能最容易被忽略、后果最严重的一条。**

协作期间，用户随时可能自己打开那个标签页，直接和 GPT 对话。这会带来两种后果：

1. **GPT 可能产生我从未见过的新断言**（改需求、加约束、撤销授权、修正方向）；
2. **我的下一步动作可能基于已过期的前提**。

如果我不检查就继续干，就会出现「按旧指令做完、才发现需求早改了」的返工。

### 为什么不能靠「我记得上次是什么」

GPT 不会通知我，页面也不会提示「有人插过话」。**唯一可靠的办法是比对指纹。**

### 操作（每次动手前、每次离开前各一次）

```bash
# ① 离开前：记录基线（收尾后立刻做）
bash system/skills/gpt-web-handoff/scripts/fingerprint-lead-turns.sh --session <sid> --save

# ② 回来动手前：比对
bash system/skills/gpt-web-handoff/scripts/fingerprint-lead-turns.sh --session <sid> --check
```

指纹口径是**最后 N 轮（默认 6）的可读文本，同时覆盖「你说：」和「ChatGPT 说：」两侧**——
因此用户自己插的那句话也会改变指纹，这正是要抓的东西。

### 判定与处置（三种情况）

| rc | 含义 | 处置 |
|---|---|---|
| **0** | 指纹一致，中间没人插话 | **直接继续**，按原计划推进。 |
| **1** | 指纹不一致，会话有变化 | **必须先读增量**，按下表分流。 |
| **3** | 无基线 / 会话不可用 | 先建基线或修守护；**不确定时按「不一致」对待**。 |

**rc=1 时的分流（关键决策）：**

读到新内容后，**先判断这条断言是什么性质**——不同性质的动作完全不同，不能一律"执行"：

| 断言性质 | 动作 |
|---|---|
| **新增需求 / 新增约束** | 重新评估影响后执行；无法安全执行时报告并停下。 |
| **撤销授权 / 明确停止 / 取消任务** | **立即停止受影响的操作**，不再继续做原任务。不做、不补做、不改道做。 |
| **含义不明确**（看不懂是否撤权） | **暂停相关操作**，交 LEAD 裁定；不猜着继续。 |
| 与当前任务无关（用户在聊别的） | 记录已阅，不执行，不打扰。 |

**「撤销授权」绝不能理解成「继续执行某项任务」**——它的语义就是立刻停手。
把撤权当成新需求去"执行"，是本技能最危险的误读。

### 停止之后的报告怎么写

```
【因新断言中止】期间收到 X（撤销授权/停止指令），已立即停止 <原任务>，
未继续执行。当前状态：<已完成的最后一步>。<是否需要回滚/清理>：<是/否>
```

不得把"已停止"写成"已完成"，也不得为了维持进度继续推进。

### 铁律

| # | 铁律 |
|---|---|
| R7 | **动手前必扫指纹**（rc=0 才直接继续）。不扫就是赌用户没插话。 |
| R8 | **按性质分流，不一概"执行"**：新增需求→评估后执行；撤销授权/停止→**立即停手**；含义不明→暂停并交 LEAD。 |
| R9 | **离开前必存基线**（`--save` 会同时存 hash 与文本，供下次出真增量）。 |
| R10 | **不把「指纹一致」当成「GPT 没变」**：它只证明最后 N 轮没变；更早的历史若被编辑，本机制抓不到（已知边界，不假装覆盖）。 |
| R10a | **基线与状态文件按 session 隔离**：不同会话各存各的，绝不用 A 会话的基线判 B 会话。 |

### 脚本能力边界（如实说明，不夸大）

| 能力 | 实际行为 |
|---|---|
| `--save` | 保存**两份**：`last_fingerprint.<sid>.txt`（hash）+ `last_fingerprint_text.<sid>.txt`（全文） |
| `--check` rc=0 | 只比 hash，一致即返回 |
| `--check` rc=1 | **真的算 diff**：用 `diff -u 旧文本 当前文本`，把 `+`/`-` 行打印出来并写入 `fingerprint_diff.<sid>.txt`。旧文本不存在时（老版本只存了 hash）降级为打印当前全文，并提示今后用 `--save` |
| `--check` rc=3 | 会话不可用、无基线，或 **diff 自身执行错误**（rc>1）——此时清除不可信增量文件，不报告任何"增量" |
| `--check` rc=64 | **session id 非法**（只允许 `A-Z a-z 0-9 _ -`，长度 ≤64）。直接报错退出，**不做字符替换**——替换会让不同 session 映射到同一文件，制造串档 |
| 状态文件 | 全部带 `.<session>.` 后缀，**不同会话互不干扰** |
| 覆盖范围 | 只覆盖最后 N 轮（默认 6）；更早历史被编辑检测不到 |

### 为什么 session id 要严格校验而不是替换

`--session` 来自外部输入。若允许 `/`、`..` 等字符直接拼进路径，状态文件会写到预期目录之外；
若改用"替换非法字符"，`a/b` 与 `a_b` 会落到同一文件，两个会话的基线互相覆盖——
**这比报错更危险，因为它静默出错**。所以选择：不合规就拒绝。

## 3. 发送时的正确姿势

```bash
export PATH="$HOME/.local/bin:$PATH"

# 1) 取 context 与 composer 引用（一次 sync，避免两次 sync 状态错位）
BSK_SCOPE=bjql bsk cooperate sync --session bjql > /tmp/sync.json
# context_id 是顶层字段，observation_id 也是顶层字段；
# 严格动作（navigate 等）需要 --observation，普通 fill/click 只需 --context。

# 2) 填内容
python3 -c "
import json
v=open('/tmp/msg.txt',encoding='utf-8').read().rstrip('\n')
open('/tmp/p.json','w',encoding='utf-8').write(json.dumps({'ref':'@eNNN','value':v},ensure_ascii=False))
"
BSK_SCOPE=bjql bsk step --session bjql --context <ctx> --action fill --params "$(cat /tmp/p.json)"

# 3) 发送（按钮 ref 每次都要重新 snapshot 取，不要复用旧的）
SD=$(BSK_SCOPE=bjql bsk snapshot --session bjql 2>/dev/null \
     | grep -oE '@e[0-9]+ button "发送"' | head -1 | grep -oE '@e[0-9]+')
printf '{"ref":"%s"}' "$SD" > /tmp/s.json
BSK_SCOPE=bjql bsk step --session bjql --context <ctx> --action click --params "$(cat /tmp/s.json)"
```

### 3.1 发送成功的三条判据（任一即可，建议全查）

1. composer 变为 `[empty]`；
2. 出现「停止」按钮（GPT 开始生成）；
3. 正文以 `StaticText "..."` 形式出现在对话区，并伴随 `复制消息` 按钮。

> 只看到 `[filled]` 不能判定成功。
>
> **包装器（2026-11-28）**：`scripts/knock_and_verify.sh <消息文件> <短码> [--force]`＝nudge＋交付核验一体——只有出现 `DELIVERY CONFIRMED` 才退 0；ABORT 退 3（stderr 带原因）、未知态退 4。调用链不得再以管道（如 `| tail`）吞其退出码——半天零进展事故的代码级根治。ABORT（线程劣化）时走 §2「新聊天」重开流程再投。

## 3.5 通道梯子：ZCode 内置浏览器 → BSK → 纯票面（作者令 2026-12-17 改向；原 2026-11-28 版为 BSK 优先）

联系 LEAD 的通道按侵入程度从低到高排，**上一级不可用才降一级，不得跳级**：

| 级 | 通道 | 何时用 | 能收到什么 |
|---|---|---|---|
| 1 | **ZCode 内置浏览器**（browser-use `iab`） | **默认**——自带同一个 ChatGPT 账号的登录态，完全不依赖 Chrome，**不会弹 Chrome 借窗** | 线程回复＋票面评论 |
| 2 | BSK（Chrome＋扩展，§3） | 内置浏览器不可用时（视口 0×0／面板未渲染＝C11、宿主异常）才用；**会借窗弹出 Chrome**，用前知会作者 | 线程回复＋票面评论 |
| 3 | 纯票面（只有 `gh`） | 1、2 都不可用时的降级兜底 | **只能收票面评论**——LEAD 常只回线程不发票（见下），此级会漏裁定 |

**铁律**：

| # | 铁律 |
|---|---|
| C1 | **默认走内置浏览器；BSK（会弹 Chrome 借窗）只在内置浏览器不可用时用；两者都不行才纯票面，且不要让作者去重开 Chrome**（2026-12-17 作者令「为什么不使用内置浏览器」改向；2026-11-28 原令「用你自己的内置浏览器」）。曾因直接降级纯票面，漏读了 LEAD 已在线程里出具的裁定。 |
| C2 | **LEAD 常只回线程、不发 #51**（2026-11-28 实证：LEAD 在线程出具复核裁定并声明「没有发布 #51 评论」）。线程裁定必须由 EXEC **原文转录上票**，标题注明「代录」并写明「LEAD 本轮未发布 #51 评论、未修改 GitHub 对象」——否则通道一断裁定就丢。 |
| C3 | 内置浏览器标签页随 ZCode 进程退出而消失；会话重开后先用 `browser.tabs.list()`＋`browser.user.openTabs()` 核对，没有再开，不要凭记忆复用旧 tab id。 |

**受测模块**（2026-11-29 建，同日按 LEAD 复审判词返工、再按真页面三次核对改出标签名无关版）：`scripts/lead_channel.mjs` 把本节 C4—C11 的流程做成受测实现——发送前校验 `sendVerified`（含发送锁：同一时刻只允许一个写者）、线程续接 `continueThread`、等回复 `waitForReply`、提取 `extractReply`，防休眠看门狗 `createWatchdog`／`withWatchdog`／`installSignalCleanup`，平台时钟自检 `platformClockProbe`。页面判定逻辑一律复用 `chatgpt-web-composer-inject/scripts/composer_verify.js`；契约测试在 `scripts/test_lead_channel.mjs`（假 tab／假时钟／假进程／假信号总线，CI 里跑），信号路径另有真实独立子进程测试 `scripts/test_lead_channel_signal_child.mjs`（SIGINT／SIGTERM × 有／无宿主处理器，真实 node 子进程＋真实信号＋平台中立的 sleep 替身进程，CI 可跑）。假页面测试只证明流程契约，不等于真页面验收；LEAD 终审之前，下面这份配方代码仍是操作口径。

**关键设计（LEAD 2026-11-29 复审判词落地）**：

1. **轮次锚点按 DOM 结构，不按消息原文，也不依赖标签名**。每轮开头是一个「叶子元素、文字恰为『你说：』／『ChatGPT 说：』」的元素（真页面 2026-11-29 三次核对：它会在 `<h4 class="sr-only">` 与 `<span class="…conversation-print…sr-only">` 之间变），每轮恰好一个，正文与标签同容器；找不到这套结构就显式报错（`TURN_LABELS_NOT_FOUND`／`TURN_STRUCTURE_UNEXPECTED`），不退化成猜。`sendVerified` 返回 `anchor`（`anchor.userText`＝最后一个用户轮次的正文**全文**，不截 80 字——前缀会碰撞），`waitForReply`／`extractReply` 每轮轮询都带它核对「最后一个用户轮次确实是那条」；对抗用例：基线后插入前 80 字相同、后缀不同的消息 → `anchorMismatch`，不认领它的回复。消息里**别出现单独成行的「你说：」／「ChatGPT 说：」**（会渲染成标题、破坏轮次判定，模块 fail-closed）；**不要连续重发两条完全相同的消息**（送达证据分不出来）。
2. **送达证据**＝composer 已清空＋（最后一个回复之后的用户轮次比发送前多 1，或回复已挂出且最后一个用户轮次确实是新的一条）；取证要「时间预算用尽**且**至少看够 3 轮」。证据不成立 → `SEND_UNCONFIRMED`，绝不重发。
3. **发送锁是目录锁，落位＝mkdir 原子创建**：同一时刻只允许一个写者——目录创建成功即得手（锁已在位必然 EEXIST，得手者唯一）；新鲜度以锁内 `at` 为权威。过期锁不在这里清——回收只走下条的目录锁三件套。
4. **过期锁的回收＝目录锁三件套（跨进程无洞）**，五审判词指出的「迟到者抢走门」交错已按此堵住：**回收权门**（`.recycle`，O_EXCL）＋**心跳**——持门期间每秒重写门内 `at`，其他回收者只在门 at 距今 >5 秒＝持有者进程死亡时才收回重占（活门抢不走，死门可收回重占）；门内**重新核验**过期（核验与搬走之间既没有别的回收者——门串行，也没有创建者——锁在位则创建者必然 EEXIST）；**目录 rename 原子搬走**过期锁＋同步核验＋mkdir 落位（得手者唯一；四审废弃的是文件级 rename 清场，本版回收由目录级 rename 把过期锁整体原子搬走）。恢复路径靠目录 rename 的 ENOTEMPTY 天然屏障收敛到「恰一个有效持有者」。确定性交错测试用可注入 io 的接管核心（`takeOverStaleDirLock`）模拟四类交错——原交错恢复／迟到搬走别人新目录／restore 遇空目录／正常接管；另有 5 独立进程×3 轮的真实 OS 确认（见实测表）。
5. **续接只认横幅容器**：先定位「聊天上下文已用完」标题（恰好一个），从它往上找含「新聊天」的最近容器，只在该容器里数和点；标题不唯一／容器定位不到／目标不唯一都有独立错误码。
6. **看门狗时钟**：`os.uptime()` 在 macOS 是墙钟算的（`time(NULL) − KERN_BOOTTIME`），机器睡它也走——不能用它判休眠。签到经 python3 读 `CLOCK_MONOTONIC`（记相邻检查的实际起始，跨进程可比）与 `CLOCK_UPTIME_RAW`（手册语义：睡眠时不增长）交叉核对；对不上（或读不到）→ `clockSkew`，一律计违规。**如实边界**：「睡眠时不增长」是手册语义，本机未做真实睡眠验证（作者 2026-11-29 裁定不再进行、就此终止）——`clockSkew:false` 表示「没发现对不上」，不是「机器一定没睡过」。防休眠靠 caffeinate，不靠这条检测。`platformClockProbe()` 用多个独立 python3 进程核「跨进程可比、增量与墙钟一致」。
7. **间隔纪律（T5 严格小于）**：`maxGapMs` 默认 240000，配置值必须 <300000（恰好等于也算迟到）；`pollMs` 是给调用方排程的建议值，必须 <maxGap。每次签到还核验 caffeinate：没有有效 PID（缺失／非法）显式报 `missing` 并计违规，不报健康；PID 在时核验进程仍在、命令行身份与登记一致（不在／探测不了／被替换／没登记身份都显式报告并计违规）。
8. **收尾三步不省**（arm 对残留、release、信号路径同一套 `stopOwned`）：探测（僵尸＝已退出）→ 核身份（没有登记身份绝不杀——`identity-unregistered`，PID 保留交人工；对不上＝pid 被复用，也绝不杀）→ SIGTERM 后轮询确认退出；确认不了就保留 PID 与现场并报 `RELEASE_UNCONFIRMED`，绝不假装成功；`withWatchdog` 把清理失败当失败（fn 的错为主、清理的错挂 `suppressed`）。SIGINT／SIGTERM 到达先精确收尾本轮 caffeinate：release 确认完成之前拦截器持续吞掉重复信号；**release 未能确认退出时控制权不交回**——保留拦截器、保留 PID 与现场、显式报错、不转发信号（把清理尝试当清理成功是三审点名的缺陷）；正常路径的 release 未能确认退出（`stopped:false` 或抛错）时**同样保留拦截器、PID 与现场、不恢复宿主处理器**，错误如实抛给调用方、由它决定重试或退出（四审 P1：此前只写了信号路径，正常路径的失败分支会撤拦截器，已修）；确认完成后才卸下拦截、装回宿主原有处理器并代为调用（原来没有就重发默认信号）。宿主处理器用 `process.rawListeners` 保存与装回，`once()` 的一次性语义原样保留（三审 P1 点名「文档承认未实现不等于满足要求」，现已实现并有真实子进程 once 变体测试）。caffeinate 由 `arm` 起自己的（绝对路径 `/usr/bin/caffeinate`，等 spawn 事件确认），TTL 只是崩溃兜底。

**真页面实测记录**（EXEC 在 LEAD 线程上实测，逐次追加）：

| 路径 | 实测结果 |
|---|---|
| `sendVerified`（返工后） | 2026-11-29 通过：新对话首条消息 `sent:true`（思考开关默认关，模块打开并复读确认；两个 URL 被链接化、正文归一化；总耗时 1.7 秒）。同日第二次真实敲门（01b38ac 版）报 `SEND_UNCONFIRMED`——消息其实送达一次、模块没重发，根因是该页面状态下 `<h4>` 标签整个从 DOM 消失（轮次结构认不出，fail-closed 正确），由此做了标签名无关的第三次修正；修正版（683c755）已在真页面一次通过：`sent:true`、证据 `how=turn-after-last-reply`、全文 anchor 取出、总耗时约 4 秒——即 LEAD 三审判词认可的「本条消息已抵达」那次发送的对账三件套。a4dfc90 版真页面**再次**一次通过（`sent:true`、证据同构、全文 anchor、约 4 秒）；ebb97e7 版真页面第三次发送一次取证成立（`sent:true`、证据同构、全文 anchor、约 3.9 秒）——三次真实发送均为一次取证成立。 |
| `continueThread` | 2026-11-29 通过（返工前的实现）：横幅「新聊天」恰好 1 个 → 点击 → 2.5 秒后 URL 变、页面出现「接续自」。返工后限定容器版本未在真页面再跑。 |
| `waitForReply` | **流式期等待语义已由 LEAD 五审判词裁定**：`generating===true` 时的结构异常在预算内继续轮询（结构恢复后照常核对锚点与稳定性），`generating===false` 的结构异常仍立即如实返回；基线阶段结构异常仍立即 fail-closed；`ANCHOR_MISMATCH` 立即终止；超时带回最后的结构异常 reason（`lastStructureReason`）。真页面到达窗口：三审窗口跨两次调用共 28 次检查，流式生成中与一次瞬时结构异常期间如实 fail-closed（当时语义，未猜、未误判命中），回复完成后用同一锚点 `extractReply` 交叉提取成功（2183 字）；四审回复窗口 12＋10 次检查，第二次遇流式期的瞬时结构异常如实返回 `TURN_STRUCTURE_UNEXPECTED`；五审回复窗口 11＋15 次检查，第二次又遇流式期异常如实返回——该行为按上述裁定已改。「等一条真正新到达的回复并 done:true 命中」继续挂起，待下一轮回复补。 |
| `readTurns`（标签名无关版） | 2026-11-29 在真页面核对：labels 4、轮次序列 UAUA、`containersOk` true、锚点取出敲门全文。 |
| 看门狗 | 2026-11-29 真进程六步全绿：release（真 SIGTERM＋确认退出、`already-gone` 如实报）、arm（真 caffeinate＋核身份＋记时钟）、checkIn（按时、mono/awake 与墙钟三方吻合）。签到超时 1 次（间隔 683 秒，如实计违规——那次是 EXEC 前台跑了一条十几分钟的命令）。`installSignalCleanup` 未在真页面宿主进程上实测——真实独立子进程信号测试已覆盖（SIGINT／SIGTERM × 有／无宿主处理器，CI 可跑）。 |
| `platformClockProbe` | 2026-11-29 通过：4 个独立 python3 进程，mono／awake 与墙钟最大偏差 13.75ms。 |
| `acquireSendLock`（跨进程回收，非真页面） | 2026-11-29 真实多进程直测：5 个独立 node 进程同时接管同一把过期锁 ×3 轮——每轮恰好 1 个得手、4 个 `SEND_LOCKED`、无 claim／recycle 残件；另有过期门／新鲜门的对照单测。测试脚本 `scripts/test_lead_channel_lock_child.mjs`。 |

**实测得到的页面事实**（已写进模块与测试）：

1. 线程变长后页面会卸载较早的轮次（一次发送前后正文 4281 → 2252 字）——所以送达证据只看末尾，不看全页。
2. 回车后那一瞬页面在忙，头一两次读取明显变慢（平时 10ms 量级）——取证要「预算用尽且看够 3 轮」。
3. 用户轮次、回复、页脚的标记逐字是「你说：」「ChatGPT 说：」「ChatGPT 可能会出错」；轮次标签与正文同容器，标签元素不依赖标签名——它会在 `<h4 class="sr-only">` 与 `<span class="…conversation-print…sr-only">` 之间变（2026-11-29 三次核对），每轮恰好一个「叶子元素、文字恰为『你说：／ChatGPT 说：』」的元素。
4. 横幅标题文字恰为「聊天上下文已用完」（`h3`），往上第 2 层容器里是「新聊天」「升级至 Go」两个按钮。
5. 新对话的标题就是第一条消息（消息原文在正文里会出现三次）；发出第一条消息后 URL 还会再变一次。
6. 新对话的思考开关默认是关的；消息里的 URL 会被链接化（发送前按 composer_verify 规则归一化）。
7. 页面 DOM 上没有稳定的角色标记（`data-message-author-role` 等）——轮次锚点只能靠「叶子元素＋文字恰为『你说：／ChatGPT 说：』」的结构，不靠标签名。
8. LEAD 的回复流式生成期间，轮次容器结构可能瞬时异常（`containersOk` 短暂为 false，流完恢复）——实测当时模块如实 fail-closed、`waitForReply` 带 reason 返回而不是猜；该暂态的等待语义已由五审判词裁定：generating 中继续轮询（细则见上 `waitForReply` 实测行）。

**操作口径**（有了模块仍然成立）：`SEND_UNCONFIRMED` 不等于没发出——先只读核对现场（`extractReply`／`readThreadState`），绝不重发；可能超过一两分钟的命令放后台跑，否则会挡住 5 分钟签到；每一步先 `tab.url()` 核对。**等信号的裸脚本必须自己撑住事件循环**：arm 会 unref 它的 caffeinate 句柄、被包裹的 fn 是 pending promise——一个除信号外没有其他活句柄的裸脚本等信号时，事件循环会排空（Node 打 unsettled top-level await 警告进入空转），此后外部信号不再被处理；要自己加 interval 或真实工作撑住循环。**看门狗签到纪律已机械化**：深调试也会错过 5 分钟窗口（实测违规 6 次），改用后台每 180 秒自动签到的循环——机制管，不靠人记（作者令「工作多就多分几个 agent／机械化」精神）。**信号收尾若未能确认 caffeinate 退出**：拦截器会一直保留（外部信号被吞、进程保持存活、错误经 `INTERRUPTED` 的 `suppressed` 显式抛出）——调用方拿到这个错误后自行决定退出方式；这是防止「把清理尝试当清理成功」的代价。

**从哪里导入模块**：仓库 `system/skills/gpt-web-handoff/scripts/` 或 `~/.agents/skills/gpt-web-handoff/scripts/`，用 `file://` 绝对路径。模块相对引用同级的 `chatgpt-web-composer-inject/scripts/composer_verify.js`，Local Agent 运行时位没有那个技能——别从运行时位导入。

**内置浏览器配方**（2026-11-28 实测，经 `control-browser` 技能，每次调用先按该技能 bootstrap）：

```js
const browser = await agent.browsers.get("iab");          // 作者明确要求内置浏览器时用 iab
const tab = await browser.tabs.new();
await tab.goto("<线程 URL>");
await tab.playwright.waitForLoadState({ state: "domcontentloaded" });

// 第一道门禁（C11），必须排在 domSnapshot 等任何页面操作之前：
// 面板没在渲染时视口是 0×0，domSnapshot／fill／截图都会先超时，检查放在它们后面就落空了。
const [w, h] = await tab.evaluate(() => [innerWidth, innerHeight]);
if (w === 0 || h === 0) throw new Error("内置浏览器面板未渲染（视口 0×0）——现在不发，见 C11");

await tab.playwright.domSnapshot();                        // 读页面：长回复完整可读，无 innerText 虚拟化截断；
                                                          // 线程很长以后这一句会稳定超时——改用下面 C8 的轻量读取

// 发送前（正文校验＋C10）。引用 chatgpt-web-composer-inject 的现行实现：
// 仓库 system/skills/chatgpt-web-composer-inject/scripts/composer_verify.js，安装位在 ~/.agents/skills/ 下同名路径
const { readComposerDom, verifyComposer, thinkingOn, readUntilStable, turnThinkingOn } =
  await import("file://<仓库>/system/skills/chatgpt-web-composer-inject/scripts/composer_verify.js");
const box = tab.playwright.getByRole("textbox", { name: "询问 ChatGPT" });
await box.fill(msg);

// ① 等读数稳定，做正文校验：逐字符全等；URL 被链接化后的渲染换行必须有 DOM 节点为证才会被归一化
let dom = await readUntilStable(() => tab.evaluate(readComposerDom), { intervalMs: 700, maxReads: 6 });
if (!dom || !verifyComposer(msg, dom, dom.innerText).ok) throw new Error("正文校验未通过——不发送；先只读核对现场，不重发不重填");

// ② 思考模式（C10）：只认「此刻」可见 composer 所属表单里的开关；关着就只点它，再复读确认
if (!thinkingOn(dom)) {
  const r = await tab.evaluate(turnThinkingOn);
  if (!r.ok) throw new Error("思考开关无法确认（" + r.reason + "）——不发送");
  dom = await tab.evaluate(readComposerDom);
}
if (!thinkingOn(dom)) throw new Error("思考模式没能确认打开——不发送");

// ③ 切换开关可能改动编辑器：回车前把正文再校验一次
if (!verifyComposer(msg, dom, dom.innerText).ok) throw new Error("切换开关后正文变了——不发送");

// 发送：回车。「发送」按钮按 role 定位去 click 会超时，不要用
await box.press("Enter");
```

| # | 要点 |
|---|---|
| C4 | **发送是否成功看事实**：发送后「你说」轮次数应 +1、输入框清空；LEAD 生成中＝存在 `button "停止"`。 |
| C5 | **等回复的探测逐次 try/catch**：页面忙时单条浏览器指令会 32s 超时，一次超时不等于通道断了；单次 JS 调用上限约 115s，分多次轮询。 |
| C6 | 新开线程里 LEAD 没有上下文，消息必须自包含（角色＋指票号＋待裁事项）；同一事项续谈优先回到已有线程。 |
| C7 | **线程上下文用尽时在原标签页续接**（2026-11-28 实测）：页面出现横幅「聊天上下文已用完」，旁边是「新聊天」「升级至 Go」两个按钮。点**横幅里**那个「新聊天」（不是侧栏那个）——它会带着本线程的摘要开一个新对话，首行显示「接续自 <旧线程名>」。`locator.click()` 在这个页面上会超时（也不接受 `timeout` 参数），改在页面内点：`tab.evaluate` 里取「不在 `nav` 内、文本恰为『新聊天』」的按钮调用 `.click()`，取到的不是恰好一个就不点。新对话的 URL 会变（发出第一条消息前后各变一次），继续用同一个 tab，每一步先 `tab.url()` 核对；代录注释写新 URL 并注明由哪个线程续接。 |
| C8 | **长线程里 `domSnapshot()` 会稳定超时**（线程一长，整页快照 32s 回不来）——这不是通道断了。读状态改用 `tab.evaluate` 轻量读取：是否在生成＝有无 `button[aria-label*="停止"]`；读最后一条回复＝`document.body.innerText` 里最后一个「ChatGPT 说：」之后的内容。 |
| C9 | 页面文本偶有乱码字符（U+FFFD）：代录时按上下文还原，并在代录说明里写明还原了什么。新对话只有自动摘要，第一条消息按 C6 写自包含，并写明「接续自线程 X（上下文已用完）」。 |
| C10 | **发送前确认思考模式开着**（作者令 2026-11-28「gpt 思考模式别忘了打开」）。页面上有**两个**同名输入框，隐藏表单那一份的开关常是「按下但禁用」——用 `querySelector` 取第一个再读它所在表单，读到的是这一份，等于读错（2026-11-28 实测踩到）。规则：①只认**可见** composer 所属表单里**恰好一个、可见、未禁用**的「思考」开关，`aria-pressed="true"` 才算开着；②关着只点这一个开关，随后**重新读取**确认确实为 true，不以「点击成功」为准；③切换后把正文再校验一次（切换可能改动编辑器）；④**最终核对发生在正文已填入且校验通过之后、按回车之前**，更早时点的核对不算数；⑤任何一步确认不了（找不到唯一开关、禁用、状态读不到）就停发。实现见 `chatgpt-web-composer-inject/scripts/composer_verify.js` 的 `thinkingOn`／`turnThinkingOn`／`readComposerDom`。 |
| C11 | **内置浏览器面板未渲染时页面视口是 0×0**（2026-11-28 实测）：`innerWidth`／`innerHeight` 均为 0，`locator.fill` 报 hidden（加 `force` 也一样）、`tab.screenshot()` 超时、`setViewportSize` 无效。这是宿主界面状态（面板被收起或窗口不可见），不是 ChatGPT 通道断。每次动手前先 `tab.evaluate(() => [innerWidth, innerHeight])`，而且**必须排在 `domSnapshot` 等页面操作之前**（否则会先撞上超时、检查落空，还容易被误判成通道故障）；为 0 就**不要硬发、不要换别的界面自动化手段**——回执落票并注明敲门未送达，面板可见后在同一线程补发。 |

## 4. 常见故障与处置

| 现象 | 原因 | 处置 |
|---|---|---|
| `session already has an unfinished command` | 有等待器/别的命令在跑 | 先 `kill -TERM` 正常结束等待器（trap 会释放锁），`sleep 2` 后重试；仅在它不响应时才 `kill -9` |
| `the control context no longer belongs to the current document` | 页面 frame 变了（导航/刷新） | 重新 `cooperate sync` 取新 ctx |
| `this action needs an explicit current observation` | 严格动作缺 `--observation` | 用 sync 返回的**顶层** `observation_id` 传 `--observation` |
| `User activity revoked this action` | 人正在操作该标签页 | 停下，`cooperate wait` 等交接，**不要抢** |
| 等待器报「超时未收到」但页面明明有回复 | baseline 取在了回复之后 | 缩短 timeout 重跑；或先手动读页面 |
| `bsk status` 显示 `browsers connected 0`，或 Chrome 进程数为 0 | Chrome 已关闭——BSK 完全依赖 Chrome＋扩展，自己没有浏览器 | 走 §3.5 内置浏览器；不要降级成纯票面，也不要让作者去重开 Chrome |
| `session creation timed out waiting for extension` 反复出现，而 `bsk doctor` 全绿 | 扩展 wedge | 不动守护（跨席铁律，别反复空转重试）；走 §3.5 内置浏览器 |
| `gh` 报 `proxyconnect tcp: dial tcp 127.0.0.1:…: connect: connection refused` | 本地代理进程已死；gh 走代理，git 走直连所以不受影响 | `no_proxy="*" https_proxy= HTTP_PROXY= HTTPS_PROXY= gh …` 绕行。**同时查看门狗**：旧看门狗把每轮失败吞掉、静默空转；`gh51_watch.sh` 会 rc=3 报错（W3） |
| 页面出现横幅「聊天上下文已用完」 | 线程上下文耗尽，本线程里无法再继续 | 按 §3.5 C7 在原标签页续接（点横幅里的「新聊天」），在新对话里按 C6/C9 发自包含的消息；不要另开 bsk 会话或窗口 |
| 内置浏览器里 `fill` 报 `Timeout waiting for fill actionability (hidden)`，或截图／`domSnapshot` 超时 | 面板未渲染，页面视口 0×0（见 §3.5 C11） | 先量 `tab.evaluate(() => [innerWidth, innerHeight])`；为 0 就不发，回执落票并注明敲门未送达，面板恢复后在同一线程补发。视口检查要放在任何页面操作之前 |
| `Browser tab '…' is unavailable` | 会话重开后旧标签页已不存在 | 按 §3.5 C3 重新列出；没有就 `tabs.new()` 重开线程 URL，不要反复重试旧 tab id |
| 思考开关的检查通过，但读到的是隐藏表单那一份（可见开关其实关着） | 页面有两个同名输入框，`querySelector` 先取到隐藏表单的 composer | 按 §3.5 C10：只认可见 composer 所属表单里唯一、可见、未禁用的开关；关着用 `turnThinkingOn` 点开后复读确认，并在回车前复核正文 |
| 桌面操作（computer-use）调用长时间无返回，也不报错 | 宿主没拉起辅助程序 | 处置见 `system/seat-operations-manual.md` §3「ZCode 桌面操作通道」 |
| 看门狗长时间没动静 | ①gh 静默失败 ②只盯票面而 LEAD 回在线程 ③BSK 会话 5 分钟空闲死亡 ④会话重开时挂在会话上的进程被带走 | 逐项查事实：`gh` 通不通、线程有没有新的「ChatGPT 说：」、会话在不在、`pmset -g assertions \| grep caffeinate` 还在不在 |

## 4.5 分工边界：先让 LEAD 做完他能做的

协作效率的分水岭不在「我多快」，而在**别把 LEAD 能做的事抢过来做**。

### 判定顺序（每次都从这个清单从上往下问）

| 顺序 | 问题 | 归属 |
|---|---|---|
| 1 | 能在 GitHub 上完成吗？（读仓库/分支/文件/Issue/PR、看 diff、搜代码、查历史、写文档、改仓库文件、开 PR、发评论） | **LEAD 做**（他先做完） |
| 2 | 能在浏览器里点完吗？（网页操作、表单、页面读取） | LEAD 优先；他做不了才轮到我 |
| 3 | 必须碰本机文件系统吗？（读本机路径、写本地目录、跑本地脚本、真实部署） | **我做** |
| 4 | 必须在本机跑真实执行链吗？（运行测试、触发技能、验证运行时行为） | **我做** |
| 5 | 都不是？ | 先问，别猜着做 |

### 铁律

| # | 铁律 |
|---|---|
| R11 | **不抢 LEAD 的工作**：凡属第 1、2 行，先让 LEAD 做；我把「他要做什么」写清楚，而不是替他做完。 |
| R12 | **报告里明确标注归属**：写「这步需 LEAD 在 GitHub 完成」或「这步我已在本地完成」，让对方一眼知道球在谁手上。 |
| R13 | **我做完本地部分就停**，把结果交回，不顺手扩张到 GitHub 侧或设计决策。 |
| R14 | **发现 LEAD 把本可自己做的工作派给我时，指出来**，并说明「这项你能做，建议你先做；我只做 X 部分」。 |
| R15 | **小问题两席自决（作者裁定 2026-11-27，两次强化后 v2 操作判据化）**：请示前必答**三问分类器**——①可逆？（分支引用/Draft PR/评论/跑测试＝可逆；main 变更/删共享资产/改历史＝难逆）②边界已由 LEAD 签发？（对象 SHA、范围、停手条件俱全）③不触碰保护清单？（main、作品内容、313/579 类受保护资产、凭据）。**三问全过＝执行类：先执行、后发票报告，不走请示**；LEAD 提案即使写「请作者批准」，EXEC 回票一句「按 R15 属执行类，按你签发边界直接执行，异议喊停」即默认通过（lazy consensus）。任一不过＝商量类：LEAD 票上商量定边界。仅「难逆且无先例边界」「新授权」「作品内容审美」三类上作者。 |

### 报告里的固定分工段（建议每次带上）

```
【分工】LEAD 需做：<GitHub 侧待办>；我已完成：<本地侧完成项>；我不做：<明确排除>
```

这样既不越位，也不让 LEAD 误以为我在等他。

## 5. 反模式（不要做）

- ❌ 开一个 `while true; do snapshot; sleep 15; done` 的常驻监听器。
- ❌ 用 `create_scheduled_task`／CronCreate 做票监听或分钟级轮询：每次触发都把 prompt 注入会话，空转也污染（2026-11-27 作者否决，取代 11-26 的豁免口径）。票监听一律用 §9 的静默后台看门狗。
- ❌ **BSK 通道死了直接降级成纯票面**——LEAD 常只回线程，会漏裁定；先换 ZCode 内置浏览器（§3.5 C1）。
- ❌ **只包住单次等待做防休眠、且挂在会话上**——会话一重开防休眠就没了；协作期间要用独立会话常驻一条并核验（§6）。
- ❌ 发送前不检查是否有等待器在跑。
- ❌ 把「监听器已落盘」当成「我已经知道内容」——**必须自己主动读**。
- ❌ 发送失败后无条件重试（可能造成重复投递）。
- ❌ **动手前不扫指纹就开工**——用户可能刚插过话，我在按过期前提干活。
- ❌ **抢 LEAD 的 GitHub 工作**——查仓库、看 diff、写文档、开 PR 都是他能做的。
- ❌ **分工含糊**：报告里不写清「谁该做什么」，导致双方互相等。
- ❌ **对执行类事项用请示式措辞**（2026-11-27 作者两连纠正后的硬约束）：R15 三问全过的事项，向作者的报告里**禁止出现**「等你批／请你裁定／授权菜单」——只准「已执行＋结果发票」；LEAD 提案里的「请作者批准」不构成升级依据，须按 R15 重新归类。

## 6. 防休眠（作者裁定：2026-11-27 适用于一切轮询；2026-11-28 加严——协作过程中电脑不可休眠）

**铁律一：协作进行期间，电脑不得休眠。** 一开始与 LEAD 协作就挂一条 `caffeinate`，而不是只包住某一次等待。

**铁律二：`caffeinate` 必须以独立会话启动，并在每次恢复工作前核验它还在。** 挂在 ZCode 会话上的后台进程会随会话重开一起消失——2026-11-28 实证：会话重开后防休眠断言归零，而当事人毫无察觉。

```bash
# 独立会话启动（不随 ZCode 会话退出）；上限按协作时长给，到期自动释放
python3 - <<'PY'
import subprocess
subprocess.Popen(["caffeinate", "-dims", "-t", "21600"], start_new_session=True,
                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
PY

# 核验（每次恢复会话、开始一轮工作前必做）：应看到 caffeinate 的断言
pmset -g assertions | grep caffeinate
```

| # | 规则 |
|---|---|
| S1 | **先 caffeinate 后挂轮询**——发现裸跑的旧实例先清掉再按本节重挂 |
| S2 | **协作期间常驻一条**；协作结束或目标完成后由 EXEC 主动结束它（`pkill -f 'caffeinate -dims'`）——不留无人认领的常驻。`-t` 上限是兜底，不是收尾手段 |
| S3 | 包住单次等待的 `caffeinate -dims bash <等待器>` 仍可用，但它随命令结束而消失，**不能替代**上面那条常驻的 |
| S4 | 电脑是否真的睡过，看事实：`pmset -g log \| grep "Entering Sleep state" \| tail -1`——最近一次睡眠早于本轮协作＝没睡过；别把「等待被打断」直接当成休眠 |

> 更正（2026-11-28）：本节旧文称「2026-11-27 实证：看门狗裸跑期间机器休眠，协作停摆数小时」。按上面 S4 的命令核对，电源日志里最近一次进入睡眠是 2026-11-24 09:45——**11-27 当天没有睡眠记录，该说法未获证实**。那几天停摆的真实根因见 §4「看门狗长时间没动静」一行（gh 静默失败／只盯票面／会话空闲死亡／进程随会话被带走）。作者「协作过程中电脑不可休眠」的裁定本身不变。

## 7. 安装范围（勿与其他阶段验收混淆）

`install.sh` 会把本技能同步到三个本机位置（`~/.agents/skills`、`~/.qoder/skills`、
Office Raccoon skills 根），因为它是**本地协作工具**，本机哪个客户端都可能用到。

但**这三个目录的部署结果不构成本阶段「Office Raccoon 技能分发」的验收证据**。
该阶段的验收对象是「GitHub 真源 → fetch 指定版本 → install/verify」这条链路，
本技能的安装只是它自己的放置动作。两件事不可互相替代。

## 8. 与其他协作约定的关系

- 席位拓扑、通道配方、故障处置：以仓库 `system/COLLAB.md` 与 `system/seat-operations-manual.md` 为真源，本技能不复制。
- 本技能只管**本地 AI 驱动网页席时的会话时序纪律**：发完再等、一次性等待、不常驻。
- 证据交付标准见 `evidence-acceptance`。

## 9. 异步两通道监听（多轮协作的现役形态，2026-11-26 建、2026-11-27 作者令：两头看）

**LEAD 的答复可能在票面，也可能只在线程**——两处都出现过（2026-11-26：票面已回，而线程等待器 480s 超时；
2026-11-28：线程里已出具裁定，票面上没有）。所以两头都要盯，缺一头就会漏裁定、空等。
多轮会话系列工作（一个任务经 GPT 多轮裁定才能完成）用**静默后台看门狗**承接：

**形态（作者 2026-11-27 两令合并定稿：两头看）**：后台**两通道**轮询脚本（`run_in_background`，60 秒一轮）：

- **通道1 票面**：`gh issue view` 判新（基线＝末条评论 id；本席自帖 `[EXEC` 开头→静默推进基线；`[LEAD` 开头→GPT 回复→触发）
- **通道2 线程**：`bsk cooperate sync` 判新（基线＝末个「ChatGPT 说：」块哈希；GPT 线程回复→触发）。**轮询本身兼作 bsk 会话 keep-alive——根治会话 5 分钟空闲死亡导致的「GPT 线程回复漏读」**；BSK 不可用时改用内置浏览器 `domSnapshot` 探测（§3.5）
- 任一通道触发→脚本退出（rc=0）→ 平台通知唤起 EXEC 处理；两通道独立判定，互不阻塞

❌ 已否决一：CronCreate 定时任务做票监听——每次触发都把 prompt 注入会话，空转也污染（2026-11-27 实证）；cron 只留给「必须定时提醒人」的场景。
❌ 已否决二：**只盯票面的单通道看门狗**——GPT 在线程里的回复会漏读（2026-11-27 作者令「两头看」，实证漏过 LEAD 的 T1 签发与三项终裁）。

票面通道用入库脚本 `scripts/gh51_watch.sh`；改过它必须跑契约测试 `scripts/test_gh51_watch.sh`（23 项，rc 0 才算数）：

```bash
# 基线＝已处理的末条评论 id。命中：打印其后全部 LEAD 评论，首行给出下一次基线
bash system/skills/gpt-web-handoff/scripts/gh51_watch.sh --after <评论id> --interval 60
bash system/skills/gpt-web-handoff/scripts/test_gh51_watch.sh
```

| # | 脚本契约（LEAD 2026-11-27 P3 复核判词＋事故教训，逐条有测试锁定） |
|---|---|
| W1 | 扫描基线之后的**全部**新评论，不是只看末条——LEAD 回帖被他席评论插队时不漏 |
| W2 | 以**正文首行席位标记**判 LEAD（`[chatgpt]`／`[gpt]`／`[LEAD…]`），不看 GitHub author——双席共用账号，按 author 判会把 EXEC 自帖当成 LEAD。首行只剥离 Markdown 标题前缀（`#`）；**引用块 `>` 里的标记不算**——引用来的内容不取得发言人身份（LEAD 2026-11-28 复核修正） |
| W3 | **gh 取不到评论必须报错退出**（rc=3 `GH_UNREACHABLE`），不得静默空转——本地代理一死 gh 连拒，旧看门狗守着永不触发的回复空转了半天 |
| W4 | 基线评论不在票中即退出（rc=4），不猜基线；`--interval` 须 <300 秒（T5） |
| W5 | 命中输出首行 `NEW_LEAD_COMMENTS <n> BASE <id> LAST <id>`——处理后以 LAST 为新基线重挂 |

铁律：

| # | 铁律 |
|---|---|
| T1 | **票面轮询只跑 `gh`，线程轮询只读不写**——两条监听通道职责：票＝LEAD 答复，线程＝LEAD 对话回复＋用户插话（插话靠 §2.5 指纹区分） |
| T2 | **判新用基线比对**：票面用评论 id、线程用回复块哈希；EXEC 自帖/自敲门后**立即推进对应基线并重启看门狗**，防止自触发 |
| T3 | **不可逆操作只请示**（2026-11-27 LEAD 复核修订：与 R15 对齐，不再把普通分支引用推送/Draft PR 一概列为请示项）——**仍需请示/授权**：合并进 main、修改 main、删除受保护对象、force-push/历史改写；**可按 R15 执行类直接办**：普通分支引用推送、Draft PR 创建（既有授权边界内） |
| T4 | **空转零痕迹**：轮询期间不产生任何会话轮次、输出或通知；唯一允许的会话进入＝命中后的处理轮 |
| T5 | **任务未完成＝永不失守**：轮询间隔必须＜5 分钟（bsk 会话空闲死亡窗口）；单实例超时（如 12h）后由**自愈主控自动续期**直至任务完成——不允许「超时后等人手动重挂」的静默断供（2026-11-27 作者约束）。重挂纪律：rc=2（超时）可直接续挂；rc=3（通道断）**不得自动重挂**——先修通道，否则只是换个姿势空转 |
| T6 | **回票必敲（2026-11-27 作者令）**：EXEC 每次回票＝LEAD 不知道——发完必须**自动敲门**（`scripts/auto_knock.sh`：恢复梯子直投→恢复→新对话→会话重启，每级显式核验 DELIVERY CONFIRMED），**禁止把发送结果交给管道尾命令掩码**；敲门失败即走梯子，全败才报人工 |
| T7 | **取不到数据≠没有新回复**：任何通道的「读失败」都必须显式报错（票面看门狗 rc=3，线程探测记 stderr），不得当成空轮——2026-11-27 半天无推进的隐性根因之一就是 gh 静默失败 |
| T8 | **两个通道拿到的裁定都落到票上**：线程里的 LEAD 裁定由 EXEC 原文转录上票并注明「代录」（§3.5 C2）——票面是唯一共同事实源，只在对话里的裁定通道一断就丢 |
