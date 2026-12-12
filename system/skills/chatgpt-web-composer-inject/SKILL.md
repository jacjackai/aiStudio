---
name: chatgpt-web-composer-inject
description: bsk 借窗驱动 ChatGPT 网页版收发消息的浏览器层配方：会话短码生命周期（空闲 5 分钟自停、新会话 tab 先 navigate）、可见 composer 定位（快照 ref 防 SPA 残留双编辑器）、原生 fill 写入与标记回读校验（execCommand 路线在 0.4.2 已退役）、发送与投递确认（含 URL mark 假阴性）、上下文耗尽会话迁移。触发：需要向 chatgpt.com 网页会话注入或发送消息、注入被吞或开头丢失、Enter/发送按钮无反应、bsk 会话暴毙重连、出现上下文耗尽横幅（「聊天上下文已用完」或免费版「…升级以在此继续」）需要迁会话、判词回复句中截断需续写（NUDGE）、线程区回读异常短疑页面虚拟化、会话 URL 失效需找回、多自动化并发派工撞通道（`permission_denied` user still operating）时使用；只管浏览器层收发，协作协议层走 dev-collab。
---

# ChatGPT Web Composer Inject

## 适用范围

- 前置：本机装有 bsk CLI，浏览器已登录 chatgpt.com。
- 职责边界：本技能只管浏览器层「注入 → 回读校验 → 发送 → 迁移」；协作协议层（QODER_PLAN/REPORT 格式、双席分工）由 dev-collab 负责。
- 判据优先于选择器：data-testid/class 会漂移，定位一律用语义判据（可见性 offsetParent、aria 标签）。
- 最后实测 2026-10-13（ChatGPT 免费版网页 UI）。平台改版后先按 §10 速查表重验判据，再全量复用。

## 流程总览

活会话（§1）→ 开会话页并处理草稿（§2）→ 定位可见 composer 注入（§3-4）→ 标记回读（§5）→ 点可见表单内发送按钮（§6）。任一步不符合预期即停，对照 §10 速查表。

## 1. 会话生命周期：短码，不是 window id

- bsk 会话随时暴毙，属常态不是异常。
- 死亡症状：`session not registered or already stopped` / `requested resource does not exist`。
- 恢复三步：`bsk session list` 与 `bsk browsers` 看现状 → `bsk session start` 新建 → 之后所有命令一律用返回的 4 位短码（如 `tqrm`）。
- 会话空闲 5 分钟即死；每次敲门先 `bsk session list`，死了 `session start` + `navigate` 到现役 URL。回读超时也先查这一条：无 active session 说明敲门会话早已死，先排除通道故障再判「对席没回」。
- **新会话的 agent tab 落在 `about:blank`**：不先 `bsk navigate --session <短码> <URL>` 就 `cooperate sync`，会报 `permission_denied`／`frame_unobservable`（2026-11-08 实测）。navigate 的 URL 是位置参数（没有 `--url`）；navigate 与「打开会话页并处理草稿」（§2）是同一步。
- 把 agent window id 当 session 传会报「未注册」——短码每次重启都变，window id 不是会话标识。
- 会话 URL（`https://chatgpt.com/c/<uuid>`）是**登记句柄，非永久有效**——站点侧自动迁移会更换 UUID（实测连迁三代后注册 URL 失效，落主页「今天想聊点什么？」），失效按 §8 末尾找回规程处理；短码是易变句柄。URL 存登记处（协议/memory），短码只在本轮用。
- **并发派工（2026-11-08 实测）**：bsk 支持多会话并行（`browsers` 的 SESSIONS 可 >1），各会话独立 Agent Window/tab，`mode=human`／`permission_denied` 按 tab 记账互不传染。多自动化同时派工时**各 `session start` 开自己的短码**（可带 `--agent-name`/`--project` 标识）再 navigate 到登记 URL，勿共用现役短码——两个自动化抢同一 tab 会互翻 mode。官方并行总纲另见 browser-skill 技能 `references/tabs-and-profiles.md`「Parallel tasks」（重点讲同 profile 登录态冲突，与本条互补）。`cooperate sync` 报 `permission_denied "user still operating this tab"` 时先辨占用方：另一自动化并发占用 → 开自己的新会话照常走，**不 `cooperate wait` 死等、不 `session stop` 别人的会话**（打断对方投递）；确是人类在操作 → 才走让渡/重绑。线程层另议：并发任务若目标同一条 ChatGPT 会话线，消息会穿插，该层仍须串行（协作纪律管）。

