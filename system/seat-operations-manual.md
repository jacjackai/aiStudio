# 席位运维手册（2026-11-14 建）

> 文件位置：本手册 2026-11-28 由仓库根目录 `seat-operations-manual.md` 改名移入 `docs/seat-ops-handbook.md`（作者令），2026-12-02 随 `docs/` 退役又移回根目录并恢复中文名（LEAD 裁定 A，见 PR #81 comment 7350979079）。带日期的历史记录里若出现 `docs/seat-ops-handbook.md`，指的就是本文件。2026-12-04 随根文档归位迁入 `system/seat-operations-manual.md`（issue #85 第二交付段）。
> **定位**：易变实测经验的唯一家——通道配方、环境事实、故障处置。通用协作契约与安全红线在 [COLLAB.md](COLLAB.md)（先读它，再用本手册查对应工具节）。
> **每条记录必须带**：验证日期、适用环境、验证状态（✅现役/⚠️失效/🧪待验证）、失效标记。**过期不删，标失效保留**——昨天的临时解法不配成明天的故障源。
> **更新责任**：任何席位实测出新事实（配方通了/坏了/环境变了）当轮更新本手册并 commit；发现与本手册冲突的现实，以现实为准并立即改手册。

## 0｜席位→执行者现状表（2026-11-17 建；novel-chapter-collab SKILL §0「执行者唯一口径」指向本表＋§1—§3）

| 职能席位 | 现行执行者 | 职责 |
|---|---|---|
| 写手席（唯一作者） | **GPT**（ChatGPT 网页版＋GitHub connector） | 写正文全文；SKILL §0 唯一指定的执行者 |
| 规划席 | 当前规划/验收会话（不绑定具体工具或产品） | 出章节卡、红线裁定写破/不写破、派工票 |
| 验收席 | 当前规划/验收会话（不绑定具体工具或产品） | 机检＋对话八项＋四问＋人工核 marker＋判词＋过闸 committed |
| 传输席 | 当前传输会话（qoder CLI 或等价通道） | issue 投递/敲门/监听/回执（纯传输不碰内容） |

> 本表记录**功能席位与当前执行会话**，不记录固定产品名。执行者随会话变化时，只更新本表，不改技能与代码。

> **变更纪律**：换执行者只改本表并 commit（SKILL 文不出现执行者名——席位职能制裁定 2026-11-16，`projects/001_空心纪元/作者裁定录.md` §7.5）。当轮任务未另行指定时按本表现任配置执行；通道配方见 §1—§3。
>
> **本表可能过期**：投递、派工、留言前先核席位在役，判法与处置见 `COLLAB.md` §7 第 9 条（2026-12-05 起）。

## 1｜投递通道：ChatGPT 网页席（✅现役，2026-11-14 实测）

