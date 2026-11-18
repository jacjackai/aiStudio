# G 四技能真实调用链验收报告（T-EXEC-G-CHAIN）

执行席：本地执行席
执行日期：2026-11-18
依据：LEAD 判词「#44 保持 OPEN，原因之一是原验收 G 四技能真实调用链仍为 PARTIAL（writer 未由技能运行时真实执行）」
作者裁定：**换新会话重跑 writer**（`new_session`）

---

## 0. 结论

**G 四环真实调用链已完成，四环均由技能运行时真实执行。**

| 环 | 技能 | 执行方式 | 结论 |
|---|---|---|---|
| 环1 writer | `novel-chapter-writer` | 独立子代理 + `get_skill` 正式加载 | ✅ 产出正文 1050 中文字符 |
| 环2 reviewer | `novel-chapter-review` | 独立子代理 + `get_skill` 正式加载 | ✅ `UNCERTAIN`（差集为零，仅缺版本绑定） |
| 环3 planner | `novel-chapter-planner` | 独立子代理 + `get_skill` 正式加载 | ✅ `PLANNING_OK` |
| 环4 collab | `novel-chapter-collab` | 真实 `chapter_pipeline.sh start` | ✅ 放行 + 阻断双向验证 |

**关键进展**：本次环2 的**依赖双向差集为零**（上一轮 PARTIAL 时是 4 项漏登）。
其余缺口只有版本绑定，属技能契约明确规定的 UNCERTAIN 情形，不是漏项。

---

## 1. 环1：writer 真实执行（本次核心）

### 1.1 加载证据（子代理自报）

| 项 | 值 |
|---|---|
| LOAD_MECHANISM | Skill 工具 `get_skill("novel-chapter-writer")` |
| revision | `ea46d6d51487e24d4186928c8d4d19cd9ce3c59f6a35dc2dc4e8818aba58ed04` |
| total_lines | 68 |
| complete | true（无分页） |

### 1.2 交付物（执行席独立复算，非采信自报）

| 项 | 值 |
|---|---|
| 路径 | `teg4-work/projects/FIXTURE-G/manuscript/第01章.md` |
| bytes | **3498** |
| sha256 | `4d8fafe885c764d4eb03aefabdf982f0a99238e9aedb0f4ed371f6782400ea9a` |
| 中文字符 | **1050**（卡要求 600–1100） |
| 首行 | `# 还书箱夜间流程（FIXTURE）` |
| 红线词命中（空心纪元/林潮/孙可可/梅姨/白水镇/灯塔/海图/礁） | **零** |
| 含引号对话 | **否** |
| 人称词（他说/她说/我问/你说/他问/她问） | **零** |

### 1.3 与上一轮 PARTIAL 的差别

上一轮（T-EXEC-004）环1 由**主上下文代写**，被 LEAD 判 `DEGRADED / NOT VERIFIED`。
本轮由**独立子代理真实加载技能后产出**，满足「由技能运行时执行」。

### 1.4 本次遇到并解决的一个真实障碍（如实记录）

首次委派时我把 fixture 放在 `/private/tmp/teg4`，**在工作区外**，子代理写入被
`WRITE_SCOPE_VIOLATION` 拒绝——它已产出正文但因路径不可写而未能落盘。

处理：把 fixture 复制到工作区内 `teg4-work/`，重新委派，写入成功。
**这是我的 fixture 位置选择错误，不是技能或环境缺陷。**

---

## 2. 环2：reviewer 真实执行

### 2.1 加载证据

| 项 | 值 |
|---|---|
| LOAD_MECHANISM | `get_skill("novel-chapter-review")` |
| revision | `b431ac82…98c08d` |
| total_lines | 121 |
| complete | true |

### 2.2 判词

> **verdict = `UNCERTAIN`**（依赖差集为空，但版本绑定缺失，按 §1/§2.5 末句不得签完整）

