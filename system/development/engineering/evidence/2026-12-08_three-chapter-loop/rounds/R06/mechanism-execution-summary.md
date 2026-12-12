# R06 机制执行结果摘要（探针席 · 供 09:00 回写 RESULT.md 引用）

> 时间：2026-12-09 02:2x +08:00｜施工席：探针席（第二席位）
> 用途：把「五问反思 → 机制改进」这一轮的**实际完成项、实跑验收、未完成项、遗留风险**收敛成一页，供另一席位 09:00 前最终复核 `RESULT.md` 时引用。**本席不写 `RESULT.md`**（另一席独占）。
> 依据：票 #108 优先序③、作者硬指令「按五问反思并修正机制」「优化和改进现有 workflow」「彻夜到 09:00」、`rounds/R05/COORDINATION.md` 探针席回执 02:0x。

## 一、五问反思 → 机制改动的完整链条（本轮核心）

| 作者五问 | 本轮暴露的机制缺口 | 机制改动 | 是否护住该问 |
|---|---|---|---|
| Q1 世界观正确吗 | 跨章客观事实（引语／时间线／词根）无专用机检，四份高分判词都没拦住 | P1—P5 跨章事实连续性探针（R06 落地）＋三处精确勘误 | ✅ 客观事实层补上 |
| Q2 人物行为符合设定吗 | 人物状态记录与正文粒度落差、无回核 | C′：`character-state-change.md` 补回核律／行号必填／派工前回核／并存状态／记录服从正文 | ✅ 规划侧准确性 |
| Q3 对话真实、无无逻辑/故作呻吟 | 关系表达模板化（R04→R05 已改）；本轮 GLM 又指出「叙事诡计 vs 笔误」不可由机检分辨 | P4/P5 候选 note 补「设计性矛盾、演戏伪装、不可靠叙述」排除清单，明确语义判断归人 | ✅ 不越界成判官 |
| **Q4 写手需要涌现，写手自己发挥了吗** | **GLM 机制判词点名「避针写作」：写手知晓探针规则后会为躲 P3 回避常用字、为过 P1 把回顾写成复制粘贴原句，机制反向塑造文风、压制涌现** | **新增规则 §3.6「写手侧不可见」硬纪律**：匹配规则对写手黑箱、不进派工单/章节卡/写手验收项；candidate 只进审校侧工作台并做字段级物理隔离；命中率不得计入写手质检分或派工优先级；误报率考核探针维护者不考核写手；**不得要求写手逐条回应 candidate**；真错走编辑修改单、修改权归编辑；交付物冻结 | ✅ **本轮最有价值的一条：把「机制会不会压制涌现」写成了可执行的防线** |
| Q5 涌现变化是否反哺大纲／下一章 | 涌现协议 §8.1／§8.2 已在 R01—R03 落地；本轮发现「规划产物滞后 vs 正文错」会被误归因 | §3.7 维护侧熔断与增量破坏防护；P5 note 补「记录服从正文，不是正文服从记录」「表面恢复轻松与深层裂痕未修复可并存」；**不重开 R03 READY** | ✅ 边界更清晰，机制线保持收敛 |

## 二、实际完成项（附实测证据，未跑的不写成通过）

| 项 | 状态 | 证据 |
|---|---|---|
| ③ DeepSeek／Grok 机制风险检查 | ✅ 完成（GLM 代偿＋两席缺席如实登记） | `R06/third-model-mechanism-risk.md` §一；DeepSeek `sign_in` 登录墙实拍、Grok `permission_denied`；GLM-5.4 极致档四问判词 SHA `8459e2e5…fd` 归档 |
| GLM 四问逐条回核与裁定 | ✅ 完成，不整包接受 | `R06/third-model-mechanism-risk.md` §三；`mechanism/GLM机制风险判词_回原文核与裁定.md`（另一席） |
| P3 规则与实现不一致修复 | ✅ 已修（删自动拆字 fallback） | `system/scripts/check_factual_continuity.py` 02:10:36；负测试 `test_p3_no_auto_split_when_root_tokens_absent` |
| 五类候选 note 补误报排除清单 | ✅ 已落 | 同上；`test_candidate_notes_carry_false_positive_checklist` 断言五类关键字 |
| 规则 §3.6／§3.7 新增硬纪律 | ✅ 已落 | `system/cross-chapter-fact-continuity-probe-rules.md`（§2 对齐、§5 验收数、§7 逐条裁定表同步） |
| 机制执行摘要 | ✅ 本文件 | `R06/mechanism-execution-summary.md` |
| 协调回报与白名单本地提交 | ✅ 见 §五 | `COORDINATION.md` 续报、git log |