- **当前现役首选投递路＝nudge.sh**（`system/skills/novel-chapter-collab/scripts/nudge.sh <单行消息文件> <session短码>`；本手册为该配方的维护真源）：fill 三轮＋按键预热＋原生 ClipboardEvent paste fallback＋GitHub chip＋发送前硬校验（正文全文全等/全长/chip/思考；2026-11-28 P1 由「正文头16字＋全长」升级，消除同前缀同长度异正文竞态）＋投递确认轮询（12 次有界）。任一环节 ABORT 即未发送，**不盲发重试**。消息**必须单行**。
- **按键预热安全边界**：预热含 Meta+A＋Backspace（全选删除）——执行前必须确认焦点位于目标 composer 且原有草稿为空或已妥善保留（nudge 自带清场回读确认；手工操作时人工确认），防止错误焦点造成非预期删除。
- **自检**：每次真实投递前 nudge 自动跑十一项自检（A—K；K＝发送前全文全等＋同前缀同长度异正文反例，2026-11-28 增）；手工验证＝`nudge.sh --self-test`（rc 0＝通过）。
- **长内容混合路**：gh issue 票承载全文，composer 只投单行敲门（GPT 读票回 issue 评论）。
- **读回复**：`[data-message-author-role]` 已失效（2026-11-14）——用 `document.body.innerText` 切片。
- **长线程劣化**（⚠️2026-11-14）：同线程多次往返后思考按钮持续 disabled＋chip 判据失效＋CDP DOM Error——放弃续会话重投；「新开会话」＝在原会话标签页内点页面「新聊天」按钮起新对话（同 bsk 会话、同标签页；2026-11-27 作者纠正：勿 bsk session start 另起会话/窗口）。✅2026-11-28：线程提示「聊天上下文已用完」时，内置浏览器通道下的具体做法（点横幅里的「新聊天」带摘要续接、长线程改用轻量读取）见 `system/skills/gpt-web-handoff/SKILL.md` §3.5 C7—C9；发送前确认面板在渲染、思考模式开着（作者令 2026-11-28）见同节 C10—C11。
- **browser-skill 微信快捷登录补丁（2026-10-07 手工，本地件）**：`~/.agents/skills/browser-skill/` 的 SKILL.md＋help-and-recovery.md 含本地改动（哈希偏离官方 `.bsk-source`）；CLI 本体是官方件。**bsk update 会刷掉补丁——每次升级后跑 `bash system/scripts/check_bsk_wechat_patch.sh`（2026-11-29 建于仓库根 `scripts/`，2026-12-03 随 #87 阶段 1 迁入 `system/scripts/`）核验：输出 PATCH MISSING 即重打补丁与警示块，PATCH PRESENT 即在位**（不凭记忆认定还在）。该文件头部另挂 bsk 跨席公约警示块（2026-11-15）。
- ⚠️失效：web-llm-probe §3.7 选择器（`textarea#pending-*-input`/`div#prompt-textarea`）——fill 对 ProseMirror 全长度段报 fill_focus_lost；逐键 press 对中文不可用。真源注记见 web-llm-probe SKILL §3.7bis。
- **投递两坑（2026-11-17 编排器实验轮实测）**：①`gh api -f body=@file` **不展开 @file**——评论体成字面「@路径」已贴出（写手读到坏票被阻断）；发评论体必须 `-F body=@file`（PATCH 改评论同理）。②`wait_reply.sh --claim` 会**自匹配派工票**——票体含机读 CLAIM 模板字样（`｜CLAIM`，反引号内也算）即误报命中（票评论不以 [qoder] 开头不被跳过）；防法＝`--since` 取票体贴定/修订时刻之后，或票内模板行不放字面 `｜` 标记；命中后先回读评论正文确认是承接不是模板再推进。
- **LEAD 回复落点＝票面或线程，两头都出现过（2026-11-26 回在票面、线程等待器 480s 白等；2026-11-28 回在线程、票面上没有）**：不要假设只落一头——票面用 `gh51_watch.sh` 盯，线程用 bsk 等待器或内置浏览器盯。LEAD 只回线程时，其裁定由 EXEC **原文转录上票**并注明「代录」。
- **敲门交付核验包装（2026-11-28）**：`knock_and_verify.sh`（gpt-web-handoff/scripts）＝nudge 包装器，DELIVERY CONFIRMED 才退 0、ABORT 退 3；起因＝`| tail` 吞 ABORT 退出码致提案未送达静默半天（0 独有提案曾未送达 GPT）。调用一律走包装器，禁止裸调 nudge 后不核验。
- **异步监听＝两通道静默后台看门狗（2026-11-26 建，2026-11-27 作者定稿，现役）**：60 秒一轮双判。通道1 票面＝入库脚本 `system/skills/gpt-web-handoff/scripts/gh51_watch.sh --after <已处理末条评论id>`——扫描基线之后的**全部**新评论、按**正文首行席位标记**判 LEAD（双席共用账号，不看 author；只剥离 Markdown 标题前缀，引用块 `>` 里的标记不算）、gh 取不到评论 **rc=3 报错不空转**（契约测试 `test_gh51_watch.sh` 23 项）。通道2 线程＝`bsk cooperate sync` 判「ChatGPT 说：」块变化，BSK 不可用时改用内置浏览器 `domSnapshot`。任一通道命中即唤起。❌ 已否决：cron 形态（prompt 注入污染）＋单通道只盯票面形态（GPT 线程回复漏读）。配方家＝gpt-web-handoff SKILL §9（T1—T8、W1—W5）。
- **回票必敲（2026-11-27 作者令）**：EXEC 回票后 LEAD 不知道——发完必须 `auto_knock.sh`（gpt-web-handoff scripts/）自动敲门：恢复梯子＋每级显式核验 DELIVERY CONFIRMED；禁止把发送结果交给管道尾命令掩码（本轮三次静默断供的共性根因）。
- **通道梯子（2026-12-17 作者令改向：联络写手席不许弹 Chrome 借窗，内置浏览器优先）**：ZCode 内置浏览器（browser-use `iab`）→ BSK → 纯票面，上一级不可用才降一级。BSK 会**借窗弹出 Chrome**（带控制器覆盖层的 ZCode 窗口）——这是 2026-12-17 改向的起因：内置浏览器可用时一律用内置浏览器（自带同一个 ChatGPT 账号登录态），BSK 只在内置浏览器不可用（视口 0×0／宿主未渲染等，见 SKILL §3.5 C11）时启用；**不要降级成纯票面**（只能收票面，会漏线程里的裁定），也不要让作者去重开 Chrome。发送＝输入框填好后回车（「发送」按钮按 role 点击会超时）；LEAD 生成中＝存在「停止」按钮；会话重开后标签页即消失，须重开。配方家＝gpt-web-handoff SKILL §3.5。
- **协作期间防休眠（2026-11-27/28 作者令）**：一开始协作就挂 `caffeinate -dims -t <秒>`，并**以独立会话启动**（python `subprocess.Popen(..., start_new_session=True)`）——挂在 ZCode 会话上的会随会话重开一起消失（2026-11-28 实证：断言归零而无人察觉）；每次恢复工作前用 `pmset -g assertions | grep caffeinate` 核验。是否真睡过看 `pmset -g log | grep "Entering Sleep state" | tail -1`。家＝gpt-web-handoff SKILL §6。
- **本地代理断→gh 全挂（2026-11-27 实证）**：gh 走 `http_proxy=127.0.0.1:…`，代理进程一死 gh 即报 `proxyconnect … connection refused`，而 git 走直连不受影响。绕行＝`no_proxy="*" https_proxy= HTTP_PROXY= HTTPS_PROXY= gh …`。看门狗若把 gh 失败吞掉，就会守着永不触发的回复静默空转半天——票面监听一律用会报错的 `gh51_watch.sh`。
- **nudge composer_state 已修 SPA 残留误读（2026-11-26，tooling/skill-maintenance）**：SPA 切会话残留的隐藏旧编辑器 offsetParent 非空，旧的「取第一个可见 .ProseMirror」会读到残留旧草稿→假报「有别的草稿」ABORT 且 `--force` 清错节点；五个量测点已统一改「`closest('form')` 过滤后取末位」（自检 A 项判据同步改）。命中症状＝PRE 长度恰为旧稿长、aria 快照却显示 `[empty]`；临时手动投递四步＝快照 ref 聚焦→`bsk fill --no-clear`→`form .ProseMirror` 回读→快照取「发送」ref 点击。
- **中文路径的三重坑（2026-12-02 退役轮实证，代价＝一轮 CI 失败）**：①`git grep`/`git ls-files` 默认 `core.quotePath=true`，非 ASCII 路径输出成八进制转义串，任何按文件名的白名单都匹配不上——比对前一律加 `-c core.quotePath=false`。②`git diff <rev>:<不存在的中文路径>` **静默返回空**，看起来像「零差异」；本轮据此误判作者裁定录未受影响，漏改三处引用，CI run 46922050028 才暴露（补提交 e1f64ba）。防法＝比对前先 `git ls-tree -r --name-only <rev> | grep <关键词>` 确认路径真的存在，再谈差异。③闸门排除自身与历史叙述要精确到**行**，按文件整体放行会让同文件日后新增的活跃旧路径引用被一起吞掉。
- **工作区干净 ≠ tip 干净**：引用类闸门必须扫两遍——工作区带 `--untracked`（新引用常在 commit 前出现）、`HEAD` 再扫一遍（CI 检出的是 commit，不是工作区）。只扫工作区的版本在 3026103 上本地 PASS、CI FAIL。
- **一次性 LEAD 等待器（现役）**：`system/skills/gpt-web-handoff/scripts/wait-lead-reply.sh --session <短码> --timeout 600 --interval 20`；单实例锁与 bsk 写互斥，退 0＝拿到回复、2＝超时、3＝通道不可用。产物 `/tmp/gpt-novel-wait/lead_reply.txt`（生成中先落 `.tmp`，可读中间态判断「是否在写」）。**调用时不要用 `| tail` 包**——管道会把中间进度全吞，看不到进展（与「回票必敲」那条同一类坑：管道尾掩码掩盖真实退出码）。
- **`gh run list --branch <分支>` 会滞后（2026-12-02 实测）**：push 后 60 秒内按 `--branch` 过滤仍只列出旧 run，据此会误判「CI 没触发」。判是否触发用 `gh run list --limit N`（不带过滤，立刻出现 in_progress），再用 `gh run view <id> --json status,conclusion,jobs` 取结论。
- **`gh51_watch.sh --after` 要的是 GraphQL 节点 id，不是 URL 里的数字评论 id（2026-12-02 实测）**：`gh issue view --json comments` 的节点只有 `id`（形如 `IC_kw...`）**且不含 `databaseId`**，把 `#issuecomment-7352004789` 这类数字 id 传进去会 `BASELINE_MISSING` rc=4——fail-closed 是对的（不猜基线、不会误报命中），代价是白等一轮。正确取法＝`gh issue view <票> --repo <repo> --json comments --jq '.comments[-1].id'`。另：`--issue <票号>` 必须显式给，缺省是 51；对 PR 号同样可用（`gh issue view` 能读 PR 的评论）。
- **CI 触发范围的证据要"隔离 push"（2026-12-02）**：证明某条 `paths` 生效／某个无过滤闸门生效，必须 push 里**只有**目标路径的提交；同批推送里夹带 `scripts/**` 之类的命中路径会让对照组失效（本轮第一笔 README 提交就因此不具证据力，补了一笔只含 README 的独立 push 才算）。
- **派代码活给写手席时的分工边界（✅2026-12-18 实测，aiStudio #8／PR #9）**：写手席（ChatGPT＋GitHub 连接器）**只有文件／对象连接器，没有可执行工作树**。让它接「执行器＋配置＋接口＋界面」的多文件联动改造，它会按「未编译验证不敢提交」交失败回执（写明阻断原因、不虚报 DONE、不开空 PR）——这属于「GPT 做不了的，本机做」。它**能稳定做**的两类：①**全新自包含文件＋单测**（把导出项与签名钉死在票里，它一次交付约 260 行＋12 组单测；夹具偶有笔误，本机一跑 tsc／单测就现形，回票点名即改，一轮约 3 分钟）；②**对 diff 的静态审查**（#7、#8 都是几分钟出判词；#8 抓到本机沙盘没覆盖的真 P1）。做法＝把票拆成「它写新文件＋审查／本机接线＋跑 tsc、单测、沙盘」，写手席的提交与本地席的提交各带自己的 `Seat:` trailer。
- **票面监听按评论计数（✅2026-12-18）**：`/Users/jack/aivc_ops/monitor_issue.sh` 里 `REPO` 写死为 `jacjackai/aiVC`，换仓库不能直接用；双席共用一个 GitHub 账号、写手席判词首行格式也不固定，按「首行席位标记」判新会漏——自写 until 循环数 `gh api --paginate "repos/<owner>/<repo>/issues/<n>/comments?per_page=100"` 的条数即可（gh 取不到数据按错误处理，不当成空轮）。后台任务单次上限约 10 分钟，到点重挂。
- **bsk 0.7.0 的共享标签页协议（✅2026-12-18 实测）**：`bsk click`／`bsk fill` 必须带 `--context`（`bsk cooperate sync --json` 返回的顶层 `context_id`），`bsk navigate`／`bsk evaluate` 必须带 `--observation`（sync 返回的顶层 `observation_id`）；ref 只认最近一次观察里的编号；页面没变化时 sync 返回 `kind=unchanged`、不带观察文本（沿用上一份）。`bsk session start` 的新标签页落在 about:blank，先 navigate。

