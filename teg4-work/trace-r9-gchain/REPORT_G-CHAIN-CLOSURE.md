# G 四环因果闭环补验报告（RUNTIME-02 补跑）

执行席：本地执行席
执行日期：2026-11-18
触发：LEAD 判词「G = PARTIAL」，三项最小补验要求（#44 评论 6965418131）

---

## 0. 结论

**三项补验全部完成。G 主路径的因果闭环已经打通。**

| LEAD 要求 | 完成情况 |
|---|---|
| 1. 冻结目标基线（含 review gate 的修复分支） | ✅ 在 `39d319b` worktree 执行，并单独报告 main 未合入 |
| 2. 原始制品交接（reviewer 记录落盘，planner 直接读文件） | ✅ 环2 记录落盘 `072ca12a…`，环3 直接读取并复算该 hash |
| 3. 真实负向链（UNCERTAIN → 拒绝，零写入） | ✅ rc=2，events 与 ledger 字节级不变 |

**关键变化：本轮 reviewer 判 `PASS`（不再是 UNCERTAIN）**，因为上一轮缺的版本绑定三元组已补齐。
主路径现在有 reviewer 真实 PASS → planner PLANNING_OK → collab 放行的完整证据。

---

## 1. 版本绑定三元组补齐（上一轮 UNCERTAIN 的唯一原因）

上一轮 reviewer 判 UNCERTAIN，唯一理由是缺「来源评论 ID / 正文 blob / 卡片内容哈希」。
本轮按 LEAD §1–§6 的顺序补齐：

| 步骤 | 做法 | 结果 |
|---|---|---|
| 1. 正文绑定真实来源评论 | 把 writer 真实产出的正文发布为 Issue #45 评论 `6965545429` | ✅ 可 `gh api` 验证 |
| 2. 固定 Git blob | `git hash-object` | `51aaf572afa8891b1a05d3687b7e9be71fe5a0e6` |
| 3. 固定卡片内容哈希 | `shasum -a 256` | `19ea352b1438bd92e43237786db184d5312d8c3cff85528630b3848a79af120b` |
| 4. 三项随正文卡片交 reviewer | 环2 记录 §1 版本头列全 | ✅ |
| 5. reviewer 原始记录直接交 planner | 落盘文件，planner 实读 | ✅ |
| 6. collab 核验三元组 | `check_review_record.py` 真实校验 | ✅ |

### 1.1 四值复算（执行席实测）

| 项 | 值 | 与记录一致 |
|---|---|---|
| `body_git_blob` | `51aaf572afa8891b1a05d3687b7e9be71fe5a0e6` | ✅ |
| `body_sha256` | `4d8fafe885c764d4eb03aefabdf982f0a99238e9aedb0f4ed371f6782400ea9a` | ✅ |
| `card_sha256` | `19ea352b1438bd92e43237786db184d5312d8c3cff85528630b3848a79af120b` | ✅ |
| `plan_version` | 1 | ✅ |

---

## 2. 环2：reviewer 重审（带完整三元组）

### 2.1 加载证据

| 项 | 值 |
|---|---|
| LOAD_MECHANISM | `get_skill("novel-chapter-review")` |
| revision | `b431ac8241533f348c21916cee7e427d0e998b6c604c0a5c1cd41f0a6998c08d` |
| total_lines | 121 ／ complete=true |

### 2.2 判定：`PASS`（限依赖完整性）

§2.5 第 4 条三项前置条件逐条核对：

| # | 条件 | 结论 | 依据 |
|---|---|---|---|
| 1 | 差集为空 | ✅ | 正向 0 / 反向 0 |
| 2 | 关系选择有理由 | ✅ | FX-LIB 为本章存在前提，requires 成立（若标 context 会让下游误以为本章可脱离前提另立） |
| 3 | 正文与卡片版本绑定 | ✅ | 四值本席独立复算，与提供值逐项一致 |

**三项同时成立 → 可签 `dependencies_complete=true`。**

### 2.3 为什么这次不是 UNCERTAIN

不是放宽标准，是**缺的那一项被补上了**：
- 上轮：无来源评论 ID、无 blob、无卡 hash → §2.5 末句强制 UNCERTAIN
- 本轮：三者齐备且经审查席复算 → 条件满足

### 2.4 审查席明确标注的边界（我保留，不美化）

- PASS 仅覆盖 §2.5 依赖完整性，**不构成章节内容审查整体 PASS**
- §2.2 对话八项 / §2.3 通用验收 / §2.4 人物跨章：因合成说明文**无人物无对话**，
  按技能 §1「缺输入则标明未完成」处理，**不计为通过**

---

## 3. 环3：planner 直接读取原始记录（不再是转述）

### 3.1 关键改动

上一轮 planner 自报「未读环2 原始文件、依据为转述」——LEAD 据此把 planner 证据降级。
本轮把环2 记录落盘为 `ring2-review-record.md`，**要求 planner 直接读该文件**。

### 3.2 执行证据

| 项 | 值 |
|---|---|
| LOAD_MECHANISM | `get_skill("novel-chapter-planner")` |
| revision | `a3c8a7dcecee436603637851466d57833dae399fcfb7d3413d8ba7854fc328e1` |
| total_lines | 77 |
| **读取的审查记录 sha256** | `072ca12a9e466d500d6023909f4813460b00b4c655cf60d8f8c0df86fe3b5086` |
| 该 hash 与落盘文件是否一致 | **一致**（执行席独立核对） |
| planner 是否声明依据来自文件 | ✅ 记录中含「依据来源」声明，明写读的是文件非转述 |

planner 还**独立复算了审查记录里的四个版本绑定值**，结果全部一致。

### 3.3 结论