## 三、实跑验收矩阵（02:1x 全部重新跑过）

| 验收 | 结果 | 命令／落点 |
|---|---|---|
| 探针负测试 | **15/15 OK**（原 12 ＋ GLM 驱动新增 3） | `python3 system/scripts/test_check_factual_continuity.py` |
| 票 #108「候选不阻断派工」 | **9/9 OK**（新增第 9 条「防避针写作·卡面白名单」断言） | `mechanism/test_factual_continuity_acceptance.py` |
| 票 #108 边界验收 | **22/22 PASS** | `mechanism/acceptance_r06_108.py` |
| D 项同源证据包前置闸 | **11/11 OK** | `system/review/tests/test_check_evidence_packet.py` |
| 交付一致性前置闸 | **9/9 OK** | `mechanism/test_check_ticket_consistency.py` |
| 另一席机制判词体检负测试 | **14/14 OK** | `mechanism/test_check_mechanism_verdict.py` |
| 体检工具对校准后脚本实跑 | **PASS findings=0 scanned=8 non_blocking=True rc=0** | `mechanism/check_mechanism_verdict.py … --out /tmp/mech_verdict_after_calibration.json` |
| 三章机检与 SHA | 与 `RESULT.md` §三 一致（2441/2155/2564，零禁词／零英文／零重复行） | 02:12 心跳记录 |

合计 **7 套测试全绿**。所有闸门默认 `rc=0`／`non_blocking=True`，`--strict` 仅人工开关、未接入任何派工链（#108 硬裁定）。

## 四、未完成项与遗留风险（如实登记，不预写为通过）

1. **最终评分口径待作者确认**：#108 建议「每个不同外部模型至少一次合格盲测 ≥90」，`external_model_threshold_met=true` 已记；但规则本身须作者拍板。GLM 首投 **83 永久保留**，不删除、不覆盖。
2. **GLM 规范化证据包与实际投递非逐字节同源**：D 项闸已落地并实跑 PASS，但 `R06/glm-v2-preflight.json` 自标「事后补录，不冒充投递前已跑闸」——该闸**尚未在真实投递链前置调用过**，接入证据仍缺。
3. **C′ 仅落模板与流程**：`R05` 既有状态记录未回改、第04章卡 MODIFY 1 未据「并存状态」校准（避免动评审快照），列为后续工作项。
4. **A（评审侧特异性探针）仍是试用**：`评审记录试用_002.md` 自标「不满足据以拦截、证据等级不升级」，尚缺「真实派工评审中当场产生并据以拦截」的记录。
5. **8 类跨章事实盲区**：登记为已知不覆盖，**本轮有意不扩探针**（防误报洪水＋零写手负担）；其中道具／身体状态归 `check_object_state.py`、专名漂移归 `check_terms.py`，其余进人工通读清单。
6. **两席口径差异**：`RESULT.md` §十／`COORDINATION.md` 旧回报写「P1—P5 负测试 9/9」，`mechanism/README.md` §5 与规则 §5 原写 12/12，实跑为 12/12 → 校准后 15/15；`score.json` 的 `mechanism_risk_review_r07.mechanism_delta` 写「配置与脚本零改动」，在 02:10 之后已失真（详见 `R06/third-model-mechanism-risk.md` §六）。**提请 09:00 复核时统一措辞，本席不代写他独占文件**。
7. **09:00 值守截止**：后台 `overnight_watch.sh`（防休眠自愈＋通道心跳＋每小时一致性闸）、`caffeinate`（pid 2515）、每 2 小时续跑自动化（validUntil 09:00）在岗；到点后按实际完成项最终复核，未跑的测试不写成通过。

## 五、红线复核与提交边界