## 2｜bsk 守护（✅现役，2026-11-14）
### 2.1 守护假死：残留进程占端口致 IPC EOF（2026-11-18 实测）

**现象**：`bsk status` / `bsk daemon start` 均报
`daemon child failed to become ready: query existing daemon status: decode IPC response: EOF`，
但 `lsof -ti :52800` 有输出——端口被占、IPC 却不可用。

**根因**：一个僵死的 `bsk daemon start` 进程（多为早前手动启动后遗留）长期持有 52800，
新实例绑定失败即退出，而旧实例的 sock 已不可响应。此时**反复 `bsk daemon start` 无效**。

**正确处置（单实例铁律）**：
1. `ps aux | grep "[b]sk"` 找出所有 `bsk daemon start` 的 PID；
2. 逐个 `kill -9 <pid>`（确认是本机 bsk、非其他席位活守护）；
3. `lsof -ti :52800` 确认端口已空；
4. `rm -f ~/.bsk/run/daemon.sock`；
5. `bsk daemon start --session-idle 30m --daemon-idle 120m`（参数一次带全，长生成期间不被回收）；
6. `bsk status` 复核 `browsers connected ≥ 1`。

**注意区分**：`launchguard.sh --name wxbsk-daemon` 守护的是**微信 wxbsk 守护**，
与本 bsk 无关，勿误杀。