## 2. 打开会话与草稿处理

- `bsk navigate --session <短码> <URL>` 打开会话页，等 composer 出现再操作。
- composer 草稿按会话保留：会话暴毙前没发出的内容，重开后仍在输入框里。
- 草稿是本轮载荷 → 先回读确认完整，再直接发送；陈稿 → 清空并回读 `len=0` 后再注入。
- 清空 composer 别用 `ce.textContent = ''` 或 `execCommand('selectAll')+delete`——React/ProseMirror 的草稿状态不入账，DOM 被清后下一次渲染会把状态里的旧文本回滚到 composer 里（实测 f70da137 06:57:19：病根找到了，React 内部草稿状态与 DOM 脱钩，execCommand 的清空被重渲染回滚）。**正解**：原生按键管线——focus 可见 composer → `Meta+A`（macOS）/ `Control+A` → `Delete`，走 React 真实输入事件。
- 重开会话先枚举再决定，勿直接重注入——草稿幸存时重复注入会叠加：实测同一报告 readback 序列 1478→2969→4447→5956（每轮原样追加一份）。

## 3. 双 composer 陷阱（吞字的根源）

- 页面可能同时存在多个 `contenteditable` 编辑器节点：包括隐藏的旧草稿节点和当前可交互的 composer。
- 这些节点可能具有相同或相近的 `aria-label`、class，不能仅凭属性相同就认定目标唯一。
- `offsetParent !== null` 只能作为可见性筛选条件之一，不能单独证明节点属于当前会话的有效 composer，也不能证明它是后续操作应使用的目标。
- 不能直接使用未过滤的 `querySelector()`：它可能命中文档序靠前的隐藏旧节点。
- 操作前必须枚举候选节点，并确认目标唯一；候选数不是 1 时停止，不得猜测或继续注入。

只读诊断示例：

```js
(() => {
  const candidates = [...document.querySelectorAll(
    'form [contenteditable="true"]'
  )].filter(ce =>
    ce.offsetParent !== null &&
    ce.closest('form') !== null
  );

  return candidates.map((ce, index) => ({
    index,
    form: ce.closest('form'),
    textLength: ce.textContent.length,
    ariaLabel: ce.getAttribute('aria-label')
  }));
})()
```

上述代码只用于枚举和诊断，不是现行投递实现。

不得把 .pop() 当作唯一性验证：它只取最后一个候选节点，并不能证明候选集合中只有一个有效 composer。

当前投递实现：novel-chapter-collab/scripts/nudge.sh。

它通过 BSK 快照识别可见 .ProseMirror，取得对应 composer_ref。

后续动作使用快照引用，不直接用 .ProseMirror 选择器执行填充、点击或按键。

脚本自带 A—J 自测；自测失败必须在发送前退出。

注入、回读、发送必须针对同一个已确认的 composer。目标不唯一、快照引用失效或状态无法确认时，一律停止。

## 4. 注入（现行：nudge.sh 快照引用流程）

现行实现以 novel-chapter-collab/scripts/nudge.sh 为准。
本技能不再提供独立的 DOM 写入配方。特别是 document.execCommand('insertText') 在 bsk 0.4.2 下已退役，不得用于真实投递。

现行投递脚本：novel-chapter-collab/scripts/nudge.sh。

当前脚本使用原生 bsk fill --no-clear；在特定会话中 fill 失败时，按脚本定义的原生 ClipboardEvent paste fallback 处理。

清场、填充、点击和按键均由脚本封装的 BSK 操作及快照引用完成。

禁止在 bsk evaluate 中通过 execCommand、直接赋值 textContent、innerHTML 等方式写入 composer。

禁止将旧脚本中的 execCommand 注入片段复制到新脚本或手工执行。

长内容、回读标记、发送确认等操作按 nudge.sh 自身实现执行；不得绕开脚本的发送前自测和硬校验。

nudge.sh --self-test 是本地固定回归测试，不连接页面、不发送消息；它通过不代表真实 DOM 或真实投递已经通过运行时验证。

真实投递必须保留脚本自身的投递确认结果；仅仅注入成功、点击成功或 composer 清空，都不能单独作为完整送达证明。

本技能其余章节中若出现与上述现行路径冲突的旧操作示例，以本节为准；旧路径只能作为历史故障记录，不得作为备用操作配方。


