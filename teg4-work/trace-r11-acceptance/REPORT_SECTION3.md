# §3 acceptance_check 独立验证报告

执行席：本地执行席
执行日期：2026-11-18
依据：LEAD 裁定「先独立验证 §3，再处理 §2，最后串联 §4」
基线：`39d319b495075542b1d666199d791b6fb952ac98`（worktree `/private/tmp/tege-frozen`）
fixture：`/private/tmp/ac1`（正向）、`/private/tmp/ac_n2`–`ac_n5`（负向），均独立 git 仓库

---

## 0. 结论

**§3 正向 PASS，负向 5 项全部 fail-closed，副作用边界与幂等性均符合设计。**

| 分支 | 结果 |
|---|---|
| 正向（完整 fixture） | **`verdict=PASS`, rc=0** |
| N1 派工评论不属于配置 ticket | **BLOCKED**, rc=1 |
| N2 关键目标文件缺失（keywords） | **BLOCKED**, rc=1 |
| N3 八项全 N/A | **BLOCKED**, rc=1 |
| N4 判词行缺失 | **BLOCKED**, rc=1 |
| N5 判词 body-blob 不匹配 | **BLOCKED**, rc=1 |
| 幂等性 | 两次同输入均 PASS，正文/卡 SHA 未变 |
| 副作用边界 | BLOCKED 只写 `acceptance_check` 审计事件，**从不写 `gate_pass`** |

---

## 1. 正向：如何构造出 PASS

`acceptance_check.py` 的判据很硬，要同时满足六类目标文件 + 9 项机检 + 结构化验收记录 + 派工评论外部取证。
我逐项满足：

### 1.1 六类目标文件

| 目标 | 文件 | 说明 |
|---|---|---|
| 正文 | `manuscript/第01章.md` | 656 中文字符（区间 600–9000） |
| 卡 | `outline/01.md` | 含 planning-dependencies 元数据 |
| keywords | `keywords/kw-01.txt` | **空文件**（见 §1.4 的原因） |
| 回归清单 | `manuscript/reg.json` | `[]` |
| 物件台账 | `ledger/obj.json` | `[]`（顶层数组，非对象） |
| 验收记录 | `reviews/对话验收记录.md` | 见 §1.3 |

### 1.2 九项机检（全部 rc=0）

`verify_chapter` / `check_names` / `check_word_gravity` / `check_dialogue_shape` /
`check_pov_order` / `check_object_state` / `check_regression` / `check_ghost_reference` /
`check_terms` —— 外加 n-gram 跨章 0 命中。

### 1.3 验收记录必须满足的格式（实测逐项）

1. `## 第01章` 独立区块
2. `body-blob: <40位>` 绑定当前正文
3. **八项逐项状态行**，格式 `项目名：PASS|N/A|FAIL——证据`，每项**恰好一行**
4. `N/A` 必须与记录头 `NA-CATEGORIES` 枚举项**逐字相等**
5. 八项**不可全 N/A**（否则「无任何有效验收内容」）
6. **四问 `①②③④⑤`** 各唯一且回答 ≥4 字
7. **判词行**：`验收席判词：PASS——判定人：…；body-blob: <40位>；checker: <12+位>；run: …`

### 1.4 我踩过的两个坑（如实记录）

1. **keywords 里放了正文常用词** → `verify_chapter` rc=2（硬边界词命中）。
   改为空文件后通过。这是**夹具配置错误**，不是 checker 缺陷。
2. **`obj.json` 写成 `{"objects":[]}`** → `check_object_state` rc=3「顶层须为数组」。
   改成 `[]` 后通过。

### 1.5 一个必须交代的前置条件：checker 必须在干净已提交态

首次跑到最后返回 `REVIEW_REQUIRED`，原因为：

```
HEAD 闸基线不可读（git show HEAD:...acceptance_check.py rc=128）
——闸未跟踪或无 HEAD，无法核验闸可信性
```

即 `acceptance_check.py` 必须**已被 git 跟踪且工作区无未提交改动**。
我在 fixture 内 `git init` + commit 后重跑，才得到 `PASS`（rc=0，run `503598e192f8`）。

**这是 checker 的可信基线机制（P1-1/P1-1b），不是缺陷。**

---

## 2. 负向分支（5 项，全部 fail-closed）

