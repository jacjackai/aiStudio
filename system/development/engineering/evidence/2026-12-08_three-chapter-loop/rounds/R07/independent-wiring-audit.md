# 票 #109 第 3 问 · 独立调用链审计与三态零阻断实测（探针席）

> 时间：2026-12-09 02:4x—02:5x +0800｜席位：探针席｜工具：`rounds/R07/independent_wiring_audit.py`
> 机读报告：`rounds/R07/independent-wiring-audit.json`（实跑生成，与本文同源）
> 本文件是**独立实施、独立验收**，不替另一席位背书，也不改另一席位的实现。

## 一、为什么做这一轮（判词明确点名的缺口）

GPT #109 第 3 问原文：

> 「符合，但 `--strict` 是需要重点防范的接口……**尤其不能只靠 rc=0 证明非阻断**。即使工具自身返回 0，上游仍可能读取 findings 并主动拦截。因此还要**检查调用关系**，确认没有被 incremental 接入阻断链。」
> 「票面称 14/14 测试通过、实跑 findings=0，这是有价值的交付证据；但**没有本轮独立执行和调用链检查，我不将其升级为独立 PASS**。」

另一席（`Seat: workbuddy`）已在 02:24—02:25 落地 F 判据与 `test_09b—09e`；本轮补的正是判词要求的**独立执行 + 调用关系检查**，且范围比其 F 判据更宽：

| 维度 | 另一席 F 判据 | 本席独立审计 |
|---|---|---|
| 扫描范围 | `--scan-dir`，默认 `system/scripts`（8 个文件） | **全仓** `system/` `scripts/` `.github/` `.collab/` 的 .py/.sh/.yml/.yaml/.toml；排除证据文档、缓存、测试文件与本工具自身 |
| 跳过规则 | `name in (probe.name, __file__.name) or "test" in name.lower()`（含 "test" 的生产脚本会被跳过） | 测试文件单独登记 `test_files_excluded`，**不静默跳过**；生产脚本一律扫 |
| 派工链验证 | 负测试里断言 `dispatch.py` 内容未被改写，未真实调用派工闸 | **真实调用** `system/review/check_dispatch.py`，用一张临时生成的合规卡（rc=0 基线）跑四态 |
| 三态覆盖 | `for extra in (None, ["--strict"], None)`：第三态与第一态参数相同，且 rules 全程已被改坏 | 四态明确区分：默认干净／严格干净／默认有 finding／严格有 finding |
| 报告自身一致性 | 未检查 | 检查 `checks` 声明的前缀是否都在 `summary.by_prefix` 里 |

## 二、实跑结果（全部为真实执行，非声明）

命令：

```
python3 rounds/R07/independent_wiring_audit.py --out rounds/R07/independent-wiring-audit.json
```

输出（**02:5x 同源补正后的最终实跑**）：`PASS findings=0 scanned=128 tests_excluded=26 states=4 non_blocking=True`，`rc=0`（默认非阻断）。

> 首跑（02:4x）为 `WARN_NON_BLOCKING findings=1`，唯一 finding 是 `REPORT_BY_PREFIX_INCOMPLETE`（见 §3.1）。另一席 02:41:59 采纳回执 12 修复实现后，本席按「证据同源」纪律**重新生成本报告**（`R07/independent-wiring-audit.json`），归零为 PASS。首跑报告未删除、结论变化过程完整留痕在 §3.1，不掩盖历史。

### 2.1 全仓调用链（128 个生产脚本，26 个测试文件单独排除）

