---
name: web-committee
description: web 版评审引擎。把章节/选题打包给网页版 ChatGPT/Claude/DeepSeek/Grok/Kimi/GLM 六席，收 schema 机读判词——E 编辑席（六维+verdict）/ A 席（AI 痕迹硬闸）/ SEED 席（选题五维）三角色。Chrome CDP 9223 驱动，判据由调用方以「判据包」传入（--criteria），驱动层零判据。带全席额度台账（免费版口径：剩余/重置时刻/最近事件一眼可见）+ 熔断三道闸（发送前扫墙/发送后复扫/台账拦截），额度耗尽的席位一封不发、过期自动翻面。与 ai-panel-debate（web 版辩论引擎）同族成对。触发：/web-committee、需要外部多模型评审章节或选题时。
version: 1.7.2
license: MIT
author: jack
tags: [review, committee, chrome, web-ai, fanqie]
---

# web-committee · web 版评审引擎

## 出处（PROVENANCE）
- origin：N2 项目 `rag/selfloop/scripts/web_committee.py` v1.4（commit 68e9319/784759e 谱系），2026-09-06 经用户批准提升为全局技能；2026-09-10 技能侧 v1.5/v1.6 大改（额度熔断三道闸 + 高端档策略组实拍重构），选择器/额度墙硬知识已两边回写。
- 复制独立：本副本与 N2 副本**互不 import 不软链**，各自演化；选择器/额度墙硬知识更新需两边回写。两侧唯一有意分歧=LOG_BASE 默认值（技能侧 `<skill>/runs/`，N2 侧项目内 legacy 路径），可用 `WEB_COMMITTEE_LOG_BASE` 统一覆盖。
- 注入/收取硬知识承继自 ai-panel-debate 模式二（2026-08-26/27 实战）+ 各席实拍修正。

## 前置条件
1. **9223 调试 Chrome 在跑**：`~/myProject/aiCompany/tools/chrome_instance.sh start web-committee`（幂等启动：CDP 归属校验 → stale 锁清理 → 拉起 → 等就绪，失败大声报错不假活）。**无头变体（用户点名才用，如"开会，无头"）**：`start web-committee --headless`——不弹窗口，CDP/截图/判词收发照常；只在冷启动生效，已跑着的有头实例要先 `stop` 再 `--headless` 起才能切。默认 headed 的理由：六席登录态是宝贵资产（profile 五席完整，约 0.6G，2026-09-10 实测），ChatGPT/Claude 等对 headless 指纹有检测风险，无头仅限用户显式点名。数据目录固定 `~/.chrome-profiles/web-committee/`（2026-09-08 迁入，技能目录内旧 chrome_profile 已移除、留符号链接桥接 E14 惯例——**备份/打包本技能目录务必 `cp -P`/`cp -Pr` 不解引用**，别把登录态 profile 拖走）。手工等价：`"Google Chrome" --remote-debugging-port=9223 --user-data-dir=~/.chrome-profiles/web-committee --no-first-run`（勿用日常 profile——Chrome 136+ 禁默认 profile 开调试，且自动化操作强度会毁日常浏览）。CDP 连不上时脚本给友好报错退出（exit 2），启停交 `chrome_instance.sh` 代管（R3 2026-09-08 修订；脚本自身绝不 spawn/kill Chrome）。**窗口策略（2026-09-10 裁定两轮迭代，替代 09-09 全屏裁定）**：有头冷启动=**随机几何·极端二选一**——每窗随机归「宽版」（近满宽+随机矮）或「高版」（近满高+随机窄）：宽/高版互相**不可能**完全包含（各缺一维），同类相含需 x/y 坐标完全重合（概率≈1/50）——多实例同开几乎必然互留可见边；几何互异顺带弱化自动化指纹。**不最小化、别被完全盖住、尽量别切空间**——完全遮挡=Chromium 判 hidden=后台节流，点击稳定性检查会超时、失败率升高（缺席记档不硬灌，但白跑）。宽/高下限（1100/700）保桌面布局断点，防站点切移动端布局坏选择器。
2. **六席登录态**：chatgpt.com / claude.ai / chat.deepseek.com / grok.com / kimi.moonshot.cn / chatglm.cn 在该实例内登录（登录动作只能人做，会话持久）。**2026-09-10 起 claude 账号被 Anthropic 挂起（见已知问题），恢复登录前该席默认缺席**。
3. **判据包**（调用方自带，格式见下）。