**教训**：不要只重启而不清残留进程——僵尸持有端口时，重启必然失败。


- CLI 在 `~/.local/bin/bsk`（PATH 补 `PATH="$HOME/.local/bin:$PATH"`）。
- 守护起不来报 `bind WS server on 127.0.0.1:52800: Address already in use`＝端口被占：`lsof -ti :52800` 查 PID，**确认归属（确为本守护残留）再 kill**，`bsk daemon start` 重启。
- **Chrome 扩展会自动拉起默认参数的守护**（守护退出后立即重连拉起）——僵死实例（WS 活着但 IPC 死、CLI 连不上）杀掉后**必须立即手动 `bsk daemon start` 抢占端口**；参数一次带全：`bsk daemon start --session-idle 20m --daemon-idle 60m`（默认 5m/10m 会在长生成中关窗、打断 GPT 回复——2026-11-14 实测两次统审被打断的根因）。
- 僵死实例判据：`lsof -i :52800` 见 bsk LISTEN 且 Chrome ESTABLISHED，但 `bsk status/doctor` 报 daemon 不可用、`daemon.sock` 连不上。
- 扩展掉线：等重连或请作者点扩展图标；`bsk browsers` 看连接。
- **多席位并发（2026-11-15 实锤）**：bsk **会话层支持并行**（每会话独立窗口/tab）；坏的是**守护实例层的启动竞争**——扩展自动拉起＋各席位 CLI 的自动 ensure 互抢端口/sock，互杀导致 IPC 假死。铁律：**守护单实例、会话可并行**——任何席位发现 IPC 假死，重建（杀本实例→rm sock→立即 start），**不得 recurring 互杀其他席位的活守护**；检测到并发占用（进程列表有非本席 bsk）→先询问归属再动手。