### 2.3 覆盖矩阵摘要

| 正文锚点 | fact_id | 关系 | 卡片位置 |
|---|---|---|---|
| 开篇状态（闭馆、照明切夜间回路、还书箱位置） | FX-LIB | requires | 卡 `fact_dependencies[0]` |
| 核心事件（投递口/传送带/扫描/分流） | FX-LIB | requires | 同上 |
| 因果链（异常件判据与旁路） | FX-LIB | requires | 同上 |
| 章末状态（断电停带、异常册入锁筐、投递口上锁） | FX-LIB | requires | 同上 |

- 承重项 **5** 个 → 卡片登记 1 个 fact_id **全覆盖**
- **正向差集 0**
- **反向差集 0**（FX-LIB 作 requires 成立，无误导下游）
- 人物信念项：正文无人物，N/A

### 2.4 唯一缺口

**版本绑定缺失**：正文无来源评论 ID、无 blob/SHA、无 commit 绑定；卡仅有 `plan_version=1`，
无卡片内容哈希。审查席据此判 UNCERTAIN，**明确区分了「漏项」与「绑定缺失」两件事**。

这是技能 §2.5 末句的明文要求，属**正确行为**，不是审查席失职。

---

## 3. 环3：planner 真实执行

### 3.1 加载证据

| 项 | 值 |
|---|---|
| LOAD_MECHANISM | `get_skill("novel-chapter-planner")` |
| revision | `a3c8a7dcecee…` |
| total_lines | 77 |

### 3.2 四问回答（原文要点）

1. **卡面 `dependencies_complete:true` 与 UNCERTAIN 是否冲突**：不构成实质冲突，是**字段语义重叠**。
   前者在「事实依赖闭包」维度成立（FX-LIB 已登记、四项 audit 全 true）；后者落在「正文版本绑定」维度。
   **责任在一侧的断言上**：卡面没有越界主张，只是无法用来证明另一维度。
2. **规划层面能否派工**：规划维度可以，**派工维度不行**——同一事实派工闸要求绑定完整，审查席没签出完整状态，故 fail-closed。
3. **版本绑定缺失归谁**：**审查席与编排器**。正文侧来源评论 ID、blob 与卡内容哈希由审查席与 collab 制品共同生成，
   由编排器强制校验。规划席只负责卡内 `plan_version`、事实 ID 与可哈希的卡面本体。
   **建议拆成两个字段**（`fact_dependencies_complete` / `version_binding`），由审查席签出时一次性写入三元组，而不是回退改卡。
4. **结论**：**`PLANNING_OK`** —— 规划层内容完备，无需重规划、无需降级；派工阻塞在绑定维度，不归规划席处置。

planner 主动声明了一处证据缺口：**它未读到审查席原始记录文件，UNCERTAIN 依据来自转述**。
这一声明诚实，我如实保留。

---

## 4. 环4：collab 真实执行

### 4.1 重要前置发现

`main`（`d3a34b4`）的 `chapter_pipeline.sh` **完全没有** review gate：

```
grep -c "check_review_record" skills/.../chapter_pipeline.sh  → 0
ls skills/.../check_review_record.py                          → 不存在
```

修复分支 `39d319b` 才有（`grep -c` → 2）。

**因此环4 必须在 `39d319b` 的 worktree 上跑**，否则测的是未修复的路径。
这也是我先在 main 上跑出 `rc=0`、随后改用 39d 才得到正确行为的原因。

### 4.2 双向验证（39d worktree）

**环4a — 无 `review_record` 时 `start`（应 fail-closed）**

```
rc=2
[BLOCKED] review_record 不可读/无效: ... review_records/card-g01.json
[BLOCKED] dispatch_preflight 审查记录缺失或未通过；不写 start event。
```
events 前后**逐字节 diff 相同**，ledger 无该章条目。

**环4b — 有合法 `review_record` 时 `start`（应放行）**