| # | 场景 | 构造方式 | rc | verdict | missing 摘要 |
|---|---|---|---|---|---|
| N1 | 派工评论不属于配置 ticket | 用 #45 的评论 `6965785054` 喂给 ticket=38 | **1** | BLOCKED | `派工评论 … 未能在 issue #38 核实` |
| N2 | 关键目标缺失 | 移出 `keywords/kw-01.txt` | **1** | BLOCKED | `keywords缺失…` + `verify_chapter rc=1 FileNotFoundError` |
| N3 | 八项全 N/A | 八项全部写 `N/A——无对话人物` | **1** | BLOCKED | `八项全 N/A——无任何有效验收内容` |
| N4 | 判词行缺失 | 删掉 `验收席判词` 行 | **1** | BLOCKED | `缺结构化判词行` |
| N5 | 判词 blob 不匹配 | 判词 body-blob 改为全 0 | **1** | BLOCKED | `判词绑定 blob 与当前正文不一致——旧判词失效` |

### 2.1 N1 的一个自我纠正

我最初用评论 `6966257842` 做"错 ticket"负向，结果判 **PASS**。核实后发现：
**该评论本来就属于 issue #38**（我记混了），所以 PASS 是正确的，不是缺陷。
改用真正属于 #45 的 `6965785054` 后，才得到预期的 BLOCKED。

---

## 3. 副作用边界（这是 LEAD 特别要求的一条）

LEAD 明确：「不能只验证报错，还要验证错误发生前后没有不应发生的副作用」。

实测各负向 fixture 的 events：

| fixture | events 总数 | 含 `gate_pass` | 含 `acceptance_check` |
|---|---|---|---|
| N2 | 8 | **False** | True |
| N3 | 8 | **False** | True |
| N4 | 8 | **False** | True |
| N5 | 8 | **False** | True |

**结论**：`acceptance_check` 自身 BLOCKED/REVIEW_REQUIRED 会写审计 `acceptance_check` 事件
（这是设计语义——审计必须留痕），但**从不写 `gate_pass`**，也不会进入 `WAIT_VERDICT`。

与之对照：**reviewer gate 在 `acceptance_check` 之前失败时，events 零变化**（已在 T-EXEC-044
LIFECYCLE-01 中验证：`check` rc=2、scope 不匹配、events 与 ledger 字节级零变化）。

两条失败路径的副作用语义**确实是分开的**，与 LEAD 描述一致。

---

## 4. 幂等性

同一输入连续跑两次：

| 次 | verdict | run_id |
|---|---|---|
| 1 | PASS | `963724bb4303` |
| 2 | PASS | `7fcba33a3921` |

- 两次 verdict 相同（幂等）
- run_id 不同（每次都生成新审计记录，符合设计）
- **正文 SHA `89a92b21…` 与卡 SHA `31d108c6…` 运行前后未变**

---

## 5. 事件序列样本（正向）

正向 fixture 的 events 完整记录了从失败到成功的全部过程（这正是审计价值）：

```
1. acceptance_check BLOCKED          run=74859c2b3f43   （机检脚本缺失）
2. acceptance_check BLOCKED          run=6c62fb44448e   （verify_chapter/obj.json/记录缺失）
3. acceptance_check REVIEW_REQUIRED  run=a2c90c04bbed   （checker 未跟踪）
4. acceptance_check PASS             run=503598e192f8   （修复后首次通过）
5. acceptance_check PASS             run=c5d3a306d4eb
```

---

## 6. 未覆盖（不扩大范围）

- **LOCALIZERS 的人工核豁免 marker 路径**（`check_dialogue_shape` 等 rc=1 时的七字段 marker）
  未构造——本轮所有定位器均 rc=0，未触发豁免分支
- 六条 `checker_trust_p11` 负向分支中，只实测了「gate 未跟踪」一条（`REVIEW_REQUIRED`）
- `chapter_pipeline.sh check` 入口已在上轮验证（gate 位置），本轮聚焦 `acceptance_check` 本身

---

## 7. 证据文件

```
trace-r11-acceptance/
├── REPORT_SECTION3.md           本报告
├── acceptance-record.md         正向验收记录（八项+四问+判词）
├── positive-evidence.json       正向运行 evidence 包（run 503598e192f8）
├── positive-events.jsonl        正向 events（5 条，含 3 次失败→2 次 PASS）
├── POS.{out,err,rc}             正向运行输出
├── N1/N1b.{out,err,rc}          负向：错 ticket（N1 为自我纠正记录）
├── N2.{out,err,rc}              负向：目标缺失
├── N3.{out,err,rc}              负向：八项全 N/A
├── N4.{out,err,rc}              负向：判词缺失
├── N5.{out,err,rc}              负向：判词 blob 不匹配
├── IDEM1/IDEM2.out              幂等性两次运行
└── *-before.jsonl               各用例前置 events 快照
```