**A 的验收限制：** 文档不能宣称 `closest('form')`＋`.pop()` 是 `nudge.sh` 的现行选择逻辑。若作者希望把这套 DOM 选择逻辑真正并入现行实现，应另行修改并测试 `nudge.sh`；不能只改文档制造实现与说明一致的假象。

## 历史归档：execCommand 注入路线（2026-11-06 起 bsk 0.4.2 下已退役）
以下内容为历史故障记录与旧实现复现，**禁止作为现行操作配方**；现行路径见上方 §4。

> **〔2026-11-06 更正：execCommand 路线在 bsk 0.4.2 下已死，仅留历史〕** 在 `bsk evaluate` 里跑 `document.execCommand('insertText')` 会被扩展记成**人类输入**（`type: input`），标签页翻成 `mode=human` 后**永久收回控制权**（`User activity revoked`，不自动过期；`cooperate wait` 不阻塞，官方 wait→sync 是空转；`--policy target` 也夺不回来）。唯一恢复＝重绑会话（`session stop` → `session start` → `navigate`）。**现行写路径＝原生 `bsk fill --no-clear`**：fill 报 `page moved focus away` 时先做一次真实按键预热（`press 'x'` → `Meta+A` → `Backspace`，全部带 `--selector`/`--ref`）再重试；清场＝点进 composer 后原生 `Meta+A`＋`Backspace`。点击/按键走原生 `click`／`press`，**禁止在任何 evaluate 里写 DOM 文本**。参考实现：`novel-chapter-collab/scripts/nudge.sh`（自测 A—I）。以下原文只作历史复现。

- 通道：`bsk evaluate --session <短码> --json '<JS>'`；表达式用 IIFE + return。
- 文本走 base64 传输、JS 内 `TextDecoder` 解码——`atob` 直插多字节中文会乱码。
- zsh 下 JS 里的 `!` 触发历史展开——表达式用单引号包裹，判断逻辑避免写 `!`（用真值判断替代）。
- 注入动作：focus 可见 composer → 光标置末（selectNodeContents + collapse(false)）→ `document.execCommand('insertText', false, text)`（ChatGPT 实测 exec=true）。**单次 insertText 换行成段落，ChatGPT 全程照此解析无障碍**——是 4 通道试错后的定型结果（弃用：bsk fill 目标失焦、execCommand('insertParagraph') 双倍膨胀 +16B=16 换行、execCommand('insertLineBreak') 仍双倍、合成 paste 事件被 preventDefault 拦且仍双换行）。注意：污染的旧会话里 execCommand 的 DOM 改动不入 ProseMirror 状态（onChange 不触发、发送按钮长禁），遇禁钮按 §1 走新会话。
- 长内容两步注入：先插说明、回读，再插正文、回读；单次超长（>100KB）必拆。
- `evaluate` 没有 `--code` 参数；也没有 `bsk exec` 子命令——都不存在，别试。

## 5. 回读校验（标记法，不信长度）

- 校验三件套：begin/end 标记命中（如 `QODER_REPORT_BEGIN`/`QODER_REPORT_END`）+ head 前缀 + tail 后缀。
- 禁止用「长度相等」做成功判据。历史上「回读比注入短 20~30 字符」（1594→1567、1500→1478）是读法差异：`textContent` 不计 `<div>`/`<p>` 之间的换行，差值随段数增长——它只说明读法不同，既不是丢字的证据，也不能反过来当「没丢字」的证据。
- **正文完整性判据＝逐字符全等，不删任何空白**（2026-11-28 修订；此前「去掉空白后做字符串全等」的口径作废——全局去空白会把真实多出或缺失的空白一并抹掉，等于放宽校验）。做法：以 DOM 结构为真值，按顺序把文本节点与自动链接节点的文字**原样**拼接，与要发送的原文全等；块（段）数必须等于原文的段数（协议消息必须单行，即 1 段）。校验的对象是**可见 composer**——页面上有两个同名输入框（§3），`querySelector` 取到的是隐藏表单那一份。
- **URL 被异步渲染成链接时的换行，必须有节点为证才能归一化**（2026-11-28 实测）：消息里的裸 URL 会在填入后的一两秒内被换成「自动链接」节点（带 `data-rich-text-generated-autolink` 的 span，内含一个不可编辑的图标组件）。`innerText` 因此在链接文字前多出一个换行（`textContent` 不多），出现的时刻不确定。只凭「换行后面是 https://」就删换行是不够的——那只能说明字符位置符合，不能证明换行来自渲染。现行规则：
  1. 原文必须先满足单行协议；原文里出现换行直接判消息不合格，不做归一化。
  2. **等读数稳定**：填入后连续两次读取结果相同（间隔约 0.7 秒，最多读 6 次），再作数；一直不稳定按不确定处理。
  3. **查 DOM**：确认该 URL 处是一个自动链接节点，且节点文字等于它登记的 `text-link-href`、是 http(s) URL。
  4. **只对已确认的节点边界归一化**：`innerText` 里紧挨该链接文字之前**恰好一个**换行可以去掉；别处多出的换行、连续两个换行、尾部多出内容，一律判不一致。
  5. 归一化之后仍执行完整正文全等比较。**证明不了来源就失败，不归一化**：读不到 DOM（可见 composer 不是恰好一个）、出现别的不可编辑装饰节点（如 @ 提及组件）、链接文字与 href 不符，都判 `UNCERTAIN`，停止自动放行。
  6. **第一次校验不一致时不重发、不重填**：先只读核对编辑器实际内容（头、尾、第一个差异位置）和是否已经发出（输入框是否清空、有无「停止」按钮），再决定下一步——防止重复投递。
  7. **禁止**全局删除空白、放宽长度、只比头尾；真实的正文差异仍然必须失败。