```
rc=0
PASS — 事实依赖与规划版本可派工
PASS — dispatch_preflight reviewer record valid: rv-g4-ring4
[WAIT_DISPATCH·暂停] 章 01 启动（现有正文 blob 51aaf572afa8）
```
events 新增**恰好一条** `start`：

```json
{"chapter":"01","event":"start","detail":{"body_blob":"51aaf572afa8891b1a05d3687b7e9be71fe5a0e6"}}
```

### 4.3 blob 一致性

| 核对项 | 值 |
|---|---|
| 正文实际 git blob | `51aaf572afa8891b1a05d3687b7e9be71fe5a0e6` |
| ledger 登记 blob | `51aaf572afa8891b1a05d3687b7e9be71fe5a0e6` |
| 结果 | **MATCH** |

### 4.4 真实来源

`check_review_record.py` 的 `verify_source()` 真实调用 `gh api`。为此在 Issue #45 发布了一条
真实 `review-record` 评论 `6965018299`，由 `record_review.py` 提取落盘（来源三字段由 GitHub 返回填充）。

---

## 5. 与「技能运行时真实执行」要求的对照

| 要求（LEAD 判词） | 本轮状态 |
|---|---|
| 四环均由技能运行时执行，不得主上下文代答 | ✅ 环1/2/3 均为独立子代理 + `get_skill`；环4 为真实脚本 |
| 保留调用 ID、revision、输入摘要、输出 hash | ✅ 见 §1.1 / §2.1 / §3.1 / §4.3 |
| 不得用「四次独立加载但未执行」冒充 | ✅ 四环均有实际产出与判词 |
| 不得生成或修改小说正文 | ✅ 仅生成合成 fixture 说明文，已标注 FIXTURE，未触碰生产 `manuscript/` |
| 生产零污染 | ✅ 见 §6 |

---

## 6. 生产零污染核验

| 文件 | SHA-256 | 与初始基线 |
|---|---|---|
| `manuscript/第01章.md` | `e957020f…` | 一致 |
| `manuscript/第02章.md` | `e528ca73…` | 一致 |
| `manuscript/第03章.md` | `cf809a2e…` | 一致 |
| `ledger/events.jsonl` | `99672839…` | 一致 |
| `ledger/planning_state.json` | `e4932277…` | 一致 |

所有 fixture 在 `/private/tmp/` 与工作区 `teg4-work/`（临时目录），`GPT_NOVEL_ROOT` 显式指向。

---

## 7. 遗留与边界

1. **版本绑定仍是 UNCERTAIN**：环2 明确判 UNCERTAIN，这是缺正文来源 ID / blob / 卡内容哈希所致。
   planner 已建议拆字段（`fact_dependencies_complete` / `version_binding`）由审查席签出三元组。
   本轮**不自行改技能、不改字段契约**，等 LEAD 裁定。
2. **环4 只在修复分支验证**：`main` 尚无 review gate，修复合入前该链在生产不可用。这不影响
   「四环真实调用链」的机制验证，但影响生产可用性。
3. **planner 未读审查席原始文件**：它如实声明依据来自转述。若要严格闭环，可在下一轮把环2 输出落成文件再喂环3。
4. **未验 `resume` / `check` / `committed`**：本轮目标是四环调用链，不含后续阶段。

---

## 8. 证据文件

```
trace-r9-gchain/
├── REPORT_G-CHAIN.md                本报告
├── ring1-writer.md                  环1 加载与交付记录
├── ring2-reviewer.md                环2 加载、覆盖矩阵、判词
├── ring3-planner.md                 环3 加载与四问回答
├── ring4-collab.md                  环4 双向验证（rc/events/blob）
├── ring4a.{rc,out,err}              无记录 → rc=2
├── ring4b.{rc,out,err}              有记录 → rc=0
├── events-before.jsonl / events-after.jsonl
└── production-baseline.txt          生产 SHA（前后一致）
```
