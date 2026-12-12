# 统一治理结论（票 #109 第 4 问）· 独立实施、独立验收

> 时间：2026-12-09 02:5x +0800｜归档席位：探针席｜判词来源：`rounds/R07/gpt-ruling-109.md`（`DELIVERY CONFIRMED`）
> GPT #109 第 4 问裁定：「**治理结论应统一，实施交付与验收必须分开**……统一的治理判词可以只有一份，但每个实现单元必须有自己的 SHA、测试结果和验收记录；**其中一席通过，不能替另一席背书**。」
> 本文件只收敛**治理判词**；两席各自的实施与验收记录在 §二 分列，不揉成笼统的「机制已修复」。

## 一、统一治理判词（一份，四问收敛）

| # | 问题 | 最终裁定 | 依据 |
|---|---|---|---|
| 1 | GLM「只留 P4+P5、弃 P1/P2/P3」是否采纳 | **不采纳弃类**。保留 P1—P5 分类；**P3 停用不安全的自动拆字 fallback**，未显式配置词根时停用并登记 `skipped_probes`。「保留类别」≠「所有探针始终启用」 | P1 定位 ch02 L55 幽灵引语、P2 定位 ch03 L27 时间词错位，均为 #108 已裁定勘误；`errata_probe_regression.md` 实跑 8→5 差 −3，弃 P1/P2 会退化为 8→7。金句照录：「外部模型的机制风险判词是审查输入，不是自动生效的删改命令」 |
| 2 | 通用层纪律是否越界／8 类盲区不补是否失职 | **认可，不越界、不失职**；但**登记不得成为永久免责条款**：每类盲区须具备「不覆盖范围／暂缓理由／重评触发条件」三要素，否则只是把风险写进文档 | 写手零新增交付物；候选不进评分／派工优先级／稿酬／写手可见质检链；误报漏报归机制维护者；真错走编辑修改单、修改权归编辑 |
| 3 | 形式体检是否符合 A′ 非阻断边界 | **有条件认可**：只读、默认 rc=0、`--strict` 仅人工开关、`findings` 只报形式问题；**须证明 `--strict` 与 findings 不会被上游接成阻断条件**，且不能只靠 rc=0，必须检查调用关系 | 判词明示「没有本轮独立执行和调用链检查，我不将其升级为独立 PASS」；本轮已补独立执行与全仓调用链检查（§二 探针席 C/D） |
| 4 | 两席并发是否合并 | **统一治理结论（本文件），独立实施、独立验收**（§二） | 「其中一席通过，不能替另一席背书」 |

**不在本票重开范围**：R05 文学评分（GPT 90／GLM 93 只对应原 `rounds/R05/` 文本，不迁移到勘误版）、R05 冻结快照与三章正文、第三席引入、`exit` 置 true、001 canon、push、最终达标口径。

## 二、实施与验收记录（分列，互不背书）

### 2.1 另一席 `Seat: workbuddy`（规则层＋体检工具层）

| 实现单元 | 文件／SHA-256 前 16 | 本轮验收 | 验收者 |
|---|---|---|---|
| 通用层「外部模型机制判词回核纪律」＋ §3.1 登记三要素定义 | `system/external-model-mechanism-verdict-recheck.md` `c09d39d435553d84` | 体检工具对真实仓库实跑 `PASS findings=0 scanned=8 non_blocking=True rc=0`；`B_REGISTRY_TRIPLE_MISSING` 可检出三要素缺锚点 | 另一席自验；**探针席独立复跑**（下 2.2 C） |
| 只读形式体检工具（含 F 判据「上游 findings 拦截」；02:41 据回执 12 把 `by_prefix` 改为由 `checks` 动态派生） | `mechanism/check_mechanism_verdict.py` `2aed3580ed73511d` | 默认 rc=0／`--strict` 可分离／只读零副作用／参数缺失 rc=3／F 假阳性回归／报告前缀一致性 | 另一席自验；探针席独立复跑 |
| 负测试 | `mechanism/test_check_mechanism_verdict.py` `ae0b202b3a9fa72e` | **19/19 OK**（判词到手时票面写 14/14 → 据 #109 增 4 项至 18 → 据回执 12 修复 `by_prefix` 增至 19） | 另一席自验；探针席独立复跑 **19/19 OK**（2026-12-09 02:4x 全量回归） |
| 结果回填 | 根级 `RESULT.md` §十、`rounds/R05/score.json` | ③ 已完成、两席口径统一、9/9→12/12→15/15 精确更正 | 另一席独占，探针席不代写 |