- 现行实现：`scripts/composer_verify.js`（见 §11）——`readComposerDom` 在页面内读可见 composer 的结构，`verifyComposer` 按上述规则判定，`readUntilStable` 等读数稳定。
- **思考模式开关（T1–T5；作者令：发消息前必须开着）**：页面上有两个同名输入框，隐藏表单那一份的开关常是「按下但禁用」，读它等于读错（2026-11-28 实测）。①只认可见 composer 所属表单里**恰好一个、可见、未禁用**的开关，`aria-pressed="true"` 才算开着（`thinkingOn`）；②关着只点这一个开关（页面内 `turnThinkingOn`），随后**重新读取**确认确实为 true，不以「点击成功」为准；③切换后把正文再校验一次（切换可能改动编辑器）；④最终核对发生在「正文已填入且校验通过之后、按 Enter 之前」，更早时点的核对不算数；⑤任何一步确认不了就停发。

## 6. 发送

- 点可见表单内的发送按钮：先 `button[data-testid=send-button]`，没有再在可见表单的按钮里按 aria「发送」枚举——testid 会漂移成 null，aria 语义更稳。
- 不要用 `bsk press Enter` 发送：它打焦点元素，常是隐藏表单 → CDP `Element is not focusable`；合成键盘事件又被 React 忽略。真实点击发送按钮是可靠路径。
- 发送成功判据 checklist（五条全过才算数）：
  1. 枚举含可见件，且已确认隐藏件内容（注入确实落在可见件）；
  2. 首尾标记完整，正文按 §5 逐字符全等校验通过（长度不作判据）；
  3. 点按钮发送，非 press；
  4. `composerLen == 0`；新会话首条另验 URL 从 `local-chatgpt%3A<uuid>` 定型为 `/c/<uuid>`；
  5. 线程区可见 END 标记。

## 7. 发送被阻塞的两种现场

- 上下文耗尽横幅在场，两种文案并存（实测枚举命中词）：其一「聊天上下文已用完」；其二「免费版」横幅，含「开始新聊天，并自动带入本次对话摘要；或升级以在此继续」与按钮「领取免费优惠」。症状相同：Enter 和点击全部无效、composer 保持内容——免费版上限，别重试，直接走 §8 迁移。
- 静默禁发（`aria-disabled=true` 且无报错条）的稳定判别法：**全页 `document.body.innerText` 扫关键词**（候选表 `[上下文容量, 开始新聊天, 聊天上下文已用完, 升级以在此继续, 领取免费优惠]`，任一命中即判定通道死亡）——不依赖横幅定位器（横幅 DOM 路径会漂移），走 body 文本扫描更稳、且能捕获 Claude/Grok 等同类静态文案的轻微变动。
- 横幅在场即判定通道死亡：停止发送尝试，不得假装已送达（§6 判据未全过＝未送达，禁止用其他通道结论顶替）；先走 §8 迁移，迁移不可行时如实上报通道状态，升级用户决策。
- 发送按钮 `aria-disabled=true` 且页面有 dialog、模型空闲：先看 dialog 是什么（GitHub 授权等账号级操作不代点，交用户决策）；连点两次无效就停手；合成事件、聚焦后 Enter 都可能无效；页面状态自行恢复后重试是安全的（草稿不丢）。

## 8. 会话迁移（上下文耗尽）

