# R06 ③ 外部模型机制风险检查：落档、通道实况与逐条裁定

> 施工席：探针席（workbuddy 并发协作中的第二席位）｜时间：2026-12-09 02:0x—02:2x +08:00
> 性质：**只查机制设计的误报／遗漏／越界风险**，不是小说评分、不重新给 R05 打分、不当第三席裁决 90 分。依据票 #108 优先序③「DeepSeek／Grok 降为只查机制误报／遗漏风险」，以及 `rounds/R05/COORDINATION.md` 探针席回执 02:0x 的分工。
> 分工边界：`mechanism/GLM机制风险判词_回原文核与裁定.md` 是**另一席位独占**的判词回核文件，本文件不覆盖、不双写；本文件负责**判词落档＋通道实况＋探针席侧的逐条处置＋据反馈的真实机制校准**。

## 一、通道实况（熔断纪律：如实记缺席，不伪造判词）

| 席 | 尝试 | 实况证据 | 结论 |
|---|---|---|---|
| **GLM**（智谱清言） | bsk 隔离 scope、GLM-5.4 极致档、会话 `wyjb`，01:55:56 发起 → 01:56:39 DONE | `/tmp/gpt-novel-wait/glm_mechanism_reply.txt`（15,821 字节）；原始快照 `mechanism/GLM机制风险判词_原始快照.txt`（SHA-256 `8459e2e575efdc281ed9d6ba3079cdac366bef9c6fd19f015ec91e01318acefd`）；纯文本 `mechanism/GLM机制风险判词_纯文本.md`；元数据 `mechanism/GLM机制风险判词_元数据.json`；监听日志 `mechanism/GLM机制风险判词_监听日志.log` | **到手**。提问文件 `/tmp/gpt-novel-wait/mechanism_risk_prompt.txt`（1,215 字节）明写「只评机制，不给小说正文打分，不臆造没看到的正文」，符合 #108 ③ 降级口径 |
| **DeepSeek** | 本席 02:0x 用独立 scope `wb-deepseek-mech` 打开 `https://chat.deepseek.com/` | `/tmp/gpt-novel-wait/deepseek_open.json`：`url=https://chat.deepseek.com/sign_in`，VOM 含「请输入手机号」「请输入验证码」「密码登录」「微信扫码登录」「使用 Apple 账号登录」，`observation_id=cfab1692-fa5c-4a91-b303-da70c1a0fc33` | **需登录，缺席**。按 `web-llm-probe` §1.6 纪律不代登录、不扫码、不填手机号；会话已 `bsk close` 关闭，不占用。不伪造判词 |
| **Grok** | 另一席位 01:5x 已试 | `grok_snap2.json` 显示「登录／注册」页与空输入框；`grok_fill2.json` 返回 `permission_denied / control_context_invalid`（「requires a valid control context from cooperate sync」） | **未登录＋填充被拒，缺席**。不伪造判词 |
| GPT | 票 #107／#108 裁定 | `rounds/R06/gpt-ruling-107.md`、`gpt-ruling-108.md` | 机制线裁定已收，本轮不重复敲门 |

> 按 `web-committee` 熔断纪律与 #108「第三席暂不引入」，**不反复空转**两个需登录的席位。作者「遇问题找 gpt／glm／deepseek／grok 推进」的指令边界已覆盖：GPT 多轮裁定、GLM 首投／复测／机制判词、DeepSeek 与 Grok 尝试后如实记缺席。

## 二、GLM 四问判词要点（原样归档，不替它下结论）