## 3｜CLI 环境事实（✅现役，2026-11-14）

- **qoder**：登录墙未破，**投递走 GUI 可视化通道**（Electron textarea AX setValue 是假写入，须 click 聚焦＋paste；验证以 jsonl 落账为准）；调用一律 `--config-dir ~/.qoder`。
- **zcode**：headless 转正默认 yolo；模型经 ListModels 查（ZCODE_MODEL 已移除）。
- **本机 shell 的三个坑（✅2026-11-28 实测）**：①`/bin/bash` 是 3.2，在 UTF-8 locale 下（本机默认 en_US.UTF-8）会把 `$变量名` 后面的多字节字符并进变量名——值和后面的文字一起丢，带 `set -u` 则直接崩；shell 脚本里一律写 `${变量名}`。CI 在 Linux 新版 bash 上看不出这个问题，由仓库闸门 `system/scripts/check_bash_var_boundary.py` 拦（修复当日仓库里 20 处中招，含小说流水线的提交成功标记与监听告警）。②zsh 里 `path` 与 `PATH` 绑定，把 `path` 当普通变量赋值会清空 PATH（表现为 `sed`／`head` 等统统「command not found」）。③非交互 shell 的 PATH 上没有 `node`，nvm 下有 v22.23.1（`/Users/jack/.nvm/versions/node/v22.23.1/bin/node`）：跑 `node --test` 或本地 CI 模拟前先把它加进 PATH。
- **内置浏览器视口 0×0 的判法（✅2026-12-18 两次实测）**：面板收起时 `visibility.set(true)` 会让 `get()` 返回 true、`tabs.list()` 也报 1280×720，但页面里 `innerWidth`／`innerHeight` 仍是 0——**以页面实测为准**，判「未渲染」，按通道梯子降级 BSK，别在 IAB 上反复重试。0×0 下 `tab.evaluate` 仍能执行（只读可用），`locator.fill`／`click`、`domSnapshot`、截图都不可用。
- **gh 取评论编号（✅2026-11-28 实测）**：`gh issue view --json comments -q '.comments[-1].id'` 给的是 GraphQL 节点 ID（`IC_…`），不是数字评论编号。数字编号取自 `gh issue comment` 返回的链接（`#issuecomment-<数字>`）或 REST：`gh api repos/<owner>/<repo>/issues/comments/<数字>`。曾把节点 ID 当编号写进给 LEAD 的消息。
- **红线**：不读 `~/.zcode/cli/config.json`（明文 key）；凭据不回显不入库。
- **ZCode 桌面操作通道（computer-use）无返回的根因与处置（✅2026-11-28 实测）**：辅助程序 `~/.zcode/computer-use/ZCode Computer Use.app`（bundle `dev.zcode.cua-helper`，v4.0.0）已安装，但宿主有时不自动拉起——此时 `list_apps`／`request_access` 25–60 秒无任何返回，也不报错（不是权限拒绝）。处置：`pgrep -f 'ZCode Computer Use'` 确认无进程 → `open -g "$HOME/.zcode/computer-use/ZCode Computer Use.app"` 手动拉起 → 重试（实测拉起后 `list_apps` 679ms 返回）。用该通道操作 Electron 应用时，辅助功能树可能只有空壳；窗口隐藏或最小化时截图会被拒（`capture_surfaces_changed`）。用完把自己拉起的应用退出。
- **GitHub 分支保护：当前套餐下私有仓库开不了（✅2026-11-28 实测）**：`jacjackai/gpt-novel` 为 Private；`GET branches/main/protection`、`rulesets`、`rules/branches/main` 均返回 403「Upgrade to GitHub Pro or make this repository public to enable this feature」——不是漏配，是 GitHub Free 个人账户的限制（仓库所有者令牌，scopes 含 `repo`、`workflow`）。LEAD 意见（#51 评论 7237524300 代录）：暂不公开仓库、不为此单独升级套餐；登记为已知治理限制，不阻塞开发。在套餐限制解除前继续执行下列**流程约束——不等同于服务器端分支保护，报告里必须区分**：①main 只接受经 LEAD 审查和明确授权的集成；②普通开发在工作分支完成、经 PR 集成；③合并前核对 PR HEAD、CI 结果和合并方式；④不把直接推送 main 当常规开发路径；⑤未经授权不对 main 做 force push、reset 或删除。到「多人持续协作／直接推送风险上升／需要 GitHub 强制 CI 通过才能合并」时再考虑升级 Pro 并配置保护规则。是否升级或公开＝作者决定。