- 点横幅里的「在新聊天中继续」——自动带摘要迁移。
- 不走侧边栏「新聊天」（不带摘要）；不碰侧边栏 Codex（仓库绑定的编码代理，另一产品）。
- 点完 URL 先是过渡态 `local-chatgpt%3A<uuid>`，稳定后为新 `/c/<uuid>`；页面出现「接续自：<旧标题>」即成功。
- 迁移后：更新会话 URL 登记（协议 §0 / memory）；首条注入前可加一段「通道迁移说明」。
- 迁移=新建一次会话，受站点新建节流约束（新建间隔 ≥10 分钟、每日 ≤8 次、每小时 ≤4 次，按协作纪律执行）；网页风控纪律（续发优先、不主动新建）下，仅在上下文真耗尽时执行。
- 迁移后按 §2 草稿幸存规则先查 composer 再决定是否重注入（迁移带入摘要，原草稿可能仍在，勿叠加）。
- **注册 URL 失效找回**：症状＝导航后落主页「今天想聊点什么？」、或 bodyLen 异常短且线程区空、或页面标题对不上登记会话。处置：侧栏「最近」按标题匹配原会话（标题可能含乱码字符，按前缀匹配），定位后把新 UUID 回填登记处。找回后先按 §2 查 composer 草稿再动作。找不到就如实上报，别硬猜。

## 9. 读回复

- 发送成功后等回复完成（无「正在思考」、出现「回答已完成」）再读全文抓判词。
- 线程区回读警惕**页面虚拟化**：渲染区只含首尾消息，`document.body.innerText` 很短 ≠ 会话空（实测 9+ 轮对话只渲染 1 轮、bodyLen=429、渲染区仅 8046 字）。`scrollTo` 被虚拟化列表（virtuoso）拦截，滚动改派 wheel 事件。读判词正解：点「最新一条回复」跳转链接 + `querySelectorAll('[data-message-author-role]')` 取最后一个元素。composer 注入回读（§5）不受虚拟化影响——虚拟化只卸线程区旧消息，别误判注入失败。
- 主路径走不通时降级：DOM 中 `data-message-author-role` 元素不一定存在（实测 2026-10-13 长跑后缺位），用「**ChatGPT 说**」正文锚点——找文本节点含「ChatGPT 说」前缀的块（AI 回复首段 ChatGPT 显式标记），取其下第一个 `<p>`/`<div>` 文本节点。**TODO**：本路径仅经预备性观察未做完整 AB 验证，下次遇到缺失主路径时实测落地。
- 判词**句中截断**先分两型再动手：线程区有「最新一条回复」跳转链接＝**显示截断**（虚拟化卸载了该条），点链接重读即可，勿发 nudge；无跳转、回复真停在半句＝**生成截断**，勿重注入报告（§2 叠加陷阱），发短续写 nudge：指明中断原句 + 末尾注明「若提示额度不支持则走 §8 迁移」，首尾带标记（如 `NUDGE-CONT`/`NUDGE-END`）经注入脚本 `--begin/--end` 发送。**nudge 文件必须自带 begin/end 标记**——忘了则脚本回读校验直接 fail（实测踩过）。
- 页面弹授权弹窗（始终允许/拒绝/允许一次）属账号级操作，列出选项交用户，不代点。

## 10. 常见错误速查表