1. **误报风险**（按烈度）：P3 最烈「中文单字歧义无边界」（「手机」拆「手＋机」，「伸手扳动机括」「天机」「机缘」皆命中，candidate 量压垮人工核）；P1「逐字匹配与转述压缩结构性冲突」（语义全等的转述必挂；原话若出自书信／内心独白／旁白也误报）；P2「章距≠叙事时间距」（双线交替／插叙错配，对白里的「三天后见」被当叙事锚点）；P5「不区分演戏／伪装桥段与规划滞后」；P4「不区分知情对象与语义方向」；共性「P4/P5 分不清作者笔误与叙事诡计，设计性矛盾持续产生核检负担，不可通过调参消除」。
2. **遗漏风险**（8 类）：身体状态连续性／道具归属与数量／死亡与在场／地理与位移／绝对时间推进／专名与称谓漂移／非引语的事实回顾／隐式时间跳。
3. **越界风险**（5 路径）：candidate 命中率进写手质检分／派工优先级／稿酬；误报洪水逼写手逐条自证清白；**写手知晓规则后「避针写作」，机制反向塑造文风**；漏检事故后给单类探针悄悄加黑名单阻断；为喂 P2/P5 要求写手补时间戳题记。防线：字段级物理隔离／熔断机制＋误报率考核探针维护者／交付物冻结＋匹配规则对写手黑箱／真错走编辑修改单且修改权归编辑。
4. **若只留两类**：P4＋P5（弃 P3／P1／P2）。理由：P5 是唯一有外部基准的交叉验证；P4 补其盲区、词表小可维护；弃 P3 因单字歧义误报不可控，弃 P1 因逐字匹配与转述笔法冲突，弃 P2 因无线束／时间戳元数据支撑。

> 判词全文与机读原文见 `mechanism/GLM机制风险判词_纯文本.md` 与原始快照；四分维度与「留 P4/P5、弃 P1/P2/P3」亦记于 `mechanism/GLM机制风险判词_元数据.json`。

## 三、探针席逐条回核与处置（对着源码，不照单全收）

按《跨模型独立判词与交付一致性规则》§1 锚点闸／§3 回原文核／对等规则：**逐条给理由、逐条表态，不整包接受**。核的是 `system/scripts/check_factual_continuity.py` 与 `system/cross-chapter-fact-continuity-probe-rules.md`（均为探针席独占）。

| GLM 论断 | 回源码结果 | 裁定与动作 |
|---|---|---|
| P3 自动拆字是系统性误报源 | **规则与实现不一致**：规则 §2 已写「不自动拆全部汉字」，代码却保留 `if not roots: roots.update(全部汉字)` 的 fallback。本项目配置显式给 `root_tokens=["挑","担"]` 未走该路径（实测 P3 恰好 3 条、无噪声），但 fallback 确实是 GLM 警告的那条路径 | **采纳并修实现**：删除 fallback；未显式配置词根时 P3 停用并登记 `skipped_probes`。新增负测试固化（GLM 的「手机／手＋机」反例直接做成 `test_p3_no_auto_split_when_root_tokens_absent`） |
| P1 逐字匹配与转述冲突 | 实现是 `q in d or d in q` **双向子串包容**，非严格逐字相等；note 原已提示「须回原文核是否属转述/概括」，但检索池只收带引号文本，书信／独白／旁白确不覆盖 | **部分采纳**：不改成模糊匹配（会让机检越界成语义判官），把「转述压缩／非对白载体／概括」写进 P1 候选 note 的人工核清单；不弃 P1（它是 ch02 L55 幽灵引语的唯一定位器） |
| P2 章距≠叙事时间距 | 实现只认项目层显式 `event_anchors`，无自动章距推断；`RELATIVE_WORDS` 不含「三天后」。但显式锚点仍隐含「1 章＝1 天」 | **采纳为边界声明**：写进 P2 note（多线交替／插叙下映射失效、对白未来时间词不是叙事锚点）；不弃 P2（ch03 L27 时间词错位的唯一定位器） |
| P5 演戏／规划滞后归因 | 实现不区分，note 原只说「须回原文核粒度落差」 | **采纳**：补「演戏／伪装／不可靠叙述属设计性矛盾」「可能是规划席滞后而非正文错」「记录服从正文，不是正文服从记录」「表面恢复轻松与深层裂痕未修复可并存」 |
| P4 对象／语义方向 | 实现只查同章 40 行内标记并存 | **采纳**：补「知情对象不同可并存」「『认出』可能只是知情的执行」 |
| 共性「不可通过调参消除」 | 成立 | **采纳为纪律**：不调参、不升格、不进写手可见链路；与 #108「语义判断归人」同向 |
| 遗漏 8 类 | 五类确未覆盖 | **登记为后续候选，本轮不扩探针**：探针族膨胀本身会变成负担；8 类中「道具归属／身体状态」有 `check_object_state.py`、「专名与称谓漂移」有 `check_terms.py`，按 §4.1 归既有定位器，其余进人工通读清单。**把盲区写进规则，比把盲区补成假阳性更有价值** |
| 越界 5 路径 | 现有 §3 五条纪律未写「写手黑箱」「误报归责」「编辑修改单」 | **全部采纳**，新增规则 §3.6／§3.7 硬纪律。其中「避针写作反向塑造文风」直接威胁作者五问 **Q4「写手需要涌现，写手自己发挥了吗」**——是本轮最有价值的一条机制改进 |
| 只留 P4＋P5，弃 P1/P2/P3 | 该建议建立在「逐字匹配／自动拆字／自动章距映射」三个与本实现不符的假设上 | **不采纳删类**：硬证据 `mechanism/errata_probe_regression.md` 实跑 P1 1→0、P2 1→0、P4 1→0（8→5，差 −3 恰等于三处勘误）。弃 P1/P2 会让两处已由 #108 裁定、已修好的确凿事实错误失去唯一定位能力。**保留五类**，转而按 GLM 的烈度排序加固：P3 修实现、P1/P2 补人工核清单、P4/P5 补设计性矛盾排除 |

