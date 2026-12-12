# mechanism/ — 本轮 loop 沉淀的机制补丁

> 三章是压力测试件；这里放的是**从五问反思里长出来的可复用工作流闸门**，不是 001 作品 canon。

## 1. check_ticket_consistency.py（交付一致性前置闸）

- 触发：R05 GPT 独立判词指出票面「第03章全文」仍是 R04 旧对白、与 unified diff 不同源，且第01/02章「未改」只有票面声明无独立 SHA 证据。
- 归属：机制缺口（派工包投递前缺同源校验），**不是正文问题**；判词明确「不构成阻断项」，但机制应补闸。
- 规则正文：`system/cross-model-independent-verdict-and-delivery-consistency-rules.md` §4。

用法：

```bash
python3 mechanism/check_ticket_consistency.py \
  --ticket /tmp/issueXXX.md \
  --chapters-dir rounds/RXX --baseline-dir rounds/RYY [--json]
```

退出码：`0=PASS` / `2=FAIL` / `3=参数或文件缺失`。机器只做逐字节一致性与行归属核验，语义判断不归机器。

### 实测证据（2026-12-09 01:1x）

| 票面 | 结果 | 关键输出 |
|---|---|---|
| `/tmp/issue105.md`（原始投递件） | **FAIL** | `chapter-03 全文逐字节一致 BAD first_diff_line=107`；`diff 的 + 行全部出现在票面全文段 BAD`（3 条新行缺失）；problems＝全文与 diff 不一致 |
| `/tmp/issue105_corrected.md`（补正件） | **PASS** | 三章全文逐字节一致；diff `-` 行属 R04、`+` 行属 R05；`+` 行出现在全文段；problems=[] |

补正动作：把票面全文段替换为 R05 同源文本，并在票首附 SHA-256 表（ch01/ch02 IDENTICAL、ch03 CHANGED 仅 L107—L113），已 `gh issue edit 105 --body-file` 投递；**不改任何判词结论**（GPT 已声明按 diff 审阅）。

## 2. 其余已落机制（R01—R03，见各轮 `mechanism-delta.md`）

| 轮 | 机制改动 | 出处 |
|---|---|---|
| R01 | 涌现协议 §8.1 人物状态变化记录＋规划席路由；评分卡 Q5 拆 a/b；新增模板 | GPT 75/100 判词 Q5 12/20 |
| R02 | 按 GPT 点名修订正文；填人物状态变化记录；第04章卡「涌现重构示例」 | GPT 85 HOLD，Q5b 阻断 |
| R03 | 清理三处文本污染；第04章卡改「保护状态而非规定镜头」；隔离沙盒真实规划闭环 13/13 断言通过＋001canon 零写入；涌现协议 §8.2 闭环证据标准 | GPT 87 READY，Q5b HOLD 解除 |
| R05 后 | 通用层新增《跨模型独立判词与交付一致性规则》＋本前置闸 | R05 判词交付清洁发现 |

## 3. 边界

- 写手零新增负担；所有闸门约束规划／审阅／工程／协作席。
- 不改 001 canon、不 push；另一席 11 个 `system/skills/` 未提交改动未碰。

## 4. GPT #106 裁定后的补充件（workbuddy 席，2026-12-09 01:3x）

> 裁定：**A 有条件认可；B 认可；两项均不重开 R03 机制线 READY**。详见 `GPT裁定与落地.md`。

| 文件 | 作用 | 状态 |
|---|---|---|
| `GPT裁定与落地.md` | 逐条裁定 → 落地映射、证据清单、未做事项诚实披露 | 已落 |
| `test_check_ticket_consistency.py` | 生产闸失败退出路径负测试：正例／旧全文／缺段／章节数错／`-` 越界／`+` 越界／`+` 行不在全文段／参数缺失 rc=3／只读零副作用 | **9/9 OK** |
| `评审记录试用_001.md` | 评审侧特异性探针模板的第一条试用记录，自标「回溯，不证明有效」 | 已落 |
| `watch_gpt_106.sh` | #106 裁定后台监听（已落盘 `r06_discuss_reply.done`） | 已完成 |

通用层落点（本目录之外，均由本席新建、不含作品专名）：

- `system/review/check_ticket_consistency.py` —— 参数化的通用交付一致性前置闸（只读，rc 0/2/3）。
- `system/templates/reviewer-specificity-probe.md` —— 评审侧特异性探针**试用**模板（非阻断、证据等级低于 §8.2）。
- `system/cross-model-independent-verdict-and-delivery-consistency-rules.md` §8 —— 两闸「串联而非合并」的责任边界、A 的试用边界、A/B 独立登记且不改 R03 READY。

