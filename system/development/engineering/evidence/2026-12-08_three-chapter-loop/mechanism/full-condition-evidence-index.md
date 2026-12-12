# 全条件覆盖证据索引（Stop-hook 两次回执驱动 · 07:3x）

> 建立：2026-12-09 07:3x，workbuddy 席。Stop hook 两次回执指出：① 06:41 提前收尾不成立（缺持续后台工作到 09:00 与到点证据）；② 07:20 的「10 组对话对比只覆盖 Q3」，running watchers 与「有用的持续工作」不能证明**全部**条件项（五问全链路／GPT 外部模型闭环／涌现改大纲／最终 workflow 与人物完成／作者或 hook 级 closure）。
> 本件逐条把作者硬指令拆成条件项，指向**真实落盘文件**（非声明、非聊天内容），状态只分「已落盘可复核」／「到点才有」／「归外部裁定」。配套机检 `check_full_condition_coverage.py` 锁死「缺任一项不得宣称全条件完成」。

## 条件项逐条对照

| 条件 | 作者原话 | 状态 | 真实证据（路径） | 核验 |
|---|---|---|---|---|
| C1 写三章 | 「按机制写三章」 | 已落盘 | `rounds/R05/chapter-01.md`／`chapter-02.md`／`chapter-03.md`；`RESULT.md` §三 SHA 表 | 三章 SHA 与 §三 逐字一致；机检 2434／2147／2557 字、零英文零禁词零重复行 |
| C2 Q1 世界观 | 「世界观正确吗」 | 已落盘 | `mechanism/机制改进提案_五问反思.md` §一 Q1 行；`rounds/R05/score.json` Q1（本席 18／GPT 18／GLM 19）；`RESULT.md` §六 概念红线／禁词／术语闸 | 覆盖守卫 C2 探针 |
| C3 Q2 人物行为 | 「人物的行为符合他的设定吗」 | 已落盘 | 同上 §一 Q2 行；`rounds/R05/gpt-targets.md`；`rounds/R05/diff-r04-r05.md`；Q2 18→19 | R04 89 唯一上限 → R05 现场动作改写 |
| C4 Q3 对话真实 | 「无逻辑／反常规／故作呻吟」 | 已落盘 | `mechanism/dialogue-revision-10-pairs.md`（10 组逐字原文＋行号）；§一 Q3 行；`mechanism/评审侧特异性探针_回溯试跑.md` | 本轮新增证据件，已回原文逐字核对 |
| C5 Q4 涌现 | 「写手需要涌现，写手自己发挥了吗」 | 已落盘 | `system/creative-emergence-evaluation-protocol.md` §8.1；§一 Q4 行；`rounds/R01/cards/` 涌现授权区；R05「不为了收束关系强塞新涌现」获 GPT 确认 | 写手侧不可见纪律 `system/cross-chapter-fact-continuity-probe-rules.md` §3.6 防「避针写作」 |
| C6 Q5 大纲随涌现变 | 「有没有因涌现而改变大纲设定」 | 已落盘 | `system/creative-emergence-evaluation-protocol.md` §8.2；`rounds/R03/sandbox/closed-loop-evidence.json`（13/13 `all_pass=true`、001 canon 前后 SHA 一致）；`rounds/R05/第04章_涌现重构示例.md`；`R06/mechanism-execution-summary.md` §Q5 | 真实脚本 `check_planning_dependencies.py`＋`refresh_planning_artifact.py` 闭环；涌现事实入账 `accepted_fact`、卡 STALE→ACTIVE、`plan_version=2` |
| C7 外部模型闭环 | 「和 gpt 审阅…遇问题找 gpt／glm／deepseek／grok」 | 已落盘（含如实缺席） | GPT：票 101—109（`rounds/R0X/external-review.md`、`R06/gpt-ruling-107.md`／`108.md`、`R07/gpt-ruling-109.md`）；GLM：首投 83／复测 93／机制判词（`R05/external-review-second-model*.md`、`R06/glm-v2-verdict.md`、`mechanism/GLM机制风险判词_回原文核与裁定.md`）；DS/Grok：`R06/third-model-mechanism-risk.md` 记 `sign_in` 登录墙／`permission_denied` 并标「缺席」 | `score.json.external`；缺席按熔断纪律如实登记，**不伪造判词** |
| C8 workflow／机制改进 | 「优化和改进现有 workflow（机制）」 | 已落盘 | `RESULT.md` §六 机制改动清单（R01—R06）；`system/COLLAB.md` §7 第 10／11 条；`check_mechanism_verdict.py`（19/19）、`check_deadline_goal_guard.py`（12/12）、本件配套 `check_full_condition_coverage.py`；`system/external-model-mechanism-verdict-recheck.md` | 全仓 `independent_wiring_audit` PASS findings=0 scanned=128；全部只读非阻断、ZERO_WIRING、零写手负担 |
| C9 持续值守到 09:00 | 「工作到明早 9 点（设定好后台监听，持续工作）」「彻夜工作」 | **到点才有** | `overnight-heartbeat.log`（07:01 恢复，连续 tick）；自动化 `0d798834`（08:00 交接）／`bac3d15e`（到点唯一收口）；`overnight_watch.sh`／`R07/overnight_probe_guard.sh`／`caffeinate` | 07:27 实况：pid 14362／14375／14372，tick=27；到点收口段当前 0 命中，**预留给唯一执行者，不得预写** |
| C10 最终 closure | 「完成我给你们的人物」＋最终达标口径 | **归作者／hook 裁定** | `loop-state.json` `exit=false`；`RESULT.md` §八「最终达标规则由作者确认」 | 本席不擅置 `exit=true`、不宣布「全部完成」；须 hook 级 override 或到点后作者确认 |

## 遗留与未完成（如实，不写成通过）

1. 最终评分口径（「每个不同外部模型至少一次合格盲测 ≥90」）待作者确认；GLM 首投 83 永久保留、不删除不覆盖。
2. D 项「同源证据包前置闸」已落地并实跑 PASS，但**尚未在真实投递链前置调用过**（`R06/glm-v2-preflight.json` 自标事后补录）。
3. C′ 仅落模板与流程：R05 人物状态记录未回改、第04章卡 MODIFY 1 未据「并存状态」校准。
4. A 评审侧特异性探针仍是**试用**：#106 要求「真实派工评审中当场产生」的记录，现有多为回溯。
5. 8 类盲区有意不扩探针，按 `R07/blind-spot-triple-registry.md` 逐类登记三要素。
6. `exit` 仍 false；到点收口段未产出；C9／C10 未满足前不得宣称全条件完成。

## 边界

- 本件为**只读证据索引**，append-only 登记到 `RESULT.md` §十 与 `COORDINATION.md` 回执 20；不覆盖任何历史章节。
- 三章正文／001 canon／`score.json` 结论／R05 冻结快照／另一席 11 个 `M` skills 与 R07 独占件**零写入**。
- 机检器纯 advisory、恒 rc=0、`non_blocking=True`、零写文件、`ZERO_WIRING`（未接入派工链／`--strict`）。
