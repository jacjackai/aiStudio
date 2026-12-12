# LC3 完整链路验收报告（§2 冻结卡 → §3 acceptance_check → §4 committed）

执行席：本地执行席
执行日期：2026-11-18
基线：`39d319b495075542b1d666199d791b6fb952ac98`（worktree `/private/tmp/tege-frozen`）
fixture：`/private/tmp/lc3`（正向）、`lc3_neg2`–`lc3_neg6`（负向），均独立 git 仓库

---

## 0. 结论

**完整链路贯通：`start → resume → reviewer(manuscript_review) → check(acceptance_check PASS) → committed`。**

| 环节 | 结果 |
|---|---|
| §2 卡先行（冻结） | **PASS**（三轮完整性检查后冻结） |
| §2 writer 按冻结卡写 | **PASS**（1162 中文字符，11/11 fact 有落点） |
| §2 reviewer 按冻结卡验收 | **PASS**（独立子代理，11/11 fact + E1–E5 全满足 + 红线未违反） |
| §3 acceptance_check（经 check） | **PASS**（rc=0，进入 WAIT_VERDICT） |
| §4 committed | **PASS**（rc=0，绑定真实 commit，blob 一致） |
| §4 负向 4 项 | **全部拒绝**，零越权推进 |

**这次没有"边写边补卡"。** 卡片先经三轮检查冻结，writer 严格照写，reviewer 只按冻结卡验收，一次通过。

---

## 1. §2 卡先行：三轮完整性检查才冻结

### 1.1 检查历程

| 轮 | 结论 | 主要缺项 |
|---|---|---|
| R1 | **NEED_PATCH** | P1–P11：禁词「账」与 `FX-HIST` 冲突、量化口径不足、场所/机构缺失、上报渠道空白、周叔离开性质未定、阿岚个人代价空缺、章末不可验收等 |
| R2 | **NEED_PATCH** | M1–M5：数字互斥（53 在正常区间内却称异常）、比较窗口不清、判据软表述、说明载体未定 |
| R3 | **READY_TO_FREEZE** | 仅 4 条冻结注记（不升 v4） |

### 1.2 R1 抓到的真冲突

`FX-HIST` 要求正文体现「台账」可回翻，但红线 R4 禁词包含「账」。
**这是卡内自相矛盾**——若直接开写，writer 必然违规或卡壳。
解法：落点词改为「**记录本**」，并在 §7 注明「正文禁『账』，卡面用『记录本』」。

### 1.3 R2 抓到的数字互斥

v2 说「差额 53 异常」，但同时写「该窗口正常 40–60 人次」——**53 落在正常区间内，逻辑不成立**。

v3 的修正（这是关键的推理补全）：

> 53 本身不异常。**异常的是基线 689 被抬高**：记录本上昨日/前日 14:00 盘点为 655/658，
> 而今日写的是 689——高出 30 余人次。
> 即：不是现在多了 53，而是「689」这个人往上抬过。

这样 `FX-DOUBT`（阿岚怀疑人为改动）才有了**可指认的落点**，且仍是她的推断不是叙事确认。

### 1.4 冻结记录（含一次重新冻结）

| 项 | 值 |
|---|---|
| 首次冻结 SHA | `339b20e90c2fb41bd62681ee29cc713d4e2de03d22a8af0b71ea25e9157966c4` |
| **重新冻结 SHA** | `d8e77316200bf2694e04b58dd81e57ec7a1e7697b8b0cc5d41a1b2f9cee4780c` |
| 重冻原因 | 注入 `planning-dependencies` 元数据块（artifact_id=card-lc3），使 `check_planning_dependencies` 可校验 |
| 内容变更 | 仅新增一行 HTML 注释元数据，卡片正文内容未动 |
| 留痕 | `card-freeze.json` 的 `refreeze_history` 字段 |

**我主动记录这次重冻**——它改变了 SHA，不能视为"冻结后没动过"。

---

## 2. §2 writer：严格按冻结卡写

| 项 | 值 |
|---|---|
| 技能 | `novel-chapter-writer`，revision `ea46d6d5…` |
| 执行方式 | 独立子代理 + `get_skill` 正式加载 |
| 输出 | `manuscript/第01章.md`，4516 bytes / **1162 中文字符**（区间 900–3000） |
| sha256 | `fcafc80b68495eb14112e5b3…` |

### 2.1 执行席独立复算（不采信自报）

| 核验项 | 结果 |
|---|---|
| 首行 | `# 第01章　夜班交接（FIXTURE）` ✓ |
| 含「账」字 | **False** ✓ |
| 含「伊莲」/「阿棠」 | **False / False** ✓ |
| 689 / 742 / 53 出现次数 | 8 / 7 / 5 ✓ |
| 655 / 658（往日值） | 3 / 3 ✓ |
| 电铃/刷卡/登记簿/对讲机/记录本 | 全部出现 ✓ |
| 后勤/技术/调度 | 全部出现 ✓ |
| 考核/调离/便笺/收到 | 全部出现 ✓ |
| E1 章末行 `00:30 \| 阿岚 \| 742 \| 已报` | **精确匹配** ✓ |
| 对话引号 | 27 处 ✓ |

---

## 3. §2 reviewer：只按冻结卡验收

| 项 | 值 |
|---|---|
| 技能 | `novel-chapter-review`，revision `b431ac82…`，121 行 |
| 执行方式 | 独立子代理 |
| **verdict** | **`PASS`** |
| 11 条 fact 有落点 | **11/11** |
| E1–E5 满足 | **5/5** |
| 红线 R1–R4 | **未违反** |
| 双向差集（阻塞方向） | **∅** |

审查记录含**逐条正文行号证据**（如 E1 → L69/L71、E3 → L55/L59、E5 → L73），不是空泛结论。

