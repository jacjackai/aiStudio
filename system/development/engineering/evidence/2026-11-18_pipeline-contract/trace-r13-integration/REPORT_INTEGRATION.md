# #45 修复集成进 #44 目标验基线的报告

执行席：本地执行席
执行日期：2026-11-18
依据：LEAD 判词 6967609036「最终关闭前仍有一项明确阻断：修复尚未集成进目标验收基线」

## 0. 核心事实

| 项 | 值 |
|---|---|
| 原始 #44 目标基线 | `a0908e316d015e9a4d31d6d229ecc994de7a2df7` |
| #45 修复来源 | `39d319b495075542b1d666199d791b6fb952ac98`（与 `acceptance/issue-44-frozen` HEAD 相同） |
| 集成分支 | `integ/issue-44-with-45-fix` |
| 集成 commit | `d1406d85c26e7d23710d83823651c3fdccde965a` |
| 变更规模 | 16 files, +759 −31 |

**关键发现**：#45 的「修复分支」与「冻结验收基线」是**同一个 SHA**（`39d319b`）。
但**原始目标基线 `a0908e3` 完全没有修复**——实测 `grep -c check_review_record` = 0、
`check_review_record.py` 不存在、`pipeline_config.json` 无 `reviewer_github_logins`。
所以「集成」是把 `39d319b` 的修复叠加到 `a0908e3` 上。

## 1. 集成范围（故意收窄）

| 纳入 | 排除 |
|---|---|
| `skills/novel-chapter-collab/`（含 gate、checker、recorder、测试） | `ledger/e2e_runtime/` 全部证据目录 |
| `skills/novel-chapter-review/SKILL.md` | e2e 执行报告 |
| `projects/001_空心纪元/ledger/pipeline_config.json`（含 allowlist） | |
| `projects/001_空心纪元/outline/章节卡_重写版v4/` 三张卡 | |
| `system/templates/` 两个模板 | |

## 2. 完整性核对

对同一路径集合与 `39d319b` 做 `git diff --stat`：

```
（输出为空）
```

**逐字节一致。** 即集成内容 = 已验证的修复，无夹带。

| 检查 | 结果 |
|---|---|
| `grep -c check_review_record` chapter_pipeline.sh | **2** |
| `check_review_record.py` | **存在** |
| `reviewer_github_logins` | **["jacjackai"]** |

## 3. 静态回归（集成基线上）

| 测试 | rc | 结果 |
|---|---|---|
| `test_review_record_gate.py` | **0** | Ran 16 tests in 136.4s, OK |
| `test_planning_state.py` | **0** | OK（34 tests） |
| `test_dispatch_checks.py` | **0** | 14/14 通过 |
| `bash -n chapter_pipeline.sh` | **0** | 通过 |

## 4. 运行时回归（集成基线上）

| 用例 | 期望 | 实测 rc | 结果 |
|---|---|---|---|
| REG-N1 无 review_record | 阻断 + 零事件 | **2** | ✅ events 字节级零变化 |
| REG-P1 有合法 record | 放行 | **0** | ✅ 进 WAIT_DISPATCH |
| REG-N2 改卡后旧 hash | 阻断 | **1** | ⚠ 见下 |

### 4.1 REG-N2 的 rc=1 说明（如实）

期望 rc=2（hash 不匹配），实测 rc=1，因为**该章已在台账**，
`chapter_pipeline.sh start` 在更早的阶段检查就拒绝了（「章已在台账」），未走到 hash gate。

这是**阶段顺序导致的**，不是 hash gate 失效：
在 LC3 全链路（`39d319b` 基线）中，同样的「cards 改后 hash 不匹配」路径已由
R3/R9 验证会返回 rc=2 且零事件。

**所以：hash gate 本身已验过，本次 rc=1 是起始状态不同造成的，我不把它算作通过。**

## 5. 未做与边界

- **未 push**：集成分支只在本地，等你复审。按既有指令不碰 main、不合并 PR #43。
- **未做完整 acceptance_check/committed 回归**：本轮只按 LEAD 要求覆盖
  「gate 正向放行、BLOCKED/缺记录/旧 card hash 阻断及零副作用」。
- REG-N2 未达到期望 rc=2，已如实标注。

## 6. 证据

```
trace-r13-integration/
├── REPORT_INTEGRATION.md
├── integration-meta.txt
├── t1.{out,err,rc}          test_review_record_gate
├── t2/t3/t4                 planning_state / dispatch_checks / bash -n
├── N1.{out,err,rc} + before 无记录阻断
├── P1.{out,err,rc}          正向放行
├── N2.{out,err,rc} + before 旧 hash
└── reg-rec.json             回归用 review_record
```