## 4｜沟通纪律（行为准则，非话术）

- 封闭问题**先答后据**；征询判断**先独立分析再表态**，不秒同意、不从单点反馈立全局规则。
- 篇幅跟问题类型走：封闭问题短答，摸底评审保完整压缩格式。
- 作者说「对话/生活化」这类词，**先辨指称对象**（场景级还是全书级），拿不准一句话复述确认。
- 对作者用故事语言，不甩内部代号。
- **小问题两席自决（作者裁定 2026-11-27，两连强化 v2）**：判据唯一权威家＝gpt-web-handoff SKILL §4.5 R15（v2 三问分类器），本节只留指针不复制全文（防第二份判据漂移）。执行要点速记：三问（可逆？边界已签发？不碰保护清单？）全过＝执行类先执行后发票；LEAD「请作者批准」措辞不构成升级依据；升级类仅难逆无先例边界、新授权、作品内容审美。

## 5｜多席协作

真源＝[COLLAB.md](COLLAB.md)（CLAIM 机读回执／RECEIPT 末行／单写者／fail-closed／监听防自匹配）——本手册不复制，冲突以 COLLAB 为准。

## 6｜知识分层纪律（作者裁定，2026-11-15）

- **机制类知识的家在仓库，不在会话记忆**：条款/规则/判词/命中案例/复审项/执行记录 → 进 `system/`（通用条款）、`system/skills/`（技能真源）、项目内的执行记录（如有）、本手册（运维事实）、COLLAB/AGENTS（契约与红线）。只有进库（git 推 GitHub）的知识，GPT 席／qoder 席／未来接手 AI 才看得到。
- **各席私有记忆（如 zcode 的 memory/）只留四样**：① 作者裁定与偏好（不在仓库的）② 进度锚点 ③ 指针（这条机制家在哪，给路径/issue 号）④ 尚未进库的教训——④ 尽快落簿记后降级为指针。
- **技能真源一律在 `gpt-novel/system/skills/<name>/`（进库）**；`~/.agents/skills/` 与 `~/.qoder/skills/` 只是安装位，靠各技能 `install.sh` 同步、`check_skill_copies.sh` 逐字节校验（skill-edit-sync 三步：定真源→改真源→同步校验）。改技能先定真源，直接改安装位＝白改（下次 install 被覆盖）。**何时必须跑（2026-12-05 起为契约纪律）：本机合并或拉取到改动 `system/skills/<name>/` 载荷件的提交后，经手席位须下发并在收口处附校验读数——见 `COLLAB.md` §7 第 8 条。**2026-11-15 novel-spine-architect 真源由 ~/.agents 单副本迁入本仓库 `system/skills/novel-spine-architect/`。
- **写任何记忆/笔记前自检一句**：「这条 GPT 需要知道吗？」需要→写仓库，记忆只留指针；不需要→才可进记忆。判据：机制条款正文＝GPT 必需要；个人进度状态＝不需要。
- 命中案例：2026-11-15 作者令「机制相关的不要动不动整到记忆里——记忆没 gh 到 GitHub，gpt 看不到」；当日完成 spine-architect 真源进库＋mech-props-landed 记忆指针化。