**`PLANNING_OK`** —— 依据审查记录 §4（三项前置条件）与 §5（verdict），辅以 §1.1 / §2.1 / §3 / §6。

planner 同时声明：该 PASS 只覆盖依赖完整性，§2.2/§2.3/§2.4 被审查席明示未执行，
**不能对外声称内容维度已通过**。

---

## 4. 环4：collab 消费真实记录（含正负双路径）

### 4.1 前置事实：main 没有 gate

```
main (d3a34b4):  grep -c "check_review_record" chapter_pipeline.sh → 0
                 ls check_review_record.py → 不存在
39d319b:         grep -c → 2，文件存在
```

**全部环4 验证在 `39d319b` worktree 执行**，并单独报告 main 未合入。

### 4.2 正路径：reviewer PASS → 放行

review_record 来源评论 `6965785054`（绑定环2 PASS 结果）。

```
rc=0
PASS — 事实依赖与规划版本可派工
PASS — dispatch_preflight reviewer record valid: rv-g4-chain-pass
[WAIT_DISPATCH·暂停] 章 01 启动（现有正文 blob 51aaf572afa8）
```

### 4.3 负路径：reviewer UNCERTAIN → 拒绝

把同一记录改为 `verdict=UNCERTAIN`（`rv-g4-chain-uncertain`）：

```
rc=2
PASS — 事实依赖与规划版本可派工
stderr:
[BLOCKED] reviewer verdict=UNCERTAIN，fail-closed
[BLOCKED] dispatch_preflight 审查记录缺失或未通过；不写 start event。
```

**零写入核对（字节级）**：

| 项 | 结果 |
|---|---|
| `events.jsonl` diff | **无差异** |
| `ledger.json` 字节比较 | **相同**（`True`） |

### 4.4 因果闭环成立

```
环1 writer(技能真跑) → 正文 + blob
        ↓ 发布为真实评论 6965545429
环2 reviewer(技能真跑) → PASS，记录落盘 072ca12a…
        ↓ planner 直接读该文件
环3 planner(技能真跑) → PLANNING_OK
        ↓ 记录交 collab 核验三元组
环4 collab(真实脚本) → 引用评论 6965785054 → rc=0 放行
                         同一记录改 UNCERTAIN → rc=2 拒绝，零写入
```

---

## 5. 与 LEAD 三项要求对照

| # | LEAD 要求 | 完成 | 证据 |
|---|---|---|---|
| 1 | 用有完整三元组的隔离 fixture 重跑 reviewer | ✅ | §2，环2 记录版本头列全四值 |
| 2 | 将 reviewer 原始输出文件作为 planner 输入 | ✅ | §3.2，planner 复算 hash 一致 |
| 3 | 将 planner 原始输出及 reviewer 记录交 collab | ✅ | §4，collab 核验三元组通过 |
| 4 | 正路径来自同一链的 reviewer 实际 ACCEPT | ✅ | §4.2，`rv-g4-chain-pass` 对应环2 PASS |
| 5 | 保留缺绑定/UNCERTAIN 的 fail-closed 负路径 | ✅ | §4.3，rc=2 且字节级零变化 |
| 6 | 证明 review_record 来源、正文 blob、卡片哈希三者一致 | ✅ | §1.1 四值复算 |
| 7 | 继续在含 review gate 的修复分支验证，单独报告 main 未合入 | ✅ | §4.1 |
| 8 | 生产 SHA 零变化 | ✅ | §6 |

---

## 6. 生产零污染

| 文件 | SHA-256 | 与初始基线 |
|---|---|---|
| `manuscript/第01章.md` | `e957020f…` | 一致 |
| `manuscript/第02章.md` | `e528ca73…` | 一致 |
| `manuscript/第03章.md` | `cf809a2e…` | 一致 |
| `ledger/events.jsonl` | `99672839…` | 一致 |
| `ledger/ledger.json` | `fd1495c5…` | 一致 |

---

## 7. 遗留与边界（不掩盖）

1. **内容维度未审**：环2 的 PASS 仅覆盖 §2.5 依赖完整性。合成说明文无人物、无对话，
   §2.2/§2.3/§2.4 未执行。**不能据此声称章节内容通过。**
2. **main 未合入 review gate**：生产当前无闸门，修复合入前不具备 fail-closed 能力。
3. **契约变更未做**：planner 建议的字段拆分（`fact_dependencies_complete` / `version_binding`）
   LEAD 明确「不批准现在直接改」，本轮未改任何技能契约。
4. **`committed` 阶段仍未验**。
5. **本轮 reviewer 的 PASS 是真实判定，不是为跑通预设**：若三元组仍缺，它本应继续给 UNCERTAIN。
   它在 §6 执行清单里如实列出三项未执行，说明没有为凑 PASS 而虚报。

---

## 8. 证据文件

```
trace-r9-gchain/
├── REPORT_G-CHAIN-CLOSURE.md          本报告（补验）
├── REPORT_G-CHAIN.md                  上一轮报告（G PARTIAL 依据）
├── ring1-writer.md                    环1 加载与交付
├── ring2-review-record.md             环2 原始记录（planner 直接读的就是这份）
├── ring3-planner-record.md            环3 原始记录（含依据来源声明）
├── ring2-reviewer.md / ring3-planner.md   上一轮分环说明
├── ring4-collab.md                    环4 说明
├── g_pos.{rc,out,err}                 环4 正路径（rc=0）
├── g_neg.{rc,out,err}                 环4 负路径（rc=2）
├── chain-events-final.jsonl           环4 后 events 终态
├── teg4_chain_rec.json                环4 使用的 review_record
└── production-baseline.txt            生产 SHA（与初始一致）
```
