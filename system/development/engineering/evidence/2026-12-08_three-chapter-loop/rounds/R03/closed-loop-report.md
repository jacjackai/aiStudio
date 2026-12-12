# R03 隔离环境真实规划闭环测试报告（回应 Q5b 唯一阻断项）

> 落档：2026-12-09 00:4x +08:00｜执行席位：本席（规划/工程）｜证据：`sandbox/closed-loop-evidence.json`｜复现脚本：`sandbox/build_and_run.py`

## 1. 为什么做这个测试

R02 GPT 判词 **85/100 · HOLD**，唯一阻断项 Q5b（7/10）：

> 「这不是要求把压力测试件强行写入正式作品，而是要求证明**机制在隔离测试环境中确实能执行真实的规划产物更新、失效传播和下一章派工**。」

缺口的确切位置在 R02 人物状态变化记录 §5：

> 「本测试件不并入 001 canon，故不写回 planning_state.json；在真实项目中此类裁定**须走** refresh_planning_artifact.py 与派工闸。」

「须走」是声明，不是证据。本次把「须走」变成「已走通」。

## 2. 设计原则

| 原则 | 落实 |
|---|---|
| 真实实现 | 只调用 `system/review/refresh_planning_artifact.py` 与 `system/review/check_planning_dependencies.py`，**未自写模拟闸** |
| 隔离 | state 与 card 均为 `R03/sandbox/` 副本；001 canon 仅被只读一次用于算 SHA |
| 零写入 | `planning_state.json` 前后 SHA 完全一致（§6） |
| 可复现 | 单脚本 `build_and_run.py`，一条命令重跑，产出结构化证据 JSON |
| 决策不上升 | 裁定由规划席 `novel-chapter-planner` 自签入 `decisions`（DEC-R03-04），未上交作者裁决 |

## 3. 证明链条（逐条对应 GPT 列出的四步）

**① 正文产生人物经历**（R03 三章正文，未改动）
- `E-R03-01`：可可发现药箱贴条上的码与卸货口新秤旁的码相同 → 形成「把两件没头没尾的事连起来」的观察动机（observation / accepted_fact）
- `E-R03-02`：可可顶了阿萍后未道歉 → 关系出现第一道裂（event / accepted_fact，关系债）

**② 规划席记录状态变化**：`R03/character-state-change-01to03.md` §1 新事实 / §2 人物状态变化 / §3 行动后果

**③ 规划席裁定**：§4 → `MODIFY`×2（E3 关系债、E2 观察动机）/ `KEEP`×1（E1 灰鸟）/ `INVALIDATE`×1（ch02 过早判断）。登记为 `DEC-R03-04`。

**④ 真实规划产物更新与派工**（沙盒内真实执行）
1. 两条涌现事实入 `facts`（accepted_fact）
2. `plan_version` 1 → 2（涌现改变规划）
3. **失效传播**：既有 3 张卡 + 新增 `chapter-card-04` 全部标 `STALE` 并写 `stale_reason`
4. 独立规划复核证据 `EV-R03-REVAL-04` 登记入 `evidence_registry`（status=verified / evidence_type=planner_revalidation / card_sha256 / verdict=REPLAN_PASS）
5. `refresh_planning_artifact.py` 凭复核记录重验证 STALE 卡 → `ACTIVE`
6. `check_planning_dependencies.py` 派工闸 `PASS`（下一章可派工）

## 4. 真实命令与输出（摘自 closed-loop-evidence.json）

| 阶段 | 命令 | rc | 真实输出 |
|---|---|---|---|
| B 前置闸 | `check_planning_dependencies.py --state sandbox/planning_state.json --card sandbox/第04章.md --chapter 04` | **2** | `[BLOCKED] 章节卡已标记 STALE: chapter-card-04` / `[BLOCKED] 规划版本已变化且未完成兼容性复核` / `BLOCKED` |
| C 重验证 | `refresh_planning_artifact.py --state … --card … --artifact-id chapter-card-04 --reviewer novel-chapter-planner --source-ref … --review-record sandbox/review_record.json` | **0** | `[ACTIVE] chapter-card-04 plan_version=2` |
| D 后置闸 | 同 B（此时 state/card 已被 refresh 原地更新） | **0** | `PASS — 事实依赖与规划版本可派工` |

阶段 B 的 `BLOCKED` 是**失效传播真实生效**的证据：涌现改变了规划版本，下游卡在重验证前确实不可派工。

## 5. 13/13 断言全部 PASS

| # | 断言 | 结果 |
|---|---|---|
| 1 | 前置闸因 STALE 阻断 | PASS |
| 2 | 前置闸因规划版本变化未复核阻断 | PASS |
| 3 | refresh 输出 [ACTIVE] 且 plan_version=2 | PASS |
| 4 | 后置闸 PASS 可派工 | PASS |
| 5 | plan_version 提升至 2 | PASS |
| 6 | 涌现事实两条入账且为 accepted_fact | PASS |
| 7 | chapter-card-04 恢复 active | PASS |
| 8 | STALE 原因已清除 | PASS |
| 9 | compatibility_review.method=planner_revalidation | PASS |
| 10 | validated_card_sha256 与实际卡片一致（内容未漂移） | PASS |
| 11 | 卡片 plan_version 与 state 同步为 2 | PASS |
| 12 | 其余历史卡仍 STALE（失效传播真实、逐张推进） | PASS |
| 13 | **001 canon 零写入（前后 SHA 一致）** | PASS |

refresh 落账的 `compatibility_review`：`{"status":"compatible","reviewed_against_version":2,"method":"planner_revalidation","reviewed_by":"novel-chapter-planner","source_ref":"R03/character-state-change-01to03.md#section4-planning-verdict","review_record_ref":"EV-R03-REVAL-04","reviewed_card_sha256":"7ece75…","validated_card_sha256":"e67a3d…"}`

## 6. 001 canon 零写入证明

```
canon_sha_before = 8e0b735d1bf4210645b90d9b0d190c82741c381e6a139cd41da6433df52e177b
canon_sha_after  = 8e0b735d1bf4210645b90d9b0d190c82741c381e6a139cd41da6433df52e177b
```
`projects/001_空心纪元/ledger/planning_state.json` 未被打开写入，正文、章节卡、source.json 亦全程未碰。

## 7. 边界与诚实披露（重要）

- 这是**隔离测试**，不是 001 正式管线。沙盒 state 为构造副本；涌现事实由规划席按「人物状态变化记录」登记，**不是从正文自动抽取**。本测试证明「机制具备执行闭环的能力」，不证明「正式作品已完成大纲演化」——后者需作者授权后按同一路径执行。
- 其余 3 张历史卡**仍保持 STALE**：失效传播是全面的，派工闭环逐张推进，而非一次性全部恢复。这比「只让第04章过闸」更接近真实系统行为。
- 本测试未修改任何通用层脚本；只新增证据与一份可复现脚本。回归测试 `test_dispatch_checks.py` 39/39、`test_review_record_gate.py` 16/16 全绿。

## 8. 复现

```bash
cd /Users/jack/myProject/gpt-novel
python3 system/development/engineering/evidence/2026-12-08_three-chapter-loop/rounds/R03/sandbox/build_and_run.py
# 期望：13/13 通过；all_pass=True；001 canon SHA 前后一致
```
