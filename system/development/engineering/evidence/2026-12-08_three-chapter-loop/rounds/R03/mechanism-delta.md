# R03 机制增量（workflow 修正留档）

> 触发：GPT R02 判词 85/100 · HOLD，唯一阻断项 Q5b「纸面演示 ≠ 真实管线执行」。
> 本轮严格遵守 GPT「不再大改正文、不堆涌现案例」指令，机制改动只落在**通用协议条款**与**可复现验证基础设施**。

## 一、通用层改动（无作品专名、不给写手加负担）

### 1. 涌现协议新增 §8.2 闭环证据标准
文件：`system/creative-emergence-evaluation-protocol.md`（英文，与协议主体一致）

五条硬要求：
1. **真实脚本，不用模拟**：必须调用 production 的 `refresh_planning_artifact.py` 与 `check_planning_dependencies.py`；手写 mock 闸不算证据。
2. **失效传播的负证据**：重验证前派工闸必须真的 BLOCK 下游卡（STALE／版本不一致）。若涌现改了 plan_version 而卡仍可派工，闸就是摆设。
3. **恢复的正证据**：重验证后卡变 ACTIVE、新 plan_version、闸 PASS，且 `compatibility_review.method=planner_revalidation`、`validated_card_sha256` 与卡片一致。
4. **零污染**：用参数化 `--state`/`--card` 隔离测试，比对权威 state 文件前后 SHA-256。「证明能力」与「改动 canon」必须解耦；测试件不必也不得写进正式作品。
5. **全面传播、逐张恢复**：plan_version 变化应让所有受影响卡 STALE，重验证逐张推进，不得为了过一张闸而一次性全恢复。

条款末尾明确：**只约束规划席与工程席，不给写手增加任何交付物、字段或约束**——写手输出仍只有正文全文。

### 2. 沿用的 R01 改动（本轮未重复造轮子）
- `system/templates/character-state-change.md`（人物状态变化记录模板）
- `system/skills/novel-chapter-planner/SKILL.md` §1 强制读取清单 + §4 路由（下一章卡须读上一章状态记录）
- 涌现协议 §8.1（规划席吸收涌现的载体）

## 二、验证基础设施（证据件，非通用层）

| 制品 | 作用 |
|---|---|
| `R03/sandbox/build_and_run.py` | 可复现编排：构造隔离沙盒 → 前置闸 → refresh → 后置闸 → 落账/零污染核验，13/13 断言 |
| `R03/sandbox/closed-loop-evidence.json` | 结构化证据（真实命令、rc、输出、前后 SHA、断言） |
| `R03/closed-loop-report.md` | 人读报告，含边界与诚实披露 |
| `R03/sandbox/watch_gpt_r03.sh` | 通宵后台监听：持续抓会话快照直到判词生成 |

## 三、本轮三条机制认识

1. **示例能演示 ≠ 管线能执行**：机制类验收要的是脚本输出（含 rc 与前后状态），不是一份写得很像的 Markdown。这条已上升为协议 §8.2。
2. **负证据比正证据更值钱**：「前置闸 BLOCKED」证明失效传播真实生效；只展示「最终 PASS」无法排除闸被绕过的可能。
3. **清洁性优化的方向**：规划席应**保护人物状态**（关系未修复、观察动机已形成），把「怎么表现」交还写手，而不是规定「必须递台阶／必须看码」。采纳 GPT R02 建议，第04章卡两条 MODIFY 已改。

## 四、未做与边界

- 未修改任何通用层 `.py` 脚本（避免破坏既有闸）；回归测试 `test_dispatch_checks.py` 39/39、`test_review_record_gate.py` 16/16 全绿。
- 未改 001 canon 正文／章节卡／`planning_state.json`（前后 SHA 一致）。
- 未 push；另一席位未提交的 skills 改动全程未碰。
- 隔离测试的沙盒 state 为构造副本，涌现事实由规划席按记录登记，**不是从正文自动抽取**；证明的是「机制具备执行闭环的能力」，不等于正式作品已完成大纲演化。