| 症状 | 原因 | 动作 |
|---|---|---|
| session not registered / does not exist | 会话暴毙 | §1 三步恢复，换新短码 |
| unexpected argument '--code' | evaluate 无此参数 | 去掉该参数 |
| unrecognized subcommand 'exec' | 无此子命令 | 用 evaluate |
| press 报 Element is not focusable | 焦点在隐藏表单 | 改点可见表单内发送按钮 |
| 注入后开头 N 字符丢失 | 打进隐藏 composer | §3 重新定位可见件，清隐藏草稿 |
| ERR_NO_SEND_BUTTON | 渲染竞态：按钮挂载晚于内容就绪（tid 瞬时 null 是伴生现象，非漂移根因；aria 兜底在竞态窗口内同样失败） | 稍候数秒重试，testid+aria 双路径重枚举后再判真缺 |
| 点击后 composerLen 不变、aria-disabled | dialog/上下文横幅阻塞 | §7 查现场，停手不连点 |
| 回读比注入短几十字符 | 读法差异：`textContent` 不计段间换行 | 不是丢字的证据，长度不作判据；以 §5 的 DOM 结构全等为准 |
| 上下文耗尽横幅（「聊天上下文已用完」或「免费版…升级以在此继续」） | 免费版上限 | §8 迁移，别重试 |
| `cooperate sync` 报 permission_denied／frame_unobservable（会话刚启动） | 新会话 tab 是 about:blank | 先 `navigate <URL>` 再 sync（§1） |
| `permission_denied "user still operating this tab"`（ready=false，会话已运行） | 并发自动化共占同一 session，或人类在操作 | 先 `session list`＋`tab list` 辨占用方：并发→开自己新会话（§1 并发派工）；人类→等让渡或重绑 |
| 发送后回读 `in_thread:false` 但 composer=0（消息含 URL） | 裸 URL 被渲染成链接节点，mark 跨进 URL 段 | 先只读回查 thread，**别重发**；mark 只取 URL 之外的文本段（`nudge.sh` 已修） |
| 填入后立即做全文校验报不一致，多出的是 URL 前的换行 | URL 被异步渲染成链接节点，`innerText` 在链接前多出换行 | §5：等读数稳定；确认 DOM 里是自动链接节点后只归一化该边界（`composer_verify.js`）；证明不了就停；不重发、不重填 |
| 思考开关的检查通过，但读到的是隐藏表单那一份（可见开关其实关着） | 页面有两个同名输入框，`querySelector` 先取到隐藏表单的 composer | §5 T1–T5：只认可见 composer 所属表单里唯一、可见、未禁用的开关；关着用 `turnThinkingOn` 点开后复读确认，并在回车前复核正文 |
| `verifyComposer` 返回 `UNCERTAIN_*` | 读不到可见 composer／出现别的装饰节点／链接文字与 href 不符 | 不放行、不归一化；只读核对现场后如实上报 |
| `--dry-run` 后真跑，chip／思考被反向切换 | 残留的 chip／思考已挂已开，再点一次是摘掉／关闭 | 脚本幂等跳过；composer 残留走 SKIP_FILL 或 `--force` |

## 10.1 双席敲门补录（gen-3 实测）

- gen-3 ChatGPT 的 GitHub chip 文本只有 `GitHub`（无 Triage/PRs 描述），校验用 `form span` 叶子文本，别用正则 `/Triage|PRs/`。
- 挂 chip 会复位「思考」开关；发送前必须重开并硬校验 `aria-pressed==="true"`，缺一不发。开关可能整段 `disabled`（会话掉线重连、刷新后仍灰，点击与合成事件都无效）——此时不硬发、不降级发送，先判断是否账号限流／模型不可用，改开新会话重挂 connector 再敲。
- 敲门消息文本避免包含「GitHub」字样，防 chip 校验假阳性（已改用 DOM 叶子校验后无碍，仍建议保持）。
- 发送后若需在整页文本里定位本席消息，可用 `document.body.innerText.lastIndexOf(消息开头)`；`[data-message-author-role]` 在当期 UI 可能缺位（§9 已有降级路径），别据此单判注入失败。

## 11. 捆绑脚本

**现行**：`scripts/composer_verify.js`（2026-11-28）——发送前正文校验，纯函数＋一个页面内读取函数，供 `tab.evaluate(readComposerDom)`、`tab.evaluate(turnThinkingOn)` 这类页面执行使用；规则见 §5（正文校验 R1–R6、思考开关 T1–T5）。契约测试：`node --test system/skills/chatgpt-web-composer-inject/scripts/test_composer_verify.js`（CI 每次运行）。

**已退役**：下面的 `chatgpt_send.sh`。

`scripts/chatgpt_send.sh` 封装 §2-§6：会话探活 → 定位可见 composer → 清陈稿 → base64+TextDecoder 注入 → 标记回读 →（`--send` 时）点发送并确认 composerLen==0。默认 dry-run，不发送。

> **2026-11-06 起本脚本已退役**：注入/清场走 `execCommand`，在 bsk 0.4.2 下会永久收回控制权（§4 更正），不得再用于真实投递。现行投递＝`novel-chapter-collab/scripts/nudge.sh`（原生 `fill --no-clear` 路径，自测 A—I）。本脚本只留历史。

```bash
scripts/chatgpt_send.sh --session <短码> --file <文本文件> [--url <会话URL>] [--begin <标记>] [--end <标记>] [--send] [--keep-draft]
```

退出码：0 成功｜2 会话/环境故障｜3 回读校验失败｜4 发送被阻塞｜5 页面状态异常（可见 composer 数≠1）｜6 用法错误。