## 7｜技能部署边界：仓库真源 ≠ 运行时副本（2026-11-20 建，SYS-1.0 阶段 5）

> 起因：`install.sh` 写的是 `~/.agents/skills/`，但 Local Agent 实际只读它自己的目录。两者长期被混为一谈，导致「改了仓库→以为运行时自动生效」的误判。

### 7.1 三层身份，不可混用

| 层 | 路径 | 角色 |
|---|---|---|
| **① 唯一真源** | `gpt-novel/system/skills/<name>/`（Git 仓库） | **技能内容的唯一真源**。任何修改只在这里做。 |
| **② 项目安装位** | `~/.agents/skills/`、`~/.qoder/skills/` | `install.sh` 的写入目标。供 `.agents`/`.qoder` 生态的 CLI 使用。 |
| **③ Local Agent 运行时** | `~/Library/Application Support/office-raccoon/agent/skills/` | 商汤小浣熊实际加载技能的目录。**是部署副本，不是第二份维护源。** |

**②和③不是同一件事。** 跑 `install.sh` 只更新②，**不会**更新③；Local Agent 也不读②。

### 7.2 `install.sh` 的性质

```
ROOT="$HOME/.agents/skills"   # 各技能 install.sh 的写入目标
```

它是**项目安装脚本**，不是 Local Agent 的安装器。**不得**把它描述成「装进 Local Agent」。若要用到 Local Agent，须按 §7.4 另行导入。