## 跨会话串行锁（2026-09-10，董事长拍板「总体大排队」）

实例按场景名单例：写作场景与 coding 场景同时发起评审，第二个会话只会复用同一 Chrome 进程（SingletonLock
只挡双进程，不挡双驱动），同时驱动=tab 抢占/判词回填错位/台账并发写。不做第二实例（六席重登成本高且免费
额度是同一池子），做**跨会话大排队**：

- 驱动入口（probe/seed/doc/review）自动抢 `~/.chrome-profiles/web-committee/.run.lock`（与 quota_cooldown
  同址；内容=pid+占用方+起时+cmd），任务结束 finally 自动释放；`--who writing/audit-run` 标识占用方
  （env `WEB_COMMITTEE_WHO` 同效），供排队方/他场指认
- **被占默认排队等候（大排队）**：每 10s 轮询，占用方退场或进程挂掉即自动接棒，轮到自己才开评——排队立即
  报占用方详情，之后每分钟心跳报已等时长；缺省不限时，`--lock-wait SEC` 设排队上限（超时 exit 5），
  `--no-wait` 才退化为立即退出（exit 5）——流水线自调度重试才用
- 崩溃残留自愈：PID 活性+命令行身份双核（承 `.autostop.pid` 惯例），占用进程已死或 pid 已被复用即清锁接管，
  排队方不等挂死进程空转；挂死（进程活着但不动）不可自愈——人工核实 pid 后 `rm` 锁文件，排队方随即接棒
- 锁只约束驱动会话，不约束实例进程（实例照常 autostop 兜底）；离线命令（--ledger/--ledger-set/--selftest）
  不抢锁。技能/N2 两副本同装同一路径锁，互斥同一实例；若将来落地第二实例（如 web-committee-code），
  env `WEB_COMMITTEE_LOCK` 指新 profile 下的锁文件即可复用同一机制

## 额度台账 + 熔断三道闸（2026-09-10，最高优先级红线）

> 起因：grok 实拍翻车——额度已耗尽（横幅「距离限制重置还剩 13小时 49分钟」），旧版不知情反复灌包 = 滥用信号。董事长拍板「必须马上纠正」，并要求升级为**全席额度台账**：每个候选一行的记录本，免费版口径下各席额度状态（次数/重置时刻）一眼可见；没额度就不试，等解封自动翻面。

### 台账（`~/.chrome-profiles/web-committee/quota_ledger.json`，与 profile 同址=与账号同生命周期，技能/N2 副本共用）

| 字段 | 说明 |
|---|---|
| status | `available`（有空间，额度未验证）/ `exhausted`（耗尽/禁言，until_ts 前拒跑）/ `unusable`（账号挂起/未登录）/ `unknown`（未探明，发送即验证）/ `disabled`（用户拍板停用）。禁言横幅（如 deepseek「禁言至 YYYY 年 M 月 D 日 HH:MM」）解析出截止时刻→同 exhausted 语义自动解封 |
| sends_today / last_send_date | 每席每日发送计数（**v2 起只记读数不拦截**）；如需试验性限流，env `WEB_COMMITTEE_DAILY_LIMIT` 设正整数才生效（缺省 0=不限） |
| quota_kind | `window`（按条数窗口：chatgpt）/ `weekly_pool`（每周用量池：grok，2026-09 调研口径——**until_ts 语义=「本周池耗尽标记/周界」而非短冷却时刻，台账打印行对 weekly_pool 显示周口径**）/ `points`（积分制可读余额：glm）/ `unknown`（deepseek 无计量等） |
| remaining / until_ts / reset_note | 能读到的才填：glm 积分余额、grok 重置倒计时、撞墙时刻；**平台不暴露的如实标未探明，不编数字** |
| last_event / evidence / last_checked_ts / source | 最近发生了什么、页面证据原句、何时核查、谁写的（run/probe/manual/import/auto） |

**状态机**：`exhausted` 且未到 until → 拦截；过了 until → **自动翻 `available(待发送验证)`**，下一次发送本身就是验证；`unusable`/`disabled` → 拦截。拦截期内连页面都不导航（零足迹）。

**更新时机**：① probe 体检后（顺手读 glm 积分、解析重置倒计时）；② 每席尝试后（成功/失败都写事件+温养计数）；③ 撞墙/禁言瞬间立即写（解析重置或禁言时刻+抓证据原句行）；④ **编辑器缺席路径也做账号级扫描**（2026-09-10 deepseek 禁言实拍：横幅顶掉 composer，看起来像编辑器坏了，实为禁言）；⑤ 手工 `--ledger-set`；⑥ 每次运行结束自动打印整表。