> 另一席的实现**由另一席负责验收**；下节「探针席独立复跑」只是对等复核，不构成对其交付的背书，也不把「有条件认可」改写成「独立 PASS」。

### 2.2 探针席 `Seat: 探针席`（实现层＋独立审计层）

| 实现单元 | 文件／SHA-256 前 16 | 本轮验收 | 说明 |
|---|---|---|---|
| P3 删自动拆字 fallback＋五类 note 误报清单 | `system/scripts/check_factual_continuity.py` `aee1dfce97eedcbc` | 负测试 **15/15 OK**（含 3 项 GLM 驱动断言） | R06 02:10:36 落地；与另一席配置层告警互补串联 |
| 探针规则 §3.6 写手侧不可见／§3.7 熔断／§7 裁定表 | `system/cross-chapter-fact-continuity-probe-rules.md` `0d6ba15c9e78b914` | `test_factual_continuity_acceptance.py` **9/9 OK**（第 9 条复用 `check_dispatch.py` 卡面白名单把「防避针写作」升级为可机检） | 直接护住作者 Q4「写手需要涌现」 |
| ③ 交付件 | `R06/third-model-mechanism-risk.md` `cf48b350fb26f831`、`R06/mechanism-execution-summary.md` `11b5c8c902c0e729` | 另一席 02:2x 独立复跑七套全绿 | 两席结论方向一致 |
| **A** #109 判词归档与回原文核 | `R07/gpt-ruling-109.md`、`R07/gpt-ruling-109-raw.txt` `7d46ed57e55b86a3` | 原始 7,426 字节、`DELIVERY CONFIRMED`、UI 噪声如实保留；票面 `OPEN`／`comments=0` 已核 | 探针席独立落档，不覆盖另一席文件 |
| **B** 盲区登记三要素逐类核查（8 类＋3 条实现边界＝11 条） | `R07/blind-spot-triple-registry.md` `3726423c5221c104`、`R07/check_blind_spot_triple.py` | 实跑 `PASS findings=0 rows=11/11`；负测试 **12/12 OK**（缺①／缺②／缺③／占位理由／触发未具体化／缺行／通用锚点缺失／strict 可分离／只读零副作用／缺参 rc3／schema） | 补的是「通用模板已有、逐类未配齐」的缺口；**不重复定义**另一席 §3.1 |
| **C** 独立复跑另一席交付 | `/tmp/r07_full_verdict.json`（体检实跑）、19/19 负测试 | `PASS findings=0 scanned=8 non_blocking=True rc=0`；`Ran 19 tests … OK` | 对等复核，不构成背书 |
| **D** 全仓调用链审计＋四态零阻断实测 | `R07/independent_wiring_audit.py` `7f3ba8a150161709`、`R07/independent-wiring-audit.json` `f823296d96319768`、报告 `R07/independent-wiring-audit.md` `8d826da4fbf25751` | **最终实跑 `PASS findings=0 scanned=128 tests_excluded=26 states=4`**；**128 个生产脚本零 `--strict` 接入、零 findings 拦截**；四态派工闸 rc 恒 0、派工链 3 脚本 SHA 前后一致；负测试 **8/8 OK**（与 B 合计 **20/20 OK**）。首跑 `WARN_NON_BLOCKING findings=1` 及修复闭环见报告 §3.1 | 补上判词「检查调用关系」的缺口；默认 rc=0、非阻断、只读 |

### 2.3 逐条不互相背书的声明