## 四、据反馈落地的真实机制校准（三处，均在探针席独占文件）

| # | 落点 | 改动 | 验收 |
|---|---|---|---|
| 1 | `system/scripts/check_factual_continuity.py` | 删 P3 自动拆字 fallback；未配置词根时停用并登记 `skipped_probes`；**五类候选 note 全部补误报排除清单**（转述压缩／非对白载体／章距≠叙事时间距／单字歧义／知情对象／演戏伪装／规划滞后／记录服从正文），每条明写「不得据此改正文」 | 负测试 **15/15**（新增 3 项：不自动拆字＋显式词根仍命中＋note 清单完整性） |
| 2 | `system/scripts/test_check_factual_continuity.py` | 上述 3 项新负测试 | 15/15 OK |
| 3 | `system/cross-chapter-fact-continuity-probe-rules.md` | §2 P3 行与实现对齐；**新增 §3.6 写手侧不可见（防避针写作，护 Q4 涌现）＋ §3.7 维护侧熔断与增量破坏防护**；§5 验收数 12/12→15/15；**新增 §7 逐条裁定表**；§6 补 8 类盲区与不可消除误报 | 见下方验收矩阵 |

**未做（硬边界）**：不改三章正文／R05 原快照／R05-errata 勘误版；不改任何分数；不改 `loop-state.json` 的 `exit`（#108：暂不置 true）；不重开 R03 READY；不新增写手交付物；不把探针接入派工阻断链；不 push；不碰另一席位独占的 `RESULT.md`／`gpt-ruling-108.md`／`GLM机制风险判词_回原文核与裁定.md`／`system/external-model-mechanism-verdict-recheck.md`／`check_mechanism_verdict.py`；不碰另一席 11 个未提交的 `system/skills/` 改动。

## 五、验收矩阵（全部为实跑，非声明）

| 验收 | 结果 | 落点／命令 |
|---|---|---|
| 探针负测试（含 3 项 GLM 驱动新断言） | **15/15 OK** | `python3 system/scripts/test_check_factual_continuity.py` |
| 票 #108「候选不阻断派工」验收 | **9/9 OK**（新增第 9 条「防避针写作·卡面白名单」断言） | `mechanism/test_factual_continuity_acceptance.py` |
| 票 #108 边界验收（勘误／A′ 非阻断／B′ 假阳性／C′ 模板） | **22/22 PASS** | `mechanism/acceptance_r06_108.py` |
| D 项同源证据包前置闸 | **11/11 OK** | `system/review/tests/test_check_evidence_packet.py` |
| 交付一致性前置闸 | **9/9 OK** | `mechanism/test_check_ticket_consistency.py` |
| 另一席位「机制判词形式体检」负测试 | **14/14 OK** | `mechanism/test_check_mechanism_verdict.py` |
| 同一体检工具对**校准后**脚本实跑 | **PASS · findings=0 · scanned=8 · non_blocking=True · rc=0** | `mechanism/check_mechanism_verdict.py --rules system/external-model-mechanism-verdict-recheck.md --config …/factual_continuity_config.json --probe-script system/scripts/check_factual_continuity.py --scan-dir system/scripts`；报告 `/tmp/mech_verdict_after_calibration.json` |
| 三章机检（字数／禁词／英文／重复行）与 SHA | 与 `RESULT.md` §三 一致 | 另一席位 02:12 心跳记录 2441/2155/2564、零命中 |