### 熔断三道闸（闸1/闸2 不可越，闸3=台账拦截可 `--ignore-cooldown` 显式越过）

| 闸 | 时机 | 行为 |
|---|---|---|
| 闸1 | 发送前（编辑器在位后） | 全页扫 quota_wall，命中即**一封不发**，台账记 exhausted |
| 闸2 | 发送后 3s | 复扫（横幅多在提交后才出现），命中立即熔断，不等收卷超时 |
| 闸3 | 席位开跑前 | 查台账，exhausted/unusable/disabled 直接缺席，不导航 |

- **quota_wall 是消耗品**：各家限额文案常改，全小写 contains 匹配；见到新型横幅→dump 文案→补 `SEATS[seat].quota_wall`→回写本文件+N2。
- 收卷循环内每轮也全页扫墙（老版只扫尾部 3000 字会漏横幅）。

## 用法
```
python3 scripts/web_committee.py --probe [--deep]        # 逐席体检（登录墙+编辑器+高端档入口；--deep 真点入口控件核对后续步，不点档位项）
python3 scripts/web_committee.py --review 1 --source 章节.md \
    --role E|A --criteria <判据包目录> [--seats glm,deepseek,...] [--out DIR] \
    [--mode premium|fast|keep] [--wait 420] [--who TAG]    # 默认 premium=提交前点高端档；--who=占用方标识（串行锁）
python3 scripts/web_committee.py --seed 种子.json --criteria <判据包目录> [--seats ...]
                                                          # seed/doc 模式缺省角色即 SEED（v1.5 修复，不再误用 E 模板）
python3 scripts/web_committee.py --doc 文档.md --role E    # 任意文档：文本注入该角色模板（占位符双风格兼容）
python3 scripts/web_committee.py --lock-wait 600         # 串行锁被占排队上限 600s（缺省不限时）；--no-wait=被占立即退
python3 scripts/web_committee.py --ignore-cooldown        # 显式越过闸3（如确认已手动等待重置）
python3 scripts/web_committee.py --ledger                 # 打印全席额度台账并退出
python3 scripts/web_committee.py --ledger-set grok=exhausted:13小时49分钟   # 手工改台账
python3 scripts/web_committee.py --ledger-set claude=unusable:账号挂起      # （available/unusable/exhausted/unknown/disabled）
python3 scripts/web_committee.py --selftest               # 离线自测（36 项：策略组/台账状态机/占位符/解析链/横幅解析等）
```
- 输出缺省落 `<skill>/runs/`（web1=章节评审、web_seeds=选题评审、quota_cooldown.json=熔断状态）；`--out` 或 `WEB_COMMITTEE_LOG_BASE` 可改。
- **退出码**：0=至少一席机读入库；2=用法/环境错误（CDP 不通、判据包角色未注册、占位符未填充拒发）；4=跑完但 0 席入库（流水线据此分支）；5=串行锁放弃（仅 --no-wait 或排队超 --lock-wait 上限；缺省不限时排队不会出现 5）。
- **默认席位（--seats 缺省）= 启用席**：chatgpt / deepseek / glm（claude 2026-09-10 停用、kimi 2026-09-06 停用、grok 额度恢复前靠熔断自动跳过）。

## 判据包格式（调用方传入）
```
<criteria_dir>/
  roles.json   # 角色注册表：{角色: {schema, required[解析必备键], loose_keys[散文兜底抽取键],
               #   loose_aliases[中文别名→键名，loose2 命中率], placeholders[模板占位符，渲染后强校验]}}
  E.md / A.md / SEED.md   # prompt 模板，占位符 {chapter} {chapter_text} {seed_label} {seed_text}
```
判据与驱动分离：换评审标准只改包，代码零改动。v1.5 起 `placeholders` 为活配置：渲染后按注册表强校验，占位符残留即拒发（exit 2）——带 `{chapter_text}` 字面量出去=评审包作废。

## 角色三席
| 角色 | 用途 | 产出 |
|---|---|---|
| E | 编辑签约线六维（题材/钩子/人设/主线/节奏/硬伤） | pass\|warn\|reject + first_show_predict |
| A | AI 痕迹硬闸（平台检测线口径） | ai_trace_score 0-100 + band |
| SEED | 新书选题五维（题材/金手指/钩子/爽点/差异化） | proceed\|restructure\|reject |