### 3.1 reviewer 明确区分了两个方向

> 卡 → 正文差集（判缺的唯一方向）= ∅
> 正文 → 卡差集（正文超出卡内容的，按委派口径只登记不算漏项）

这正是「卡冻结」应有的语义：**卡是基准，正文超出允许，卡声明未写才算缺。**

---

## 4. §3 acceptance_check（经 `chapter_pipeline.sh check`）

```
rc=0
PASS — manuscript_review reviewer record valid: rv-lc3-final-pass
[GATE] 运行验收闸……
[WAIT_VERDICT·暂停] 闸 PASS。验收席判词确认并真实 commit 后：...committed 01
```

### 4.1 这次触发了此前未测的分支

§3 独立验证时所有定位器 rc=0，未进入豁免分支。本轮 `check_dialogue_shape` 与
`check_ghost_reference` 均报候选（rc=1），需人工核豁免。按七字段格式补 marker 后通过：

```
check_dialogue_shape 人工核（第01章）：候选为连续台词段，人工判为分歧对话的必要推进，非机械重复｜判定人：…｜body-blob: …｜checker: …｜run: …｜locator: L45-L60
check_ghost_reference 人工核（第01章）：候选为「记录本」引用，人工判为本章内已建立物件，非幽灵引用｜判定人：…｜body-blob: …｜checker: …｜run: …｜locator: L52,L63
```

**这补上了 §3 独立验证的未覆盖项。**

### 4.2 过程中的一个前置依赖

用 `manuscript_review` 记录跑 `start` 会被拒（`review_scope 与当前生命周期检查点不匹配`）。
必须先有 `dispatch_preflight` 记录过 `start`，再换 `manuscript_review` 过 `check`。
**这是双阶段审查设计的正确行为**，不是缺陷。

---

## 5. §4 committed：正向 + 四个负向

### 5.1 正向

```
rc=0
[COMMITTED] 章 01 ↔ 真实 commit 2cf7b140778d5ecc792d616760ef0b3ef0936128（blob 一致）。
```

断言逐项成立：HEAD 正文 blob = ledger `body_blob` = `cc8b4785…`；`last_verdict=PASS`；
`last_run_id` = `gate_run_id`；committed 事件记录 HEAD 与 blob；stage=COMMITTED。

### 5.2 负向 4 项

| # | 场景 | rc | 输出 | 未写 committed 事件 |
|---|---|---|---|---|
| C1 | 未过 gate 直接 committed | **1** | `章 01 stage=none——须先过闸` | ✅ |
| C2 | HEAD 正文 blob ≠ ledger blob | **1** | `拒绝：HEAD 章 blob ≠ 验收绑定 blob——先重新验收` | ✅ |
| C3 | `last_verdict=BLOCKED` | **1** | `拒绝：最近验收 verdict=BLOCKED（须 PASS）——先重过闸` | ✅ |
| C4 | `last_run ≠ gate_run` | **1** | `拒绝：last_run … ≠ gate_run …（签字与最近验收不同 run）——先重过闸` | ✅ |

### 5.3 我在 C2 上犯的错（如实记录）

第一次构造 C2 时，我 `printf >> 正文` 后 `git commit` 报 `nothing to commit`——
因为那次改动**已经在之前的 commit 里提交了**，导致 HEAD blob 仍等于 ledger blob，
`committed` 判 PASS 是**正确行为**，我却一度以为发现了缺陷。

核实后（工作区 blob `76dcc6b7…` ≠ HEAD blob `cc8b4785…`，说明改动未进 HEAD）重建 fixture，
才得到预期的拒绝。**这是我把测试构造错了，不是代码缺陷。**

---

## 6. 生产零污染

`manuscript/第01–03章`、`events.jsonl`、`ledger.json` SHA-256 与初始基线**逐项一致**。
未改 main、未合并 PR、未改技能、未在冻结分支提交。
全部 fixture 位于 `/private/tmp/`，`GPT_NOVEL_ROOT` 显式指向。

---

## 7. 边界（不扩大）

- 本轮只验 `dispatch_preflight` + `manuscript_review` + `check` + `committed` 主线
- **未**重做 §1 resume 的 4 项状态语义（已于上轮 T-EXEC-044-LIFECYCLE-01 验过正路径与 3 个负向）
- `COMMITTED` 后正文变化触发 reverify 的路径：未单独构造（C2/C4 已覆盖「旧授权不可复用」的等价否定）
- 真实 GitHub 评论仅用于来源链验证（评审记录评论 3 条），未 mock `gh api`

---

## 8. 证据文件

```
trace-r12-fullchain/
├── REPORT_LC3-FULLCHAIN.md      本报告
├── frozen-card.md               冻结卡（SHA d8e77316…）
├── card-freeze.json             冻结记录（含 refreeze_history）
├── card-integrity-check.md      R1 检查（NEED_PATCH, P1-P11）
├── card-integrity-check-v2.md   R2 检查（NEED_PATCH, M1-M5）
├── card-integrity-check-v3.md   R3 检查（READY_TO_FREEZE）
├── ring2-freeze-verdict.md      reviewer 按冻结卡验收（PASS，含行号证据）
├── acceptance-record.md         §3 验收记录（八项+四问+判词+两处人工核 marker）
├── events-final.jsonl           全链路 events（含 committed）
├── check{,2,3}.{out,err,rc}     §3 三次 check（BLOCKED→BLOCKED→PASS）
├── start{,2}.{out,err,rc}       start（缺 preflight → 补齐后 PASS）
├── resume.{out,err,rc}          resume 真实提取
├── committed.{out,err,rc}       §4 正向
├── C1–C4.{out,err,rc}           §4 四个负向
└── production-after.txt         生产 SHA（与初始一致）
```