## 六、与另一席位裁定的口径差异（如实登记，供 09:00 复核统一）

两席在同一时段独立处理同一份 GLM 判词，结论方向一致（**五类全保留、不采纳弃类、不扩探针、零写手负担**），但有一处时间差产生的表述差异：

- 另一席位 `mechanism/GLM机制风险判词_回原文核与裁定.md`（**02:09** 落盘，§3.1／§四）写：「自动拆字路径确实存在于脚本第 199—201 行」「配置与脚本**零改动**」，并把 R1 落地为「配置体检工具在 `root_tokens` 为空时告警（不阻断）」。
- 探针席在 **02:10:36** 删除了该 fallback（本文件 §四 第 1 项），因此：
  - 「脚本零改动」一句在 02:10 之后**已失真**，但它是另一席位对其**自身动作**的如实声明（它确实没改脚本），不构成对探针席改动的否认；
  - 另一席位 02:12:28 生成的 `mechanism/mechanism_verdict_R06_report.json` 记录的 `probe_script.sha256` 为 `aee1dfce…f7ec56d5b281`，与校准后脚本实际 SHA **完全一致**——即体检工具是在校准后的脚本上跑的，PASS 有效；
  - 两处处置**互补而非冲突**：配置层「为空则告警」＋实现层「为空则停用」，两道防线串联；GLM 的 P3 警告被更彻底地消除。
- 另：`RESULT.md` §十 与 `COORDINATION.md` 旧回报写「P1—P5 负测试 **9/9**」，`mechanism/README.md` §5 与规则 §5 原写 **12/12**，实跑为 12/12（校准后 15/15）。这是历史口径不一致，探针席不擅自改另一席独占的 `RESULT.md`，提请 09:00 复核时统一为「校准前 12/12 → 校准后 15/15」。

> 建议给 09:00 回写 `RESULT.md` 的一席：把 `score.json` 的 `mechanism_risk_review_r07.mechanism_delta` 中「配置与脚本零改动」微调为「配置零改动；探针席独占脚本另做 P3 fallback 删除与 note 清单校准，体检工具对新脚本实跑 PASS」，避免最终文档与工作区实际状态不符。本席不代写。

### 追加（02:2x）：§3.6「防避针写作」从纸面纪律升级为可机检

- 发现既有 `system/review/check_dispatch.py` 的 `ALLOWED_SECTIONS` 白名单锁死写手可见卡面（仅「梗概／出场／红线／执行边界与创作自由」四节），任何未授权二级标题 `FAIL`（rc=2）——**探针词表／触发词／章距映射根本无处可放**。按 #106「不重复实现」纪律，不新增第二个防泄漏闸，只把这条既有能力登记为 §3.6 的可机检依托。
- 实测：构造含「## 事实连续性探针词表」节的假卡 → `[FAIL] 未知章节标题: 不允许的二级标题：事实连续性探针词表`、rc=2；干净卡该项 `[PASS] 未知章节标题: 无`。
- 固化为 `mechanism/test_factual_continuity_acceptance.py` 第 9 条断言（含正反两侧），**8/8 → 9/9 OK**；其余 6 套回归同步复跑全绿（15/15、22/22、11/11、9/9、14/14、体检 PASS）。
- 口径同步：本文件与 `mechanism-execution-summary.md`、规则 §3/§5/§7 的验收计数已统一为 9/9。**`RESULT.md` §十 与 `mechanism/README.md` §5 仍写「8/8」（另一席独占），提请 09:00 复核时同步为 9/9**，本席不代写。