## 影子席协议（新引擎候选，flag-only）

引入 API / CLI / 新 web 址做候选判官时，先跑影子，**不参与主判聚合**：

1. **同源判据包**：直接 import 生产 `web_committee.py` 的 `build_payload` / `parse_response` / `sanitize_verdict`，驱动层零判据，禁止复制判据。
2. **预注册冻结**：发车前写死验收线（有效回执率 / schema 合规率 / 重复采纳），口径从代码真源机检——解析档位只有 `strict/loose/loose2/fail`（无 lenient），verdict 值域含 `warn`；跑完禁改阈值/判据/加臂。
3. **隔离与标记**：影子产物独立目录，文件名带 engine（如 `qodercli__qwen38max__E`）；不写主台账、不进 findings 池。
4. **生产指纹**：只读生产章节；跑前跑后比对 ledger/state/drafts（行数 + sha256），断言不变。
5. **失败处置**：已发车判失败不回溯；仅改运输层（如显式 system prompt）也须另立 v2 预注册并写明唯一变量。
6. **通道锁**：影子走 web 席时排同一跨会话串行锁；走 API/CLI 时不受 9223 锁约束。

参考件：N2 `reports/qodercli_probe_20261030/`（v1 输出 `<tool_call>` 判失败 → v2 加 `--system-prompt` 8/8，flag-only 不参与聚合）。

## 决策不上升（跨模型协作通则；Jack 2026-12-06 定）

协作中的执行层决定**不交用户**：主导方先写下自己的独立意见，只把任务与事实发给对方、请它先独立判断，再对比、定案、直接执行，只向用户报结果。花钱、人选、授权、对外承诺，以及项目机制里明文规定的人审闸门，仍归用户（不催）。完整做法见 `dev-collab` 与 `github-relay-collab` 技能的「决策不上升」一节。

## 纪律红线（违反即翻车）
1. **机读铁律**：判词过 strict/loose/loose2 三级解析才入统计，parse_fail 只留 raw（散文判词不计）。verdict/scores 入库前归一化（中文同义词映射+分数强转 int，野值打 `verdict_nonstandard` 标不丢弃）。
2. **账号温养 v2（2026-09-16 拍板，推翻 09-10 计数器制）**：顺序执行绝不并发——单场内六席串行 + 跨会话实例串行锁（被占排队等候轮到为止，见「跨会话串行锁」节）；**每日条数上限废除**（缺省 0=信号驱动：额度与否由熔断三道闸读平台信号自动管，平台告知才停）；治行为风控靠**动作间隔随机化 5–12s**（替代固定 5s 机械节奏）；失败缺席记档，禁重试风暴；发送后验证 composer 已清空（发送未生效不重试，防正文滞留误发）。
3. **额度熔断**：见「额度台账 + 熔断三道闸」节。台账拦截期内绝不导航、绝不重试；`--ignore-cooldown` 只能在用户显式点名时用。

> **温养纪律 v2 变更记录（2026-09-16，董事长拍板）**：09-10 的 `DAILY_SEND_LIMIT=1` 计数器制废除——它防错了对象（撞墙是额度问题，三道闸自动管；claude/deepseek 阵亡是行为风控，靠拟人化治，条数限制两者都不治）。缺省不限条数、间隔随机化、账号事件率当反馈读数。回滚开关：env `WEB_COMMITTEE_DAILY_LIMIT=<n>`。
4. **缺席宽容**：席位挂了/额度尽/未登录就少一票，≥3 席即可开评——设计如此，不为凑满死磕。
5. **诊断纪律**：web 席产出=预检硬闸+选题输入+诊断积累；意见驱动系统修正须 Kappa≥0.4×金标交叉验证（勿重蹈「评委驱动修系统」三周零签约的覆辙）。
6. 动作间隔 ≥5s；Chrome 生命周期统一走 `aiCompany/tools/chrome_instance.sh`（幂等启动 + 身份校验优雅关闭，只碰 `~/.chrome-profiles/` 在册实例）；绝不 pkill/killall 按进程名杀，绝不碰日常 Chrome。

## 模式配置矩阵·策略组版（2026-09-10 全席实拍重构）