- 三章仍为**机制压力测试件**，未并入 `projects/001_空心纪元/manuscript/第一卷/`；001 canon **零写入**；**未 push**。
- 另一席 11 个 `system/skills/` 未提交改动**全程未碰**；本地提交仅用白名单路径（探针席独占的 `system/scripts/check_factual_continuity.py`＋`test_check_factual_continuity.py`、`system/cross-chapter-fact-continuity-probe-rules.md`、`R06/third-model-mechanism-risk.md`、`R06/mechanism-execution-summary.md`、`COORDINATION.md` 追加段、`loop-state.json` 追加段）。
- 通用层零作品专名；作品专属取值一律在 `projects/` 或本 evidence 目录的项目层配置。
- **写手唯一交付物仍是正文全文**：本轮所有机制增量约束规划／审阅／工程／协作席，零新增字段／附件／自评／脚本调用。
- R03 READY 全程未被重开；#106／#108 的新工作项独立登记、独立验收。
- `loop-state.json` 的 `exit` **未置 true**（#108 明确暂不置 true；通宵值守到 09:00 的义务未结束）。

### 追加（02:2x）：§3.6「防避针写作」从纸面纪律升级为可机检

- 发现既有 `system/review/check_dispatch.py` 的 `ALLOWED_SECTIONS` 白名单锁死写手可见卡面（仅「梗概／出场／红线／执行边界与创作自由」四节），任何未授权二级标题 `FAIL`（rc=2）——**探针词表／触发词／章距映射根本无处可放**。按 #106「不重复实现」纪律，不新增第二个防泄漏闸，只把这条既有能力登记为 §3.6 的可机检依托。
- 实测：构造含「## 事实连续性探针词表」节的假卡 → `[FAIL] 未知章节标题: 不允许的二级标题：事实连续性探针词表`、rc=2；干净卡该项 `[PASS] 未知章节标题: 无`。
- 固化为 `mechanism/test_factual_continuity_acceptance.py` 第 9 条断言（含正反两侧），**8/8 → 9/9 OK**；其余 6 套回归同步复跑全绿（15/15、22/22、11/11、9/9、14/14、体检 PASS）。
- 口径同步：本文件与 `mechanism-execution-summary.md`、规则 §3/§5/§7 的验收计数已统一为 9/9。**`RESULT.md` §十 与 `mechanism/README.md` §5 仍写「8/8」（另一席独占），提请 09:00 复核时同步为 9/9**，本席不代写。

## 附：R06 后 Q5「涌现反哺大纲」机制健康度实证复核（02:2x）

- 作者五问 Q5 的核心是「大纲不能一成不变，故事不以作者意志为转移，应据涌现而变化」。核查现有机制：**涌现协议 §6** 三级影响分级（章级／卷级／作品级）＋ **§8.1** 要求分开评估「涌现是否被承接」与「是否强到要改大纲」（明确「不得要求每次涌现都改大纲」）＋ **§9** 权限边界（改作者硬约束须授权，权限内结构改动由规划席定）＋ **`outline-comparison-rules.md` §1**（卷级结构改动须作者批准）——四者互相咬合，**分层边界清晰，无「大纲一成不变」或「涌现可随意改卷大纲」的误读空间**。
- 关键在 **§8.2「演示 ≠ 执行」硬标准**：闭环必须有真实脚本执行证据。本席在 R06 全部改动之后**复跑** `rounds/R03/sandbox/build_and_run.py`（隔离沙盒，只调 `system/review/refresh_planning_artifact.py` 与 `check_planning_dependencies.py` 真实实现）：
  - **13/13 断言全通过**：前置闸因 STALE 阻断／因规划版本未复核阻断 → refresh 输出 ACTIVE 且 `plan_version=2` → 后置派工闸 PASS → 两条涌现事实入账为 `accepted_fact` → 卡片恢复 active、`compatibility_review.method=planner_revalidation`、`validated_card_sha256` 一致 → 其余历史卡仍 STALE（失效传播真实、逐张推进）。
  - **001 canon 零写入**：`projects/001_空心纪元/ledger/planning_state.json` 复跑前后 SHA 均为 `8e0b735d1bf42…`（脚本内与外部独立核验各一次，一致）。
- 结论：**Q5「涌现 → 大纲随动 → 下一章可派工」的闭环在历经 R04—R06 及并发席位改动后仍可执行、未退化**；证明机制不因后续校准而失效。证据 `rounds/R03/sandbox/closed-loop-evidence.json`（`all_pass=true`、`13/13`）。
- 本次为**只读复跑＋证据复核**，未改涌现协议、未改 `outline-comparison-rules.md`、未重开 R03 READY、未写 001 canon、未改三章正文。