> **2026-11-28 增补（LEAD 裁定，#51 评论 7224944905、7225618937）**：`gpt-web-handoff`、`novel-chapter-collab`、`skill-edit-sync` 三个技能的 `install.sh` 已把 ③ 列为**明确声明的安装目标**（③ 的根目录不存在则跳过、不新建）。经安装器写入 ③ 只是**文件级部署**——能证明「运行时目录里的文件与 main 一致」，**不能**代替 §7.4 的官方导入验收（C 步 revision 核验），报告里不得写成「已通过官方导入装入 Local Agent」。其余技能的安装器未声明 ③，不擅自扩大（`dev-collab`、`chatgpt-github-connect`、`chatgpt-web-composer-inject` 三个协作技能经 LEAD 明确裁定**不**加 ③）。`check_skill_copies.sh` 自 2026-11-28 起把 ③ 纳入判定。**部署回执不得冒称 Local Agent 已加载新 revision**——那只按 §7.4 的 C 步核验。

### 7.3 导入语义：一次性，不是同步

Local Agent 的「Skills → Installed → Install from Local」是**一次性导入**：把当时那份文件拷进运行时目录，之后与仓库脱钩。

- 无源路径登记、无 watch、无 pull
- 运行时目录里没有通用技能 revision 字段（只有内置 `raccoon-visualize` 有 digest 收据）
- **仓库更新不会自动传播到运行时**

### 7.4 更新与核验（三步，缺一不可）

**第一步｜改真源**：只改 `system/skills/<name>/`，提交进库。

**第二步｜导入或重新导入**：Local Agent → Install from Local → 选中该技能目录。已存在的同名技能会被要求确认覆盖（`conflictPolicy: overwrite`）。

**第三步｜核对实际部署版本**（这一步最容易被跳过）：

```bash
# A. 比文件内容：真源 vs 运行时副本，逐字节
diff -r system/skills/<name>/ \
  "$HOME/Library/Application Support/office-raccoon/agent/skills/<name>/" \
  --exclude=__pycache__ --exclude=install.sh

# B. 比哈希：单文件口径
shasum -a256 system/skills/<name>/SKILL.md \
  "$HOME/Library/Application Support/office-raccoon/agent/skills/<name>/SKILL.md"

# C. 比运行时实际加载的 revision（最权威）
#    用 list_skills 查该技能，记下 revision；再用 get_skill 读，比对同一 revision。
#    revision 变化 = 运行时确实换成了新内容；revision 不变 = 还是旧版，导入没生效。
```

**判据**：A 无差异 且 B 哈希相同 且 C 的 revision 与本次改动对应 —— 三者齐备才算「运行时已更新」。只做 A/B 不做 C，就无法排除「文件换了但运行时仍加载缓存版本」。

### 7.5 临时探针的清理

验证导入链路时可造一次性探针技能（单文件 `SKILL.md`，调用返回固定标记）。用完必须清理并核验：

```bash
# 1. 移出运行时目录（不要留在原地）
mv "$HOME/Library/Application Support/office-raccoon/agent/skills/<probe-name>" /tmp/

# 2. 核验：目录不存在 + list 查不到
ls -d "$HOME/Library/Application Support/office-raccoon/agent/skills/<probe-name>"   # 应报 No such file
# 3. 用 list_skills 搜该名字，应返回 total: 0
```

### 7.6 明确不做

- **不开发同步器**：仓库→运行时的自动同步不在系统范围内，靠 §7.4 手工三步。
- **不直接 `cp` 进应用内部目录冒充官方导入**：`cp` 只能证明「运行时能读到该目录里的文件」，**不能**证明官方导入入口工作正常。两者是不同命题，报告中不得混写。经技能自己的 `install.sh` **明确声明的目标**下发除外（§7.2 增补），仍只是文件级部署。
- **不改应用内部配置**、不把运行时副本当第二真源回来改；要把 ③ 声明为某个安装器的目标，须经 LEAD/作者裁定，不为导入 Local Agent 另改安装器。


- 作品层动作（出卡/写/修/机检/登记/commit）＝按机制自主执行、做完报告不等批准；机制层（system/＋system/skills/）改动仍须命中案例＋作者批准。
- 写手席＝ChatGPT 管线（单席直写被作者两问否决；「未被否≠被追认」）。
- 授权范围与例外边界全文在作者裁定录 §5。