> **全席高端档铁律**（2026-09-08 董事长拍板，覆盖当日旧矩阵）：提交评审包前，驱动先启用该席的高端模式（思考/专家档）。免费额度烧尽即熔断记档，**禁降档硬塞**。元规则：**档位=仪器配置，改档=仪器换代重基线**，台账 `mode` 字段记 `premium(...) / premium:partial / premium:unverified / fast / keep`，partial/unverified 读数视同 fast 段剔除。**盲审红线不变**：高端档 ≠ 开搜索，E/SEED 席禁搜索防在架书盲审污染。
>
> **2026-09-10 实拍修正**：deepseek 只点专家模式不点深度思考（董事长点名瑕疵）→ 策略组两步修复并实弹验证；其余各席入口全部按当日 DOM 实拍重配。

| 席位 | 高端档入口（2026-09-10 实拍） | 状态 |
|---|---|---|
| chatgpt | composer「思考」pill（aria-pressed 单步开关）；旧两步菜单留作兜底策略 | **实弹验证过**（aria-pressed=true 复核） |
| deepseek | ①`div[role=radio]` 专家模式（幂等）→ ②`div.ds-toggle-button` 深度思考 chip（aria-pressed+`ds-toggle-button--selected`） | **实弹验证过**（aria-pressed=true 复核）——修「只点专家没点深度思考」 |
| grok | 「Fast」下拉 → menuitemradio **Expert**（菜单=Build/Auto/Expert/Heavy；Expert=思考档；**Heavy=SuperGrok 付费墙禁点**）；选完触发钮文本 Fast→Expert（VERIFY 表证实） | 待额度恢复后首跑验证（今 22:41 前熔断中） |
| glm | `.think-mode-trigger` 下拉=GLM-5.3/GLM-Flash(new)/思考强度：极致；选档按 2026-12-05 新规矩（web-llm-probe §1.6）：每席先开思考、选最高级可用版本——GLM 首选 5.4，不可用再 5.3 | **实弹验证过**（trigger='GLM-Flash极致' 复核） |
| claude | 模型菜单→Extended thinking（表保留） | **停用**（账号被挂起，见已知问题） |
| kimi | 长思考/深度思考（表保留） | 停用（2026-09-06 拍板） |

- **策略组结构**：`MODE_PREMIUM[seat] = [策略, ...]`（依序尝试）；每策略=`[步骤, ...]`；每步=选择器列表（按序试点）或 `{"verify": [...]}`（核对步：只在位核对不点击）。每策略最后一步才是模式控件（toggle 语义）：aria-pressed/aria-checked=true 已开启即跳点；非最后一步（radio/开菜单）为幂等控件无条件点击。
- **收敛验证**：最后一步点击后读状态，明确未激活→补点一次；控件消失/状态读不出→查 `MODE_PREMIUM_VERIFY` 表（grok：触发钮文本变 Expert 即证实）；仍不行→`premium:unverified` 记档照发。
- **收卷窗口已按思考档上调（2026-09-10）**：chatgpt 240s / claude 300s / deepseek 420s / grok 300s / glm 300s；稳定判据 3 轮（15s 无增长才收，防思考档流式卡顿误截断）；仍不够 `--wait SEC` 覆盖。
- **选择器是消耗品**：改版先 dump 页面骨架实拍，再改 `MODE_PREMIUM`/`MODE_PREMIUM_VERIFY` 表，回写本段（N2 副本两边同步）。`--probe --deep` 会真点首策略第一步入口（幂等控件），菜单项只看不点。

### 分层调度频率（2026-09-16 温养 v2 配套，依据 aiCompany notes/2026-09-16_web平台免费额度调研.md）

| 层 | 席位 | 调度口径 |
|---|---|---|
| 高频层 | DeepSeek | 无计量（网页版免费几乎不限次），**主力评审优先席**；唯一风险是行为风控（曾有禁言实拍）→ 靠动作间隔随机化治风控 |
| 周池层 | Grok | 每周用量池（`quota_kind=weekly_pool`）：平时攒额度，**仅要紧评审动用**；爆发式连发极危险，调度按周配额规划 |
| 窗口层 | ChatGPT | 思考档约 10 条/5h（普通聊天不限次）：密集评审按 5h 窗间隔派发，超额回落 mini |
| 停用 | Claude | 账号已注销（2026-09-12），web 侧永久退役；claude 族评审由 API 链承担 |
| 积分层 | GLM | 按台账积分余额预算派发；选档不因省积分降档——按 web-llm-probe §1.6（2026-12-05）选每席最高级可用版本 |