> 注意：A 仍是试用，尚无「真实派工评审中当场产生并据以拦截」的记录；B 已具备接入条件但尚未改写既有投递脚本（不碰其他席位未提交改动）。

## 5. R06 新增两项（workbuddy 席，2026-12-09 01:4x—02:0x）

> 触发：GLM-5.4 极致档盲测 93/pass（`rounds/R06/glm-v2-verdict.md`）点出五类「引用／时间线／词根／知情来源／状态记录」问题；本席回原文核，确认五问评分卡**没有「跨章事实连续性」维度**，四份判词里只有换角度的那次抓到。按票 #107「不重开 R05、不改正文」，五条候选一律不施工，只转机制输入。

| 文件 | 作用 | 验收 |
|---|---|---|
| `system/cross-chapter-fact-continuity-probe-rules.md` | 通用层规则：P1—P5 定义、非阻断纪律、与既有四个定位器的复用/互补边界 | 已落 |
| `system/scripts/check_factual_continuity.py` | 参数化机检（配置驱动，不含作品专名），输出 candidate 报告＋SHA，`--strict` 才把命中置 1；**默认有命中仍 rc=0（票 #108：严禁变成阻断闸）** | **15/15 负测试 OK**（初记 9/9 → 12/12 → 校准后 15/15） |
| `system/scripts/test_check_factual_continuity.py` | 五类全命中／干净样本零命中／三类误报回归／锚点行号定位／B′ 假阳性／缺参 rc=3／三个退出码／报告 SHA／GLM 驱动 3 项（不自动拆字＋显式词根仍命中＋note 清单） | 15/15 OK |
| `mechanism/test_factual_continuity_acceptance.py` | 票 #108 验收证据：候选不阻断派工、真实三章 L55/L27/L69 定位、只读零副作用、`--strict` 可分离、正样本 rc=0、落盘报告与实时复跑同源、第 9 条「防避针写作·卡面白名单」 | **9/9 OK**（初记 8/8 → 校准后 9/9） |
| `factual_continuity_config.json` | 作品层取值（章节文件、引号对、红线词根、事件锚点章距、知情标记、状态记录） | 已落 |
| `factual_continuity_R05_report.json` | 对 R05 三章实跑：**8 条候选、五类全覆盖**，与 GLM 五条 new_issues 一一对应 | 已落 |
| `system/review/check_evidence_packet.py` | 同源证据包前置闸：A 清单／B 独立性／C 三章逐字节一致＋SHA／D 两道准备留痕／E SHA 表 | **11/11 负测试 OK** |
| `system/review/tests/test_check_evidence_packet.py` | 正例＋缺节／泄漏／不同源／preflight 四项缺失／rc=3／只读零副作用／否定声明误报回归 | 11/11 OK |
| `evidence_packet_config.json` | 作品层取值（必需节、机读泄漏模式、章节标题正则、章节文件） | 已落 |
| `evidence_packet_R06_report.json` | 对规范化 `rounds/R06/evidence-packet.md` 实跑：**PASS**（A/B/C/D 全 OK） | 已落 |
| `rounds/R06/glm-v2-preflight.json` | GLM v2 两道准备的页面事实留痕，**自标「事后补录，不冒充投递前已跑闸」** | 已落 |

**两项均独立登记、独立验收，不改 R03 READY；零写手负担；不碰正文/判词/score.json 的写者角色。** 与 `check_ticket_consistency.py`、送达确认串联不合并（见通用规则 §4）。四套测试合计 **44/44**（15/15 探针负测试 ＋ 9/9 票 #108 验收 ＋ 11/11 证据包闸 ＋ 9/9 既有交付闸回归；票 #109 02:4x 口径统一后的最终实跑值）。

> **票 #108 校准（02:0x）**：GPT 裁定 A′「严禁接入阻断链」、B′「必须测假阳性」、C′「认可且不重开 R03 READY，关系状态可并存、不得要求正文服从状态表」。本席据此把规则文件 §3/§4.1/§6 收紧，补 9/9 验收证据与 B′ 假阳性测试；`acceptance_check.py` **不接入、不改动**。`R05-errata/` 三处勘误由另一席位独占施工，勘误落地后可用本探针复跑验证 P1/P2/P4 三条候选是否消失（不改其他段落的回归证据），本席不碰正文。

> 实测中修掉的两处自身缺陷（如实记录）：① 事实探针 P1 初版把「同章更早对白」和「后置『这句』」误判成幽灵引语，修正后 P1 由 3 条（1 真 2 误）降为 1 条（真）；② 证据包闸 B 项初版把「本材料**不含任何既有评分**」这句声明误判为泄漏，改为只查机读分数/判词字段后归零，并加回归测试。**闸自己先要可信。**

