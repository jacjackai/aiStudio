# CHANGELOG

- 2026-10-07 新增 §3.11-3.13（老会话 composer 无 id 用 placeholder+:has() 锚 / 长文本 fill 焦点丢失改拆短消息分投 / bsk session 中途更换 tabId 跟返回值）+ §4.3 补充（老会话 UI 无 send-button，Enter 可靠）。
- 2026-10-07 **v1.3.0 升级为五阶段闭环**（§1.5）：新增阶段0「先给问题全貌」、阶段3「送审循环 ≤3 轮且每轮只发改动点」、阶段4「三角度验证（盲读/对抗/实现者）」；§2.2 提问模板补【规矩】三条（干货短答/对等关系/可指正问错）；§7 补收敛矩阵规格深谈实证（含「重复审同一种 review 几乎不产生新信息」）。依据：novelStudio 两份规格五轮核对式审阅全过 → 换成三角度立刻暴露结构性角色缺失（install.sh 同步安装件）。
  - §3.14 新增「同一会话多 tab 读写分裂」纪律（本轮实测：写 A 读 B → 滚不动 → 误判「没发出去」→ 盲目重发；与 §3.2.1「别人的 tab」症状/判据不同，另立一条）。
  - §1.5 修正：核对式审阅轮次由「5 轮」更正为「7 轮」（矩阵 5 + 配置 2，避免埋假权威数字）；补阶段1/2 桩节、「交替打交替修」节奏、收手判据（含「连续两轮同处反复=已知缺口，登记不再循环」）。
- 2026-10-09 **v1.3.1 ChatGPT 注入配方按现 UI 重写（v1.3.0 配方整体失效，novelStudio 缺陷工单驱动）**：
  - §3.7 主配方重写：旧 `pbcopy → click div#prompt-textarea → meta+v → Enter` 三步里 ①`div#prompt-textarea` 在首页/线程页命中 0（选择器不存在）②`meta+v` 修饰键不生效（回读字面量 v）③`fill` 在当前 UI 整体失效（中文与纯 ASCII 四字符 `test` 均报 `fill target changed or lost focus`，回读为空，真失败非误报）。新主路=引传输层 `web_worker.py --bsk-run --seat chatgpt`（insert_text→exec_command 降级链 + 回读校验）；agent 直驱兜底=现 UI 选择器 `textarea#pending-home-input`（首页）/ `textarea#pending-conversation-input`（线程页）+ 逐键 `press` 注入（唯一可用底层兜底，实测 `press a` 回读 `<p>a</p>` 成功）。选择器依据 `~/dsh-workspaces/webRecruit/sites.json` `seats.chatgpt._note`（2026-10-06 实拍），本工单 2026-10-09 复测确认。
  - §3.11 重写：「新建会话输入框是 div#prompt-textarea」为 2026-10-07 时 UI 形态，现 UI 已失效；改列首页/线程页两个不同选择器表，并声明旧写法属历史记述不执行。
  - §3.12 证伪清单补全：`meta+v` 一条扩为「修饰键**整体**不生效」（2026-10-09 复现）；新增「当前 ChatGPT UI 下 `fill` 整体失效（§3.7 实测）」与「长消息必须走传输层，不要逐键硬拼」。
  - §4.1 投递方式表重排：传输层=首选（长文本唯一可靠路）；剪贴板 `pbcopy → meta+v` 由「偶发失败」改判「已证伪」；分段 fill 改标「视 UI 形态，当前 ChatGPT UI 整体失效」；§4.2「fill 超时≠失败」标注为历史记述、现 UI 不适用。
  - §4.3 重写：现行 UI 无 send-button，`press Enter` 可靠（短消息）；长消息走传输层；投递前先截图确认 UI 形态。
  防腐烂标注：§3.7/§3.11/§3.12 各节明写「选择器实测日期 + sites.json `_note` 依据」，下次 UI 改版按 §3.7 传输层或现 UI 选择器重新校准，不得静默沿用旧选择器。