## 席位适配表维护
选择器与限额文案都是消耗品（各家 UI 常改版），2026-09-10 一日内的实拍变化：grok「Think」按钮已没了（变 Fast 下拉四选项）；glm「深度思考」chip 已没了（变 `.think-mode-trigger` 模型+思考强度下拉，无 aria 无文字按钮、须聚焦输入框才渲染）；deepseek 专家模式与深度思考是两个独立控件。chatgpt composer 换版（#prompt-textarea→混淆类名 textarea，已加 textarea 兜底）。**各家失败时先 dump 页面骨架实拍，再改 SEATS/MODE_PREMIUM/quota_wall 表，回写本 SKILL.md 硬知识段（N2 两边同步）**。

> **发问前两道准备（2026-12-05 用户指令，规则真源＝web-llm-probe §1.6，本处不重复维护）**：
> 每席评审前先**开思考模式**（页面事实核对已开，核不过不发），再**选最高级可用版本**
> （可用＝当前账号不额外付费就能用；不可用依次降级，如 GLM 首选 5.4、5.4 不可用再 5.3；Kimi / DeepSeek 同理）。
> **脚本内 `MODE_PREMIUM["glm"]` 仍是 verify 核对型（只核对不选档）**，下次运行前须按 §1.6 新规矩更新并实拍核对。

## 已知问题（2026-09-10 更新）
- **2026-09-10 claude 账号被 Anthropic 挂起**：`claude.ai/restricted`「Your account is on hold on Sep 10, 2026, 6:25 AM because of unusual activity」，申诉审核约 10 天。已 `enabled=false` 停用防雪上加霜；**申诉（Request a review）只能人做**。前车之鉴：高频自动化评审就是「unusual activity」，各席节奏纪律（红线 2/3）必须守。
- **2026-09-10 grok 额度翻车→熔断机制**：grok 额度耗尽（重置约 22:41 当晚），旧版不知情反复灌包；v1.5 三道闸修复+人工预置冷却。冷却自然过期前勿 `--ignore-cooldown` 硬闯。
- **2026-09-10 全线战况（台账在册，一天三起账号级事件=节奏过猛的铁证）**：claude 挂起 06:25（申诉≈10 天）；deepseek **禁言至 09-11 10:10**（「违反用户使用规范」横幅顶掉 composer，曾误判编辑器缺席）；chatgpt 额度墙至 21:03（闸2 实抓）；grok 额度墙至 22:41（截图人工预置）；kimi 停用；**glm 是当日唯一健康席**（积分 863.53）。应对（09-10 当时的处置，09-16 已被 v2 推翻）：台账全线在册、解封后首轮发送自动验证翻面；当时另落了 `DAILY_SEND_LIMIT=1` 计数器，后判定防错对象（见红线 2 的 v2 变更记录）已废除。
- **2026-09-09 资产化+桥接**：profile 实体迁 `~/.chrome-profiles/web-committee/`（五席登录态完整，约 0.6G），**旧路径 `~/.agents/skills/web-committee/chrome_profile` 已符号链接桥接**——E14 惯例（9224+旧路径）与 `WEB_COMMITTEE_CDP` 原样可跑。9223 端口冲突已解除（chrome9223 守护 bootout、zhihu 迁 9225）；委员会端口 9223（注册表）vs 9224（xfiles 战役惯例）白天仲裁中（ALERTS.md 2026-09-09）。启停交 `aiCompany/tools/chrome_instance.sh`。
- chatgpt：编辑器间歇缺席（登录 OK 但 textarea 点击偶发超时）——重试或错峰可救。站点共有「编辑器间歇挂载」现象：错峰低频是正解，深夜/清晨窗成功率高。
- payload >6000 字符时驱动会告警（各站 composer 有字数上限，超限静默不发送）；发送后 composer 未清空=未生效，记档不重试。

### grok 档位禁点修正（2026-09-12）
- 实拍：免费账号点 Fast→Expert 会弹出 SuperGrok 价目页（URL 变 `#subscribe`），收卷必 timeout。
  证据：`web_runs/grok_TECH_*_fail.png`（价为 Lite $10/SuperGrok $30/Plus $100/Heavy $300）。
- 菜单实拍：`menuitemradio` = Fast/Build/Auto/Expert/Heavy，原选择器只匹配 Expert 一项，**不是误点 Heavy**。
- 处置：`MODE_PREMIUM['grok']` 改为**只核对不点击**；在位且已是 Expert 才认 premium，否则 `premium:unverified` 以 Fast 档发送。
- 纪律：**严禁再点 grok 任何档位项**；若站点将来放开 Expert，先实拍确认再改回。
