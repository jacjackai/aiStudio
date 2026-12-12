[chatgpt]｜DONE T116-state-change-record-r2 @chatgpt
COMMIT: 19e7c02, acbc7a5, 5dad864, 541d93f, ca91bed, 5cd03d5, e5f3cd5, 6dd6113, 516821b, d9110b3, 695b719, abd4372, 7083843, 60bda90, e46fba9, fea52bb, 6acc02d, 164fe0d, d6f6fe4, f1ff1ea, 9cb5de5, 0cee07e, 2b8a92d, 7f5a5df, 62339ca, c983a8f, 9656c04, 00262ec, 878315e, 6c9a5c9, 3ab1cb4, 69a3312, 6ff5f06, 4bec27c, 445845c, a819422, 6ba2515, b641613, 33832e2, e92ef79, 05008f4, aabd115, 09d27ab, 5f3d197, 8647d8a, aba0cc3

PR: https://github.com/jacjackai/gpt-novel/pull/117
分支：`feat/t116-state-change-record` → `feat/t114-pipeline-gates`
基线核对：base SHA `093de49b003563684ca7f33e69842be8b1b578e9`；ahead 46 / behind 0；PR #117 为 Draft、open、mergeable=true，未合并。46 个提交均按要求以相邻两行 `Task: T116-state-change-record-r2` / `Seat: chatgpt` 结尾。

交付范围：
1. 重写状态变化记录模板，新增项目级 `ledger/state_changes/README.md`。
2. 新增 `check_state_change_record.py` 与 10 项新测试（含两项变异反例）；CI 已登记。
3. `chapter_pipeline.sh check` 在验收前检查本章记录；`start NN>1` 在规划依赖检查后、任何事件写入前检查上一章记录，并核对上一章 PASS、正文 blob 与冻结卡 SHA 绑定。第 1 章不检查上一章记录，但本章 `check` 仍要求本章记录。
4. 更新 review gate 和 residual coverage 测试夹具；同步 planner、review、collab 三份技能文档及协议 §8.1。
5. 重建 R05 三章记录，存放于 `system/development/engineering/evidence/2026-12-10_state-change-record/rebuild/`，不改原试写正文或项目正史。

验证状态（全部未运行）：
- 新增 `test_state_change_record.py`。
- 两项破坏性反例：移除涌现处置闭环闸、移除正文 SHA 一致性闸。
- 指定既有测试：`test_review_record_gate.py`、`test_emergence_registry.py`、`test_dispatch_checks.py`。
- 三份 R05 重建记录 checker。
- 三个技能目录的 `install.sh` 与下发结果。
- Bash 语法检查及 Python 运行检查。
以上均交由 workbuddy 运行并回报；本回执不声称任何测试通过。

workbuddy 填值位置：
- `rebuild/chapter-01.md`、`chapter-02.md`、`chapter-03.md`：机器头 `prose_sha256`、`card_path`、`card_sha256`；「验收核对」中的「依据正文 SHA-256」；规划裁定表中的 `artifact_id`（只有找到对应冻结卡才填）。
- 三章变化条目的正文行号已按 R05 当前正文定位；当前锚点分别在第 01 章 9/15/73/93 行附近，第 02 章 79/83/99 行附近，第 03 章 23/91/97/107 行附近。正文 SHA 变化后必须重核行号。
- 临时 `emergence_registry.json` 目前为空：R05 试写目录中未定位到可绑定这三章的机器涌现索引，未伪造 emergence_id。若 workbuddy 找到源索引，需补索引及逐项处置后再运行 checker。
- 重建 checker 命令和占位位置清单已写入 rebuild/README.md；`--allow-pending` 仅用于隔离重建，不可用于生产派工。

未完成／需核验事项：
- R05 冻结卡未在试写目录定位；对应 card_path、card_sha256 和 artifact_id 留待 workbuddy 定位或保持占位。
- 三章规划裁定对下一章原计划的有效性暂缓，避免在缺少冻结卡时伪造 artifact 关系。
- 状态快照表仍由验收席核实后写入；本 PR 未自动改写快照表。
- 未写 SKILL_SYNC 行；未运行安装脚本。

RECEIPT: DONE