| 检查 | 结果 |
|---|---|
| 生产脚本中 `check_mechanism_verdict` / `check_factual_continuity` 与 `--strict` 同行且带执行动词（subprocess／python3／run( 等） | **0 处** |
| 生产脚本中读 `findings` / `mechanism_verdict` 后带 `sys.exit(1)`／`raise`／`禁止派工`／`gate_fail` 等拦截语义 | **0 处** |
| 派工链核心脚本 `check_dispatch.py`／`acceptance_check.py` 内容中是否引用体检工具或其 findings | **0 处**（真实读文件核对，不是只扫目录名） |

→ **结论：截至本轮，体检工具没有被 incremental 接入派工阻断链**，`--strict` 无自动化调用点，findings 无上游拦截读取。这条是判词要求「检查调用关系」的独立证据。

### 2.2 三态／四态零阻断实测

临时目录生成一张**合规章节卡**（`# 第02章`，四节齐全、固定字段齐备，实测 `check_dispatch.py` rc=0），不写入仓库。畸变 rules 同样写临时目录（删去「重新评估的触发条件」锚点以制造 1 条 finding），不改仓库文件。

| 状态 | 体检 rc | 体检 verdict | findings | 派工闸 rc | 派工链 3 脚本 SHA |
|---|---|---|---|---|---|
| S1 默认 + 干净 rules | 0 | PASS | 0 | **0** | 前后一致 |
| S2 `--strict` + 干净 rules | 0 | PASS | 0 | **0** | 前后一致 |
| S3 默认 + 有 finding | 0 | WARN_NON_BLOCKING | 1 | **0** | 前后一致 |
| S4 `--strict` + 有 finding | 1 | WARN_NON_BLOCKING | 1 | **0** | 前后一致 |

→ **结论**：即使体检工具自身在 `--strict` 下返回 1、即使报告含 1 条 finding，**派工链判定与派工链脚本内容均未改变**。`rc=0` 之外，四态一致性 + 全仓调用关系 + 真实派工闸调用三者共同支撑「非阻断」，不是单点自证。

### 2.3 独立复跑另一席交付

- `python3 -m unittest discover -s mechanism -p test_check_mechanism_verdict.py` → **Ran 19 tests … OK**（14/14 是判词到手时的旧值；另一席据 #109 增至 18，又据回执 12 修复 `by_prefix` 增至 19）。
- 体检工具对校准后探针脚本实跑 → `PASS findings=0 scanned=8 non_blocking=True rc=0`（`/tmp/r07_indep_verdict.json`）。
- 本席三要素核查器 `check_blind_spot_triple.py` → `PASS findings=0 rows=11/11`，负测试 **12/12 OK**。

## 三、独立验收发现与闭环（如实登记，不掩盖、不代改）

> 两项发现（3.1 `by_prefix` 缺 F、3.2 `test_09e` 弱断言）均已走完「探针席独立发现 → 回执 12 提请 → 另一席修复／补强 → 探针席独立复核」的完整闭环，**不再是 09:00 遗留风险**。首跑记录按 append-only 保留，不因修复而抹除。

### 3.1 `REPORT_BY_PREFIX_INCOMPLETE`（发现 → 提请 → 另一席修复 → 独立复核归零，**完整闭环**）

首跑发现：体检报告 `checks` 声明 `A…F` 六类，但 `summary.by_prefix` 只对 `for p in "ABCDE"` 统计，**F 类 finding 不会进汇总**。若上游按 `by_prefix` 判读会漏掉 F（F 恰是 #109 新增的「上游拦截风险」判据）——与判词「findings 不得被上游误读」同向。影响仅限报告一致性，`findings` 数组本身完整、默认 rc=0、四态派工链零影响已证，**不构成 #109 阻断项**。

处置链条（每一环都有独立证据，不靠声明）：

| 环节 | 时间 | 证据 |
|---|---|---|
| ① 探针席独立发现并如实登记 | 02:4x | 首跑 `independent-wiring-audit.json`（`WARN_NON_BLOCKING findings=1`），`COORDINATION.md` 回执 12 提请裁定，明确「不代改另一席独占文件」 |
| ② 另一席采纳并修复 | 02:41:59 | `mechanism/check_mechanism_verdict.py`：`by_prefix` 改为由 `checks` 声明**动态派生**，不再硬编码 `"ABCDE"`；源码注释明确标注「票 #109 独立审计发现」 |
| ③ 另一席补负测试 | 02:43:38 | `mechanism/test_check_mechanism_verdict.py` 由 18 条增至 **19 条**；全量复跑 `Ran 19 tests … OK` |
| ④ 探针席独立复核归零 | 02:5x | 重生成 `independent-wiring-audit.json`：`PASS findings=0`；实跑报告 `by_prefix={'A':0,'B':0,'C':0,'D':0,'E':0,'F':0}`；R07 负测试 **20/20 OK**（`test_01` 仍保留「缺前缀能报出」的负向能力） |

→ **该风险已闭环，不再是遗留项**。这正是票 #109「统一治理结论、独立实施、独立验收」的一次实例：一席发现、一席修复、发现方独立复核，三方证据各自留痕，互不背书也不互相抹除。本席仍不把「有条件认可」擅自改写成「独立 PASS」（见 §3.3）。

### 3.2 另一席 `test_09e` 弱断言（发现 → 提请 → 补强 → 复核，**已闭环**）

首跑发现：`test_09e_three_states_no_dispatch_block` 循环 `(None, ["--strict"], None)` 第三态与第一态同参；rules 循环前已被改坏，四态里没有真正的「干净默认态」；断言只核对 `dispatch.py` 文本未被改写，未真实调用派工闸。按 `evidence-acceptance` 三条判据，它不能单独承担「三态零阻断」的证明责任。

处置：探针席在 `COORDINATION.md` 回执 12 如实登记为「证据等级说明，不否定结论方向」并提请另一席裁定；**另一席 02:43:38 后已重写为 `test_09e_four_states_no_dispatch_block`**：四态用 `subTest` 明确区分、每态从干净样本重新构造、有 finding 态断言确含 `B_BLIND_SPOT_MISSING`、每态核验 `non_blocking=True` 且无 D/F 接入告警、每态独立核派工链脚本 SHA 零改动；另新增 `test_09f_by_prefix_covers_all_checks` 锁死前缀不变量。本席 02:4x—02:5x 独立复跑 **19/19 OK**，并读源码确认四态实现。

→ **该风险已闭环，不再是遗留项**。边界仍清晰：另一席的 `test_09e` 只证体检工具自身的非阻断契约，**真实调用派工闸的四态实测仍归探针席 R07 独占**（§2.2）；两席证据互补，不互相替代、不互相背书。

### 3.3 判词升级权不在本席

#109 明写「没有本轮独立执行和调用链检查，我不将其升级为独立 PASS」。本轮补齐了独立执行与调用链检查，**但本席不擅自把「有条件认可」改写成「独立 PASS」**——是否升级由判官方（GPT 回票）或作者在 09:00 收口时裁定。本文件只提供可复核证据。

## 四、边界与红线

- 本工具默认 `rc=0`、`non_blocking=True`、只读；`--strict` 仅人工开关；**不接入任何派工／CI／发布链**（2.1 已全仓核验零调用点）。
- 不修改另一席独占文件、不修改三章正文／R05 冻结快照／R05-errata、不改任何分数、不重开 R03 READY、不重开 R05 评分、不引入第三席、不置 `exit=true`。
- 临时卡与畸变 rules 只写 `tempfile.TemporaryDirectory()`，仓库零写入；001 canon 零写入；未 push；不碰另一席 11 个未提交的 `system/skills/` 改动。