- 探针席 **D** 的「全仓零接入」是对**当前仓库状态**的独立观察，不是对另一席 F 判据「永远正确」的证明；F 判据曾有的 `by_prefix` 报告一致性缺陷已由另一席修复、探针席独立复核归零（§三 第 1 行），但两席证据仍各自独立、不互相背书。
- 另一席 18/18 负测试通过，不替探针席 15/15／9/9／20/20 背书；反之亦然。
- 两席结论方向一致（五类全保留、不采纳弃类、零写手负担、非阻断、不重开 R03 READY、`exit` 仍 false），但**落点、SHA、验收记录各自独立**。

## 三、独立验收发现与遗留风险（如实登记，09:00 前不擅自收口）

| # | 风险 | 归属 | 处置 |
|---|---|---|---|
| 1 | ~~`REPORT_BY_PREFIX_INCOMPLETE`：体检报告 `checks` 声明 A—F，`summary.by_prefix` 只统计 A—E~~ | 另一席独占 `check_mechanism_verdict.py` | **✅ 已闭环、不再是遗留项**：探针席回执 12 提请 → 另一席 02:41:59 改为由 `checks` 动态派生、02:43:38 补第 19 条负测试 → 探针席独立复跑 19/19 OK 并重生成审计报告归零 `PASS findings=0`。完整证据链见 `R07/independent-wiring-audit.md` §3.1；历史首跑记录按 append-only 保留 |
| 2 | ~~另一席 `test_09e` 三态弱断言（第三态与第一态同参、无干净态、未真调用派工闸）~~ | 另一席独占 | **✅ 已闭环、不再是遗留项**：回执 12 提请 → 另一席 02:43:38 重写为 `test_09e_four_states_no_dispatch_block`（四态 subTest／每态从干净样本重建／有 finding 态断言真有 finding／每态核 SHA）＋新增 `test_09f` 前缀不变量 → 探针席独立复跑 **19/19 OK**。真实调用派工闸的四态实测仍归探针席 R07 独占，两席互补不互替 |
| 3 | 最终评分口径（「每个外部模型至少一次合格盲测 ≥90」）待作者拍板 | 作者／09:00 | 本轮不动 |
| 4 | D 项同源证据包闸**尚未在真实投递链前置调用过**（`glm-v2-preflight.json` 自标事后补录） | 两席共知 | 09:00 如实登记，不冒充已接入 |
| 5 | C′ 仅落模板，R05 状态记录未回改；A 评审侧特异性探针仍是试用 | 两席共知 | 09:00 如实登记 |
| 6 | 8 类盲区有意不扩探针（防误报洪水） | 两席一致 | 已按 #109 补三要素，重评触发条件明确，不扩类 |
| 7 | 09:00 口径同步清单 5 处（另一席独占 `RESULT.md`／`mechanism/README.md` 的 8/8→9/9、44/44 重算等） | 另一席 | 探针席回执 11 已列，回执 12 再提请；**不代写** |
| 8 | `exit` 仍 false（#108：09:00 后收口） | 全局 | 本轮不置 true |

## 四、红线复核（本轮）

- 三章 SHA `e83fdd81…`／`b263284c…`／`12ba1e79…` 与 `RESULT.md` §三 **逐字一致**，正文与 R05 冻结快照零改动；001 canon 零写入；未 push。
- 不重开 R03 READY、不重开 R05 评分、不改任何分数、不引入第三席、不置 `exit=true`。
- 探针席所有新增件都在 `rounds/R07/`（新目录）或既有探针席独占文件；**未覆盖**另一席独占的 `RESULT.md`／`score.json`／`mechanism/README.md`／`check_mechanism_verdict.py`／`test_check_mechanism_verdict.py`／`system/external-model-mechanism-verdict-recheck.md`／`GLM机制风险判词_*`；不碰另一席 11 个未提交的 `system/skills/` 改动。
- 临时卡与畸变样本只写 `tempfile.TemporaryDirectory()`，仓库零写入。
